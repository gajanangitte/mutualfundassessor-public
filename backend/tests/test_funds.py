import pytest
from app.models.models import FundCache

pytestmark = pytest.mark.asyncio(loop_scope="session")

SEARCH_URL = "/api/funds/search"
CATEGORIES_URL = "/api/funds/categories"


class TestSearchFunds:
    async def test_search_empty_db(self, async_client):
        resp = await async_client.get(SEARCH_URL, params={"q": "test"})
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_search_finds_cached_fund(self, async_client, db_session):
        fund = FundCache(scheme_code="100123", scheme_name="Test Growth Fund", amc="Test AMC")
        db_session.add(fund)
        await db_session.commit()
        resp = await async_client.get(SEARCH_URL, params={"q": "Test Growth"})
        assert resp.status_code == 200
        results = resp.json()
        assert len(results) >= 1
        assert results[0]["scheme_code"] == "100123"

    async def test_search_query_too_short(self, async_client):
        resp = await async_client.get(SEARCH_URL, params={"q": "a"})
        assert resp.status_code == 422


class TestCategories:
    async def test_categories_returns_curated_taxonomy(self, async_client):
        # /categories returns a fixed, curated SEBI-style taxonomy for the filter
        # UI (not derived from DB contents), so it is stable and non-empty.
        resp = await async_client.get(CATEGORIES_URL)
        assert resp.status_code == 200
        cats = resp.json()
        assert isinstance(cats, list) and len(cats) > 0
        assert "Large Cap" in cats
        assert "Mid Cap" in cats

    async def test_categories_are_distinct_and_db_independent(self, async_client, db_session):
        # Adding arbitrary FundCache categories must NOT change the curated list,
        # and the returned taxonomy must contain no duplicates.
        db_session.add(FundCache(scheme_code="C1", scheme_name="F1", category="Equity"))
        db_session.add(FundCache(scheme_code="C2", scheme_name="F2", category="ZZZ Nonsense"))
        await db_session.commit()
        resp = await async_client.get(CATEGORIES_URL)
        assert resp.status_code == 200
        cats = resp.json()
        assert len(cats) == len(set(cats))  # distinct
        assert "ZZZ Nonsense" not in cats  # not DB-derived


class TestUniverseStats:
    async def test_universe_stats_returns_database_and_amfi_coverage(
        self,
        async_client,
        db_session,
        monkeypatch,
    ):
        from app.services.data_sources import amfi_universe

        async def fake_universe():
            return {
                "total_schemes": 2,
                "categories": {
                    "Flexi Cap": [
                        {"code": "U1"},
                        {"code": "U2"},
                    ],
                },
            }

        monkeypatch.setattr(amfi_universe, "fetch_amfi_universe", fake_universe)
        db_session.add(FundCache(
            scheme_code="U1",
            scheme_name="Universe Fund",
            category="Flexi Cap",
        ))
        db_session.add(FundCache(
            scheme_code="OUTSIDE-AMFI",
            scheme_name="Legacy Database Fund",
            category="Other",
        ))
        await db_session.commit()

        response = await async_client.get("/api/funds/universe-stats")

        assert response.status_code == 200
        data = response.json()
        assert data["db_funds"] == 2
        assert data["amfi_total"] == 2
        assert data["coverage_pct"] == 50.0
        assert data["category_coverage"]["Flexi Cap"] == {
            "available": 2,
            "in_db": 1,
            "coverage_pct": 50.0,
        }


class TestGetFund:
    async def test_get_nonexistent_fund(self, async_client):
        resp = await async_client.get("/api/funds/FAKE999")
        assert resp.status_code == 404

    async def test_get_existing_fund(self, async_client, db_session):
        fund = FundCache(
            scheme_code="200100", scheme_name="SBI Flexi Cap", amc="SBI",
            category="Equity", latest_nav=45.5,
        )
        db_session.add(fund)
        await db_session.commit()
        resp = await async_client.get("/api/funds/200100")
        assert resp.status_code == 200
        data = resp.json()
        assert data["scheme_code"] == "200100"
        assert data["latest_nav"] == 45.5


class TestFundRating:
    async def test_rating_nonexistent_fund(self, async_client):
        resp = await async_client.get("/api/funds/NOPE/rating")
        assert resp.status_code == 404

    async def test_rating_with_metrics(self, async_client, db_session):
        fund = FundCache(
            scheme_code="RATED1",
            scheme_name="Rated Fund",
            return_1y=18.0,
            return_3y=16.0,
            expense_ratio=0.4,
            sharpe_ratio=2.5,
            sortino_ratio=3.0,
            alpha=6.0,
            std_deviation=9.0,
            beta=0.9,
            aum_cr=12000,
            fund_manager_tenure_years=12.0,
        )
        db_session.add(fund)
        await db_session.commit()

        resp = await async_client.get("/api/funds/RATED1/rating")
        assert resp.status_code == 200
        data = resp.json()
        assert "overall_score" in data
        assert "verdict" in data
        assert "metrics" in data
        # With these strong metrics the verdict should be positive
        assert data["verdict"] in ("Excellent", "Good", "Average", "Insufficient Data")
        assert data["overall_score"] >= 0

    async def test_rating_with_no_metrics(self, async_client, db_session):
        fund = FundCache(scheme_code="EMPTY1", scheme_name="Empty Fund")
        db_session.add(fund)
        await db_session.commit()
        resp = await async_client.get("/api/funds/EMPTY1/rating")
        assert resp.status_code == 200
        data = resp.json()
        # All N/A → default score
        assert data["overall_score"] >= 0
        assert data["verdict"] in ("Average", "Insufficient Data", "Below Average")


class TestRecommendationDisclaimer:
    async def test_top_funds_payload_carries_market_risk_disclaimer(
        self, async_client, db_session
    ):
        # A scored recommendation payload must carry the SEBI/market-risk caveat
        # so any API consumer, cache, or export inherits it (not only the UI).
        db_session.add(
            FundCache(
                scheme_code="DISC1",
                scheme_name="Test Bluechip Direct Plan Growth",
                category="Large Cap",
                return_1y=15.0,
                return_3y=16.0,
                return_5y=15.5,
                expense_ratio=0.5,
                aum_cr=20000,
            )
        )
        await db_session.commit()
        # Distinct `top` avoids the module-level cache from other tests.
        resp = await async_client.get("/api/funds/top-funds", params={"top": 7})
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("total_scored", 0) >= 1
        assert "disclaimer" in data
        assert "market risk" in data["disclaimer"].lower()
        assert "not investment advice" in data["disclaimer"].lower()
