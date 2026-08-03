from datetime import datetime, timedelta
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth import _sign_guest_id
from app.models.models import (
    PortfolioHolding,
    PortfolioSnapshot,
    UserProfile,
    WatchlistItem,
)
from app.services.scheduler import _async_send_weekly_digests


pytestmark = pytest.mark.asyncio(loop_scope="session")


def guest_header() -> dict:
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


async def _user_id(async_client, headers) -> int:
    response = await async_client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200
    return response.json()["id"]


class TestNotificationPreferences:
    async def test_guest_cannot_enable_email_reminders(self, async_client):
        headers = guest_header()
        response = await async_client.put(
            "/api/user/notification-preferences",
            headers=headers,
            json={"weekly_digest": True, "nav_alerts": False},
        )
        assert response.status_code == 400
        assert "Sign in with an email account" in response.json()["detail"]

    async def test_guest_can_save_a_partial_disable(self, async_client):
        response = await async_client.put(
            "/api/user/notification-preferences",
            headers=guest_header(),
            json={"weekly_digest": False},
        )
        assert response.status_code == 200
        assert response.json()["weekly_digest"] is False

    async def test_preferences_persist_for_user_with_email(
        self,
        async_client,
        db_session,
    ):
        headers = guest_header()
        user_id = await _user_id(async_client, headers)
        result = await db_session.execute(
            select(UserProfile).where(UserProfile.id == user_id)
        )
        user = result.scalar_one()
        user.email = "investor@example.com"
        await db_session.commit()

        response = await async_client.put(
            "/api/user/notification-preferences",
            headers=headers,
            json={"weekly_digest": True, "nav_alerts": False},
        )
        assert response.status_code == 200
        assert response.json()["weekly_digest"] is True
        assert response.json()["nav_alerts"] is False

        saved = await async_client.get(
            "/api/user/notification-preferences",
            headers=headers,
        )
        assert saved.status_code == 200
        assert saved.json()["weekly_digest"] is True
        assert saved.json()["nav_alerts"] is False
        assert saved.json()["email"] == "investor@example.com"

        partial = await async_client.put(
            "/api/user/notification-preferences",
            headers=headers,
            json={"weekly_digest": False},
        )
        assert partial.status_code == 200
        assert partial.json()["weekly_digest"] is False
        assert partial.json()["nav_alerts"] is False


class TestWeeklyDigestJob:
    async def test_sends_once_and_records_delivery(
        self,
        async_client,
        db_session,
    ):
        headers = guest_header()
        user_id = await _user_id(async_client, headers)
        now = datetime(2026, 7, 14, 7, 30)
        today = now.date()

        result = await db_session.execute(
            select(UserProfile).where(UserProfile.id == user_id)
        )
        user = result.scalar_one()
        user.email = "investor@example.com"
        user.display_name = "Test Investor"
        user.weekly_digest_enabled = True
        db_session.add_all([
            PortfolioHolding(
                user_id=user_id,
                scheme_code="100001",
                scheme_name="Test Flexi Cap Fund",
                units=100,
                invested_amount=10000,
                current_value=11000,
            ),
            PortfolioSnapshot(
                user_id=user_id,
                snapshot_date=today - timedelta(days=8),
                total_invested=10000,
                total_current_value=10000,
                total_gain=0,
                total_gain_pct=0,
                num_holdings=1,
            ),
            PortfolioSnapshot(
                user_id=user_id,
                snapshot_date=today,
                total_invested=10000,
                total_current_value=11000,
                total_gain=1000,
                total_gain_pct=10,
                num_holdings=1,
            ),
            WatchlistItem(
                user_id=user_id,
                scheme_code="100002",
                scheme_name="Triggered Fund",
                is_triggered=True,
                triggered_at=now - timedelta(days=1),
            ),
        ])
        await db_session.commit()

        deliveries = []

        async def fake_send_digest(**payload):
            deliveries.append(payload)
            return True

        session_factory = async_sessionmaker(
            db_session.bind,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        sent = await _async_send_weekly_digests(
            session_factory=session_factory,
            send_digest=fake_send_digest,
            now=now,
        )
        assert sent == 1
        assert len(deliveries) == 1
        assert deliveries[0]["weekly_change_pct"] == 10
        assert deliveries[0]["alerts_triggered"] == 1

        duplicate = await _async_send_weekly_digests(
            session_factory=session_factory,
            send_digest=fake_send_digest,
            now=now + timedelta(days=1),
        )
        assert duplicate == 0
        assert len(deliveries) == 1

        async with session_factory() as session:
            saved = await session.get(UserProfile, user_id)
            assert saved.last_digest_sent_at == now
            saved.last_digest_sent_at = None
            await session.commit()

        async def failed_send_digest(**_payload):
            return False

        failed = await _async_send_weekly_digests(
            session_factory=session_factory,
            send_digest=failed_send_digest,
            now=now + timedelta(days=7),
        )
        assert failed == 0

        async with session_factory() as session:
            saved = await session.get(UserProfile, user_id)
            assert saved.last_digest_sent_at is None
