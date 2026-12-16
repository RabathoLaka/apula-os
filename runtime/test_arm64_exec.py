import struct
import unittest
from runtime.arm64_exec import UnsupportedImage, execute, load

def fixture(words=(0xD28004E0, 0xD65F03C0), extra=b"", *, platform=2):
    # MOVZ X0,#39; RET. This freestanding, self-authored fixture uses no Apple code.
    code = struct.pack("<" + "I" * len(words), *words)
    segment = struct.pack("<II16sQQQQiiII", 0x19, 72, b"__TEXT",
                          0x100000000, 4096, 0, 256 + len(code), 5, 5, 0, 0)
    main = struct.pack("<IIQQ", 0x80000028, 24, 256, 0)
    build = struct.pack("<6I", 0x32, 24, platform, 17 << 16, 17 << 16, 0)
    table = segment + main + build + extra
    header = struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2, 3 + bool(extra), len(table), 0, 0)
    return (header + table).ljust(256, bytes(1)) + code

class Arm64CoreTest(unittest.TestCase):
    def test_executes_arm64_and_returns_register(self):
        self.assertEqual(execute(fixture()), 39)

    def test_bounds_infinite_loop(self):
        with self.assertRaisesRegex(UnsupportedImage, "budget"):
            execute(fixture((0x14000000,)), instruction_limit=16)

    def test_rejects_unemulated_system_call(self):
        with self.assertRaisesRegex(UnsupportedImage, "Guest stopped"):
            execute(fixture((0xD4000001, 0xD65F03C0)))

    def test_rejects_store_format(self):
        encryption = struct.pack("<6I", 0x2C, 24, 256, 4096, 1, 0)
        with self.assertRaisesRegex(UnsupportedImage, "Encrypted"):
            load(fixture(extra=encryption))

    def test_rejects_dynamic_dependencies(self):
        with self.assertRaisesRegex(UnsupportedImage, "dynamic linker"):
            load(fixture(extra=struct.pack("<6I", 0xC, 24, 0, 0, 0, 0)))

    def test_rejects_non_ios_platform(self):
        with self.assertRaisesRegex(UnsupportedImage, "iOS"):
            load(fixture(platform=1))

    def test_rejects_overlapping_mappings(self):
        data = bytearray(fixture())
        struct.pack_into("<Q", data, 56, 0x6FFF000000)
        with self.assertRaisesRegex(UnsupportedImage, "overlap"):
            load(bytes(data))
