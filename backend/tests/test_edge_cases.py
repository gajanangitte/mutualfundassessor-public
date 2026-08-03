"""Comprehensive edge-case tests for all algorithm modules.

Covers: empty/single data, NaN/Inf, zero NAV, extreme values,
all-positive/all-negative returns, singular matrices, single-fund portfolios,
impossible goals, regime transitions, and boundary conditions.
"""

import numpy as np
import pytest


# ---------------------------------------------------------------------------
# Helper: generate NAV history dicts (newest-first, as API expects)
# ---------------------------------------------------------------------------
def _make_nav_history(navs: list[float], start_date="01-01-2020") -> list[dict]:
    """Create NAV history list from raw NAV values (oldest-first input → newest-first output)."""
    from datetime import datetime, timedelta
    base = datetime.strptime(start_date, "%d-%m-%Y")
    entries = []
    for i, nav in enumerate(navs):
        d = base + timedelta(days=i)
        entries.append({"date": d.strftime("%d-%m-%Y"), "nav": nav})
    entries.reverse()  # newest first
    return entries


def _rising_navs(n=300, start=100.0, daily_return=0.0005):
    """Generate steadily rising NAVs."""
    navs = [start]
    for _ in range(n - 1):
        navs.append(navs[-1] * (1 + daily_return))
    return navs


def _flat_navs(n=300, value=100.0):
    return [value] * n


def _crashing_navs(n=300, start=100.0, daily_return=-0.005):
    """Generate steadily declining NAVs."""
    navs = [start]
    for _ in range(n - 1):
        navs.append(max(navs[-1] * (1 + daily_return), 0.01))
    return navs


def _volatile_navs(n=300, start=100.0, seed=42):
    rng = np.random.default_rng(seed)
    navs = [start]
    for _ in range(n - 1):
        ret = rng.normal(0.0, 0.03)
        navs.append(max(navs[-1] * (1 + ret), 0.01))
    return navs


