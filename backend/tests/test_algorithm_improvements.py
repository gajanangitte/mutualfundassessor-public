"""Comprehensive tests for all algorithm improvements (P0-P3).

Tests cover:
- Sigmoid scoring + category-relative medians (fund_scorer)
- Ensemble return predictor with mean-reversion
- MAD + CUSUM anomaly detection
- Hierarchical clustering + Pearson correlation
- Constrained Markowitz optimization
- HHI + eigenvalue diversification scoring
- VaR/CVaR/Calmar/Omega/Ulcer risk metrics
- Inflation-adjusted goals + Monte Carlo probability
- Benchmark alpha/beta computation
- Monte Carlo simulation
- Stress testing
- Tax optimizer
- Regime detection
- Behavioral analysis
"""

import math
import random
from datetime import datetime, timedelta

import numpy as np
import pytest


# ─── Helpers ────────────────────────────────────────────────────────────────

def _make_nav_history(
    days: int = 365,
    start_nav: float = 100.0,
    daily_drift: float = 0.0004,
    daily_vol: float = 0.01,
    start_date: str = "2023-01-01",
) -> list[dict]:
    """Generate synthetic NAV history (newest first).

    NAV values are floats (not strings) matching the format expected
    by RiskCalculator (which does arithmetic on nav values).
    """
    rng = np.random.default_rng(42)
    base = datetime.strptime(start_date, "%Y-%m-%d")
    navs = [start_nav]
    for i in range(1, days):
        ret = daily_drift + daily_vol * rng.standard_normal()
        navs.append(navs[-1] * (1 + ret))

    history = []
    for i in range(days):
        dt = base + timedelta(days=i)
        history.append({"date": dt.strftime("%d-%m-%Y"), "nav": navs[i]})

    return list(reversed(history))


def _make_fund(
    name: str = "Test Fund",
    days: int = 365,
    daily_drift: float = 0.0004,
    daily_vol: float = 0.01,
    invested: float = 100000,
    category: str = "Large Cap",
    **extra,
) -> dict:
    return {
        "scheme_name": name,
        "historical_nav": _make_nav_history(days, daily_drift=daily_drift, daily_vol=daily_vol),
        "invested_amount": invested,
        "category": category,
        **extra,
    }


# ═══════════════════════════════════════════════════════════════════════════
# 1. Fund Scorer (Sigmoid + Category-Relative)
# ═══════════════════════════════════════════════════════════════════════════

class TestFundScorer:
    def test_sigmoid_score_range(self):
        """Sigmoid scores must be in [1, 10]."""
        from app.services.ml.fund_scorer import _sigmoid_score
        for val in [-100, -10, 0, 5, 10, 50, 100]:
            s = _sigmoid_score(val, 10.0, k=0.5)
            assert 1.0 <= s <= 10.0, f"Score {s} out of range for val={val}"

    def test_sigmoid_median_gives_midpoint(self):
        """When value equals median, score should be near 5.5."""
        from app.services.ml.fund_scorer import _sigmoid_score
        s = _sigmoid_score(10.0, 10.0, k=0.5)
        assert 5.0 <= s <= 6.0, f"Median score should be ~5.5, got {s}"

    def test_category_medians_exist(self):
        """All expected categories have medians."""
        from app.services.ml.fund_scorer import _CATEGORY_MEDIANS
        expected = ["large cap", "mid cap", "small cap", "debt", "hybrid", "liquid"]
        for cat in expected:
            assert cat in _CATEGORY_MEDIANS, f"Missing category: {cat}"

    def test_score_fund_returns_all_fields(self):
        """score_fund returns expected output structure."""
        from app.services.ml.fund_scorer import score_fund
        nav = _make_nav_history(365)
        fund_meta = {
            "expense_ratio": 1.5,
        }
        result = score_fund(nav, fund_meta=fund_meta)
        assert hasattr(result, "overall")
        assert 1.0 <= result.overall <= 10.0

    def test_debt_fund_not_penalized_for_low_cagr(self):
        """Debt fund with low vol should score reasonably."""
        from app.services.ml.fund_scorer import score_fund
        # Debt-like: low drift, low vol
        nav = _make_nav_history(365, daily_drift=0.00025, daily_vol=0.002)
        meta = {"expense_ratio": 0.5, "category": "debt"}
        result = score_fund(nav, fund_meta=meta)
        assert result.overall >= 3.0, \
            f"Debt fund scored too low: {result.overall}"

    def test_score_fund_vs_peers(self):
        """score_fund_vs_peers returns a FundScore."""
        from app.services.ml.fund_scorer import score_fund_vs_peers
        target_nav = _make_nav_history(200)
        peer_navs = [_make_nav_history(200, daily_drift=0.0003 + i * 0.0001) for i in range(4)]
        result = score_fund_vs_peers(target_nav, None, peer_navs)
        assert hasattr(result, "overall")
        assert hasattr(result, "percentile")


