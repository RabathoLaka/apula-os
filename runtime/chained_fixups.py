"""Bounded ARM64 iOS chained fixups for Apula's synthetic libSystem ABI."""
import struct

LIBSYSTEM = b"/usr/lib/libSystem.B.dylib"
DYLD = b"/usr/lib/dyld"
SYSCALLS = {b"_exit": 1, b"_getpid": 20, b"_read": 3, b"_write": 4}
CAP = 4096


class InvalidFixup(ValueError):
    pass


def stub_page(address):
    code, symbols = bytearray(), {}
    for name, call in SYSCALLS.items():
        symbols[name] = address + len(code)
        # mov x16, call; svc #0x80; b.cc ret; mov x0, -1; ret.
        code.extend(struct.pack("<5I", 0xD2800010 | (call << 5), 0xD4001001,
                                0x54000043, 0x92800000, 0xD65F03C0))
    return bytes(code), symbols


def apply_plan(data, location, segments, symbols):
    start, size = location
    if size < 28 or start + size > len(data):
        raise InvalidFixup("Invalid chained fixup region")
    block = memoryview(data)[start:start + size]

    def take(fmt, at, limit=None):
        width = struct.calcsize(fmt)
        bound = len(block) if limit is None else limit
        if at < 0 or at + width > bound:
            raise InvalidFixup("Truncated chained fixup table")
        return struct.unpack_from(fmt, block, at)

    version, starts, imports, names, count, fmt, compressed = take("<7I", 0)
    if (version or fmt != 1 or compressed or count > CAP
            or not 28 <= starts < imports <= names <= len(block)
            or imports + 4 * count > names):
        raise InvalidFixup("Unsupported chained fixup header")

    # Only strong, zero-addend imports from the single declared library.
    targets = []
    for i in range(count):
        value, = take("<I", imports + 4 * i, names)
        if value & 0x1ff != 1:
            raise InvalidFixup("Unsupported dylib ordinal or weak import")
        at = names + (value >> 9)
        limit = min(len(block), at + 256)
        end = data.find(b"\0", start + at, start + limit)
        if end < 0:
            raise InvalidFixup("Malformed import name")
        name = data[start + at:end]
        if name not in symbols:
            raise InvalidFixup(f"No guest implementation for {name!r}")
        targets.append(symbols[name])

    nseg, = take("<I", starts, imports)
    if nseg > len(segments) or nseg > 128:
        raise InvalidFixup("Invalid chained segment count")
    table_end = starts + 4 + 4 * nseg
    patches = {}
    base = min(s.address for s in segments if s is not None)
    for index in range(nseg):
        delta, = take("<I", starts + 4 + 4 * index, imports)
        if delta == 0:
            continue
        at = starts + delta
        seg = segments[index]
        if seg is None or seg.permissions & 4 or at < table_end:
            raise InvalidFixup("Fixups must patch non-executable data")
        sz, pg, fmt, offset, _, pages = take("<IHHQIH", at, imports)
        if (pg not in (4096, 16384) or fmt not in (2, 6)
                or offset != seg.address - base or sz != 22 + 2 * pages
                or pages > (seg.size + pg - 1) // pg or at + sz > imports):
            raise InvalidFixup("Unsupported chained segment format")
        for page in range(pages):
            pos, = take("<H", at + 22 + 2 * page, at + sz)
            if pos == 0xffff:
                continue
            if pos & 0x8000:
                raise InvalidFixup("Multiple chain starts per page are unsupported")
            while True:
                within = page * pg + pos
                va = seg.address + within
                if (pos % 4 or pos + 8 > pg or within + 8 > seg.length
                        or va in patches or va - 4 in patches or va + 4 in patches
                        or len(patches) >= CAP):
                    raise InvalidFixup("Chained pointer is outside bounds or overlaps")
                raw, = struct.unpack_from("<Q", data, seg.offset + within)
                if raw >> 63:
                    ordinal = raw & 0xffffff
                    if ordinal >= len(targets) or (raw >> 24) & ((1 << 27) - 1):
                        raise InvalidFixup("Unsupported chained binding")
                    target = targets[ordinal]
                else:
                    if (raw >> 36) & 0x7fff:
                        raise InvalidFixup("Tagged or reserved rebase bits are unsupported")
                    target = (raw & ((1 << 36) - 1)) + (base if fmt == 6 else 0)
                    if not any(s and s.address <= target < s.address + s.size for s in segments):
                        raise InvalidFixup("Chained rebase would point outside the guest image")
                patches[va] = target
                advance = 4 * ((raw >> 51) & 0xfff)
                if not advance:
                    break
                pos += advance
    return tuple(patches.items())
