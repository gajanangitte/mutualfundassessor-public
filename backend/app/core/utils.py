"""Shared utility functions."""

try:
    import numpy as np
    _has_numpy = True
except ImportError:
    _has_numpy = False


def sanitize_numpy(obj):
    """Recursively convert numpy types to native Python for JSON/Pydantic serialization."""
    if not _has_numpy:
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, dict):
        return {k: sanitize_numpy(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(sanitize_numpy(v) for v in obj)
    return obj
