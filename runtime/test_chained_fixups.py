import struct
import unittest

from runtime.arm64_exec import UnsupportedImage, execute, load

BASE = 0x100000000
CHAIN = 0x2000


def fixture(*, symbol=b"_getpid", start=0, data_segment_prot=1,
            rebase=True, encryption=False):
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


class ChainedFixupTests(unittest.TestCase):
    def test_calls_guest_import_and_resolves_rebase(self):
        binary = fixture()
        self.assertEqual(dict(load(binary).fixups)[BASE+4096], BASE+512)
        self.assertEqual(execute(binary), 1)

    def test_calls_import_without_rebase(self):
        self.assertEqual(execute(fixture(rebase=False)), 1)

    def test_unimplemented_import_is_rejected(self):
        with self.assertRaisesRegex(UnsupportedImage, "No guest implementation"):
            load(fixture(symbol=b"_not_here"))

    def test_executable_section_cannot_be_patched(self):
        with self.assertRaisesRegex(UnsupportedImage, "non-executable"):
            load(fixture(data_segment_prot=5))

    def test_out_of_bounds_chain_is_rejected(self):
        with self.assertRaisesRegex(UnsupportedImage, "outside bounds"):
            load(fixture(start=4092))

    def test_app_store_encryption_still_rejected(self):
        with self.assertRaisesRegex(UnsupportedImage, "Encrypted"):
            load(fixture(encryption=True))
