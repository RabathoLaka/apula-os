"""Build a self-authored, reproducible Apula runtime demonstration IPA."""
import argparse
from pathlib import Path
import plistlib
import struct
from zipfile import ZipFile, ZipInfo

BASE = 0x100000000
CHAIN = 0x2000


def fixture(*, symbol=b"_getpid", start=0, data_segment_prot=1,
            rebase=True, encryption=False, code=None):
    def segment(name, va, offset, length, prot):
        return struct.pack("<II16sQQQQiiII", 0x19, 72, name, va, 4096,
                           offset, length, prot, prot, 0, 0)

    def named(op, length, name):
        size = (length + len(name) + 8) & -8
        return struct.pack("<III", op, size, length).ljust(length, b"\0") + name.ljust(size-length, b"\0")

    names = symbol + b"\0"
    seg_chains = struct.pack("<IHHQIHH", 24, 4096, 6, 4096, 0, 1, start)
    starts = struct.pack("<III", 2, 0, 12) + seg_chains
    imports = 28 + len(starts)
    chain = struct.pack("<7I", 0, 28, imports, imports+4, 1, 1, 0) + starts
    chain += struct.pack("<I", 1) + names
    # adrp x8, +4096; ldr x8, [x8, #8 or #0]; br x8.
    if code is None:
        code = struct.pack("<3I", 0xB0000008, 0xF9400508 if rebase else 0xF9400108, 0xD61F0100)
    commands = [
        segment(b"__TEXT", BASE, 0, 512 + len(code), 5),
        segment(b"__DATA_CONST", BASE + 4096, 4096, 16, data_segment_prot),
        struct.pack("<IIQQ", 0x80000028, 24, 512, 0),
        struct.pack("<6I", 0x32, 24, 2, 17 << 16, 17 << 16, 0),
        named(0xC, 24, b"/usr/lib/libSystem.B.dylib"),
        named(0xE, 12, b"/usr/lib/dyld"),
        struct.pack("<4I", 0x80000034, 16, CHAIN, len(chain)),
    ]
    if encryption:
        commands.append(struct.pack("<6I", 0x2C, 24, 512, 4096, 1, 0))
    table = b"".join(commands)
    header = struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2,
                         len(commands), len(table), 0, 0)
    pointer_data = struct.pack("<QQ", 512 | (2 << 51), 1 << 63) if rebase else struct.pack("<QQ", 1 << 63, 0)
    return ((header + table).ljust(512, b"\0") + code).ljust(4096, b"\0") + pointer_data.ljust(4096, b"\0") + chain


MESSAGE = b"Hello from an iOS app package running in Apula.\n"
BUNDLE = {
    "CFBundlePackageType": "APPL",
    "CFBundleIdentifier": "org.apula.demo",
    "CFBundleExecutable": "ApulaDemo",
    "CFBundleSupportedPlatforms": ["iPhoneOS"],
    "MinimumOSVersion": "17.0",
}


def demo_image():
    # Save the entry return address; call imported write; restore and return 0.
    # The ADR at byte 8 points to the message at byte 40.
    code = struct.pack("<10I",
        0xA9BF7BFD, 0xD2800020, 0x10000101, 0xD2800002 | (len(MESSAGE) << 5),
        0xB0000008, 0xF9400508, 0xD63F0100,
        0xD2800000, 0xA8C17BFD, 0xD65F03C0,
    )
    return fixture(symbol=b"_write", code=code + MESSAGE)


def write_demo(path):
    root = "Payload/ApulaDemo.app/"
    with ZipFile(path, "x") as archive:
        for name, payload, mode in (
            ("Info.plist", plistlib.dumps(BUNDLE, fmt=plistlib.FMT_BINARY), 0o100644),
            ("ApulaDemo", demo_image(), 0o100755),
        ):
            entry = ZipInfo(root + name)
            entry.create_system = 3
            entry.external_attr = mode << 16
            archive.writestr(entry, payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        write_demo(args.output)
    except OSError as error:
        parser.exit(1, f"Apula demo: {error}\n")


if __name__ == "__main__":
    main()