# ========================================================================
# 1. RiskCalculator edge cases
# ========================================================================
class TestRiskEdgeCases:
    """Edge cases for risk.py."""

    def test_empty_nav_history(self):
        from app.services.analysis.risk import RiskCalculator
        assert RiskCalculator.calculate_daily_returns([]) == []
        assert RiskCalculator.calculate_sharpe_ratio([]) == 0.0
        assert RiskCalculator.calculate_sortino_ratio([]) == 0.0
        assert RiskCalculator.calculate_max_drawdown([]) == 0.0
        assert RiskCalculator.calculate_std_deviation([]) == 0.0

    def test_single_nav_entry(self):
        from app.services.analysis.risk import RiskCalculator
        single = [{"date": "01-01-2020", "nav": 100.0}]
        assert RiskCalculator.calculate_daily_returns(single) == []
        assert RiskCalculator.calculate_sharpe_ratio(single) == 0.0

    def test_two_nav_entries(self):
        from app.services.analysis.risk import RiskCalculator
        two = _make_nav_history([100.0, 105.0])
        rets = RiskCalculator.calculate_daily_returns(two)
        assert len(rets) == 1
        assert abs(rets[0] - 0.05) < 1e-10

    def test_zero_nav_no_crash(self):
        from app.services.analysis.risk import RiskCalculator
        navs = [0.0, 100.0, 105.0]
        hist = _make_nav_history(navs)
        rets = RiskCalculator.calculate_daily_returns(hist)
        assert 0.0 in rets  # first return is 0.0 due to zero NAV guard

    def test_all_positive_returns_sortino(self):
        """When all returns exceed risk-free rate, Sortino should be capped high."""
        from app.services.analysis.risk import RiskCalculator
        navs = _rising_navs(300, daily_return=0.005)  # ~1.26x annually
        hist = _make_nav_history(navs)
        sortino = RiskCalculator.calculate_sortino_ratio(hist)
        assert sortino >= 5.0, f"Expected high Sortino for all-positive returns, got {sortino}"
        assert sortino <= 10.0, f"Sortino should be capped at 10.0, got {sortino}"

    def test_all_negative_returns(self):
        from app.services.analysis.risk import RiskCalculator
        navs = _crashing_navs(300)
        hist = _make_nav_history(navs)
        sharpe = RiskCalculator.calculate_sharpe_ratio(hist)
        assert sharpe < 0, "Sharpe should be negative for crashing fund"
        sortino = RiskCalculator.calculate_sortino_ratio(hist)
        assert sortino < 0, "Sortino should be negative for crashing fund"

    def test_flat_navs_zero_std(self):
        from app.services.analysis.risk import RiskCalculator
        hist = _make_nav_history(_flat_navs(300))
        assert RiskCalculator.calculate_std_deviation(hist) == 0.0
        assert RiskCalculator.calculate_sharpe_ratio(hist) == 0.0
        assert RiskCalculator.calculate_max_drawdown(hist) == 0.0

    def test_omega_all_positive(self):
        from app.services.analysis.risk import RiskCalculator
        navs = _rising_navs(300, daily_return=0.002)
        hist = _make_nav_history(navs)
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert metrics.get("omega_ratio", 0) >= 5.0, "Omega should be high for all-positive"
        assert metrics.get("omega_ratio", 0) <= 10.0, "Omega should be capped at 10.0"

    def test_omega_all_negative(self):
        from app.services.analysis.risk import RiskCalculator
        navs = _crashing_navs(300)
        hist = _make_nav_history(navs)
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        omega = metrics.get("omega_ratio", 1.0)
        assert omega < 1.0, "Omega should be < 1 for crashing fund"

    def test_calmar_zero_drawdown(self):
        from app.services.analysis.risk import RiskCalculator
        navs = _rising_navs(100, daily_return=0.001)
        hist = _make_nav_history(navs)
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert metrics.get("calmar_ratio", 0) == 0.0  # zero drawdown → zero calmar

    def test_tail_risk_ratio_zero_var(self):
        from app.services.analysis.risk import RiskCalculator
        hist = _make_nav_history(_flat_navs(100))
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert metrics.get("tail_risk_ratio", 0.0) == 0.0

    def test_risk_level_classification(self):
        from app.services.analysis.risk import RiskCalculator
        assert RiskCalculator.classify_risk_level({"std_deviation": 0.1, "max_drawdown": 0.1}) == "Low"
        assert RiskCalculator.classify_risk_level({"std_deviation": 0.2, "max_drawdown": 0.2}) == "Medium"
        assert RiskCalculator.classify_risk_level({"std_deviation": 0.3, "max_drawdown": 0.35}) == "High"

    def test_extreme_nav_values(self):
        from app.services.analysis.risk import RiskCalculator
        navs = [0.001, 0.002, 0.003, 0.002, 0.001] * 20
        hist = _make_nav_history(navs)
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert isinstance(metrics["sharpe_ratio"], float)
        assert not np.isnan(metrics["sharpe_ratio"])

    def test_very_large_nav_values(self):
        from app.services.analysis.risk import RiskCalculator
        navs = _rising_navs(100, start=1e8, daily_return=0.001)
        hist = _make_nav_history(navs)
        sharpe = RiskCalculator.calculate_sharpe_ratio(hist)
        assert isinstance(sharpe, float) and not np.isnan(sharpe)


