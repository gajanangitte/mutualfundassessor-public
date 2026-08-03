"""Unit conversions at API presentation boundaries."""


def decimal_to_percent(value: float | None, digits: int = 2) -> float | None:
    """Convert a decimal ratio (0.12) to percentage points (12.0)."""
    if value is None:
        return None
    return round(float(value) * 100, digits)


def decimal_metrics_to_percent(
    metrics: dict | None,
    keys: set[str] | tuple[str, ...],
    digits: int = 2,
) -> dict:
    """Convert selected decimal-valued metrics while preserving other fields."""
    result = dict(metrics or {})
    for key in keys:
        if key in result and result[key] is not None:
            result[key] = decimal_to_percent(result[key], digits)
    return result
