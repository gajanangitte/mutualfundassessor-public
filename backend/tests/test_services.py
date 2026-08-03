import pytest
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.data_sources.aggregator import DataAggregator
from app.services.data_sources.mfdata_client import MFDataClient
from app.services.data_sources.scheme_identity import (
    strict_scheme_identity_match,
)
from app.api.routes.funds import _compute_rating
from app.models.models import FundCache


class TestComputeReturnsFromNav:
    def test_empty_nav(self):
        assert DataAggregator._compute_returns_from_nav([]) == {}

    def test_valid_1y_return(self):
        today = datetime(2024, 6, 1)
        one_year_ago = today - timedelta(days=365)
        nav_entries = [
            {"date": today.strftime("%d-%m-%Y"), "nav": "110"},
            {"date": one_year_ago.strftime("%d-%m-%Y"), "nav": "100"},
        ]
        result = DataAggregator._compute_returns_from_nav(nav_entries)
        assert "return_1y" in result
        assert abs(result["return_1y"] - 10.0) < 0.5

    def test_invalid_nav_entries(self):
        nav_entries = [{"date": "invalid", "nav": "abc"}]
        result = DataAggregator._compute_returns_from_nav(nav_entries)
        assert result == {}

    def test_zero_nav_returns_empty(self):
        today = datetime(2024, 6, 1)
        nav_entries = [{"date": today.strftime("%d-%m-%Y"), "nav": "0"}]
        result = DataAggregator._compute_returns_from_nav(nav_entries)
        assert result == {}


class TestParseTenure:
    def test_years_and_months(self):
        assert DataAggregator._parse_tenure("3 Years 6 Months") == 3.5

    def test_only_years(self):
        assert DataAggregator._parse_tenure("5 Years") == 5.0

    def test_only_months(self):
        assert DataAggregator._parse_tenure("8 Months") == 0.7

    def test_none_input(self):
        assert DataAggregator._parse_tenure(None) is None

    def test_empty_string(self):
        assert DataAggregator._parse_tenure("") is None

    def test_unparseable_string(self):
        assert DataAggregator._parse_tenure("unknown") is None

    def test_yr_abbreviation(self):
        assert DataAggregator._parse_tenure("2 yr 3 mon") == 2.2


class TestSafeFloat:
    def test_valid_float(self):
        assert DataAggregator._safe_float("3.14") == 3.14

    def test_valid_int(self):
        assert DataAggregator._safe_float(42) == 42.0

    def test_none(self):
        assert DataAggregator._safe_float(None) is None

    def test_invalid_string(self):
        assert DataAggregator._safe_float("N/A") is None

    def test_empty_string(self):
        assert DataAggregator._safe_float("") is None


def test_aggregator_does_not_use_fuzzy_financial_fallbacks():
    aggregator = DataAggregator(None)
    merged = aggregator._merge(
        "122639",
        "Example Flexi Cap Fund - Direct Plan - Growth",
        {"nav": 110, "nav_date": "2026-07-15", "category": "AMFI Category"},
        {
            "scheme_category": "Equity Scheme - Flexi Cap Fund",
            "nav_data": [
                {"date": "15-07-2026", "nav": "110"},
                {"date": "15-07-2025", "nav": "100"},
            ],
        },
        {
            "expense_ratio": 2.9,
            "aum_cr": 999999,
            "returns": {"return_1y": 999},
            "risk_metrics": {"std_deviation": 99},
        },
        {"category": "Wrong Fuzzy Category", "sub_category": "Wrong"},
        ["amfi", "mfapi"],
        etm={"expense_ratio": 2.8, "aum_cr": 888888},
        mfdata={},
    )

    assert merged["category"] == "Equity Scheme - Flexi Cap Fund"
    assert merged["return_1y"] == 10
    assert merged["expense_ratio"] is None
    assert merged["aum_cr"] is None


def test_aggregator_rejects_absurd_expense_ratio_from_scraper():
    """Junk expense ratios (e.g. 10.0 on index/ETF rows) must not reach the DB
    and distort cost scoring; a real ER is kept unchanged (er-sanity-bounds)."""
    aggregator = DataAggregator(None)

    def _merged_with_er(er):
        return aggregator._merge(
            "122639",
            "Example Index Fund - Direct Plan - Growth",
            {"nav": 110, "nav_date": "2026-07-15"},
            {"scheme_category": "Equity Scheme - Index Fund", "nav_data": []},
            {},
            {},
            ["amfi", "mfapi"],
            etm={},
            mfdata={"expense_ratio": er},
        )

    assert _merged_with_er(10.0)["expense_ratio"] is None
    assert _merged_with_er(-1)["expense_ratio"] is None
    assert _merged_with_er(0)["expense_ratio"] is None
    assert _merged_with_er(0.2)["expense_ratio"] == 0.2
    assert _merged_with_er("1.15")["expense_ratio"] == 1.15


