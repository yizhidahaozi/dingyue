"""Persist privacy-minimized node test history and derive a conservative stable feed."""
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


def update_node_history(selected, results, checked_at=None):
    """Return (history, stable_uris, summary); None history means prior state unavailable."""
    now = checked_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(days=WINDOW_DAYS)

    try:
        response = requests.get(
            HISTORY_URL,
            headers={"User-Agent": "Mozilla/5.0 subscription-updater/1.0", "Cache-Control": "no-cache"},
            timeout=15,
        )
        if response.status_code == 404:
            history = {"schema_version": 1, "nodes": {}}
        else:
            response.raise_for_status()
            history = response.json()
            if history.get("schema_version") != 1 or not isinstance(history.get("nodes"), dict):
                raise ValueError("Unsupported node history schema")
    except Exception as exc:
        print(f"Node history unavailable; preserving previous history and skipping stable feed: {exc}")
        return None, [], {"status": "unavailable", "error": str(exc)[:200]}

    nodes = history["nodes"]
    current_successes = []
    for (node, uri), (ok, latency_ms) in zip(selected, results):
        node_id = hashlib.sha256(uri.encode("utf-8")).hexdigest()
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
    for node_id, uri in current_successes:
        checks = nodes.get(node_id, {}).get("checks", [])
        total = len(checks)
        successes = sum(1 for check in checks if check.get("ok"))
        rate = successes / total if total else 0.0
        if total >= MIN_CHECKS and rate >= MIN_SUCCESS_RATE:
            stable_uris.append(uri)

    history = {
        "schema_version": 1,
        "updated_at": now.isoformat(),
        "window_days": WINDOW_DAYS,
        "identity": "sha256 of exact original V2Ray share URI; raw URIs are not stored in history",
        "nodes": nodes,
    }
    summary = {
        "status": "active",
        "history_node_count": len(nodes),
        "history_window_days": WINDOW_DAYS,
        "stable_subscription_count": len(stable_uris),
        "stable_min_checks": MIN_CHECKS,
        "stable_min_success_rate": MIN_SUCCESS_RATE,
        "stable_definition": "currently passing nodes with at least 2 checks in 30 days and >=80% historical success",
    }
    print("Node stability tracking: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return history, stable_uris, summary