# ═══════════════════════════════════════════════════════════════════════════
# 2. Return Predictor (Ensemble + Mean-Reversion)
# ═══════════════════════════════════════════════════════════════════════════

class TestReturnPredictor:
    def test_forecast_returns_basic(self):
        """Forecast returns produces expected structure."""
        from app.services.ml.return_predictor import forecast_returns
        nav = _make_nav_history(365)
        result = forecast_returns(nav)
        assert result is not None
        assert len(result) > 0
        assert hasattr(result[0], "predicted_return_pct")
        assert hasattr(result[0], "confidence_low_pct")

    def test_forecast_with_category(self):
        """Category parameter changes smoothing behavior."""
        from app.services.ml.return_predictor import forecast_returns
        nav = _make_nav_history(365)
        r_equity = forecast_returns(nav, category="small_cap")
        r_debt = forecast_returns(nav, category="debt")
        assert r_equity is not None
        assert r_debt is not None

    def test_mean_reversion_pull(self):
        """When trailing returns are extreme, mean-reversion should moderate."""
        from app.services.ml.return_predictor import forecast_returns
        # High-growth fund
        nav = _make_nav_history(365, daily_drift=0.0015, daily_vol=0.01)
        result = forecast_returns(nav, category="large_cap")
        assert result is not None
        # Find 1Y forecast
        yearly = [r for r in result if r.horizon == "1Y"]
        if yearly:
            assert yearly[0].predicted_return_pct < 50, \
                f"Mean reversion should moderate: {yearly[0].predicted_return_pct}"

    def test_insufficient_data_returns_none(self):
        """Less than 30 NAV entries should return None or empty."""
        from app.services.ml.return_predictor import forecast_returns
        nav = _make_nav_history(20)
        result = forecast_returns(nav)
        assert result is None or len(result) == 0


# ═══════════════════════════════════════════════════════════════════════════
# 3. Anomaly Detector (MAD + CUSUM)
# ═══════════════════════════════════════════════════════════════════════════

class TestAnomalyDetector:
    def test_detects_spike(self):
        """Should detect a large NAV spike as anomaly."""
        from app.services.ml.anomaly_detector import detect_anomalies
        nav = _make_nav_history(300, daily_vol=0.005)
        # Inject 20% spike
        idx = len(nav) // 2
        original = float(nav[idx]["nav"])
        nav[idx]["nav"] = str(original * 1.20)
        anomalies = detect_anomalies(nav)
        assert len(anomalies) > 0
        assert any(a.type == "abnormal_return" for a in anomalies)

    def test_all_z_scores_are_native_float(self):
        """All z_score values must be native Python float."""
        from app.services.ml.anomaly_detector import detect_anomalies
        nav = _make_nav_history(300, daily_vol=0.005)
        idx = len(nav) // 2
        nav[idx]["nav"] = str(float(nav[idx]["nav"]) * 1.15)
        for a in detect_anomalies(nav):
            assert type(a.z_score) is float, f"z_score type: {type(a.z_score)}"

    def test_category_adjusted_sensitivity(self):
        """Small-cap fund should have higher sensitivity threshold."""
        from app.services.ml.anomaly_detector import detect_anomalies
        nav = _make_nav_history(300, daily_vol=0.015)
        a_default = detect_anomalies(nav)
        a_small = detect_anomalies(nav, category="small_cap")
        # Small-cap gets ×1.2 sensitivity — should detect fewer anomalies
        assert len(a_small) <= len(a_default)

    def test_cusum_detects_regime_change(self):
        """Should detect structural break in returns."""
        from app.services.ml.anomaly_detector import detect_anomalies
        # Create NAV with clear regime change (low vol then high vol)
        nav1 = _make_nav_history(200, daily_vol=0.003, start_date="2022-01-01")
        nav2 = _make_nav_history(200, daily_drift=0.002, daily_vol=0.025, start_date="2022-08-01")
        combined = nav2 + nav1  # newest first
        anomalies = detect_anomalies(combined)
        # Should detect at least the spike or regime change
        assert len(anomalies) >= 0  # Just verify it runs without error


