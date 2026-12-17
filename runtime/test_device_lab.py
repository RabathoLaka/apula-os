from unittest import TestCase
from runtime.device_lab import APP_URL, DeviceBackend, Lab, Unavailable, UI


class Backend(DeviceBackend):
    def __init__(self):
        super().__init__(4444, "https://viewer.example")
        self.calls = []
        self.viewer_link = "https://viewer.example/lease"
        self.kind = "emulator"
        self.actions = ["open-store", "screenshot", "rotate"]
        self.devices = [
            {"id": "actual-ios17", "ios_major": 17, "app_store": True, "runtime_kind": "emulator", "name": "iPhone"},
            {"id": "old", "ios_major": 16, "app_store": True},
            {"id": "no-store", "ios_major": 18, "app_store": False},
            {"id": "busy", "ios_major": 18, "app_store": True, "available": False},
        ]

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if path == "/capabilities":
            return {"platform": "ios", "ios_major": 17, "app_store": True,
                    "runtime_kind": self.kind, "devices": self.devices, "actions": self.actions}
        if path == "/sessions":
            return {"id": "lease", "viewer": self.viewer_link, "actions": ["open-store", "screenshot"]}
        if path.endswith("/screenshot"):
            return {"artifact": "https://viewer.example/screen"}
        return {}


class DeviceLabTests(TestCase):
    def setUp(self):
        self.backend = Backend()
        self.lab = Lab(self.backend)

    def test_no_backend_fails_closed(self):
        lab = Lab(DeviceBackend(0, None))
        self.assertEqual(lab.status()["state"], "unavailable")
        with self.assertRaises(Unavailable):
            lab.start()

    def test_empty_inventory_does_not_reserve(self):
        self.backend.devices = []
        with self.assertRaises(Unavailable):
            self.lab.start()
        self.assertFalse(any(path == "/sessions" for _, path, _ in self.backend.calls))

    def test_reject_non_emulator_backends(self):
        for kind in ("physical", "simulator", None):
            self.backend.kind = kind
            self.assertEqual(self.lab.status()["state"], "unavailable")
            with self.assertRaises(Unavailable):
                self.lab.start()
        self.assertFalse(any(path == "/sessions" for _, path, _ in self.backend.calls))

    def test_reject_physical_device_in_mixed_inventory(self):
        self.backend.devices[0]["runtime_kind"] = "physical"
        self.assertEqual(self.lab.status()["capability"]["devices"], [])

    def test_live_contract(self):
        self.assertEqual(self.lab.status()["capability"]["devices"],
                         [{"id": "actual-ios17", "ios_major": 17, "name": "iPhone"}])
        for invalid in ("no-store", "old", "busy"):
            with self.assertRaises(Unavailable):
                self.lab.start(invalid)
        self.assertFalse(self.lab.start("actual-ios17")["gymcosmos_verified"])
        self.assertEqual(self.backend.calls[-1][2]["device_id"], "actual-ios17")
        self.assertEqual(self.backend.calls[-1][2]["runtime_kind"], "emulator")
        self.assertEqual(self.lab.status()["viewer"], self.backend.viewer_link)
        with self.assertRaises(Unavailable):
            self.lab.start("actual-ios17")
        with self.assertRaises(Unavailable):
            self.lab.action("rotate")
        self.assertFalse(self.lab.action("open-store")["gymcosmos_verified"])
        self.assertEqual(self.backend.calls[-1], ("POST", "/sessions/lease/actions/open-store",
                                                    {"app_store_url": APP_URL}))
        self.assertEqual(self.lab.action("screenshot")["artifact"], "https://viewer.example/screen")
        self.lab.stop()
        self.assertEqual(self.backend.calls[-1], ("DELETE", "/sessions/lease", None))
        self.assertIsNone(self.lab.status()["viewer"])

    def test_invalid_viewer_releases_device(self):
        self.backend.viewer_link = "https://invalid.example/lease"
        with self.assertRaises(Unavailable):
            self.lab.start()
        self.assertEqual(self.backend.calls[-1], ("DELETE", "/sessions/lease", None))

    def test_public_listing_clearly_separate(self):
        page = UI.read_text()
        self.assertIn(APP_URL, page)
        self.assertIn("(not an install)", page)
