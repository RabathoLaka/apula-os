import struct
import unittest
from runtime.arm64_exec import UnsupportedImage, execute, execute_process, load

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

    def test_rejects_non_darwin_trap(self):
        with self.assertRaisesRegex(UnsupportedImage, "Guest stopped"):
            execute(fixture((0xD4000001, 0xD65F03C0)))

    def test_rejects_store_format(self):
        encryption = struct.pack("<6I", 0x2C, 24, 256, 4096, 1, 0)
        with self.assertRaisesRegex(UnsupportedImage, "Encrypted"):
            load(fixture(extra=encryption))

    def test_rejects_dynamic_dependencies(self):
        with self.assertRaisesRegex(UnsupportedImage, "dylib or linker"):
            load(fixture(extra=struct.pack("<6I", 0xC, 24, 0, 0, 0, 0)))

    def test_rejects_non_ios_platform(self):
        with self.assertRaisesRegex(UnsupportedImage, "iOS"):
            load(fixture(platform=1))

    def test_rejects_overlapping_mappings(self):
        data = bytearray(fixture())
        struct.pack_into("<Q", data, 56, 0x6FFF000000)
        with self.assertRaisesRegex(UnsupportedImage, "overlap"):
            load(bytes(data))

    def test_process_writes_and_exits(self):
        program = (
            0xD2800020, 0x100000E1, 0xD2800082, 0xD2800090, 0xD4001001,
            0xD28000E0, 0xD2800030, 0xD4001001, 0x0A216B6F,
        )
        result = execute_process(fixture(program))
        self.assertEqual((result.returned, result.status, result.stdout, result.stderr),
                         (False, 7, b"ok!\n", b""))

    def test_guest_reads_input_and_echoes_it(self):
        program = (
            0xD10043FF, 0x910003E1, 0xD2800062, 0xD2800000, 0xD2800070, 0xD4001001,
            0xAA0003E2, 0xD2800020, 0xD2800090, 0xD4001001,
            0xD2800000, 0xD2800030, 0xD4001001,
        )
        result = execute_process(fixture(program), stdin=b"hi\n")
        self.assertFalse(result.returned)
        self.assertEqual(result.stdout, b"hi\n")

    def test_unknown_darwin_call_returns_enosys(self):
        # Synthetic syscall 2047 is not implemented; X0 returns Darwin ENOSYS (78).
        self.assertEqual(execute(fixture((0xD280FFF0, 0xD4001001, 0xD65F03C0))), 78)

    def test_guest_cannot_write_into_read_only_code(self):
        program = (0xD2800000, 0x10FFFFE1, 0xD2800022, 0xD2800070, 0xD4001001, 0xD65F03C0)
        self.assertEqual(execute_process(fixture(program), stdin=b"!").status, 14)
