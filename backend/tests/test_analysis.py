import pytest
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from sqlalchemy import event

from app.core.auth import _sign_guest_id
from app.models.models import FundCache
from app.services.ai.engine import AIServiceUnavailable

pytestmark = pytest.mark.asyncio(loop_scope="session")

PROFILE_URL = "/api/user/profile"
HOLDINGS_URL = "/api/portfolio/holdings"


def _guest_headers():
    """A fresh, HMAC-signed guest ID header — the stable identity real clients send."""
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}

VALID_PROFILE = {
    "monthly_salary": 100000,
    "monthly_commitment": 20000,
    "risk_tolerance": "moderate",
}

VALID_HOLDING = {
    "scheme_code": "119551",
    "scheme_name": "Axis Bluechip Fund",
    "units": 100,
    "invested_amount": 50000,
}


class TestFundAnalysis:
    async def test_fund_analysis_refreshes_and_returns(self, async_client):
        """POST /api/analysis/fund/{code} calls DataAggregator and AIEngine."""
        mock_fund = AsyncMock()
        mock_fund.scheme_code = "119551"
        mock_fund.scheme_name = "Axis Bluechip Fund"
        mock_fund.amc = "Axis"
        mock_fund.category = "Equity"
        mock_fund.sub_category = "Large Cap"
        mock_fund.latest_nav = 45.0
        mock_fund.expense_ratio = 0.5
        mock_fund.aum_cr = 10000
        mock_fund.fund_manager = "Test Manager"
        mock_fund.fund_manager_tenure_years = 5.0
        mock_fund.historical_nav = []
        mock_fund.rating_value_research = 4
        mock_fund.rating_moneycontrol = 4.0
        mock_fund.top_holdings = []
        mock_fund.sector_allocation = []
        mock_fund.market_cap_allocation = {}

        ai_result = {
            "overall_score": 7.5,
            "risk_rating": "Moderate",
            "future_outlook": "Positive",
            "pros": ["Good returns"],
            "cons": ["High expense ratio"],
            "recommendation": "Hold",
            "manager_verdict": "Stable",
            "cost_verdict": "Average",
        }

        with patch("app.api.routes.analysis.DataAggregator") as MockAgg, \
             patch("app.api.routes.analysis.AIEngine") as MockAI:
            MockAgg.return_value.refresh_fund = AsyncMock(return_value=mock_fund)
            MockAI.return_value.analyze_fund = AsyncMock(return_value=ai_result)

            resp = await async_client.post(
                "/api/analysis/fund/119551",
                headers=_guest_headers(),
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["scheme_code"] == "119551"
            assert data["overall_score"] == 7.5
            assert "pros" in data

    async def test_fund_analysis_reports_ai_provider_outage(self, async_client):
        mock_fund = AsyncMock()
        mock_fund.scheme_code = "119551"
        mock_fund.scheme_name = "Axis Bluechip Fund"
        mock_fund.amc = "Axis"
        mock_fund.category = "Equity"
        mock_fund.sub_category = "Large Cap"
        mock_fund.latest_nav = 45.0
        mock_fund.expense_ratio = 0.5
        mock_fund.aum_cr = 10000
        mock_fund.fund_manager = "Test Manager"
        mock_fund.fund_manager_tenure_years = 5.0
        mock_fund.historical_nav = []
        mock_fund.rating_value_research = 4
        mock_fund.rating_moneycontrol = 4.0
        mock_fund.top_holdings = []
        mock_fund.sector_allocation = []
        mock_fund.market_cap_allocation = {}

        with patch("app.api.routes.analysis.DataAggregator") as MockAgg, \
             patch("app.api.routes.analysis.AIEngine") as MockAI:
            MockAgg.return_value.refresh_fund = AsyncMock(return_value=mock_fund)
            MockAI.return_value.analyze_fund = AsyncMock(
                side_effect=AIServiceUnavailable("quota exhausted")
            )

            resp = await async_client.post(
                "/api/analysis/fund/119551",
                headers={**_guest_headers(), "Origin": "http://localhost:5173"},
            )

        assert resp.status_code == 503
        assert "temporarily unavailable" in resp.json()["detail"]
        assert resp.headers["retry-after"] == "300"
        assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


class TestPortfolioAnalysis:
    async def test_portfolio_no_profile(self, async_client):
        resp = await async_client.post("/api/analysis/portfolio", headers=_guest_headers())
        assert resp.status_code == 404

    async def test_portfolio_no_holdings(self, async_client):
        h = _guest_headers()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        resp = await async_client.post("/api/analysis/portfolio", headers=h)
        assert resp.status_code == 404
        assert "holdings" in resp.json()["detail"].lower()

    async def test_portfolio_health_reports_holdings_without_rankable_data(
        self,
        async_client,
        db_session,
    ):
        headers = _guest_headers()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=headers)
        db_session.add(FundCache(
            scheme_code="999999999",
            scheme_name="Unknown Portfolio Health Fund",
            category="Direct",
            latest_nav=10,
            return_1y=5,
        ))
        await db_session.commit()
        holding = {
            **VALID_HOLDING,
            "scheme_code": "999999999",
            "scheme_name": "Unknown Portfolio Health Fund",
        }
        created = await async_client.post(HOLDINGS_URL, json=holding, headers=headers)
        assert created.status_code == 200

        response = await async_client.post(
            "/api/analysis/portfolio-health",
            headers=headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["health"] == "Insufficient Data"
        assert data["health_score"] is None
        assert data["health_confidence"] == "Low"
        assert data["analysis_coverage"]["scored_funds"] == 0
        assert data["analysis_coverage"]["insufficient_data_funds"] == 1
        assert data["fund_scores"][0]["analysis_status"] == "insufficient_data"
        assert data["fund_scores"][0]["scheme_code"] == "999999999"

    async def test_portfolio_health_excludes_inactive_peers_and_lists_inactive_holdings(
        self,
        async_client,
        db_session,
    ):
        active_code = "999999991"
        inactive_code = "999999992"
        db_session.add_all([
            FundCache(
                scheme_code=active_code,
                scheme_name="Active Flexi Cap Fund - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund",
                latest_nav=500,
                return_1y=10,
                return_3y=12,
                return_5y=14,
            ),
            FundCache(
                scheme_code=inactive_code,
                scheme_name="Closed Flexi Cap Fund - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund",
                latest_nav=500,
                return_1y=50,
                return_3y=40,
                return_5y=30,
                fund_status="likely_closed",
            ),
        ])
        await db_session.commit()

        headers = _guest_headers()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=headers)
        for code, name in (
            (active_code, "Active Flexi Cap Fund - Direct Growth"),
            (inactive_code, "Closed Flexi Cap Fund - Direct Growth"),
        ):
            created = await async_client.post(
                HOLDINGS_URL,
                json={**VALID_HOLDING, "scheme_code": code, "scheme_name": name},
                headers=headers,
            )
            assert created.status_code == 200

        response = await async_client.post(
            "/api/analysis/portfolio-health",
            headers=headers,
        )

        assert response.status_code == 200
        scores = {
            score["scheme_code"]: score
            for score in response.json()["fund_scores"]
        }
        assert scores[active_code]["analysis_status"] == "scored"
        assert scores[active_code]["peer_count"] == 1
        assert scores[active_code]["peer_rank"] == 1
        assert scores[inactive_code]["analysis_status"] == "insufficient_data"
        assert "likely closed" in scores[inactive_code]["flags"][0]


