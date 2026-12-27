"""Unit tests for adaptive node test selection and history metrics."""
import unittest
from datetime import datetime, timezone

from node_history import rank_by_test_need


class NodeHistorySelectionTests(unittest.TestCase):
    def test_never_tested_nodes_are_prioritized(self):
        candidates = [({"name": "recent"}, "vless://recent"), ({"name": "new"}, "vless://new")]
        import hashlib
        recent_id = hashlib.sha256("vless://recent".encode()).hexdigest()
        history = {"nodes": {
            recent_id: {"checks": [{"checked_at": "2026-12-27T00:00:00+00:00"}]}
        }}
        ranked = rank_by_test_need(candidates, history)
        self.assertEqual(ranked[0][1], "vless://new")

    def test_oldest_test_is_prioritized(self):
        candidates = [({"name": "newer"}, "vless://newer"), ({"name": "older"}, "vless://older")]
        import hashlib
        ids = {uri: hashlib.sha256(uri.encode()).hexdigest() for _, uri in candidates}
        history = {"nodes": {
            ids["vless://newer"]: {"checks": [{"checked_at": "2026-12-27T00:00:00+00:00"}]},
            ids["vless://older"]: {"checks": [{"checked_at": "2026-12-26T00:00:00+00:00"}]},
        }}
        ranked = rank_by_test_need(candidates, history)
        self.assertEqual(ranked[0][1], "vless://older")

    def test_fewest_checks_break_tie(self):
        candidates = [({"name": "many"}, "vless://many"), ({"name": "few"}, "vless://few")]
        import hashlib
        ids = {uri: hashlib.sha256(uri.encode()).hexdigest() for _, uri in candidates}
        stamp = "2026-12-26T00:00:00+00:00"
        history = {"nodes": {
            ids["vless://many"]: {"checks": [{"checked_at": stamp}, {"checked_at": stamp}]},
            ids["vless://few"]: {"checks": [{"checked_at": stamp}]},
        }}
        ranked = rank_by_test_need(candidates, history)
        self.assertEqual(ranked[0][1], "vless://few")


if __name__ == "__main__":
    unittest.main()
