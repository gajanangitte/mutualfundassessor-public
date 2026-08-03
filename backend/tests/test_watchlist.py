import uuid

import pytest
from app.models.models import FundCache
from app.core.auth import _sign_guest_id

pytestmark = pytest.mark.asyncio(loop_scope="session")

WATCHLIST_URL = "/api/watchlist"
SCHEME_CODE = "119551"


def signed_guest_header() -> dict:
    """A valid, HMAC-signed guest ID header (the only kind the API accepts)."""
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


GUEST_HEADERS = signed_guest_header()


class TestGetWatchlist:
    async def test_empty_watchlist(self, async_client):
        resp = await async_client.get(WATCHLIST_URL, headers=GUEST_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == []
        assert data["count"] == 0


class TestAddToWatchlist:
    async def test_add_fund(self, async_client, db_session):
        h = signed_guest_header()
        # Seed a fund so the watchlist route can find it
        db_session.add(FundCache(
            scheme_code=SCHEME_CODE,
            scheme_name="HDFC Balanced Advantage Fund",
            category="Hybrid",
            latest_nav=35.5,
        ))
        await db_session.commit()

        resp = await async_client.post(
            WATCHLIST_URL,
            json={"scheme_code": SCHEME_CODE},
            headers=h,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["message"] == "Added to watchlist"
        assert data["item"]["scheme_code"] == SCHEME_CODE

    async def test_duplicate_add_fails(self, async_client, db_session):
        h = signed_guest_header()
        db_session.add(FundCache(
            scheme_code="119552",
            scheme_name="ICICI Pru Bluechip",
            category="Equity",
            latest_nav=50.0,
        ))
        await db_session.commit()

        await async_client.post(
            WATCHLIST_URL, json={"scheme_code": "119552"}, headers=h,
        )
        resp = await async_client.post(
            WATCHLIST_URL, json={"scheme_code": "119552"}, headers=h,
        )
        assert resp.status_code == 400
        assert "already" in resp.json()["detail"].lower()

    async def test_add_missing_scheme_code(self, async_client):
        h = signed_guest_header()
        resp = await async_client.post(WATCHLIST_URL, json={}, headers=h)
        assert resp.status_code == 400

    async def test_add_nonexistent_fund(self, async_client):
        h = signed_guest_header()
        resp = await async_client.post(
            WATCHLIST_URL, json={"scheme_code": "999999"}, headers=h,
        )
        assert resp.status_code == 404


class TestDeleteFromWatchlist:
    async def test_remove_fund(self, async_client, db_session):
        h = signed_guest_header()
        db_session.add(FundCache(
            scheme_code="119553",
            scheme_name="SBI Small Cap Fund",
            category="Equity",
            latest_nav=120.0,
        ))
        await db_session.commit()

        # Add then remove
        await async_client.post(
            WATCHLIST_URL, json={"scheme_code": "119553"}, headers=h,
        )
        resp = await async_client.delete(f"{WATCHLIST_URL}/119553", headers=h)
        assert resp.status_code == 200
        assert "removed" in resp.json()["message"].lower()

        # Confirm watchlist is empty
        get_resp = await async_client.get(WATCHLIST_URL, headers=h)
        assert get_resp.json()["count"] == 0

    async def test_remove_nonexistent_returns_200(self, async_client):
        """Route returns 200 even if item doesn't exist (idempotent delete)."""
        h = signed_guest_header()
        resp = await async_client.delete(f"{WATCHLIST_URL}/000000", headers=h)
        assert resp.status_code == 200
