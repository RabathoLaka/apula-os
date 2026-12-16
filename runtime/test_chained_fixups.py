import struct
import unittest

from runtime.arm64_exec import UnsupportedImage, execute, load

from runtime.demo_ipa import BASE, fixture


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
