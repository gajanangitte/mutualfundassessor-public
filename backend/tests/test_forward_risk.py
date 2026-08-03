"""Regression tests for transparent forward-risk context and scenarios."""

from datetime import datetime, timedelta

import pytest

from app.services.analysis.macro_scenarios import (
    get_scenario_catalog,
    run_forward_macro_scenarios,
)
from app.services.analysis.scoring_backtest import (
    _build_point_in_time_fund,
    run_peer_ranking_backtest,
)
from app.services.backtest.simulator import compute_metrics_at_date
from app.services.analysis.stress_test import run_historical_stress_test
from app.services.data_sources import market_signals
from app.services.news.sentiment import _keyword_sentiment, classify_forward_events


def test_missing_market_inputs_do_not_become_normal_defaults():
    regime = market_signals._derive_market_regime({})

    assert regime["regime"] == "INSUFFICIENT DATA"
    assert regime["confidence"] == "Insufficient"
    assert regime["available_signal_count"] == 0
    assert regime["is_predictive"] is False
    assert all(value is None for value in regime["inputs"].values())


def test_market_regime_reports_coverage_and_reasons():
    regime = market_signals._derive_market_regime({
        "india_vix": {"vix": 28.0},
        "usd_inr": {"change_5d_pct": 1.8},
        "fii_dii_flows": {"fii_net_cr": -3500, "fii_stance": "Heavy selling"},
    })

    assert regime["regime"] == "ELEVATED STRESS"
    assert regime["confidence"] == "Medium"
    assert regime["available_signal_count"] == 3
    assert len(regime["reasons"]) == 3
    assert regime["is_predictive"] is False


@pytest.mark.asyncio
async def test_nifty_level_does_not_fabricate_pe(monkeypatch):
    async def fake_fetch(*_args, **_kwargs):
        return {"chart": {"result": [{"meta": {"regularMarketPrice": 25123.4}}]}}

    monkeypatch.setattr(market_signals, "_fetch_json", fake_fetch)
    result = await market_signals.fetch_nifty_pe()

    assert result["nifty_price"] == 25123.4
    assert result["approx_pe"] is None
    assert result["valuation_status"] == "not_estimated"


@pytest.mark.asyncio
async def test_currency_trend_uses_change_not_absolute_level(monkeypatch):
    async def fake_fetch(*_args, **_kwargs):
        closes = [90.0, 90.1, 90.0, 90.1, 90.0, 89.4]
        return {"chart": {"result": [{"indicators": {"quote": [{"close": closes}]}}]}}

    monkeypatch.setattr(market_signals, "_fetch_json", fake_fetch)
    result = await market_signals.fetch_usd_inr()

    assert result["usd_inr"] == 89.4
    assert result["trend"] == "Rupee strengthening"
    assert result["change_5d_pct"] < 0


def test_forward_event_tags_cover_trade_supply_chain_and_energy():
    events, channels, confidence = classify_forward_events(
        "Tariffs and a shipping disruption raise freight costs as crude oil climbs."
    )

    assert {"tariff_trade", "supply_chain", "commodity_energy"} <= set(events)
    assert {"Export demand", "Freight", "Inflation"} <= set(channels)
    assert confidence == "High"


def test_forward_event_tags_do_not_match_substrings_inside_words():
    events, channels, confidence = classify_forward_events(
        "Bank shares move forward after strong earnings."
    )

    assert "geopolitical" not in events
    assert "Risk appetite" not in channels
    assert confidence == "Low"


def test_forward_event_tags_match_common_plural_terms():
    headline = "US sanctions and blockades push oil prices higher as bond yields rise."
    events, channels, confidence = classify_forward_events(headline)

    assert {"geopolitical", "commodity_energy", "rates_inflation"} <= set(events)
    assert {"Risk appetite", "Energy earnings", "Bond duration"} <= set(channels)
    assert confidence == "High"
    assert _keyword_sentiment(headline) < 0


def test_scenario_catalog_never_invents_event_probability():
    catalog = get_scenario_catalog()

    assert len(catalog) >= 6
    assert all(item["calibrated_probability"] is None for item in catalog)
    assert all(item["probability_status"] == "not_estimated" for item in catalog)
    assert all(item["model_status"] == "conditional_sensitivity_not_forecast" for item in catalog)


def test_actual_sector_exposure_changes_currency_sensitivity():
    funds = [{
        "scheme_name": "Diversified Equity Fund",
        "category": "large cap",
        "current_value": 100000,
        "sector_allocation": [
            {"sector": "Information Technology", "percentage": 80},
            {"sector": "Financial Services", "percentage": 20},
        ],
    }]

    result = {
        item.scenario_id: item
        for item in run_forward_macro_scenarios(funds)
    }["inr_depreciation"]

    assert result.impact_mid_pct > 0
    assert result.exposure_confidence == "Medium"
    assert "information technology" in result.per_fund_impact[0]["drivers"]


def test_gold_and_equity_have_different_geopolitical_sensitivity():
    funds = [
        {"scheme_name": "Gold Fund", "category": "gold", "current_value": 50000},
        {"scheme_name": "Large Cap Fund", "category": "large cap", "current_value": 50000},
    ]

    result = {
        item.scenario_id: item
        for item in run_forward_macro_scenarios(funds)
    }["geopolitical_escalation"]
    impacts = {item["fund_name"]: item for item in result.per_fund_impact}

    assert impacts["Gold Fund"]["impact_mid_pct"] > 0
    assert impacts["Large Cap Fund"]["impact_mid_pct"] < 0
    assert result.impact_low_pct <= result.impact_mid_pct <= result.impact_high_pct


