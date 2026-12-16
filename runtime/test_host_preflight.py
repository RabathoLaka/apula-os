import unittest

from runtime.host_preflight import MEMORY_BYTES, STORAGE_BYTES, memory_limit, screen


class HostPreflightTests(unittest.TestCase):
    def test_cgroup_limit_cannot_be_hidden_by_host_memory(self):
        self.assertEqual(memory_limit("MemTotal: 33554432 kB", "10737418240"), 10737418240)

    def test_cgroup_unbounded_uses_host_memory(self):
        self.assertEqual(memory_limit("MemTotal: 16777216 kB", "max"), 16 * 1024**3)

    def test_missing_memory_is_not_a_pass(self):
        self.assertIsNone(memory_limit("", "max"))
        self.assertFalse(screen("Linux", "x86_64", None, STORAGE_BYTES, True)
                         ["checks"]["memory_at_least_16_GB"])

    def test_cloud_like_host_reports_independent_failures(self):
        result = screen("Linux", "x86_64", 10 * 1024**3, 20 * 1024**3, False)
        self.assertEqual(list(result["checks"].values()), [True, False, False, False])

    def test_passing_screen_claims_neither_vulkan_nor_app_store(self):
        result = screen("Linux", "x86_64", MEMORY_BYTES, STORAGE_BYTES, True)
        self.assertTrue(all(result["checks"].values()))
        self.assertFalse(result["vulkan_verified"])
        self.assertFalse(result["app_store_verified"])


if __name__ == "__main__":
    unittest.main()