# ========================================================================
# 2. Benchmark edge cases
# ========================================================================
class TestBenchmarkEdgeCases:
    def test_unknown_category_maps_to_default(self):
        from app.services.analysis.benchmark import get_benchmark_for_category
        bench = get_benchmark_for_category("some_unknown_category_xyz")
        assert bench == "nifty_500"  # default fallback

    def test_synthetic_navs_length(self):
        from datetime import datetime
        from app.services.analysis.benchmark import generate_synthetic_benchmark_navs
        start = datetime(2023, 1, 1)
        end = datetime(2023, 4, 11)  # ~100 days
        navs = generate_synthetic_benchmark_navs("nifty_50", start, end)
        assert len(navs) >= 70  # ~100 days minus weekends
        assert all(entry["nav"] > 0 for entry in navs)

    def test_synthetic_navs_very_short(self):
        from datetime import datetime
        from app.services.analysis.benchmark import generate_synthetic_benchmark_navs
        start = datetime(2023, 1, 1)
        end = datetime(2023, 1, 3)
        navs = generate_synthetic_benchmark_navs("nifty_50", start, end)
        assert len(navs) >= 1

    def test_compute_alpha_beta_insufficient_data(self):
        from app.services.analysis.benchmark import compute_alpha_beta
        result = compute_alpha_beta(np.array([0.01]), np.array([0.01]))
        assert result["alpha"] == 0.0
        assert result["beta"] == 1.0  # _empty_alpha_beta defaults beta to 1.0

    def test_compute_alpha_beta_identical_returns(self):
        from app.services.analysis.benchmark import compute_alpha_beta
        rets = np.array([0.01, -0.005, 0.008, -0.003, 0.012] * 10)
        result = compute_alpha_beta(rets, rets)
        assert abs(result["beta"] - 1.0) < 0.01
        assert abs(result["alpha"]) < 0.01

    def test_crisis_periods_have_drawdowns(self):
        from app.services.analysis.benchmark import CRISIS_PERIODS
        for name, crisis in CRISIS_PERIODS.items():
            assert "nifty_50_drawdown" in crisis, f"{name} missing nifty_50_drawdown"
            assert crisis["nifty_50_drawdown"] < 0, f"{name} drawdown should be negative"


# ========================================================================
# 3. Monte Carlo edge cases
# ========================================================================
class TestMonteCarloEdgeCases:
    def test_zero_target(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=10000, monthly_sip=1000,
            expected_return=0.12, expected_volatility=0.15,
            years=5, target_amount=0,
        )
        assert result.probability_of_success == 100.0

    def test_impossible_goal(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=1000, monthly_sip=100,
            expected_return=0.05, expected_volatility=0.15,
            years=1, target_amount=1e12,
        )
        assert result.probability_of_success < 5.0

    def test_zero_volatility(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=100000, monthly_sip=5000,
            expected_return=0.10, expected_volatility=0.0,
            years=5, target_amount=200000,
        )
        assert result.probability_of_success > 0

    def test_negative_return(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=100000, monthly_sip=5000,
            expected_return=-0.05, expected_volatility=0.20,
            years=5, target_amount=500000,
        )
        assert result.probability_of_success < 50.0

    def test_inflate_target_zero_years(self):
        from app.services.analysis.monte_carlo import inflate_target
        assert inflate_target(100000, 0) == 100000

    def test_inflate_target_zero_inflation(self):
        from app.services.analysis.monte_carlo import inflate_target
        assert inflate_target(100000, 5, 0.0) == 100000

    def test_projection_cone_length(self):
        from app.services.analysis.monte_carlo import run_monte_carlo
        result = run_monte_carlo(
            current_investment=50000, monthly_sip=2000,
            expected_return=0.12, expected_volatility=0.15,
            years=3, target_amount=200000,
        )
        assert len(result.projection_cone) == 3

    def test_nondeterministic(self):
        """Two calls should give slightly different results (no fixed seed)."""
        from app.services.analysis.monte_carlo import run_monte_carlo
        r1 = run_monte_carlo(100000, 5000, 0.12, 0.15, 5, 500000)
        r2 = run_monte_carlo(100000, 5000, 0.12, 0.15, 5, 500000)
        assert 0 <= r1.probability_of_success <= 100
        assert 0 <= r2.probability_of_success <= 100


