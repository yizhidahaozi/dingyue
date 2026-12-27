"""Fail-closed guard against unexpectedly degraded subscription releases."""


def validate_publish_quality(current_manifest, previous_manifest):
    """Reject a drastic usable-node drop while preserving the previous release."""
    current = current_manifest.get("proxy_usable_count")
    if not isinstance(current, int) or current <= 0:
        raise ValueError("Current manifest has no positive proxy_usable_count")
    if previous_manifest is None:
        return {"allowed": True, "reason": "no previous manifest baseline", "current": current}
    previous = previous_manifest.get("proxy_usable_count")
    if not isinstance(previous, int) or previous < 0:
        raise ValueError("Previous manifest has an invalid proxy_usable_count")
    if previous < 20:
        return {"allowed": True, "reason": "previous baseline below protection threshold", "previous": previous, "current": current}
    minimum = max(10, (previous + 1) // 2)
    if current < minimum:
        raise ValueError(
            f"Refusing degraded release: usable nodes fell from {previous} to {current}; "
            f"minimum allowed is {minimum} (50% floor, with a 10-node minimum)."
        )
    return {
        "allowed": True,
        "reason": "usable-node count within protected range",
        "previous": previous,
        "current": current,
        "minimum": minimum,
    }