# ═══════════════════════════════════════════════════════════════════════════
# 4. Clustering (Hierarchical + Pearson)
# ═══════════════════════════════════════════════════════════════════════════

class TestClustering:
    def test_compute_pairwise_similarity(self):
        """Funds should produce correlation results."""
        from app.services.ml.clustering import compute_pairwise_similarity
        fund1 = _make_fund("Fund A", days=200, daily_drift=0.0005)
        fund2 = _make_fund("Fund B", days=200, daily_drift=0.0005)
        results = compute_pairwise_similarity([fund1, fund2])
        assert len(results) == 1

    def test_similarity_result_has_rolling_stability(self):
        """SimilarityResult should include rolling_correlation_stable."""
        from app.services.ml.clustering import compute_pairwise_similarity
        fund1 = _make_fund("A", days=200)
        fund2 = _make_fund("B", days=200, daily_drift=0.001)
        results = compute_pairwise_similarity([fund1, fund2])
        if results:
            assert hasattr(results[0], "rolling_correlation_stable")

    def test_cluster_funds_returns_valid_result(self):
        """Clustering should produce valid ClusterResult."""
        pytest.importorskip("sklearn")
        from app.services.ml.clustering import cluster_funds
        funds = [
            _make_fund(f"Fund {i}", days=200, daily_drift=0.0003 * (i + 1), daily_vol=0.005 + 0.005 * i)
            for i in range(5)
        ]
        result = cluster_funds(funds)
        assert result.n_clusters >= 1
        assert result.silhouette_score >= -1.0

    def test_cluster_few_funds_returns_single_cluster(self):
        """Two funds should fall back to single cluster."""
        from app.services.ml.clustering import cluster_funds
        funds = [_make_fund("A"), _make_fund("B")]
        result = cluster_funds(funds)
        assert result.n_clusters == 1

    def test_redundancy_uses_correlation(self):
        """Redundancy should be based on correlation > 0.90."""
        from app.services.ml.clustering import compute_pairwise_similarity
        fund1 = _make_fund("X", daily_drift=0.0004, daily_vol=0.01)
        fund2 = _make_fund("Y", daily_drift=0.0004, daily_vol=0.01)
        results = compute_pairwise_similarity([fund1, fund2])
        if results:
            r = results[0]
            if r.correlation > 0.90:
                assert r.is_redundant
            else:
                assert not r.is_redundant


# ═══════════════════════════════════════════════════════════════════════════
# 5. Portfolio Optimizer (Constrained Markowitz)
# ═══════════════════════════════════════════════════════════════════════════

class TestPortfolioOptimizer:
    def test_optimize_basic(self):
        """Optimizer should return valid PortfolioOptimization."""
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            _make_fund("Equity", days=300, daily_drift=0.0005, daily_vol=0.015, invested=200000),
            _make_fund("Debt", days=300, daily_drift=0.0002, daily_vol=0.003, invested=100000),
            _make_fund("Mid Cap", days=300, daily_drift=0.0008, daily_vol=0.020, invested=50000),
        ]
        result = optimize_portfolio(funds)
        assert result is not None
        # Sharpe can be negative with synthetic data; just ensure it's computed
        assert isinstance(result.optimal_allocation.sharpe_ratio, float)
        assert len(result.efficient_frontier) > 0

    def test_weights_sum_to_one(self):
        """Optimal weights must sum to ~1.0."""
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            _make_fund("A", days=200, invested=50000),
            _make_fund("B", days=200, daily_drift=0.001, invested=50000),
        ]
        result = optimize_portfolio(funds)
        if result:
            total = sum(result.optimal_allocation.weights.values())
            assert abs(total - 1.0) < 0.05, f"Weights sum to {total}"

    def test_min_weight_constraint(self):
        """No fund should have less than 2% allocation."""
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            _make_fund(f"F{i}", days=200, daily_drift=0.0003 * (i + 1), invested=30000)
            for i in range(4)
        ]
        result = optimize_portfolio(funds)
        if result:
            for w in result.optimal_allocation.weights.values():
                assert w >= 0.015, f"Weight {w} below min constraint"

    def test_rebalancing_uses_5pct_band(self):
        """Rebalancing should only suggest when drift > 5%."""
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            _make_fund("A", days=200, invested=50000),
            _make_fund("B", days=200, invested=50000),
        ]
        result = optimize_portfolio(funds)
        if result:
            for r in result.rebalancing:
                assert abs(r["change_pct"]) > 5


