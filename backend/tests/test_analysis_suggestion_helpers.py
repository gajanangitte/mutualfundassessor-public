from types import SimpleNamespace

from app.api.routes.analysis import (
    _build_portfolio_fund_dict,
    _build_fund_detail_analysis,
    _build_risk_return_profile,
    _collect_monte_carlo_inputs,
    _enrich_sip_current_amounts,
    _merge_rebalancing_suggestions,
    _portfolio_health_summary,
)
from app.services.analysis.suggestions import (
    _get_equivalent_categories,
    build_replacement_suggestion,
)
from app.services.analysis.performance import PerformanceCalculator
from app.services.analysis.risk import RiskCalculator


def test_ai_cannot_switch_a_fund_above_replacement_threshold():
    fund_name = "Parag Parikh Flexi Cap Fund - Direct Growth"
    result = _merge_rebalancing_suggestions(
        ml_rebalancing=[],
        ai_rebalancing=[{
            "fund": fund_name,
            "action": "Consider switching",
            "reason": "AI-generated caution",
        }],
        ml_scores={fund_name: SimpleNamespace(overall=5.7)},
        fund_dicts=[{"scheme_name": fund_name}],
    )

    assert result == []


def test_debt_replacement_uses_real_peer_ranked_category_labels():
    score = SimpleNamespace(
        overall=3.5,
        returns_score=3.0,
        risk_score=5.0,
        cost_score=5.0,
        quality_score=5.0,
    )
    result = build_replacement_suggestion(
        weak_fund={"scheme_name": "Weak Banking & PSU Debt Fund"},
        ml_score=score,
        top_picks={
            "Corporate Bond": [{
                "scheme_name": "Better Corporate Bond Fund - Direct Growth",
                "scheme_code": "CB1",
                "ml_score": 7.8,
            }],
        },
        category="Debt Scheme - Banking & PSU Fund",
    )

    assert _get_equivalent_categories("debt scheme - banking & psu fund") == ["Corporate Bond"]
    assert result["replacement_scheme_code"] == "CB1"
    assert "fund quality score 7.8/10" in result["expected_improvement"]


def test_ai_rebalancing_rejects_non_portfolio_funds():
    result = _merge_rebalancing_suggestions(
        ml_rebalancing=[],
        ai_rebalancing=[{"fund": "Hallucinated Fund", "action": "Exit"}],
        ml_scores={},
        fund_dicts=[{"scheme_name": "Actual Holding"}],
    )

    assert result == []


def test_ai_cannot_consolidate_a_fund_above_replacement_threshold():
    fund_name = "Parag Parikh Flexi Cap Fund - Direct Growth"
    result = _merge_rebalancing_suggestions(
        ml_rebalancing=[],
        ai_rebalancing=[{"fund": fund_name, "action": "Consolidate"}],
        ml_scores={fund_name: SimpleNamespace(overall=5.7)},
        fund_dicts=[{"scheme_name": fund_name}],
    )

    assert result == []


def test_sip_suggestion_uses_actual_holding_amount():
    fund_name = "Parag Parikh Flexi Cap Fund - Direct Growth"
    result = _enrich_sip_current_amounts(
        sip_suggestions=[{
            "fund_name": fund_name,
            "current_sip": 0,
            "suggested_sip": 3000,
        }],
        fund_dicts=[{
            "scheme_code": "122639",
            "scheme_name": fund_name,
            "sip_amount": 5000,
        }],
    )

    assert result[0]["current_sip"] == 5000


def test_portfolio_fund_dict_preserves_cached_five_year_return():
    holding = SimpleNamespace(
        scheme_code="123",
        scheme_name="Example Fund - Direct Growth",
        invested_amount=100000,
        units=1000,
        is_sip=True,
        sip_amount=5000,
    )
    cached = SimpleNamespace(return_5y=14.25)

    result = _build_portfolio_fund_dict(holding, cached)

    assert result["return_5y"] == 14.25


def test_portfolio_health_is_insufficient_when_no_holding_can_be_scored():
    holdings = [
        SimpleNamespace(
            scheme_code="UNKNOWN",
            current_value=100000,
            invested_amount=90000,
        )
    ]

    result = _portfolio_health_summary(
        holdings,
        [{
            "scheme_code": "UNKNOWN",
            "score": None,
            "analysis_status": "insufficient_data",
            "data_coverage": 0,
        }],
        issues_count=0,
    )

    assert result["health"] == "Insufficient Data"
    assert result["health_score"] is None
    assert result["health_confidence"] == "Low"
    assert result["analysis_coverage"]["scored_funds"] == 0


