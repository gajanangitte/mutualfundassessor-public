"""Unit tests for SEBI Risk-o-meter derivation (derive_risk_label)."""

import pytest

from app.services.analysis.risk import derive_risk_label


@pytest.mark.parametrize(
    "category,expected",
    [
        ("Debt Scheme - Overnight Fund", "Low"),
        ("Debt Scheme - Liquid Fund", "Low to Moderate"),
        ("Hybrid Scheme - Arbitrage Fund", "Low to Moderate"),
        ("Debt Scheme - Ultra Short Duration Fund", "Low to Moderate"),
        ("Debt Scheme - Money Market Fund", "Moderate"),
        ("Debt Scheme - Short Duration Fund", "Moderate"),
        ("Debt Scheme - Corporate Bond Fund", "Moderate"),
        ("Debt Scheme - Banking and PSU Fund", "Moderate"),
        ("Debt Scheme - Credit Risk Fund", "High"),
        ("Debt Scheme - Gilt Fund", "Moderately High"),
        ("Debt Scheme - Dynamic Bond", "Moderately High"),
        ("Hybrid Scheme - Conservative Hybrid Fund", "Moderately High"),
        ("Hybrid Scheme - Equity Savings", "Moderately High"),
        ("Hybrid Scheme - Balanced Hybrid Fund", "High"),
        ("Hybrid Scheme - Aggressive Hybrid Fund", "Very High"),
        ("Hybrid Scheme - Multi Asset Allocation", "Very High"),
        ("Equity Scheme - Large Cap Fund", "Very High"),
        ("Equity Scheme - Small Cap Fund", "Very High"),
        ("Equity Scheme - ELSS", "Very High"),
        ("Equity Scheme - Sectoral/ Thematic", "Very High"),
        ("Solution Oriented Scheme - Retirement Fund", "Very High"),
        ("Income", "Moderately High"),
    ],
)
def test_category_mapping(category, expected):
    assert derive_risk_label(category, None) == expected


def test_equity_is_very_high_regardless_of_std():
    # Category is the authoritative signal; equity stays Very High even if a
    # (bad) low std value is present.
    assert derive_risk_label("Equity Scheme - Mid Cap Fund", 2.0) == "Very High"


def test_ambiguous_index_uses_volatility():
    # Index/FoF/ETF wrappers vary by underlying → use realized volatility.
    assert derive_risk_label("Other Scheme - Index Funds", 14.0) == "Moderately High"
    assert derive_risk_label("Other Scheme - Index Funds", 25.0) == "Very High"


def test_ambiguous_index_defaults_to_very_high_without_std():
    assert derive_risk_label("Other Scheme - Index Funds", None) == "Very High"


def test_gold_etf_defaults_high_without_std():
    assert derive_risk_label("Other Scheme - Gold ETF", None) == "High"


@pytest.mark.parametrize(
    "std,expected",
    [
        (1.0, "Low"),
        (3.0, "Low to Moderate"),
        (7.0, "Moderate"),
        (12.0, "Moderately High"),
        (18.0, "High"),
        (25.0, "Very High"),
    ],
)
def test_volatility_fallback_bands(std, expected):
    # Corrupted / unknown category falls back to volatility bands.
    assert derive_risk_label("1099 Days", std) == expected


def test_returns_none_when_nothing_usable():
    assert derive_risk_label(None, None) is None
    assert derive_risk_label("", None) is None
    assert derive_risk_label("Growth", None) is None
    # Non-positive / invalid std is treated as no signal.
    assert derive_risk_label(None, -5) is None
    assert derive_risk_label(None, 0) is None
