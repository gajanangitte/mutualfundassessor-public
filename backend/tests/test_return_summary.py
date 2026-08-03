from datetime import datetime, timedelta
import uuid
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.auth import _sign_guest_id
from app.models.models import (
    AnalysisHistory,
    DashboardVisit,
    PortfolioHolding,
    PortfolioSnapshot,
    WatchlistItem,
)


pytestmark = pytest.mark.asyncio(loop_scope="session")


def guest_header() -> dict:
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


async def _user_id(async_client, headers):
    response = await async_client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200
    return response.json()["id"]


class TestReturnSummary:
    async def test_summary_is_user_scoped_and_actionable(self, async_client, db_session):
        headers = guest_header()
        user_id = await _user_id(async_client, headers)
        now = datetime.utcnow()
        snapshot_today = now.date()
        sip_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()

        db_session.add(DashboardVisit(
            user_id=user_id,
            last_visit_at=now - timedelta(days=2),
        ))
        db_session.add_all([
            PortfolioSnapshot(
                user_id=user_id,
                snapshot_date=snapshot_today - timedelta(days=2),
                total_invested=10000,
                total_current_value=10000,
                total_gain=0,
                total_gain_pct=0,
                num_holdings=1,
            ),
            PortfolioSnapshot(
                user_id=user_id,
                snapshot_date=snapshot_today,
                total_invested=10000,
                total_current_value=11000,
                total_gain=1000,
                total_gain_pct=10,
                num_holdings=1,
            ),
            PortfolioHolding(
                user_id=user_id,
                scheme_code="100001",
                scheme_name="Test SIP Fund - Direct Growth",
                units=10,
                purchase_nav=100,
                invested_amount=1000,
                current_value=1100,
                is_sip=True,
                sip_amount=500,
                sip_day=sip_today.day,
                sip_active=True,
            ),
            WatchlistItem(
                user_id=user_id,
                scheme_code="100002",
                scheme_name="Triggered Fund - Direct Growth",
                nav_at_add=100,
                is_triggered=True,
                triggered_at=now - timedelta(hours=1),
            ),
            AnalysisHistory(
                user_id=user_id,
                analysis_type="portfolio",
                result={"score": 7.1},
                created_at=now - timedelta(days=10),
            ),
        ])
        await db_session.commit()

        response = await async_client.get("/api/user/return-summary", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["previous_visit"] is not None
        assert data["portfolio_change"]["amount"] == 1000
        assert data["portfolio_change"]["pct"] == 10
        assert data["active_sip_count"] == 1
        assert data["sips_due_within_7_days"] == 1
        assert data["triggered_watchlist_count"] == 1
        assert data["analysis_is_stale"] is True
        assert data["latest_analysis"]["portfolio"]["age_days"] >= 10

    async def test_other_users_activity_is_not_exposed(self, async_client, db_session):
        owner_headers = guest_header()
        viewer_headers = guest_header()
        owner_id = await _user_id(async_client, owner_headers)
        await _user_id(async_client, viewer_headers)
        db_session.add(WatchlistItem(
            user_id=owner_id,
            scheme_code="200001",
            scheme_name="Private Alert Fund - Direct Growth",
            nav_at_add=100,
            is_triggered=True,
        ))
        await db_session.commit()

        response = await async_client.get(
            "/api/user/return-summary",
            headers=viewer_headers,
        )
        assert response.status_code == 200
        assert response.json()["triggered_watchlist_count"] == 0

        visit_result = await db_session.execute(
            select(DashboardVisit).where(DashboardVisit.user_id == owner_id)
        )
        assert visit_result.scalar_one_or_none() is None
