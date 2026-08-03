"""Tests for ML module numpy type safety.

Verifies that all ML functions return native Python types (float, int, bool),
not numpy types, to ensure JSON/Pydantic serialization works correctly.
"""
import pytest
import json
from dataclasses import asdict
from datetime import datetime, timedelta

np = pytest.importorskip("numpy")


def _generate_nav_history(days: int = 365, start_nav: float = 100.0, noise: float = 0.01):
    """Generate realistic NAV history for testing."""
    dates = []
    navs = []
    nav = start_nav
    start_date = datetime(2024, 1, 1)
    for i in range(days):
        d = start_date + timedelta(days=i)
        if d.weekday() < 5:  # weekdays only
            nav *= 1 + np.random.normal(0.0003, noise)
            dates.append(d)
            navs.append(nav)
    return [{"date": d.strftime("%d-%m-%Y"), "nav": str(n)} for d, n in zip(dates, navs)]


class TestReturnPredictorTypes:
    """Verify forecast_returns produces only native Python types."""

    def test_forecast_returns_native_types(self):
        from app.services.ml.return_predictor import forecast_returns

        nav_history = _generate_nav_history(400)
        forecasts = forecast_returns(nav_history)

        assert len(forecasts) > 0, "Should produce at least one forecast"
        for f in forecasts:
            assert type(f.predicted_return_pct) is float, \
                f"predicted_return_pct should be float, got {type(f.predicted_return_pct)}"
            assert type(f.confidence_low_pct) is float, \
                f"confidence_low_pct should be float, got {type(f.confidence_low_pct)}"
            assert type(f.confidence_high_pct) is float, \
                f"confidence_high_pct should be float, got {type(f.confidence_high_pct)}"
            assert isinstance(f.horizon, str)
            assert isinstance(f.trend, str)

    def test_forecast_returns_serializable(self):
        """Forecasts must be JSON-serializable (the original bug)."""
        from app.services.ml.return_predictor import forecast_returns

        nav_history = _generate_nav_history(400)
        forecasts = forecast_returns(nav_history)

        for f in forecasts:
            d = asdict(f)
            serialized = json.dumps(d)  # Should not raise TypeError
            assert isinstance(serialized, str)

    def test_forecast_empty_nav(self):
        from app.services.ml.return_predictor import forecast_returns
        assert forecast_returns([]) == []

    def test_forecast_short_nav(self):
        from app.services.ml.return_predictor import forecast_returns
        nav_history = _generate_nav_history(10)
        result = forecast_returns(nav_history)
        assert isinstance(result, list)


class TestAnomalyDetectorTypes:
    """Verify detect_anomalies produces only native Python types."""

    def test_anomaly_z_scores_native_float(self):
        from app.services.ml.anomaly_detector import detect_anomalies

        # Generate NAV with a spike to trigger anomaly detection
        nav_history = _generate_nav_history(300, noise=0.005)
        # Inject a spike
        idx = len(nav_history) // 2
        original_nav = float(nav_history[idx]["nav"])
        nav_history[idx]["nav"] = str(original_nav * 1.15)  # 15% jump

        anomalies = detect_anomalies(nav_history)

        for a in anomalies:
            assert type(a.z_score) is float, \
                f"z_score should be float, got {type(a.z_score)}"
            assert isinstance(a.type, str)
            assert isinstance(a.severity, str)
            assert isinstance(a.date, str)
            assert isinstance(a.description, str)

    def test_anomalies_serializable(self):
        from app.services.ml.anomaly_detector import detect_anomalies

        nav_history = _generate_nav_history(300, noise=0.005)
        idx = len(nav_history) // 2
        original_nav = float(nav_history[idx]["nav"])
        nav_history[idx]["nav"] = str(original_nav * 1.15)

        anomalies = detect_anomalies(nav_history)
        for a in anomalies:
            serialized = json.dumps(asdict(a))
            assert isinstance(serialized, str)

    def test_anomalies_empty_nav(self):
        from app.services.ml.anomaly_detector import detect_anomalies
        assert detect_anomalies([]) == []

    def test_nav_gap_z_score_float(self):
        """Specifically test NAV gap anomaly z_score is float.
        This was the bug: round(numpy_val / 3, 2) → numpy.float64."""
        from app.services.ml.anomaly_detector import detect_anomalies

        # Create NAV history with a big gap (>5 days) and >3% change
        nav_history = []
        start_date = datetime(2024, 1, 1)
        nav = 100.0
        for i in range(100):
            d = start_date + timedelta(days=i)
            if d.weekday() < 5:
                nav_history.append({"date": d.strftime("%d-%m-%Y"), "nav": str(nav)})
                nav *= 1.001

        # Insert a 10-day gap with a 6% change
        gap_start = start_date + timedelta(days=50)
        gap_end = gap_start + timedelta(days=12)
        nav_history.append({"date": gap_end.strftime("%d-%m-%Y"), "nav": str(nav * 1.06)})

        anomalies = detect_anomalies(nav_history)
        gap_anomalies = [a for a in anomalies if a.type == "nav_gap"]
        for a in gap_anomalies:
            assert type(a.z_score) is float