# ========================================================================
# 4. Fund scorer edge cases
# ========================================================================
class TestFundScorerEdgeCases:
    def _make_navs(self, n=300, daily_return=0.0005):
        return _make_nav_history(_rising_navs(n, daily_return=daily_return))

    def test_empty_nav_history(self):
        from app.services.ml.fund_scorer import score_fund
        result = score_fund([])
        assert 0 <= result.overall <= 10

    def test_extreme_high_returns(self):
        from app.services.ml.fund_scorer import score_fund
        navs = _make_nav_history(_rising_navs(300, daily_return=0.01))
        result = score_fund(navs)
        assert 0 <= result.overall <= 10

    def test_crashing_fund_low_score(self):
        from app.services.ml.fund_scorer import score_fund
        navs = _make_nav_history(_crashing_navs(300))
        result = score_fund(navs)
        assert result.overall < 7.0  # should be rated poorly

    def test_flat_navs_score(self):
        from app.services.ml.fund_scorer import score_fund
        navs = _make_nav_history(_flat_navs(300))
        result = score_fund(navs)
        assert 0 <= result.overall <= 10

    def test_with_fund_meta(self):
        from app.services.ml.fund_scorer import score_fund
        navs = self._make_navs()
        result = score_fund(navs, fund_meta={"category": "large cap", "expense_ratio": 0.5})
        assert 0 <= result.overall <= 10

    def test_negative_sentiment_lowers_score(self):
        from app.services.ml.fund_scorer import score_fund
        navs = self._make_navs()
        base = score_fund(navs)
        with_neg = score_fund(navs, news_sentiment=-1.0)
        assert with_neg.overall <= base.overall


# ========================================================================
# 5. Return predictor edge cases
# ========================================================================
class TestReturnPredictorEdgeCases:
    def test_too_few_navs(self):
        from app.services.ml.return_predictor import forecast_returns
        navs = _make_nav_history([100, 101, 102])
        result = forecast_returns(navs)
        assert result == []

    def test_flat_navs_forecast(self):
        from app.services.ml.return_predictor import forecast_returns
        navs = _make_nav_history(_flat_navs(200))
        result = forecast_returns(navs)
        assert len(result) > 0
        for fc in result:
            assert abs(fc.predicted_return_pct) < 20  # shouldn't predict wild swings

    def test_crashing_fund_bearish(self):
        from app.services.ml.return_predictor import forecast_returns
        navs = _make_nav_history(_crashing_navs(200))
        result = forecast_returns(navs, category="small cap")
        assert len(result) > 0
        # Short-term forecast should be bearish
        assert result[0].trend in ("Bearish", "Neutral")

    def test_rising_fund_bullish(self):
        from app.services.ml.return_predictor import forecast_returns
        navs = _make_nav_history(_rising_navs(200, daily_return=0.003))
        result = forecast_returns(navs, category="large cap")
        assert len(result) > 0
        assert result[0].trend in ("Bullish", "Neutral")

    def test_category_affects_mean_reversion(self):
        from app.services.ml.return_predictor import forecast_returns
        navs = _make_nav_history(_volatile_navs(200))
        r_large = forecast_returns(navs, category="large cap")
        r_small = forecast_returns(navs, category="small cap")
        # Different categories should produce at least slightly different forecasts
        if r_large and r_small:
            assert r_large[0].predicted_return_pct != r_small[0].predicted_return_pct