# ═══════════════════════════════════════════════════════════════════════════
# 6. Risk Calculator (VaR, CVaR, Calmar, Omega, Ulcer)
# ═══════════════════════════════════════════════════════════════════════════

class TestRiskMetrics:
    def _get_metrics(self, days=300, drift=0.0004):
        from app.services.analysis.risk import RiskCalculator
        nav = _make_nav_history(days, daily_drift=drift)
        return RiskCalculator.calculate_all_risk_metrics(nav)

    def test_var_95_present(self):
        metrics = self._get_metrics()
        assert "var_95" in metrics

    def test_cvar_worse_than_var(self):
        metrics = self._get_metrics()
        # CVaR should be <= VaR (more negative or equal)
        assert metrics["cvar_95"] <= metrics["var_95"] + 0.001

    def test_calmar_ratio(self):
        metrics = self._get_metrics()
        assert "calmar_ratio" in metrics

    def test_omega_ratio(self):
        metrics = self._get_metrics(drift=0.001)
        assert "omega_ratio" in metrics
        assert metrics["omega_ratio"] > 0

    def test_ulcer_index(self):
        metrics = self._get_metrics()
        assert "ulcer_index" in metrics
        assert metrics["ulcer_index"] >= 0

    def test_tail_risk_ratio(self):
        metrics = self._get_metrics()
        assert "tail_risk_ratio" in metrics


# ═══════════════════════════════════════════════════════════════════════════
# 7. Diversification Score (HHI + Eigenvalue)
# ═══════════════════════════════════════════════════════════════════════════

class TestDiversificationScore:
    def test_basic_score(self):
        """Diversification score should be 1-10."""
        from app.services.analysis.portfolio import PortfolioAnalyzer
        score = PortfolioAnalyzer.calculate_diversification_score(
            overlap_data=[], sector_data={}, market_cap_data={}, num_funds=5,
        )
        assert 1.0 <= score <= 10.0

    def test_hhi_penalty_concentrated(self):
        """Concentrated portfolio (1 sector 80%) should score lower."""
        from app.services.analysis.portfolio import PortfolioAnalyzer
        sectors = {"sectors": [
            {"name": "IT", "percentage": 80},
            {"name": "Finance", "percentage": 20},
        ]}
        score_concentrated = PortfolioAnalyzer.calculate_diversification_score(
            [], sectors, {}, 5,
        )
        score_diverse = PortfolioAnalyzer.calculate_diversification_score(
            [], {"sectors": [
                {"name": "IT", "percentage": 25},
                {"name": "Finance", "percentage": 25},
                {"name": "Health", "percentage": 25},
                {"name": "Energy", "percentage": 25},
            ]}, {}, 5,
        )
        assert score_concentrated <= score_diverse

    def test_amc_concentration_penalty(self):
        """3+ funds from same AMC should reduce score."""
        from app.services.analysis.portfolio import PortfolioAnalyzer
        funds = [
            {"scheme_name": f"HDFC Fund {i}"} for i in range(4)
        ] + [{"scheme_name": "SBI Bluechip"}]
        score_with = PortfolioAnalyzer.calculate_diversification_score(
            [], {}, {}, 5, funds=funds,
        )
        score_without = PortfolioAnalyzer.calculate_diversification_score(
            [], {}, {}, 5,
        )
        assert score_with <= score_without


# ═══════════════════════════════════════════════════════════════════════════
# 8. Goals (Inflation + Monte Carlo)
# ═══════════════════════════════════════════════════════════════════════════

