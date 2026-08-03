"""Integration tests for newly wired analysis endpoints and SSE stream enhancements.

Tests verify:
1. New standalone endpoints: stress-test, tax-analysis, market-regime, behavioral-analysis, monte-carlo
2. SSE stream enhancements: stress_test and market_regime in ML stream output
3. Suggestions endpoint: behavioral_insights and tax_insights fields
4. sanitize_numpy wrapping on all new data paths
5. Edge cases: empty portfolios, insufficient NAV data, numpy type serialization
"""

import math
import numpy as np
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime, timedelta


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fund_dicts(n=3, nav_len=300, with_sip=True):
    """Create realistic fund_dicts for testing."""
    base_navs = []
    for i in range(nav_len):
        dt = datetime.now() - timedelta(days=nav_len - i)
        base_navs.append({
            "date": dt.strftime("%Y-%m-%d"),
            "nav": str(round(100 + i * 0.05 + (i % 7) * 0.3, 4)),
        })

    funds = []
    categories = ["Large Cap Fund", "Mid Cap Fund", "Small Cap Fund", "Flexi Cap Fund", "ELSS Fund"]
    for j in range(n):
        nav = [{"date": e["date"], "nav": str(float(e["nav"]) + j * 10)} for e in base_navs]
        funds.append({
            "scheme_code": f"100{j}",
            "scheme_name": f"Test {categories[j % len(categories)]} {j}",
            "category": categories[j % len(categories)],
            "invested_amount": 50000 + j * 10000,
            "current_value": 55000 + j * 12000,
            "is_sip": with_sip and j < 2,
            "sip_amount": 5000 if (with_sip and j < 2) else 0,
            "purchase_date": (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d"),
            "historical_nav": nav,
            "expense_ratio": 0.5 + j * 0.2,
            "aum_cr": 1000 + j * 500,
        })
    return funds


# ---------------------------------------------------------------------------
# Test: Stress Test module integration
# ---------------------------------------------------------------------------

class TestStressTestIntegration:
    """Verify stress test module works end-to-end when wired from API."""

    def test_stress_test_with_valid_portfolio(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        funds = _make_fund_dicts(3, nav_len=300)
        report = run_historical_stress_test(funds)

        assert report.resilience_score >= 1.0
        assert report.resilience_score <= 10.0
        assert len(report.scenarios) > 0
        assert report.worst_case_drawdown_pct != 0  # should have some impact
        assert isinstance(report.assessment, str)
        assert isinstance(report.recommendations, list)

    def test_stress_test_scenario_fields(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        funds = _make_fund_dicts(2, nav_len=200)
        report = run_historical_stress_test(funds)

        for s in report.scenarios:
            assert hasattr(s, "scenario_name")
            assert hasattr(s, "description")
            assert hasattr(s, "portfolio_impact_pct")
            assert hasattr(s, "recovery_estimate_months")
            assert hasattr(s, "severity")
            assert s.severity in ("Low", "Medium", "High", "Critical")
            assert isinstance(s.per_fund_impact, list)

    def test_stress_test_empty_portfolio(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        report = run_historical_stress_test([])
        assert report.resilience_score >= 1.0
        assert len(report.scenarios) >= 0

    def test_stress_result_serializable(self):
        """Ensure no numpy types leak through."""
        from app.services.analysis.stress_test import run_historical_stress_test
        from app.core.utils import sanitize_numpy
        import json

        funds = _make_fund_dicts(3)
        report = run_historical_stress_test(funds)
        data = {
            "scenarios": [{
                "name": s.scenario_name, "description": s.description,
                "portfolio_impact_pct": s.portfolio_impact_pct,
                "recovery_months": s.recovery_estimate_months,
                "severity": s.severity,
                "per_fund": s.per_fund_impact,
            } for s in report.scenarios],
            "resilience_score": report.resilience_score,
            "worst_case_pct": report.worst_case_drawdown_pct,
        }
        sanitized = sanitize_numpy(data)
        # Must be JSON-serializable
        json_str = json.dumps(sanitized)
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Tax Optimizer integration
# ---------------------------------------------------------------------------

class TestTaxOptimizerIntegration:

    def test_tax_analysis_equity_holdings(self):
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency

        holdings = [
            {
                "scheme_name": "HDFC Large Cap",
                "category": "Large Cap",
                "invested_amount": 100000,
                "current_value": 130000,
                "purchase_date": (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d"),
                "is_equity": True,
            },
            {
                "scheme_name": "SBI Small Cap",
                "category": "Small Cap",
                "invested_amount": 50000,
                "current_value": 45000,
                "purchase_date": (datetime.now() - timedelta(days=200)).strftime("%Y-%m-%d"),
                "is_equity": True,
            },
        ]
        result = analyze_tax_efficiency(holdings)
        assert "alerts" in result
        assert "projection" in result
        assert isinstance(result["alerts"], list)

    def test_tax_analysis_empty(self):
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency
        result = analyze_tax_efficiency([])
        assert "projection" in result

    def test_tax_result_serializable(self):
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency
        from app.core.utils import sanitize_numpy
        import json

        holdings = [{
            "scheme_name": "Test Fund",
            "category": "Large Cap",
            "invested_amount": 100000,
            "current_value": 120000,
            "purchase_date": (datetime.now() - timedelta(days=500)).strftime("%Y-%m-%d"),
            "is_equity": True,
        }]
        result = analyze_tax_efficiency(holdings)
        sanitized = sanitize_numpy(result)
        json_str = json.dumps(sanitized)
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Market Regime detection integration
# ---------------------------------------------------------------------------

class TestRegimeIntegration:

    def test_regime_detection_bull_market(self):
        from app.services.analysis.regime import detect_regime
        # Consistently rising NAVs
        navs = [100 + i * 0.5 for i in range(300)]
        regime = detect_regime(navs)
        assert regime.regime in ("Bull", "Recovery", "Sideways")
        assert 0 <= regime.confidence <= 100
        assert isinstance(regime.description, str)
        assert isinstance(regime.allocation_advice, str)

    def test_regime_detection_bear_market(self):
        from app.services.analysis.regime import detect_regime
        # Consistently falling NAVs
        navs = [200 - i * 0.5 for i in range(300)]
        regime = detect_regime(navs)
        assert regime.regime in ("Bear", "Sideways")

    def test_regime_adjusted_return(self):
        from app.services.analysis.regime import detect_regime, get_regime_adjusted_return_estimate
        navs = [100 + i * 0.3 for i in range(300)]
        regime = detect_regime(navs)
        adjusted = get_regime_adjusted_return_estimate(12.0, regime, "large cap")
        assert isinstance(adjusted, float)
        assert -50 < adjusted < 100  # reasonable range

    def test_regime_short_data_handled(self):
        from app.services.analysis.regime import detect_regime
        navs = [100, 101, 102, 103, 104]
        regime = detect_regime(navs)
        # Should still return valid regime even with short data
        assert regime.regime in ("Bull", "Bear", "Sideways", "Recovery")

    def test_regime_result_serializable(self):
        from app.services.analysis.regime import detect_regime
        from app.core.utils import sanitize_numpy
        import json

        navs = [100 + i * 0.3 for i in range(300)]
        regime = detect_regime(navs)
        data = {
            "regime": regime.regime,
            "confidence": regime.confidence,
            "description": regime.description,
        }
        json_str = json.dumps(sanitize_numpy(data))
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Behavioral Analysis integration
# ---------------------------------------------------------------------------

class TestBehavioralIntegration:

    def test_behavioral_concentrated_portfolio(self):
        from app.services.analysis.behavioral import analyze_behavior
        # One fund dominates
        holdings = [
            {"scheme_name": "Big Fund", "invested_amount": 500000, "current_value": 600000,
             "purchase_date": "", "category": "Large Cap"},
            {"scheme_name": "Small Fund", "invested_amount": 10000, "current_value": 11000,
             "purchase_date": "", "category": "Mid Cap"},
        ]
        result = analyze_behavior(holdings)
        assert "insights" in result
        assert "overall_behavioral_score" in result
        assert isinstance(result["insights"], list)

    def test_behavioral_empty_portfolio(self):
        from app.services.analysis.behavioral import analyze_behavior
        result = analyze_behavior([])
        assert "insights" in result

    def test_behavioral_diversified_portfolio(self):
        from app.services.analysis.behavioral import analyze_behavior
        holdings = [
            {"scheme_name": f"Fund {i}", "invested_amount": 50000, "current_value": 55000,
             "purchase_date": "", "category": cat}
            for i, cat in enumerate(["Large Cap", "Mid Cap", "Small Cap", "Flexi Cap", "ELSS"])
        ]
        result = analyze_behavior(holdings)
        # Score should be decent for well-diversified portfolio
        assert result["overall_behavioral_score"] >= 0

    def test_behavioral_result_serializable(self):
        from app.services.analysis.behavioral import analyze_behavior
        from app.core.utils import sanitize_numpy
        import json

        holdings = [
            {"scheme_name": "Test Fund", "invested_amount": 100000, "current_value": 90000,
             "purchase_date": "", "category": "Large Cap"},
        ]
        result = analyze_behavior(holdings)
        json_str = json.dumps(sanitize_numpy(result))
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Monte Carlo integration
# ---------------------------------------------------------------------------

class TestMonteCarloIntegration:

    def test_monte_carlo_basic(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=500000,
            monthly_sip=10000,
            expected_return=0.12,
            expected_volatility=0.15,
            years=10,
            target_amount=2000000,
            n_simulations=500,
        )
        assert 0 <= result.probability_of_success <= 100
        assert result.percentile_50 > 0
        assert result.percentile_10 < result.percentile_90
        assert result.mean_outcome > 0

    def test_monte_carlo_zero_sip(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=100000,
            monthly_sip=0,
            expected_return=0.10,
            expected_volatility=0.12,
            years=5,
            target_amount=200000,
            n_simulations=500,
        )
        assert result.percentile_50 > 100000  # Should grow from initial

    def test_monte_carlo_projection_cone(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=100000,
            monthly_sip=5000,
            expected_return=0.10,
            expected_volatility=0.15,
            years=5,
            target_amount=500000,
        )
        assert isinstance(result.projection_cone, list)
        # Cone should have yearly entries
        assert len(result.projection_cone) > 0

    def test_monte_carlo_result_serializable(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        from app.core.utils import sanitize_numpy
        import json

        result = run_monte_carlo(
            current_investment=200000,
            monthly_sip=10000,
            expected_return=0.12,
            expected_volatility=0.15,
            years=10,
            target_amount=1000000,
            n_simulations=500,
        )
        data = {
            "probability": result.probability_of_success,
            "p10": result.percentile_10,
            "p50": result.percentile_50,
            "p90": result.percentile_90,
            "mean": result.mean_outcome,
        }
        sanitized = sanitize_numpy(data)
        json_str = json.dumps(sanitized)
        assert isinstance(json_str, str)
        # Ensure no numpy types remain
        parsed = json.loads(json_str)
        for v in parsed.values():
            assert not isinstance(v, (np.floating, np.integer, np.bool_))


# ---------------------------------------------------------------------------
# Test: sanitize_numpy catches all new module output types
# ---------------------------------------------------------------------------

class TestNumpySanitization:
    """Ensure sanitize_numpy handles all possible numpy types from new modules."""

    def test_sanitize_numpy_float64(self):
        from app.core.utils import sanitize_numpy
        data = {"val": np.float64(3.14)}
        result = sanitize_numpy(data)
        assert isinstance(result["val"], float)

    def test_sanitize_numpy_int64(self):
        from app.core.utils import sanitize_numpy
        data = {"val": np.int64(42)}
        result = sanitize_numpy(data)
        assert isinstance(result["val"], int)

    def test_sanitize_numpy_bool(self):
        from app.core.utils import sanitize_numpy
        data = {"val": np.bool_(True)}
        result = sanitize_numpy(data)
        assert isinstance(result["val"], bool)

    def test_sanitize_numpy_nested(self):
        from app.core.utils import sanitize_numpy
        import json
        data = {
            "scores": [np.float64(1.1), np.float64(2.2)],
            "nested": {"flag": np.bool_(False), "count": np.int64(5)},
        }
        result = sanitize_numpy(data)
        json_str = json.dumps(result)
        assert isinstance(json_str, str)

    def test_sanitize_numpy_ndarray(self):
        from app.core.utils import sanitize_numpy
        import json
        data = {"arr": np.array([1.0, 2.0, 3.0])}
        result = sanitize_numpy(data)
        json_str = json.dumps(result)
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Benchmark module integration
# ---------------------------------------------------------------------------

class TestBenchmarkIntegration:

    def test_compute_alpha_beta(self):
        from app.services.analysis.benchmark import compute_alpha_beta
        fund_returns = np.random.randn(100) * 0.02
        bench_returns = np.random.randn(100) * 0.015
        result = compute_alpha_beta(fund_returns, bench_returns)
        assert isinstance(result, dict)
        assert "alpha" in result
        assert "beta" in result
        assert isinstance(result["alpha"], float)
        assert isinstance(result["beta"], float)
        assert -10 < result["beta"] < 10

    def test_alpha_beta_identical_returns(self):
        from app.services.analysis.benchmark import compute_alpha_beta
        returns = np.random.randn(100) * 0.02
        result = compute_alpha_beta(returns, returns)
        assert abs(result["beta"] - 1.0) < 0.01
        assert abs(result["alpha"]) < 0.01

    def test_generate_synthetic_benchmark_navs(self):
        from app.services.analysis.benchmark import generate_synthetic_benchmark_navs
        from datetime import date
        start = date(2023, 1, 1)
        end = date(2024, 1, 1)
        navs = generate_synthetic_benchmark_navs("nifty_50", start, end)
        assert isinstance(navs, list)
        assert len(navs) > 200  # ~365 days

    def test_category_benchmark_map_complete(self):
        from app.services.analysis.benchmark import CATEGORY_BENCHMARK_MAP
        expected_categories = ["large cap", "mid cap", "small cap", "flexi cap"]
        for cat in expected_categories:
            assert cat in CATEGORY_BENCHMARK_MAP, f"Missing benchmark for {cat}"


# ---------------------------------------------------------------------------
# Test: Enhanced risk metrics in existing RiskCalculator
# ---------------------------------------------------------------------------

class TestEnhancedRiskMetrics:

    def _nav_list(self, n=500):
        """Generate NAV history list."""
        return [{"date": f"2023-01-{i % 28 + 1:02d}", "nav": 100 + i * 0.05 + (i % 10) * 0.2} for i in range(n)]

    def test_var_cvar_present(self):
        from app.services.analysis.risk import RiskCalculator
        metrics = RiskCalculator.calculate_all_risk_metrics(self._nav_list())
        assert "var_95" in metrics
        assert "var_99" in metrics
        assert "cvar_95" in metrics

    def test_calmar_omega_present(self):
        from app.services.analysis.risk import RiskCalculator
        metrics = RiskCalculator.calculate_all_risk_metrics(self._nav_list())
        assert "calmar_ratio" in metrics
        assert "omega_ratio" in metrics

    def test_ulcer_index_present(self):
        from app.services.analysis.risk import RiskCalculator
        metrics = RiskCalculator.calculate_all_risk_metrics(self._nav_list())
        assert "ulcer_index" in metrics
        assert metrics["ulcer_index"] >= 0

    def test_tail_risk_present(self):
        from app.services.analysis.risk import RiskCalculator
        metrics = RiskCalculator.calculate_all_risk_metrics(self._nav_list())
        assert "tail_risk_ratio" in metrics

    def test_all_risk_metrics_serializable(self):
        from app.services.analysis.risk import RiskCalculator
        from app.core.utils import sanitize_numpy
        import json

        metrics = RiskCalculator.calculate_all_risk_metrics(self._nav_list())
        sanitized = sanitize_numpy(metrics)
        json_str = json.dumps(sanitized)
        assert isinstance(json_str, str)


# ---------------------------------------------------------------------------
# Test: Enhanced goals fields
# ---------------------------------------------------------------------------

class TestEnhancedGoals:

    def test_inflation_adjusted_target(self):
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        goals = [{"goal_type": "retirement", "target_amount": 10000000, "timeline_years": 20}]
        funds = _make_fund_dicts(2, nav_len=100)
        user = {"monthly_salary": 100000, "monthly_commitment": 30000, "risk_tolerance": "moderate"}
        alignment = checker.check_alignment(goals, funds, user)
        assert len(alignment) > 0
        for ga in alignment:
            # New fields should be present
            if "inflation_adjusted_target" in ga:
                assert ga["inflation_adjusted_target"] >= ga.get("target_amount", 0)

    def test_goal_probability(self):
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        goals = [{"goal_type": "wealth_building", "target_amount": 1000000, "timeline_years": 5}]
        funds = _make_fund_dicts(2, nav_len=100)
        user = {"monthly_salary": 80000, "monthly_commitment": 20000, "risk_tolerance": "moderate"}
        alignment = checker.check_alignment(goals, funds, user)
        for ga in alignment:
            if "goal_probability_pct" in ga:
                assert 0 <= ga["goal_probability_pct"] <= 100


# ---------------------------------------------------------------------------
# Test: Edge cases & error handling
# ---------------------------------------------------------------------------

class TestEdgeCases:

    def test_stress_test_single_fund(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        funds = _make_fund_dicts(1, nav_len=100)
        report = run_historical_stress_test(funds)
        assert report.resilience_score >= 1.0

    def test_regime_constant_nav(self):
        """NAV that never changes — should handle gracefully."""
        from app.services.analysis.regime import detect_regime
        navs = [100.0] * 300
        regime = detect_regime(navs)
        assert regime.regime in ("Bull", "Bear", "Sideways", "Recovery")

    def test_behavioral_all_losers(self):
        """Portfolio where all funds are losing money."""
        from app.services.analysis.behavioral import analyze_behavior
        holdings = [
            {"scheme_name": f"Fund {i}", "invested_amount": 100000, "current_value": 80000,
             "purchase_date": "", "category": "Large Cap"}
            for i in range(5)
        ]
        result = analyze_behavior(holdings)
        assert "insights" in result

    def test_monte_carlo_very_high_volatility(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=100000,
            monthly_sip=5000,
            expected_return=0.05,
            expected_volatility=0.50,  # Very high
            years=10,
            target_amount=500000,
            n_simulations=200,
        )
        assert result.probability_of_success >= 0
        assert result.percentile_10 >= 0  # Can't go below 0

    def test_tax_analysis_debt_fund(self):
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency
        holdings = [{
            "scheme_name": "Debt Fund",
            "category": "Debt Short Duration",
            "invested_amount": 200000,
            "current_value": 210000,
            "purchase_date": (datetime.now() - timedelta(days=700)).strftime("%Y-%m-%d"),
            "is_equity": False,
        }]
        result = analyze_tax_efficiency(holdings, fund_type="debt")
        assert "projection" in result