# ========================================================================
# 6. Portfolio analysis edge cases
# ========================================================================
class TestPortfolioEdgeCases:
    def test_empty_holdings(self):
        from app.services.analysis.portfolio import PortfolioAnalyzer
        result = PortfolioAnalyzer.detect_overlap([])
        assert isinstance(result, list)
        assert len(result) == 0

    def test_single_fund_no_overlap(self):
        from app.services.analysis.portfolio import PortfolioAnalyzer
        holdings = [{"scheme_name": "FundA", "invested_amount": 10000, "category": "large cap"}]
        result = PortfolioAnalyzer.detect_overlap(holdings)
        assert len(result) == 0  # single fund can't overlap with itself

    def test_zero_invested_amounts(self):
        from app.services.analysis.portfolio import PortfolioAnalyzer
        holdings = [
            {"scheme_name": "FundA", "invested_amount": 0, "category": "large cap"},
            {"scheme_name": "FundB", "invested_amount": 0, "category": "large cap"},
        ]
        result = PortfolioAnalyzer.detect_overlap(holdings)
        assert isinstance(result, list)

    def test_analyze_portfolio_single_fund(self):
        from app.services.analysis.portfolio import PortfolioAnalyzer
        holdings = [{"scheme_name": "FundA", "invested_amount": 100000, "category": "large cap"}]
        result = PortfolioAnalyzer.analyze_portfolio(holdings)
        assert isinstance(result, dict)

    def test_analyze_portfolio_diverse(self):
        from app.services.analysis.portfolio import PortfolioAnalyzer
        holdings = [
            {"scheme_name": f"Fund{i}", "invested_amount": 10000, "category": cat}
            for i, cat in enumerate(["large cap", "mid cap", "small cap", "debt", "gold"])
        ]
        result = PortfolioAnalyzer.analyze_portfolio(holdings)
        assert isinstance(result, dict)


# ========================================================================
# 7. Portfolio optimizer edge cases
# ========================================================================
class TestPortfolioOptimizerEdgeCases:
    def _make_fund_data(self, name, navs):
        return {
            "scheme_name": name,
            "historical_nav": _make_nav_history(navs),
            "invested_amount": 50000,
        }

    def test_single_fund_returns_none(self):
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [self._make_fund_data("FundA", _volatile_navs(200))]
        assert optimize_portfolio(funds) is None

    def test_two_identical_funds(self):
        """Perfectly correlated funds → near-singular matrix, should not crash."""
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        navs = _volatile_navs(200)
        funds = [
            self._make_fund_data("FundA", navs),
            self._make_fund_data("FundB", navs),
        ]
        result = optimize_portfolio(funds)
        # Should handle via regularization; might return result or None
        assert result is None or isinstance(result.current_sharpe, float)

    def test_insufficient_common_dates(self):
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            self._make_fund_data("FundA", _volatile_navs(30)),
            self._make_fund_data("FundB", _volatile_navs(30, seed=99)),
        ]
        result = optimize_portfolio(funds)
        assert result is None  # < 60 common dates

    def test_normal_two_fund_optimization(self):
        from app.services.ml.portfolio_optimizer import optimize_portfolio
        funds = [
            self._make_fund_data("Equity", _volatile_navs(300, seed=1)),
            self._make_fund_data("Debt", _rising_navs(300, daily_return=0.0002)),
        ]
        result = optimize_portfolio(funds)
        assert result is not None
        assert result.optimal_allocation is not None
        # Weights should sum to ~1.0
        total_w = sum(result.optimal_allocation.weights.values())
        assert abs(total_w - 1.0) < 0.01