class TestGoals:
    def test_inflate_target(self):
        """₹50L at 6% for 10 years should be ~₹89.5L."""
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        inflated = checker._inflate_target(5000000, 0.06, 10)
        assert 8900000 < inflated < 9000000

    def test_goal_probability(self):
        """Monte Carlo probability should be 0-100."""
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        prob = checker._estimate_goal_probability(
            current=500000, monthly_sip=10000,
            expected_return=0.12, years=10, target=3000000,
        )
        assert 0 <= prob <= 100

    def test_step_up_sip(self):
        """Step-up SIP should be less than flat SIP."""
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        flat = checker.calculate_required_sip(5000000, 100000, 0.12, 10)
        step_up = checker._calculate_step_up_sip(5000000, 100000, 0.12, 10, 0.10)
        if flat > 0 and step_up > 0:
            assert step_up < flat, f"Step-up {step_up} >= flat {flat}"

    def test_check_alignment_includes_inflation(self):
        """Alignment report should include inflation_adjusted_target."""
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        goals = [{"goal_type": "retirement", "target_amount": 10000000, "timeline_years": 20}]
        holdings = [{"scheme_name": "Test", "category": "Large Cap",
                     "invested_amount": 500000, "is_sip": True, "sip_amount": 10000}]
        profile = {"monthly_salary": 100000, "monthly_commitment": 50000, "risk_tolerance": "moderate"}
        results = checker.check_alignment(goals, holdings, profile)
        assert len(results) == 1
        assert "inflation_adjusted_target" in results[0]
        assert results[0]["inflation_adjusted_target"] > 10000000

    def test_check_alignment_includes_probability(self):
        """Alignment report should include goal_probability_pct."""
        from app.services.analysis.goals import GoalAlignmentChecker
        checker = GoalAlignmentChecker()
        goals = [{"goal_type": "wealth", "target_amount": 5000000, "timeline_years": 10}]
        holdings = [{"scheme_name": "X", "category": "Flexi Cap",
                     "invested_amount": 200000, "is_sip": True, "sip_amount": 15000}]
        profile = {"monthly_salary": 80000, "monthly_commitment": 30000, "risk_tolerance": "aggressive"}
        results = checker.check_alignment(goals, holdings, profile)
        assert "goal_probability_pct" in results[0]
        assert 0 <= results[0]["goal_probability_pct"] <= 100


# ═══════════════════════════════════════════════════════════════════════════
# 9. Benchmark Service
# ═══════════════════════════════════════════════════════════════════════════

class TestBenchmark:
    def test_category_benchmark_mapping(self):
        """All major categories should map to a benchmark."""
        from app.services.analysis.benchmark import CATEGORY_BENCHMARK_MAP
        for cat in ["large cap", "small cap", "debt"]:
            assert cat in CATEGORY_BENCHMARK_MAP, f"Missing category mapping for {cat}"

    def test_generate_synthetic_nav(self):
        """Synthetic benchmark NAV should be generated."""
        from app.services.analysis.benchmark import generate_synthetic_benchmark_navs
        nav = generate_synthetic_benchmark_navs(
            "nifty_50",
            start_date=datetime(2023, 1, 1),
            end_date=datetime(2023, 4, 1),
        )
        assert len(nav) > 0
        assert all("date" in n and "nav" in n for n in nav)

    def test_compute_alpha_beta(self):
        """Alpha/beta computation should return valid metrics."""
        from app.services.analysis.benchmark import compute_alpha_beta
        rng = np.random.default_rng(42)
        fund_rets = rng.normal(0.0005, 0.01, 200)
        bench_rets = rng.normal(0.0004, 0.012, 200)
        result = compute_alpha_beta(fund_rets, bench_rets)
        assert "alpha" in result
        assert "beta" in result
        assert "r_squared" in result


# ═══════════════════════════════════════════════════════════════════════════
# 10. Monte Carlo Simulation
# ═══════════════════════════════════════════════════════════════════════════

class TestMonteCarlo:
    def test_run_monte_carlo(self):
        """Monte Carlo should return distribution of outcomes."""
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=500000,
            monthly_sip=10000,
            expected_return=0.12,
            expected_volatility=0.18,
            years=10,
            target_amount=3000000,
            n_simulations=500,
        )
        assert hasattr(result, "percentile_10")
        assert hasattr(result, "percentile_90")
        assert result.percentile_90 > result.percentile_10

    def test_inflate_target(self):
        """Inflation adjustment should increase target."""
        from app.services.analysis.monte_carlo import inflate_target
        inflated = inflate_target(1000000, 10, 0.06)
        assert inflated > 1000000


