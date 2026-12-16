from pathlib import Path
import plistlib
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZipInfo

from runtime.app_bundle import read_bundle
from runtime.arm64_exec import execute, UnsupportedImage
from runtime.test_arm64_exec import fixture

ROOT = "Payload/ApulaFixture.app/"
INFO = {
    "CFBundlePackageType": "APPL", "CFBundleIdentifier": "org.apula.fixture",
    "CFBundleExecutable": "Fixture", "MinimumOSVersion": "17.0",
    "CFBundleSupportedPlatforms": ["iPhoneOS"],
}


class AppBundleTests(unittest.TestCase):
    def pack(self, metadata=INFO, *, binary=None, second=False,
             link=False, fmt=plistlib.FMT_BINARY):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        ipa = Path(directory.name) / "App.ipa"
        with ZipFile(ipa, "w") as z:
            z.writestr(ROOT + "Info.plist", plistlib.dumps(metadata, fmt=fmt))
            entry = ZipInfo(ROOT + "Fixture")
            if link:
                entry.create_system = 3
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, fixture() if binary is None else binary)
            if second:
                z.writestr("Payload/Other.app/Info.plist", plistlib.dumps(INFO))
        return ipa

    def test_launches_executable_from_ipa(self):
        bundle = read_bundle(self.pack())
        self.assertEqual(bundle.identifier, "org.apula.fixture")
        self.assertEqual(bundle.minimum_os, "17.0")
        self.assertEqual(execute(bundle.image), 39)

    def test_stores_xml_metadata(self):
        self.assertEqual(read_bundle(self.pack(fmt=plistlib.FMT_XML)).executable, "Fixture")

    def test_rejects_multiple_top_level_apps(self):
        with self.assertRaisesRegex(UnsupportedImage, "one top-level"):
            read_bundle(self.pack(second=True))

    def test_rejects_path_instead_of_executable_name(self):
        with self.assertRaisesRegex(UnsupportedImage, "CFBundleExecutable"):
            read_bundle(self.pack({**INFO, "CFBundleExecutable": "../Fixture"}))

    def test_rejects_executable_symlink(self):
        with self.assertRaisesRegex(UnsupportedImage, "regular"):
            read_bundle(self.pack(link=True))

    def test_rejects_simulator_metadata(self):
        with self.assertRaisesRegex(UnsupportedImage, "device iOS"):
            read_bundle(self.pack({**INFO, "CFBundleSupportedPlatforms": ["iPhoneSimulator"]}))
