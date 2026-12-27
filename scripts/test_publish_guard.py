"""Tests for the fail-closed subscription publication guard."""
import unittest

from publish_guard import validate_publish_quality


class PublishGuardTests(unittest.TestCase):
    def test_allows_first_release_without_baseline(self):
        self.assertTrue(validate_publish_quality({"proxy_usable_count": 25}, None)["allowed"])

    def test_rejects_large_drop(self):
        with self.assertRaisesRegex(ValueError, "Refusing degraded release"):
            validate_publish_quality({"proxy_usable_count": 40}, {"proxy_usable_count": 100})

    def test_allows_count_at_half_floor(self):
        result = validate_publish_quality({"proxy_usable_count": 50}, {"proxy_usable_count": 100})
        self.assertEqual(result["minimum"], 50)

    def test_rejects_zero_current_nodes(self):
        with self.assertRaises(ValueError):
            validate_publish_quality({"proxy_usable_count": 0}, {"proxy_usable_count": 100})

    def test_small_previous_baseline_does_not_overreact(self):
        result = validate_publish_quality({"proxy_usable_count": 5}, {"proxy_usable_count": 8})
        self.assertTrue(result["allowed"])


if __name__ == "__main__":
    unittest.main()