def test_portfolio_health_confidence_accounts_for_missing_portfolio_value():
    holdings = [
        SimpleNamespace(
            scheme_code="SCORED",
            current_value=10000,
            invested_amount=10000,
        ),
        SimpleNamespace(
            scheme_code="MISSING",
            current_value=90000,
            invested_amount=90000,
        ),
    ]

    result = _portfolio_health_summary(
        holdings,
        [{
            "scheme_code": "SCORED",
            "score": 80,
            "recommendation": "Buy",
            "analysis_status": "scored",
            "data_coverage": 83,
        }],
        issues_count=0,
    )

    assert result["health_score"] == 95
    assert result["health_confidence"] == "Low"
    assert result["analysis_coverage"]["fund_coverage_pct"] == 50.0
    assert result["analysis_coverage"]["value_coverage_pct"] == 10.0
    assert result["analysis_coverage"]["metric_coverage_pct"] == 8.3


def test_portfolio_health_confidence_is_high_for_complete_metric_coverage():
    holdings = [
        SimpleNamespace(
            scheme_code="A",
            current_value=60000,
            invested_amount=50000,
        ),
        SimpleNamespace(
            scheme_code="B",
            current_value=40000,
            invested_amount=40000,
        ),
    ]
    scores = [
        {
            "scheme_code": code,
            "score": 80,
            "recommendation": "Buy",
            "analysis_status": "scored",
            "data_coverage": 83,
        }
        for code in ("A", "B")
    ]

    result = _portfolio_health_summary(holdings, scores, issues_count=0)

    assert result["health_confidence"] == "High"
    assert result["analysis_coverage"]["fund_coverage_pct"] == 100.0
    assert result["analysis_coverage"]["value_coverage_pct"] == 100.0
    assert result["analysis_coverage"]["metric_coverage_pct"] == 83.0


def test_risk_return_profile_converts_calculator_decimals_to_percent(monkeypatch):
    monkeypatch.setattr(
        RiskCalculator,
        "calculate_all_risk_metrics",
        lambda _nav: {"std_deviation": 0.15},
    )
    monkeypatch.setattr(
        PerformanceCalculator,
        "calculate_returns",
        lambda _nav: {"return_3y": 0.12, "return_1y": 0.10},
    )

    result = _build_risk_return_profile([{
        "scheme_name": "Sample Fund",
        "category": "Flexi Cap",
        "historical_nav": [{}] * 30,
    }])

    assert result[0]["std_dev"] == 15.0
    assert result[0]["return_pct"] == 12.0


def test_fund_detail_analysis_converts_displayed_percent_metrics():
    result = _build_fund_detail_analysis(
        performance={
            "return_1y": 0.12,
            "return_3y": 0.15,
        },
        risk_metrics={
            "std_deviation": 0.18,
            "max_drawdown": 0.22,
            "var_95": -0.04,
            "cvar_95": -0.06,
            "sharpe_ratio": 1.25,
            "ulcer_index": 8.5,
        },
    )

    assert result["returns"] == {
        "return_1y": 12.0,
        "return_3y": 15.0,
    }
    assert result["risk_metrics"]["std_deviation"] == 18.0
    assert result["risk_metrics"]["max_drawdown"] == 22.0
    assert result["risk_metrics"]["var_95"] == -4.0
    assert result["risk_metrics"]["cvar_95"] == -6.0
    assert result["risk_metrics"]["sharpe_ratio"] == 1.25
    assert result["risk_metrics"]["ulcer_index"] == 8.5


def test_monte_carlo_inputs_keep_calculator_values_as_decimals(monkeypatch):
    monkeypatch.setattr(
        RiskCalculator,
        "calculate_all_risk_metrics",
        lambda _nav: {"std_deviation": 0.18},
    )
    monkeypatch.setattr(
        PerformanceCalculator,
        "calculate_returns",
        lambda _nav: {"return_1y": 0.12},
    )

    total, sip, assumptions, _ = _collect_monte_carlo_inputs([{
        "invested_amount": 100000,
        "sip_amount": 5000,
        "is_sip": True,
        "category": "Flexi Cap",
        "historical_nav": [{}] * 60,
    }])

    assert total == 100000
    assert sip == 5000
    assert assumptions == [(0.12, 0.18, 1.0, "Flexi Cap")]