class TestAnalysisUtilityEndpoints:
    async def test_market_valuation_is_unavailable_when_sources_fail(
        self,
        async_client,
        monkeypatch,
    ):
        import httpx

        class FailingHTTPClient:
            async def __aenter__(self):
                raise RuntimeError("NSE unavailable")

            async def __aexit__(self, exc_type, exc, traceback):
                return False

        monkeypatch.setattr(
            httpx,
            "AsyncClient",
            lambda *args, **kwargs: FailingHTTPClient(),
        )
        monkeypatch.setitem(
            sys.modules,
            "yfinance",
            SimpleNamespace(
                Ticker=lambda _symbol: (_ for _ in ()).throw(RuntimeError("Yahoo unavailable"))
            ),
        )
        monkeypatch.delenv("NIFTY_PE", raising=False)
        monkeypatch.delenv("NIFTY_PB", raising=False)

        response = await async_client.get("/api/analysis/market-valuation")

        assert response.status_code == 200
        data = response.json()
        assert data["available"] is False
        assert data["current_pe"] is None
        assert data["zone"] == "Unavailable"
        assert data["is_predictive"] is False
        assert "market-timing conclusion" in data["advice"]

    async def test_rejected_cache_clear_does_not_consume_admin_rate_limit(
        self,
        async_client,
        monkeypatch,
    ):
        monkeypatch.setenv("ADMIN_SECRET", "test-admin-secret")

        response = await async_client.post(
            "/api/analysis/clear-cache",
            headers=_guest_headers(),
        )

        assert response.status_code == 403
        assert "admin access required" in response.json()["detail"]

        admin_response = await async_client.post(
            "/api/analysis/clear-cache",
            headers={**_guest_headers(), "X-Admin-Secret": "test-admin-secret"},
        )
        assert admin_response.status_code == 200

    async def test_starter_portfolio_marks_ranked_and_fallback_examples_truthfully(
        self,
        async_client,
        db_session,
    ):
        fund_queries = []

        def capture_fund_query(_conn, _cursor, statement, _parameters, _context, _executemany):
            if "FROM fund_cache" in statement:
                fund_queries.append(statement)

        event.listen(db_session.bind.sync_engine, "before_cursor_execute", capture_fund_query)
        db_session.add_all([
            FundCache(
                scheme_code="START-LARGE",
                scheme_name="Starter Large Cap Fund - Direct Growth",
                category="Equity Scheme - Large Cap Fund",
                return_1y=12,
                return_3y=14,
                return_5y=13,
                expense_ratio=0.5,
                aum_cr=10000,
            ),
            FundCache(
                scheme_code="START-LIQUID",
                scheme_name="Starter Liquid Fund - Direct Growth",
                category="Debt Scheme - Liquid Fund",
                return_5y=6,
                expense_ratio=0.2,
                aum_cr=5000,
            ),
        ])
        await db_session.commit()

        try:
            response = await async_client.post(
                "/api/analysis/starter-portfolio",
                json={
                    "age": 35,
                    "risk_appetite": "conservative",
                    "monthly_sip": 10000,
                    "horizon_years": 10,
                },
            )
        finally:
            event.remove(
                db_session.bind.sync_engine,
                "before_cursor_execute",
                capture_fund_query,
            )

        assert response.status_code == 200
        data = response.json()
        by_category = {item["category"]: item for item in data["portfolio"]}
        assert by_category["Large Cap"]["data_source"] == "ranked"
        assert by_category["Liquid / Money Market"]["data_source"] == "ranked"
        assert by_category["Short Duration Debt"]["data_source"] == "fallback"
        assert by_category["Broad Equity Index Fund"]["data_source"] == "fallback"
        assert data["data_driven"] is False
        assert "clearly marked fallback examples" in data["note"]
        assert fund_queries
        assert all("historical_nav" not in statement for statement in fund_queries)
        assert any("fund_status" in statement for statement in fund_queries)


