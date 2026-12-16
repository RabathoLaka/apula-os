import unittest
from unittest.mock import patch
from runtime.acceptance import BUNDLE, STORE, Unavailable, make_rpc, observe, version_major

def fake(version="26.6.2", model="iPhone17,3", store=True, target=True, foreground=BUNDLE, verified=True):
    def rpc(method, args=None):
        if method == "device.info": return {"ios_version": version, "model": model, "udid": "never exported"}
        if method == "apps.info":
            b = args["bundle_id"]
            if (b == STORE and store) or (b == BUNDLE and target): return {"bundle_id": b}
            raise Unavailable(method)
        if method == "apps.foreground": return {"bundle_id": foreground, "verified": verified}
        raise AssertionError(method)
    return rpc

class AcceptanceTests(unittest.TestCase):
    def test_old_and_nonphone_rejected(self):
        for case in (fake(version="16.7"), fake(model="AppleTV6,2"), fake(version="unknown")):
            self.assertEqual(observe(case)["status"], "guest_not_verified")
    def test_version_boundary(self):
        self.assertEqual(version_major("17.0"), 17)
        self.assertEqual(version_major("27.0 beta 7"), 27)
        self.assertIsNone(version_major("iOS twenty"))
    def test_store_presence_not_proof(self):
        result = observe(fake(target=False, foreground=STORE))
        self.assertEqual(result["status"], "gymcosmos_not_installed_or_unverified")
        self.assertTrue(result["stages"]["app_store_foreground_verified"])
        self.assertFalse(result["store_download_observed"])
    def test_foreground_verification_required(self):
        self.assertEqual(observe(fake(verified=False))["status"], "gymcosmos_not_foreground_verified")
    def test_running_not_accepted_as_store_or_browser_evidence(self):
        state = observe(fake())
        self.assertEqual(state["status"], "gymcosmos_running_install_source_unverified")
        self.assertFalse(state["browser_session_observed"])
        self.assertFalse(state["store_download_observed"])
        self.assertNotIn("udid", repr(state))
    @patch("runtime.acceptance.subprocess.run")
    def test_cli_arguments_not_shell_interpreted(self, run):
        run.return_value.stdout = '{"bundle_id":"com.apple.AppStore"}'
        self.assertEqual(make_rpc("test name")("apps.info", {"bundle_id": STORE})["bundle_id"], STORE)
        self.assertEqual(run.call_args.args[0][3], "test name")
        self.assertNotIn("shell", run.call_args.kwargs)

if __name__ == "__main__":
    unittest.main()