def test_moneycontrol_list_performance_does_not_clobber_1y_with_10y():
    """A performance LIST with a 10Y entry must map 10Y to return_10y, not
    overwrite return_1y (substring 'in' matching collided '10Y' with '1')."""
    import json as _json
    from bs4 import BeautifulSoup
    from app.services.data_sources.moneycontrol_scraper import MoneyControlScraper

    payload = {
        "props": {
            "pageProps": {
                "data": {
                    "performance": [
                        {"period": "1Y", "value": "18.5"},
                        {"period": "3Y", "value": "22.1"},
                        {"period": "5Y", "value": "16.4"},
                        {"period": "10Y", "value": "13.2"},
                    ]
                }
            }
        }
    }
    html = f'<html><body><script id="__NEXT_DATA__">{_json.dumps(payload)}</script></body></html>'
    soup = BeautifulSoup(html, "html.parser")

    parsed = MoneyControlScraper()._parse_next_data(soup)
    assert parsed is not None
    returns = parsed["returns"]
    assert returns["return_1y"] == 18.5
    assert returns["return_3y"] == 22.1
    assert returns["return_5y"] == 16.4
    assert returns["return_10y"] == 13.2


def test_strict_scheme_identity_rejects_fund_plan_and_option_mismatches():
    expected = "Example Flexi Cap Fund - Direct Plan - Growth"

    assert strict_scheme_identity_match(
        expected,
        "Example Flexicap Fund Direct Growth",
    )
    assert not strict_scheme_identity_match(
        expected,
        "Example Flexi Cap Fund Regular Plan Growth",
    )
    assert not strict_scheme_identity_match(
        expected,
        "Example Flexi Cap Fund Direct IDCW",
    )
    assert not strict_scheme_identity_match(
        expected,
        "Example Mid Cap Fund Direct Growth",
    )


@pytest.mark.asyncio
async def test_mfdata_does_not_copy_aum_from_related_variant(monkeypatch):
    client = MFDataClient()

    async def fake_scheme(_code):
        return {
            "expense_ratio": 0.5,
            "aum": None,
            "related_variants": [
                {
                    "amfi_code": "999999",
                    "plan_type": "regular",
                    "option_type": "growth",
                    "aum": 1230000000,
                }
            ],
        }

    monkeypatch.setattr(client, "get_scheme", fake_scheme)

    result = await client.get_risk_metrics("122639")

    assert result["expense_ratio"] == 0.5
    assert "aum_cr" not in result


@pytest.mark.asyncio
async def test_aggregator_upsert_preserves_existing_field_provenance(db_session):
    fund = FundCache(
        scheme_code="888001",
        scheme_name="Provenance Fund",
        aum_cr=1000,
        metadata_provenance={
            "aum_cr": {"status": "verified", "source": "mfdata_exact"}
        },
        data_sources=["mfdata_exact"],
    )
    db_session.add(fund)
    await db_session.commit()

    aggregator = DataAggregator(db_session)
    await aggregator._upsert(
        "888001",
        {
            "scheme_code": "888001",
            "scheme_name": "Provenance Fund",
            "return_1y": 10,
            "metadata_provenance": {
                "return_1y": {
                    "status": "verified",
                    "source": "mfapi_exact_nav",
                }
            },
            "data_sources": ["mfapi_exact"],
        },
    )

    await db_session.refresh(fund)
    assert fund.metadata_provenance["aum_cr"]["source"] == "mfdata_exact"
    assert fund.metadata_provenance["return_1y"]["source"] == "mfapi_exact_nav"
    assert fund.data_sources == ["mfapi_exact", "mfdata_exact"]


@pytest.mark.asyncio
async def test_refresh_fund_keeps_verified_nonfinancial_enrichment_enabled(
    db_session,
    monkeypatch,
):
    aggregator = DataAggregator(db_session)
    calls = []

    async def fake_guarded(source, _coro_fn):
        calls.append(source)
        return {
            "amfi": {
                "nav": 110,
                "nav_date": "2026-07-15",
                "scheme_name": "Example Flexi Cap Fund - Direct Plan - Growth",
            },
            "mfapi": {
                "scheme_name": "Example Flexi Cap Fund - Direct Plan - Growth",
                "scheme_category": "Equity Scheme - Flexi Cap Fund",
                "nav_data": [
                    {"date": "15-07-2026", "nav": "110"},
                    {"date": "15-07-2025", "nav": "100"},
                ],
            },
            "mfdata": {},
            "moneycontrol": {
                "fund_manager": "Verified Manager",
                "expense_ratio": 2.9,
                "returns": {},
                "risk_metrics": {},
            },
            "valueresearch": {
                "rating": 5,
                "top_holdings": [{"name": "Example Co", "percentage": 5}],
            },
            "etmoney": {
                "sector_allocation": [{"sector": "Finance", "percentage": 20}],
            },
        }[source]

    monkeypatch.setattr(aggregator, "_guarded_fetch", fake_guarded)

    fund = await aggregator.refresh_fund(
        "777001",
        "Example Flexi Cap Fund - Direct Plan - Growth",
    )

    assert {"moneycontrol", "valueresearch", "etmoney"} <= set(calls)
    assert fund.fund_manager == "Verified Manager"
    assert fund.top_holdings == [{"name": "Example Co", "percentage": 5}]
    assert fund.sector_allocation == [{"sector": "Finance", "percentage": 20}]
    assert fund.expense_ratio is None