class TestSuggestions:
    async def test_suggestions_no_analysis(self, async_client):
        resp = await async_client.get(
            "/api/suggestions/",
            headers=_guest_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "no_suggestions"


class TestCalculatorInputValidation:
    """Calculator endpoints must reject non-numeric body fields with a 422
    client error rather than crashing with a 500 (finding malformed-request-500).
    """

    async def test_what_if_non_numeric_amount_returns_422(self, async_client):
        resp = await async_client.post(
            "/api/analysis/what-if",
            json={"action": "add_sip", "amount": "not-a-number", "duration_years": 5},
            headers=_guest_headers(),
        )
        assert resp.status_code == 422
        assert "amount" in resp.json()["detail"].lower()

    async def test_what_if_non_numeric_duration_returns_422(self, async_client):
        resp = await async_client.post(
            "/api/analysis/what-if",
            json={"action": "add_sip", "amount": 5000, "duration_years": "ten"},
            headers=_guest_headers(),
        )
        assert resp.status_code == 422
        assert "duration_years" in resp.json()["detail"].lower()

    async def test_what_if_valid_numeric_strings_still_accepted(self, async_client):
        """Numeric strings (as browsers often send) must still coerce cleanly."""
        resp = await async_client.post(
            "/api/analysis/what-if",
            json={"action": "add_sip", "amount": "5000", "duration_years": "5"},
            headers=_guest_headers(),
        )
        assert resp.status_code == 200

    async def test_what_if_missing_fields_use_defaults(self, async_client):
        resp = await async_client.post(
            "/api/analysis/what-if",
            json={"action": "add_sip"},
            headers=_guest_headers(),
        )
        assert resp.status_code == 200
