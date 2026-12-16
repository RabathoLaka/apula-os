"""Execute a trusted, freestanding ARM64 Mach-O fixture with Unicorn.

This is an app-level execution core, not an iOS environment or Store client.
"""
from dataclasses import dataclass
import argparse
from pathlib import Path
from . import chained_fixups
import struct
import sys

PAGE = 4096
MAX_BYTES = 32 << 20
STACK = 0x6FFF000000
STACK_SIZE = 64 << 10
STOP = STACK + STACK_SIZE
STUBS = STACK - PAGE


class UnsupportedImage(ValueError):
    pass


@dataclass(frozen=True)
class Segment:
    address: int
    size: int
    offset: int
    length: int
    permissions: int


@dataclass(frozen=True)
class Image:
    entry: int
    segments: tuple[Segment, ...]
    fixups: tuple[tuple[int, int], ...] = ()


def load(data: bytes) -> Image:
    if not 32 <= len(data) <= MAX_BYTES:
        raise UnsupportedImage("Executable is empty, truncated or exceeds the size limit")
    magic, cpu, subtype, kind, count, size, _, _ = struct.unpack_from("<8I", data)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x0100000C, 2) or subtype & 0x00FFFFFF != 0:
        raise UnsupportedImage("Use a thin, non-arm64e ARM64 Mach-O executable")
    end = 32 + size
    if end > len(data) or not 1 <= count <= 128:
        raise UnsupportedImage("Invalid Mach-O load table")
    at, entry, platform = 32, None, None
    segments, ordinals = [], []
    libc, dyld, fixup, page_zero = False, False, None, False
    for _ in range(count):
        if at + 8 > end:
            raise UnsupportedImage("Truncated command header")
        op, n = struct.unpack_from("<II", data, at)
        if n < 8 or n % 8 or at + n > end:
            raise UnsupportedImage("Invalid load-command size")
        if op == 0x19:
            if n < 72:
                raise UnsupportedImage("Truncated segment")
            _, _, name, va, vm, file_at, file_len, _, prot, sections, _ = struct.unpack_from(
                "<II16sQQQQiiII", data, at
            )
            if n != 72 + sections * 80:
                raise UnsupportedImage("Invalid segment section table")
            if name.rstrip(bytes(1)) != b"__PAGEZERO":
                if not 0 < vm <= MAX_BYTES or va % PAGE or va < PAGE or va + vm >= 1 << 47:
                    raise UnsupportedImage("Invalid virtual segment")
                if file_len > vm or file_at + file_len > len(data) or prot not in (1, 3, 5):
                    raise UnsupportedImage("Invalid file mapping or unsafe segment permissions")
                segments.append(Segment(va, vm, file_at, file_len, prot))
                ordinals.append(segments[-1])
            elif file_len or prot or page_zero or va:
                raise UnsupportedImage("Page zero must be inaccessible")
            else:
                page_zero = True
                ordinals.append(None)
        elif op == 0x80000028:  # LC_MAIN
            if n != 24 or entry is not None:
                raise UnsupportedImage("Invalid or duplicate entrypoint")
            entry, _ = struct.unpack_from("<QQ", data, at + 8)
        elif op == 0x32:  # LC_BUILD_VERSION
            if n < 24 or platform is not None:
                raise UnsupportedImage("Invalid or duplicate platform command")
            platform, _, _, tools = struct.unpack_from("<4I", data, at + 8)
            if n != 24 + 8 * tools:
                raise UnsupportedImage("Invalid build-tool table")
        elif op in (0xC, 0xE):  # LC_LOAD_DYLIB or LC_LOAD_DYLINKER
            minimum = 24 if op == 0xC else 12
            if n < minimum:
                raise UnsupportedImage("Truncated dylib or linker command")
            rel, = struct.unpack_from("<I", data, at + 8)
            if not minimum <= rel < n:
                raise UnsupportedImage("Invalid dylib or linker name offset")
            name, term, _ = data[at + rel:at + n].partition(b"\0")
            if not term:
                raise UnsupportedImage("Unterminated dylib or linker name")
            if op == 0xC and name == chained_fixups.LIBSYSTEM and not libc:
                libc = True
            elif op == 0xE and name == chained_fixups.DYLD and not dyld:
                dyld = True
            else:
                raise UnsupportedImage("Unsupported dynamic linker or dylib")
        elif op == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
            if n != 16 or fixup is not None:
                raise UnsupportedImage("Invalid chained fixup command")
            fixup = struct.unpack_from("<II", data, at + 8)
        elif op in (0x21, 0x2C):  # LC_ENCRYPTION_INFO / LC_ENCRYPTION_INFO_64
            raise UnsupportedImage("Encrypted and Store-format executables are unsupported")
        elif op not in (0x2, 0xB, 0x1B, 0x1D, 0x26, 0x29, 0x80000033):  # unused metadata
            raise UnsupportedImage(f"Unsupported load command 0x{op:X}: no dynamic linker")
        at += n
    if at != end or entry is None or platform != 2:
        raise UnsupportedImage("Missing iOS build platform or entrypoint")
    ranges = [(s.address, s.address + align(s.size)) for s in segments]
    ranges.append((STUBS, STOP + PAGE))
    ordered = sorted(ranges)
    if sum(hi - lo for lo, hi in ordered) > MAX_BYTES or any(
        hi > next_lo for (_, hi), (next_lo, _) in zip(ordered, ordered[1:])
    ):
        raise UnsupportedImage("Mappings overlap or exceed the memory budget")
    executable = [s for s in segments if s.permissions & 4 and s.offset <= entry < s.offset + s.length - 3]
    if len(executable) != 1 or entry % 4 or entry < end:
        raise UnsupportedImage("Entrypoint is not aligned file-backed code")
    segment = executable[0]
    if (libc or dyld) and fixup is None:
        raise UnsupportedImage("Dynamic binaries require supported chained fixups")
    patches = ()
    if fixup is not None:
        _, symbols = chained_fixups.stub_page(STUBS)
        try:
            patches = chained_fixups.apply_plan(data, fixup, ordinals, symbols if libc else {})
        except chained_fixups.InvalidFixup as error:
            raise UnsupportedImage(str(error)) from error
    return Image(segment.address + entry - segment.offset, tuple(segments), patches)