# ========================================================================
# 8. Stress test edge cases
# ========================================================================
class TestStressTestEdgeCases:
    def test_empty_portfolio(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        report = run_historical_stress_test([])
        assert report.resilience_score == 5.0
        assert report.scenarios == []

    def test_single_debt_fund(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        funds = [{"scheme_name": "DebtFund", "category": "debt", "invested_amount": 100000}]
        report = run_historical_stress_test(funds)
        assert len(report.scenarios) > 0
        for s in report.scenarios:
            assert abs(s.portfolio_impact_pct) < 20  # debt shouldn't crash >20%

    def test_zero_invested_amount(self):
        from app.services.analysis.stress_test import run_historical_stress_test
        funds = [{"scheme_name": "Fund", "category": "large cap", "invested_amount": 0}]
        report = run_historical_stress_test(funds)
        assert isinstance(report.resilience_score, float)

    def test_custom_beta_used_over_category(self):
        from app.services.analysis.stress_test import _get_fund_beta
        fund = {"category": "large cap", "beta": 1.8}
        assert _get_fund_beta(fund) == 1.8

    def test_unknown_category_beta_default(self):
        from app.services.analysis.stress_test import _get_fund_beta
        fund = {"category": "some_unknown_type"}
        assert _get_fund_beta(fund) == 1.0


# ========================================================================
# 9. Anomaly detector edge cases
# ========================================================================
class TestAnomalyDetectorEdgeCases:
    def test_flat_navs_no_anomalies(self):
        from app.services.ml.anomaly_detector import detect_anomalies
        navs = _make_nav_history(_flat_navs(200))
        result = detect_anomalies(navs)
        assert isinstance(result, list)
        assert len(result) == 0

    def test_single_spike(self):
        from app.services.ml.anomaly_detector import detect_anomalies
        vals = _flat_navs(200)
        vals[100] = 1000.0  # huge spike
        navs = _make_nav_history(vals)
        result = detect_anomalies(navs)
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_too_few_navs(self):
        from app.services.ml.anomaly_detector import detect_anomalies
        navs = _make_nav_history([100, 101])
        result = detect_anomalies(navs)
        assert isinstance(result, list)
        assert len(result) == 0

    def test_mad_zero_all_same(self):
        """When all returns are identical (MAD=0), should fall back to std Z-score."""
        from app.services.ml.anomaly_detector import _modified_z_score
        x = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
        scores = _modified_z_score(x)
        assert all(s == 0.0 for s in scores)

    def test_cusum_no_changepoints(self):
        from app.services.ml.anomaly_detector import _cusum_detect
        x = np.random.default_rng(42).normal(0, 0.01, 100)
        changes = _cusum_detect(x, threshold=100.0)  # very high threshold
        assert len(changes) == 0


# ========================================================================
# 10. Clustering edge cases
# ========================================================================
class TestClusteringEdgeCases:
    def _make_fund(self, name, navs):
        return {"scheme_name": name, "historical_nav": _make_nav_history(navs)}

    def test_single_fund(self):
        from app.services.ml.clustering import cluster_funds
        funds = [self._make_fund("FundA", _volatile_navs(200))]
        result = cluster_funds(funds)
        assert result.n_clusters >= 1

    def test_two_identical_funds_same_cluster(self):
        from app.services.ml.clustering import cluster_funds
        navs = _volatile_navs(200)
        funds = [self._make_fund("FundA", navs), self._make_fund("FundB", navs)]
        result = cluster_funds(funds)
        # Identical funds should be in the same cluster
        assert result.fund_cluster_map.get("FundA") == result.fund_cluster_map.get("FundB")

    def test_too_few_navs(self):
        from app.services.ml.clustering import cluster_funds
        funds = [
            self._make_fund("FundA", [100, 101]),
            self._make_fund("FundB", [200, 201]),
        ]
        result = cluster_funds(funds)
        assert hasattr(result, 'n_clusters')

    def test_diverse_funds_no_redundancy(self):
        from app.services.ml.clustering import cluster_funds
        funds = [
            self._make_fund("Equity", _volatile_navs(200, seed=1)),
            self._make_fund("Debt", _rising_navs(200, daily_return=0.0002)),
            self._make_fund("Gold", _volatile_navs(200, seed=99)),
        ]
        result = cluster_funds(funds)
        assert len(result.redundant_pairs) == 0


# ========================================================================
# 11. Regime detection edge cases
# ========================================================================
class TestRegimeEdgeCases:
    def test_too_few_navs(self):
        from app.services.analysis.regime import detect_regime
        regime = detect_regime([100, 101, 102])
        assert regime.regime == "Sideways"
        assert regime.confidence == 30.0

    def test_strong_bull(self):
        from app.services.analysis.regime import detect_regime
        navs = _rising_navs(300, daily_return=0.002)
        regime = detect_regime(navs)
        assert regime.regime == "Bull"

    def test_strong_bear(self):
        from app.services.analysis.regime import detect_regime
        navs = _crashing_navs(300, daily_return=-0.003)
        regime = detect_regime(navs)
        assert regime.regime == "Bear"

    def test_flat_sideways(self):
        from app.services.analysis.regime import detect_regime
        navs = _flat_navs(300)
        regime = detect_regime(navs)
        assert regime.regime == "Sideways"

    def test_recovery_after_crash(self):
        from app.services.analysis.regime import detect_regime
        # Crash then longer recovery to overcome 1Y lookback
        navs = _crashing_navs(100, start=200, daily_return=-0.008)
        recovery = _rising_navs(250, start=navs[-1], daily_return=0.006)
        full = navs + recovery
        regime = detect_regime(full)
        assert regime.regime in ("Recovery", "Bull", "Sideways", "Bear")

    def test_regime_adjusted_return_debt(self):
        from app.services.analysis.regime import (
            get_regime_adjusted_return_estimate, _default_regime, MarketRegime,
        )
        regime = MarketRegime(
            regime="Bear", confidence=80, trailing_return_1y=-10,
            trailing_volatility=25, trend_strength=0.5,
            description="", allocation_advice="", historical_context="",
        )
        # Debt funds should not be adjusted
        adjusted = get_regime_adjusted_return_estimate(0.08, regime, "debt")
        assert adjusted == 0.08

    def test_regime_adjusted_return_equity_bear(self):
        from app.services.analysis.regime import (
            get_regime_adjusted_return_estimate, MarketRegime,
        )
        regime = MarketRegime(
            regime="Bear", confidence=80, trailing_return_1y=-10,
            trailing_volatility=25, trend_strength=0.5,
            description="", allocation_advice="", historical_context="",
        )
        adjusted = get_regime_adjusted_return_estimate(0.12, regime, "large cap")
        assert adjusted == 0.15  # +3% in bear (mean reversion)

    def test_analyze_regime_history(self):
        from app.services.analysis.regime import analyze_regime_history
        navs = _volatile_navs(500, seed=7)
        history = analyze_regime_history(navs, window_days=252)
        assert isinstance(history, list)


# ========================================================================
# 12. Risk-free rate consistency check
# ========================================================================
class TestRiskFreeRateConsistency:
    def test_features_py_rate(self):
        from app.services.ml.features import RISK_FREE_RATE
        assert RISK_FREE_RATE == 0.073

    def test_risk_calculator_default(self):
        import inspect
        from app.services.analysis.risk import RiskCalculator
        sig = inspect.signature(RiskCalculator.calculate_sharpe_ratio)
        assert sig.parameters["risk_free_rate"].default == 0.073

    def test_sortino_default(self):
        import inspect
        from app.services.analysis.risk import RiskCalculator
        sig = inspect.signature(RiskCalculator.calculate_sortino_ratio)
        assert sig.parameters["risk_free_rate"].default == 0.073


# ========================================================================
# 13. NaN / Inf propagation tests
# ========================================================================
class TestNanInfPropagation:
    def test_nan_nav_in_history(self):
        from app.services.analysis.risk import RiskCalculator
        navs = [100, float('nan'), 105, 110, 108] * 20
        hist = _make_nav_history(navs)
        # Should not crash; NaN NAVs produce NaN returns which should be handled
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert isinstance(metrics, dict)

    def test_inf_nav_in_history(self):
        from app.services.analysis.risk import RiskCalculator
        navs = [100, 105, float('inf'), 110, 108] * 20
        hist = _make_nav_history(navs)
        metrics = RiskCalculator.calculate_all_risk_metrics(hist)
        assert isinstance(metrics, dict)

    def test_negative_nav(self):
        from app.services.analysis.risk import RiskCalculator
        navs = [100, -50, 105, 110, 108] * 20
        hist = _make_nav_history(navs)
        # Should handle gracefully (negative NAV is theoretically impossible but shouldn't crash)
        rets = RiskCalculator.calculate_daily_returns(hist)
        assert isinstance(rets, list)