@pytest.mark.asyncio
async def test_refresh_fund_throttles_retries_for_unavailable_exact_metadata(
    db_session,
    monkeypatch,
):
    now = datetime.utcnow()
    fund = FundCache(
        scheme_code="777002",
        scheme_name="Short History Fund",
        latest_nav=10,
        nav_date=now,
        last_refreshed=now - timedelta(hours=1),
        metadata_attempted_at=now - timedelta(hours=1),
        return_1y=None,
        historical_nav=None,
        sharpe_ratio=None,
    )
    db_session.add(fund)
    await db_session.commit()
    aggregator = DataAggregator(db_session)

    async def unexpected_fetch(*_args, **_kwargs):
        raise AssertionError("fresh retry cooldown should use cached data")

    monkeypatch.setattr(aggregator, "_guarded_fetch", unexpected_fetch)

    cached = await aggregator.refresh_fund("777002", max_age_hours=24)

    assert cached.id == fund.id


class TestComputeRating:
    def _make_fund(self, **kwargs):
        """Create a mock fund object with historical_nav for the unified scorer."""
        import numpy as np
        defaults = {
            "return_1y": None, "return_3y": None,
            "expense_ratio": None, "sharpe_ratio": None,
            "sortino_ratio": None, "alpha": None,
            "std_deviation": None, "beta": None,
            "aum_cr": None, "fund_manager_tenure_years": None,
            "category": "flexi cap",
            "fund_manager": "Test Manager",
        }
        defaults.update(kwargs)

        # Generate synthetic NAV history that matches the desired characteristics
        nav = 100.0
        daily_ret = (defaults.get("return_1y") or 12) / 100 / 252
        volatility = (defaults.get("std_deviation") or 15) / 100 / np.sqrt(252)
        rng = np.random.default_rng(42)
        navs = []
        from datetime import datetime, timedelta
        base = datetime(2022, 1, 1)
        for i in range(500):
            d = base + timedelta(days=i)
            if d.weekday() < 5:
                navs.append({"date": d.strftime("%d-%m-%Y"), "nav": round(nav, 4)})
                nav *= (1 + daily_ret + rng.normal(0, volatility))
                nav = max(nav, 1)
        defaults["historical_nav"] = navs
        defaults["latest_nav"] = nav
        defaults["scheme_code"] = "999999"
        defaults["scheme_name"] = "Test Fund"
        defaults["amc"] = "Test AMC"
        return SimpleNamespace(**defaults)

    def test_all_none_returns_default(self):
        fund = self._make_fund()
        result = _compute_rating(fund)
        assert 1 <= result["overall_score"] <= 10
        assert result["verdict"] in ("Excellent", "Good", "Average", "Below Average", "Poor")

    def test_excellent_metrics(self):
        fund = self._make_fund(
            return_1y=20, return_3y=18,
            expense_ratio=0.3, sharpe_ratio=2.5,
            sortino_ratio=3, alpha=6,
            std_deviation=8, beta=0.9,
            aum_cr=15000, fund_manager_tenure_years=15,
        )
        result = _compute_rating(fund)
        assert result["overall_score"] >= 5
        assert result["verdict"] in ("Excellent", "Good", "Average")

    def test_poor_metrics(self):
        fund = self._make_fund(
            return_1y=-5, return_3y=2,
            expense_ratio=2.5, sharpe_ratio=0.3,
            sortino_ratio=0.2, alpha=-5,
            std_deviation=30, beta=1.5,
            aum_cr=200, fund_manager_tenure_years=0.5,
        )
        result = _compute_rating(fund)
        assert result["overall_score"] <= 6

    def test_mixed_metrics(self):
        fund = self._make_fund(
            return_1y=12, return_3y=10,
            expense_ratio=1.2, sharpe_ratio=1.2,
        )
        result = _compute_rating(fund)
        assert 3 <= result["overall_score"] <= 8