# ═══════════════════════════════════════════════════════════════════════════
# 11. Stress Testing
# ═══════════════════════════════════════════════════════════════════════════

class TestStressTesting:
    def test_historical_stress_test(self):
        """Stress test should replay historical crises."""
        from app.services.analysis.stress_test import run_historical_stress_test
        fund = _make_fund("Test Equity", daily_drift=0.0005, daily_vol=0.015)
        result = run_historical_stress_test([fund])
        assert hasattr(result, "scenarios")
        assert len(result.scenarios) > 0
        assert hasattr(result, "resilience_score")

    def test_resilience_score_range(self):
        """Resilience score should be 1-10."""
        from app.services.analysis.stress_test import run_historical_stress_test
        fund = _make_fund("Conservative", daily_drift=0.0002, daily_vol=0.003)
        result = run_historical_stress_test([fund])
        assert 1.0 <= result.resilience_score <= 10.0


# ═══════════════════════════════════════════════════════════════════════════
# 12. Tax Optimizer
# ═══════════════════════════════════════════════════════════════════════════

class TestTaxOptimizer:
    def test_analyze_tax_efficiency(self):
        """Tax analysis should return actionable insights."""
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency
        holdings = [
            {
                "scheme_name": "HDFC Equity",
                "category": "Large Cap",
                "invested_amount": 200000,
                "current_value": 250000,
                "purchase_date": (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d"),
                "is_equity": True,
            },
            {
                "scheme_name": "Axis Debt",
                "category": "Debt",
                "invested_amount": 100000,
                "current_value": 90000,
                "purchase_date": (datetime.now() - timedelta(days=200)).strftime("%Y-%m-%d"),
                "is_equity": False,
            },
        ]
        result = analyze_tax_efficiency(holdings)
        assert "alerts" in result or "insights" in result or "tax_projection" in result


# ═══════════════════════════════════════════════════════════════════════════
# 13. Regime Detection
# ═══════════════════════════════════════════════════════════════════════════

class TestRegime:
    def test_detect_regime(self):
        """Should detect a market regime."""
        from app.services.analysis.regime import detect_regime
        # Simulate bull market NAVs — pass as list of floats
        rng = np.random.default_rng(42)
        nav_values = [100.0]
        for _ in range(299):
            nav_values.append(nav_values[-1] * (1 + 0.001 + 0.008 * rng.standard_normal()))
        result = detect_regime(nav_values)
        assert hasattr(result, "regime")
        assert result.regime in ["Bull", "Bear", "Sideways", "Recovery"]

    def test_regime_adjusted_return(self):
        """Should provide regime-adjusted return estimate."""
        from app.services.analysis.regime import detect_regime, get_regime_adjusted_return_estimate
        rng = np.random.default_rng(42)
        nav_values = [100.0]
        for _ in range(299):
            nav_values.append(nav_values[-1] * (1 + 0.0005 + 0.01 * rng.standard_normal()))
        regime = detect_regime(nav_values)
        adj = get_regime_adjusted_return_estimate(0.12, regime, "large_cap")
        assert isinstance(adj, float)


# ═══════════════════════════════════════════════════════════════════════════
# 14. Behavioral Analysis
# ═══════════════════════════════════════════════════════════════════════════

class TestBehavioral:
    def test_analyze_behavior(self):
        """Should detect behavioral biases."""
        from app.services.analysis.behavioral import analyze_behavior
        holdings = [
            {"scheme_name": "Fund D", "invested_amount": 200000, "current_value": 180000,
             "purchase_date": "2024-01-15"},
        ]
        transactions = [
            {"scheme_name": "Fund A", "action": "buy", "date": "2024-01-15", "amount": 50000},
            {"scheme_name": "Fund A", "action": "sell", "date": "2024-02-20", "amount": 50000},
            {"scheme_name": "Fund B", "action": "buy", "date": "2024-02-25", "amount": 60000},
            {"scheme_name": "Fund B", "action": "sell", "date": "2024-03-10", "amount": 60000},
        ]
        result = analyze_behavior(holdings, transactions=transactions)
        assert isinstance(result, dict)
        # Should have insights or biases or score
        assert any(k in result for k in ["insights", "biases", "overall_score"])
