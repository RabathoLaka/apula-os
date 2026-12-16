import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from runtime.demo_ipa import BUNDLE, MESSAGE, write_demo


class DemoIPATest(unittest.TestCase):
    def test_build_inspect_and_launch(self):
        with TemporaryDirectory() as directory:
            ipa = Path(directory) / "ApulaDemo.ipa"
            second = Path(directory) / "Repeat.ipa"
            write_demo(ipa)
            write_demo(second)
            self.assertEqual(ipa.read_bytes(), second.read_bytes())
            with self.assertRaises(FileExistsError):
                write_demo(ipa)
            cmd = [sys.executable, "-m", "runtime.app_bundle"]
            inspection = subprocess.run(cmd + ["--inspect", str(ipa)], capture_output=True, check=True)
            self.assertEqual(json.loads(inspection.stdout)["bundle_id"], BUNDLE["CFBundleIdentifier"])
            run = subprocess.run(cmd + [str(ipa)], capture_output=True, check=True)
            self.assertEqual(run.stdout, MESSAGE)
            self.assertEqual(run.stderr, b"")
