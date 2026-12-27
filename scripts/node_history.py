"""Persist privacy-minimized node history and prioritize under-tested nodes."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import requests

HISTORY_URL = (
    "https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/"
    "main/output/node-history.json"
)
WINDOW_DAYS = 30
MAX_CHECKS_PER_NODE = 20
MAX_NODES = 20000
MIN_CHECKS = 2
MIN_SUCCESS_RATE = 0.80


def load_node_history():
    """Load prior history once so sampling and updates use the same snapshot."""
    try:
        response = requests.get(
            HISTORY_URL,
            headers={"User-Agent": "Mozilla/5.0 subscription-updater/1.0", "Cache-Control": "no-cache"},
            timeout=15,
        )
        if response.status_code == 404:
            return {"schema_version": 1, "nodes": {}}
        response.raise_for_status()
        history = response.json()
        if history.get("schema_version") != 1 or not isinstance(history.get("nodes"), dict):
            raise ValueError("Unsupported node history schema")
        return history
    except Exception as exc:
        print(f"Node history unavailable; adaptive sampling and stable feed disabled: {exc}")
        return None


def node_history_id(node, uri):
    """Return a display-name-independent ID, falling back for unparsed nodes."""
    identity = {field: value for field, value in node.items() if field != "name"}
    if not identity:
        return hashlib.sha256(uri.encode("utf-8")).hexdigest()
    canonical = json.dumps(
        identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _legacy_uri_id(uri):
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()


def rank_by_test_need(candidates, history):
    """Order candidates by oldest test, then fewest checks, then stable identity hash."""
    nodes = history.get("nodes", {}) if isinstance(history, dict) else {}

    def priority(item):
        node, uri = item
        node_id = node_history_id(node, uri)
        record = nodes.get(node_id)
        if record is None:
            record = nodes.get(_legacy_uri_id(uri), {})
        checks = record.get("checks", [])
        valid = []
        for check in checks:
            try:
                stamp = datetime.fromisoformat(check["checked_at"])
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                valid.append(stamp.astimezone(timezone.utc))
            except (KeyError, TypeError, ValueError):
                continue
        last_checked = max(valid).timestamp() if valid else 0
        return (last_checked, len(valid), bytes.fromhex(node_id))

    return sorted(candidates, key=priority)


def update_node_history(selected, results, checked_at=None, prior_history=None):
    """Return (history, stable_uris, summary); None history means prior state unavailable."""
    now = checked_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(days=WINDOW_DAYS)

    history = prior_history if prior_history is not None else load_node_history()
    if history is None:
        return None, [], {"status": "unavailable", "error": "prior history could not be loaded"}

    nodes = history["nodes"]
    current_successes = []
    for (node, uri), (ok, latency_ms) in zip(selected, results):
        node_id = node_history_id(node, uri)
        legacy_id = _legacy_uri_id(uri)
        if legacy_id != node_id and legacy_id in nodes:
            legacy_record = nodes.pop(legacy_id)
            if node_id in nodes:
                merged = nodes[node_id].setdefault("checks", [])
                merged.extend(legacy_record.get("checks", []))
                merged.sort(key=lambda item: item.get("checked_at", ""))
            else:
                nodes[node_id] = legacy_record
        record = nodes.setdefault(node_id, {"checks": []})
        checks = record.setdefault("checks", [])
        checks.append({
            "checked_at": now.isoformat(),
            "ok": bool(ok),
            "latency_ms": round(float(latency_ms), 1) if ok and latency_ms is not None else None,
        })
        if ok:
            current_successes.append((node_id, uri))

    # Retain a rolling 30-day window and bound each node's check history.
    for node_id in list(nodes):
        record = nodes[node_id]
        retained = []
        for check in record.get("checks", []):
            try:
                stamp = datetime.fromisoformat(check["checked_at"])
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                if stamp.astimezone(timezone.utc) >= cutoff:
                    retained.append(check)
            except (KeyError, TypeError, ValueError):
                continue
        record["checks"] = retained[-MAX_CHECKS_PER_NODE:]
        if not record["checks"]:
            del nodes[node_id]

    if len(nodes) > MAX_NODES:
        ordered = sorted(
            nodes.items(),
            key=lambda item: item[1]["checks"][-1]["checked_at"],
            reverse=True,
        )
        nodes = dict(ordered[:MAX_NODES])

    stable_uris = []
    success_rates = []
    latency_samples = []
    for node_id, record in nodes.items():
        checks = record.get("checks", [])
        total = len(checks)
        successes = sum(1 for check in checks if check.get("ok"))
        rate = successes / total if total else 0.0
        if total:
            success_rates.append(rate)
        streak = 0
        for check in reversed(checks):
            if check.get("ok"):
                streak += 1
            else:
                break
        record["metrics"] = {
            "checks_30d": total,
            "successes_30d": successes,
            "success_rate_30d": round(rate, 4),
            "consecutive_successes": streak,
            "last_checked_at": checks[-1]["checked_at"] if checks else None,
            "last_success_at": next(
                (check["checked_at"] for check in reversed(checks) if check.get("ok")), None
            ),
        }
        latency_samples.extend(
            check["latency_ms"] for check in checks
            if check.get("ok") and isinstance(check.get("latency_ms"), (int, float))
        )

    for node_id, uri in current_successes:
        metrics = nodes.get(node_id, {}).get("metrics", {})
        if metrics.get("checks_30d", 0) >= MIN_CHECKS and metrics.get("success_rate_30d", 0) >= MIN_SUCCESS_RATE:
            stable_uris.append(uri)

    history = {
        "schema_version": 1,
        "updated_at": now.isoformat(),
        "window_days": WINDOW_DAYS,
        "identity": "sha256 of canonical parsed proxy fields excluding display name; raw URIs are not stored in history",
        "nodes": nodes,
    }
    summary = {
        "status": "active",
        "history_node_count": len(nodes),
        "history_window_days": WINDOW_DAYS,
        "stable_subscription_count": len(stable_uris),
        "stable_min_checks": MIN_CHECKS,
        "stable_min_success_rate": MIN_SUCCESS_RATE,
        "nodes_with_history_count": len(success_rates),
        "mean_success_rate_30d": round(sum(success_rates) / len(success_rates), 4) if success_rates else None,
        "latency_sample_count_30d": len(latency_samples),
        "stable_definition": "currently passing nodes with at least 2 checks in 30 days and >=80% historical success",
        "metrics_note": "Per-node metrics are derived from retained checks; this is historical test consistency, not uptime monitoring.",
    }
    # Count repeated-success streaks from the persisted per-node metrics.
    summary["nodes_with_consecutive_successes_count"] = sum(
        1 for record in nodes.values()
        if record.get("metrics", {}).get("consecutive_successes", 0) >= 2
    )
    print("Node stability tracking: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return history, stable_uris, summary