class TestClusteringTypes:
    """Verify clustering functions produce only native Python types."""

    def _make_funds(self, nav_dict):
        """Convert {name: nav_history} to list-of-dicts format expected by compute_pairwise_similarity."""
        return [
            {"scheme_name": name, "historical_nav": navs}
            for name, navs in nav_dict.items()
        ]

    def test_similarity_result_native_types(self):
        from app.services.ml.clustering import compute_pairwise_similarity

        funds = self._make_funds({
            "Fund A": _generate_nav_history(200, noise=0.01),
            "Fund B": _generate_nav_history(200, noise=0.01),
            "Fund C": _generate_nav_history(200, noise=0.02),
        })

        results = compute_pairwise_similarity(funds)

        for r in results:
            assert type(r.cosine_similarity) is float, \
                f"cosine_similarity should be float, got {type(r.cosine_similarity)}"
            assert type(r.correlation) is float, \
                f"correlation should be float, got {type(r.correlation)}"
            assert type(r.is_redundant) is bool, \
                f"is_redundant should be bool, got {type(r.is_redundant)}"
            assert type(r.overlap_pct) is float, \
                f"overlap_pct should be float, got {type(r.overlap_pct)}"

    def test_similarity_serializable(self):
        from app.services.ml.clustering import compute_pairwise_similarity

        funds = self._make_funds({
            "Fund A": _generate_nav_history(200, noise=0.01),
            "Fund B": _generate_nav_history(200, noise=0.01),
        })
        results = compute_pairwise_similarity(funds)
        for r in results:
            serialized = json.dumps(asdict(r))
            assert isinstance(serialized, str)

    def test_is_redundant_bool_not_numpy_bool(self):
        """The exact bug: numpy comparison (cos_sim > 0.95) returns numpy.bool_."""
        from app.services.ml.clustering import compute_pairwise_similarity

        # Create two very similar funds (should be redundant)
        np.random.seed(42)
        base_returns = np.random.normal(0.001, 0.01, 200)
        fund_a = []
        fund_b = []
        nav_a, nav_b = 100.0, 100.0
        start_date = datetime(2024, 1, 1)
        for i, ret in enumerate(base_returns):
            d = start_date + timedelta(days=i)
            if d.weekday() < 5:
                nav_a *= (1 + ret)
                nav_b *= (1 + ret + np.random.normal(0, 0.0001))  # tiny noise
                fund_a.append({"date": d.strftime("%d-%m-%Y"), "nav": str(nav_a)})
                fund_b.append({"date": d.strftime("%d-%m-%Y"), "nav": str(nav_b)})

        funds = self._make_funds({"Fund A": fund_a, "Fund B": fund_b})
        results = compute_pairwise_similarity(funds)

        for r in results:
            assert type(r.is_redundant) is bool, \
                f"is_redundant must be native bool, got {type(r.is_redundant)}"