def align(n: int) -> int:
    return (n + PAGE - 1) & -PAGE


def execute_process(data: bytes, *, stdin: bytes = b"", instruction_limit: int = 100_000):
    if not 1 <= instruction_limit <= 1_000_000:
        raise ValueError("Instruction limit must be between 1 and 1,000,000")
    image = load(data)
    from unicorn import UC_ARCH_ARM64, UC_MODE_ARM, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE, Uc, UcError
    from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X30
    from .darwin_process import DarwinProcess

    machine = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    process = DarwinProcess(stdin)
    process.install(machine)
    for s in image.segments:
        machine.mem_map(s.address, align(s.size), UC_PROT_READ | UC_PROT_WRITE)
        if s.length:
            machine.mem_write(s.address, data[s.offset : s.offset + s.length])
    if image.fixups:
        code, _ = chained_fixups.stub_page(STUBS)
        machine.mem_map(STUBS, PAGE, UC_PROT_READ | UC_PROT_WRITE)
        machine.mem_write(STUBS, code)
        machine.mem_protect(STUBS, PAGE, UC_PROT_READ | UC_PROT_EXEC)
        for address, target in image.fixups:
            machine.mem_write(address, struct.pack("<Q", target))
    for s in image.segments:
        machine.mem_protect(s.address, align(s.size), s.permissions)
    machine.mem_map(STACK, STACK_SIZE, UC_PROT_READ | UC_PROT_WRITE)
    machine.reg_write(UC_ARM64_REG_SP, STOP)
    machine.reg_write(UC_ARM64_REG_X30, STOP)
    try:
        machine.emu_start(image.entry, STOP, timeout=1_000_000, count=instruction_limit)
    except UcError as error:
        raise UnsupportedImage(f"Guest stopped: {error}") from error
    if process.fault:
        raise UnsupportedImage(f"Guest stopped: {process.fault}")
    if process.exit_status is None and machine.reg_read(UC_ARM64_REG_PC) != STOP:
        raise UnsupportedImage("Guest did not return before its execution budget expired")
    return process.result(machine)


def execute(data: bytes, *, instruction_limit: int = 100_000) -> int:
    return execute_process(data, instruction_limit=instruction_limit).status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--stdin", type=Path, help="local file to provide as the guest standard input")
    options = parser.parse_args()
    try:
        with options.executable.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
        stdin = b""
        if options.stdin:
            from .darwin_process import IO_LIMIT
            with options.stdin.open("rb") as input_stream:
                stdin = input_stream.read(IO_LIMIT + 1)
        result = execute_process(data, stdin=stdin)
        sys.stdout.buffer.write(result.stdout)
        sys.stderr.buffer.write(result.stderr)
        if result.returned:
            print(result.status)
        else:
            raise SystemExit(result.status)
    except (OSError, ValueError, ModuleNotFoundError) as error:
        parser.exit(1, f"Apula app core: {error}\n")


if __name__ == "__main__":
    main()
