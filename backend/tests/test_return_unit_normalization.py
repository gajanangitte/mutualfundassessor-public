import pytest

from app.api.routes.funds import _merge_comparison_returns
from app.services.analysis import benchmark
from app.services.analysis.benchmark import nav_values_oldest_first
from app.services.analysis.units import decimal_metrics_to_percent


def test_compare_merges_computed_and_cached_returns_in_percentage_points():
    result = _merge_comparison_returns(
        {
            "return_1y": 0.12,
            "return_3y": 0.205,
            "return_5y": None,
        },
        {
            "return_1y": 11.0,
            "return_3y": 19.0,
            "return_5y": 18.25,
        },
    )

    assert result == {"1Y": 12.0, "3Y": 20.5, "5Y": 18.25}


def test_benchmark_metrics_convert_returns_and_volatility_only():
    result = decimal_metrics_to_percent(
        {
            "return_1y": 0.12,
            "volatility": 0.15,
            "source": "live",
        },
        ("return_1y", "volatility"),
    )

    assert result == {
        "return_1y": 12.0,
        "volatility": 15.0,
        "source": "live",
    }


def test_benchmark_nav_values_are_sorted_oldest_first():
    result = nav_values_oldest_first([
        {"date": "03-01-2026", "nav": 103},
        {"date": "01-01-2026", "nav": 100},
        {"date": "02-01-2026", "nav": 101},
    ])

    assert result == [100.0, 101.0, 103.0]


@pytest.mark.asyncio
async def test_live_benchmark_missing_horizon_keeps_decimal_fallback(monkeypatch):
    async def fake_live_navs(_benchmark_id, _db):
        return [{"date": "01-01-2026", "nav": 100}] * 61

    async def fake_live_returns(_benchmark_id, _db):
        return {"1Y": 12.0, "volatility": 15.0, "source": "live"}

    monkeypatch.setattr(benchmark, "get_live_benchmark_navs", fake_live_navs)
    monkeypatch.setattr(
        benchmark,
        "compute_benchmark_returns_from_db",
        fake_live_returns,
    )

    result = await benchmark.get_benchmark_data_for_fund_async(
        "Large Cap",
        [],
        object(),
    )
    fallback = benchmark.get_benchmark_returns(result["benchmark_id"])

    assert result["benchmark_returns"]["return_1y"] == 0.12
    assert result["benchmark_returns"]["return_3y"] == fallback["return_3y"]
    assert result["benchmark_returns"]["volatility"] == 0.15