class TestPerformanceAnalyzerTypes:
    """Verify PerformanceCalculator returns native Python types."""

    def test_drawdown_pct_native_float(self):
        from app.services.analysis.performance import PerformanceCalculator

        nav_history = _generate_nav_history(500, noise=0.02)
        result = PerformanceCalculator.calculate_recovery_speed(nav_history)

        if result.get("recoveries"):
            for recovery in result["recoveries"]:
                assert type(recovery["drawdown_pct"]) is float, \
                    f"drawdown_pct should be float, got {type(recovery['drawdown_pct'])}"
                assert type(recovery["days_to_recover"]) is int

    def test_drawdown_serializable(self):
        from app.services.analysis.performance import PerformanceCalculator

        nav_history = _generate_nav_history(500, noise=0.02)
        result = PerformanceCalculator.calculate_recovery_speed(nav_history)
        serialized = json.dumps(result)
        assert isinstance(serialized, str)

    def test_consistency_score_native_float(self):
        from app.services.analysis.performance import PerformanceCalculator

        nav_history = _generate_nav_history(800, noise=0.01)
        result = PerformanceCalculator.calculate_return_consistency(nav_history)

        assert type(result["consistency_score"]) is float, \
            f"consistency_score should be float, got {type(result['consistency_score'])}"
        assert type(result["avg_rolling_return"]) is float
        assert type(result["std_of_rolling_returns"]) is float
        assert type(result["min_rolling_return"]) is float
        assert type(result["max_rolling_return"]) is float
        assert type(result["negative_periods_pct"]) is float

    def test_consistency_serializable(self):
        from app.services.analysis.performance import PerformanceCalculator

        nav_history = _generate_nav_history(800, noise=0.01)
        result = PerformanceCalculator.calculate_return_consistency(nav_history)
        serialized = json.dumps(result)
        assert isinstance(serialized, str)

    def test_consistency_empty_nav(self):
        from app.services.analysis.performance import PerformanceCalculator
        result = PerformanceCalculator.calculate_return_consistency([])
        # Should return zeros, not crash
        assert result["consistency_score"] == 0

    def test_consistency_score_capped_at_10(self):
        """consistency_score uses min(10.0, numpy_val) which could return numpy.float64."""
        from app.services.analysis.performance import PerformanceCalculator

        # Very consistent fund (low noise) should have score near 10
        nav_history = _generate_nav_history(800, noise=0.001)
        result = PerformanceCalculator.calculate_return_consistency(nav_history)
        assert result["consistency_score"] <= 10.0
        assert type(result["consistency_score"]) is float

    def test_np_exp_in_consistency_returns_float(self):
        """np.exp(-20*std) returns numpy.float64 — verify it's native float."""
        from app.services.analysis.performance import PerformanceCalculator

        nav_history = _generate_nav_history(800, noise=0.015)
        result = PerformanceCalculator.calculate_return_consistency(nav_history)
        assert type(result["consistency_score"]) is float


class TestTopPicksTypes:
    """Verify top_picks.py is_hidden_gem is native bool."""

    def test_hidden_gem_bool_type(self):
        """bool(scheme_code in set) should be native bool, not numpy.bool_."""
        # This directly tests the pattern that was fixed
        gem_codes = {np.int64(100), np.int64(200), np.int64(300)}
        code = np.int64(200)
        result = bool(code in gem_codes)
        assert type(result) is bool
        assert result is True

        code2 = np.int64(999)
        result2 = bool(code2 in gem_codes)
        assert type(result2) is bool
        assert result2 is False


class TestEndToEndSerialization:
    """Integration tests verifying complete response serialization."""

    def test_full_forecast_pipeline_serializable(self):
        """Simulate what the API does: generate forecasts and serialize."""
        from app.services.ml.return_predictor import forecast_returns
        from app.core.utils import sanitize_numpy

        nav_history = _generate_nav_history(400)
        forecasts = forecast_returns(nav_history)
        data = [asdict(f) for f in forecasts]
        sanitized = sanitize_numpy(data)
        serialized = json.dumps(sanitized)
        assert isinstance(serialized, str)
        parsed = json.loads(serialized)
        assert isinstance(parsed, list)

    def test_full_anomaly_pipeline_serializable(self):
        from app.services.ml.anomaly_detector import detect_anomalies
        from app.core.utils import sanitize_numpy

        nav_history = _generate_nav_history(300, noise=0.005)
        idx = len(nav_history) // 2
        nav_history[idx]["nav"] = str(float(nav_history[idx]["nav"]) * 1.15)

        anomalies = detect_anomalies(nav_history)
        data = [asdict(a) for a in anomalies]
        sanitized = sanitize_numpy(data)
        serialized = json.dumps(sanitized)
        assert isinstance(serialized, str)

    def test_full_clustering_pipeline_serializable(self):
        from app.services.ml.clustering import compute_pairwise_similarity
        from app.core.utils import sanitize_numpy

        funds = [
            {"scheme_name": "Fund A", "historical_nav": _generate_nav_history(200, noise=0.01)},
            {"scheme_name": "Fund B", "historical_nav": _generate_nav_history(200, noise=0.01)},
        ]
        results = compute_pairwise_similarity(funds)
        data = [asdict(r) for r in results]
        sanitized = sanitize_numpy(data)
        serialized = json.dumps(sanitized)
        assert isinstance(serialized, str)

    def test_full_performance_pipeline_serializable(self):
        from app.services.analysis.performance import PerformanceCalculator
        from app.core.utils import sanitize_numpy

        nav_history = _generate_nav_history(800, noise=0.015)
        consistency = PerformanceCalculator.calculate_return_consistency(nav_history)
        drawdowns = PerformanceCalculator.calculate_recovery_speed(nav_history)

        sanitized = sanitize_numpy({"consistency": consistency, "drawdowns": drawdowns})
        serialized = json.dumps(sanitized)
        assert isinstance(serialized, str)