def test_rate_shock_uses_debt_duration_category():
    funds = [
        {"scheme_name": "Long Duration Fund", "category": "long duration debt", "current_value": 50000},
        {"scheme_name": "Liquid Fund", "category": "liquid", "current_value": 50000},
    ]

    result = {
        item.scenario_id: item
        for item in run_forward_macro_scenarios(funds)
    }["rate_shock"]
    impacts = {item["fund_name"]: item for item in result.per_fund_impact}

    assert impacts["Long Duration Fund"]["impact_mid_pct"] < impacts["Liquid Fund"]["impact_mid_pct"]
    assert "7y" in impacts["Long Duration Fund"]["drivers"][0]


def test_forward_scenarios_do_not_change_historical_resilience_set():
    report = run_historical_stress_test([{
        "scheme_name": "Large Cap Fund",
        "category": "large cap",
        "invested_amount": 100000,
    }])

    assert len(report.forward_scenarios) >= 6
    assert all(item.calibrated_probability is None for item in report.forward_scenarios)
    assert all(item not in report.scenarios for item in report.forward_scenarios)


def _trending_nav(start: datetime, days: int, annual_return: float) -> list[dict]:
    daily_growth = (1 + annual_return) ** (1 / 365)
    return [
        {
            "date": (start + timedelta(days=day)).strftime("%Y-%m-%d"),
            "nav": 100 * daily_growth ** day,
        }
        for day in range(days)
    ]


def test_point_in_time_ranking_excludes_current_metadata():
    fund = {
        "scheme_code": "100001",
        "scheme_name": "Example Direct Plan Growth",
        "category": "Large Cap Fund",
        "historical_nav": _trending_nav(datetime(2020, 1, 1), 1500, 0.12),
        "aum_cr": 99999,
        "expense_ratio": 0.01,
        "fund_manager_tenure_years": 20,
        "portfolio_turnover": 5,
        "top_holdings": [{"name": "Example", "percentage": 90}],
    }

    point_in_time = _build_point_in_time_fund(fund, datetime(2023, 1, 1))

    assert point_in_time is not None
    assert point_in_time["aum_cr"] is None
    assert point_in_time["expense_ratio"] is None
    assert point_in_time["fund_manager_tenure_years"] is None
    assert point_in_time["portfolio_turnover"] is None
    assert point_in_time["top_holdings"] == []


def test_point_in_time_metrics_preserve_valid_zero_drawdown():
    metrics = compute_metrics_at_date(
        _trending_nav(datetime(2020, 1, 1), 1500, 0.08),
        datetime(2023, 1, 1),
    )

    assert metrics is not None
    assert metrics["max_drawdown"] == 0.0


def test_peer_ranking_backtest_is_honest_about_predictive_limits():
    start = datetime(2020, 1, 1)
    funds = [
        {
            "scheme_code": str(200000 + index),
            "scheme_name": f"Test Fund {index} Direct Plan Growth",
            "category": "Large Cap Fund",
            "fund_status": "active",
            "historical_nav": _trending_nav(start, 2200, 0.04 + index * 0.015),
            "aum_cr": 100000 - index,
            "expense_ratio": 0.01 + index,
        }
        for index in range(10)
    ]

    report = run_peer_ranking_backtest(
        funds,
        test_dates=[datetime(2024, 1, 1)],
        forward_months=12,
        min_nav_days=252,
    )

    assert report["aggregate"]["test_count"] == 1
    assert report["aggregate"]["avg_spearman_rank_correlation"] > 0
    assert report["validation"]["scorer"] == "production_peer_aware_ranking"
    assert report["validation"]["target"] == "category_relative_forward_return"
    assert report["validation"]["current_aum_used"] is False
    assert report["validation"]["current_expense_ratio_used"] is False
    assert report["validation"]["overlapping_windows"] is False
    assert report["validation"]["survivorship_bias_controlled"] is False
    assert report["validation"]["user_facing_prediction_allowed"] is False


def test_peer_ranking_backtest_does_not_invent_signal_from_tied_scores():
    start = datetime(2020, 1, 1)
    test_date = datetime(2024, 1, 1)
    pre_test_days = (test_date - start).days
    funds = []
    for index in range(10):
        nav = _trending_nav(start, pre_test_days + 1, 0.10)
        last_nav = nav[-1]["nav"]
        future_rate = 0.02 + index * 0.02
        daily_growth = (1 + future_rate) ** (1 / 365)
        nav.extend([
            {
                "date": (test_date + timedelta(days=day)).strftime("%Y-%m-%d"),
                "nav": last_nav * daily_growth ** day,
            }
            for day in range(1, 370)
        ])
        funds.append({
            "scheme_code": str(300000 + index),
            "scheme_name": f"Tied Fund {index} Direct Plan Growth",
            "category": "Large Cap Fund",
            "fund_status": "active",
            "historical_nav": nav,
        })

    first = run_peer_ranking_backtest(funds, [test_date], forward_months=12)
    reversed_order = run_peer_ranking_backtest(list(reversed(funds)), [test_date], forward_months=12)

    assert first["aggregate"]["avg_spearman_rank_correlation"] == 0
    assert first["aggregate"]["avg_category_relative_spread_pct"] == 0
    assert first["aggregate"]["evidence_status"] == "no_stable_positive_association"
    assert reversed_order["aggregate"] == first["aggregate"]
