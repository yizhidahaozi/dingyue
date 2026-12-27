"""Unit tests for adaptive node test selection and history metrics."""
import unittest
from datetime import datetime, timezone

from node_history import node_history_id, rank_by_test_need, summarize_country_test_results, update_node_history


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

    def test_quality_score_rewards_success_recency_and_low_latency(self):
        node = {"type": "vless", "server": "quality.example", "port": 443, "uuid": "q", "name": "quality"}
        uri = "vless://q@quality.example:443#quality"
        prior = {"schema_version": 1, "nodes": {
            node_history_id(node, uri): {"checks": [
                {"checked_at": "2026-12-25T00:00:00+00:00", "ok": True, "latency_ms": 120.0},
                {"checked_at": "2026-12-26T00:00:00+00:00", "ok": True, "latency_ms": 110.0},
            ]}
        }}
        history, _, _ = update_node_history(
            [(node, uri)], [(True, 100.0)],
            checked_at=datetime(2026, 12, 27, tzinfo=timezone.utc),
            prior_history=prior,
        )
        metrics = history["nodes"][node_history_id(node, uri)]["metrics"]
        self.assertEqual(metrics["checks_30d"], 3)
        self.assertEqual(metrics["success_rate_30d"], 1.0)
        self.assertEqual(metrics["average_latency_ms_30d"], 110.0)
        self.assertEqual(metrics["quality_confidence"], 1.0)
        self.assertGreaterEqual(metrics["quality_score"], 79.0)
        self.assertLessEqual(metrics["quality_score"], 100.0)

    def test_single_check_is_marked_low_confidence_and_discounted(self):
        node = {"type": "vless", "server": "new.example", "port": 443, "uuid": "new", "name": "new"}
        uri = "vless://new@new.example:443#new"
        history, _, _ = update_node_history(
            [(node, uri)], [(True, 100.0)],
            checked_at=datetime(2026, 12, 27, tzinfo=timezone.utc),
            prior_history={"schema_version": 1, "nodes": {}},
        )
        metrics = history["nodes"][node_history_id(node, uri)]["metrics"]
        self.assertEqual(metrics["quality_confidence"], 0.333)
        self.assertLess(metrics["quality_score"], 35.0)

    def test_country_test_summary_tracks_success_and_japan_retests(self):
        summary = summarize_country_test_results([
            {"country_code": "JP", "usable": True, "repeat_tested": True, "repeat_usable": True},
            {"country_code": "JP", "usable": False, "repeat_tested": True, "repeat_usable": False},
            {"country_code": "US", "usable": True},
            {"country_code": None, "usable": False},
        ])
        self.assertEqual(summary["JP"]["tested"], 2)
        self.assertEqual(summary["JP"]["usable"], 1)
        self.assertEqual(summary["JP"]["repeat_tested"], 2)
        self.assertEqual(summary["JP"]["repeat_usable"], 1)
        self.assertEqual(summary["JP"]["success_rate"], 0.5)
        self.assertEqual(summary["US"]["success_rate"], 1.0)
        self.assertEqual(summary["unknown"]["tested"], 1)

    def test_display_name_does_not_change_history_identity(self):
        first = {"type": "vless", "server": "example.com", "port": 443, "uuid": "id", "name": "old"}
        renamed = dict(first, name="new")
        self.assertEqual(
            node_history_id(first, "vless://id@example.com:443#old"),
            node_history_id(renamed, "vless://id@example.com:443#new"),
        )

    def test_legacy_uri_history_is_migrated_and_preserved(self):
        import hashlib
        node = {"type": "vless", "server": "example.com", "port": 443, "uuid": "id", "name": "renamed"}
        uri = "vless://id@example.com:443#renamed"
        legacy_id = hashlib.sha256(uri.encode()).hexdigest()
        stamp = "2026-12-26T00:00:00+00:00"
        prior = {"schema_version": 1, "nodes": {
            legacy_id: {"checks": [{"checked_at": stamp, "ok": True, "latency_ms": 120.0}]}
        }}
        history, stable, summary = update_node_history(
            [(node, uri)], [(True, 100.0)],
            checked_at=datetime(2026, 12, 27, tzinfo=timezone.utc),
            prior_history=prior,
        )
        canonical_id = node_history_id(node, uri)
        self.assertNotIn(legacy_id, history["nodes"])
        self.assertEqual(len(history["nodes"][canonical_id]["checks"]), 2)
        self.assertEqual(history["nodes"][canonical_id]["metrics"]["successes_30d"], 2)

    def test_ranking_uses_canonical_history_after_rename(self):
        older = {"type": "vless", "server": "old.example", "port": 443, "uuid": "a", "name": "old"}
        newer = {"type": "vless", "server": "new.example", "port": 443, "uuid": "b", "name": "new"}
        old_uri = "vless://a@old.example:443#renamed"
        new_uri = "vless://b@new.example:443#new"
        history = {"nodes": {
            node_history_id(older, old_uri): {"checks": [{"checked_at": "2026-12-26T00:00:00+00:00"}]},
            node_history_id(newer, new_uri): {"checks": [{"checked_at": "2026-12-27T00:00:00+00:00"}]},
        }}
        renamed_old = dict(older, name="renamed")
        ranked = rank_by_test_need([(newer, new_uri), (renamed_old, old_uri)], history)
        self.assertEqual(ranked[0][1], old_uri)


if __name__ == "__main__":
    unittest.main()
