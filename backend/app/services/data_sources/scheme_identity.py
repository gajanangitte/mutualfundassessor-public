"""Conservative scheme-name identity checks for name-resolved sources."""

from __future__ import annotations

import re

_NOISE = {
    "fund",
    "scheme",
    "plan",
    "option",
    "the",
    "of",
    "and",
    "mutual",
    "open",
    "ended",
}
_VARIANT = {
    "direct",
    "dir",
    "regular",
    "reg",
    "growth",
    "gr",
    "idcw",
    "dividend",
    "payout",
    "reinvestment",
    "reinvest",
    "income",
    "distribution",
}
_COMPOUNDS = {
    "flexicap": "flexi cap",
    "midcap": "mid cap",
    "smallcap": "small cap",
    "largecap": "large cap",
    "multicap": "multi cap",
    "bluechip": "blue chip",
}


def _tokens(name: str) -> tuple[str, ...]:
    normalized = (name or "").lower()
    for compound, expanded in _COMPOUNDS.items():
        normalized = normalized.replace(compound, expanded)
    tokens = re.split(r"[^a-z0-9]+", normalized)
    return tuple(
        token
        for token in tokens
        if token and token not in _NOISE and token not in _VARIANT
    )


def _plan(name: str) -> str:
    tokens = set(re.split(r"[^a-z0-9]+", (name or "").lower()))
    if tokens & {"direct", "dir"}:
        return "direct"
    if tokens & {"regular", "reg"}:
        return "regular"
    return "regular"


def _option(name: str) -> str | None:
    lowered = (name or "").lower()
    tokens = set(re.split(r"[^a-z0-9]+", lowered))
    if tokens & {"reinvest", "reinvestment"}:
        return "idcw_reinvestment"
    if "payout" in tokens:
        return "idcw_payout"
    if "idcw" in tokens:
        return "idcw"
    if tokens & {"growth", "gr"}:
        return "growth"
    if "dividend yield" not in lowered and "dividend" in tokens:
        return "idcw"
    return None


def strict_scheme_identity_match(expected: str, candidate: str) -> bool:
    """Require the same fund tokens and compatible plan/option variants."""
    expected_tokens = _tokens(expected)
    candidate_tokens = _tokens(candidate)
    if not expected_tokens or expected_tokens != candidate_tokens:
        return False
    if _plan(expected) != _plan(candidate):
        return False

    expected_option = _option(expected)
    candidate_option = _option(candidate)
    return (
        expected_option is None
        or candidate_option is not None
        and expected_option == candidate_option
    )
