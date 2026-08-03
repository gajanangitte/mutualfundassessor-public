import uuid

import pytest
from sqlalchemy import func, select

from app.core.auth import _sign_guest_id, _verify_guest_id, verify_signed_guest_id
from app.core.config import (
    DEFAULT_GUEST_SECRET_KEY,
    Settings,
    get_settings,
    is_production_environment,
)
from app.models.models import UserProfile

pytestmark = pytest.mark.asyncio(loop_scope="session")


def signed_guest_header() -> dict:
    """A valid, HMAC-signed guest ID header (the only kind the API accepts)."""
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


GUEST_HEADERS = signed_guest_header()


class TestSseToken:
    async def test_create_sse_token(self, async_client):
        resp = await async_client.post("/api/auth/sse-token", headers=signed_guest_header())
        assert resp.status_code == 200
        data = resp.json()
        assert "sse_token" in data
        assert "expires_in" in data
        assert isinstance(data["sse_token"], str)
        assert len(data["sse_token"]) > 0

    async def test_portfolio_stream_rejects_guest_token_in_query(self, async_client):
        response = await async_client.get(
            "/api/analysis/portfolio-stream",
            params={"guest_id": _sign_guest_id(str(uuid.uuid4()))},
        )
        assert response.status_code == 200
        assert "Authentication required" in response.text

    async def test_ml_stream_rejects_guest_token_in_query(self, async_client):
        response = await async_client.get(
            "/api/analysis/ml-portfolio-stream",
            params={"guest_id": _sign_guest_id(str(uuid.uuid4()))},
        )
        assert response.status_code == 200
        assert "Authentication required" in response.text


class TestGetMe:
    async def test_missing_identity_is_rejected_without_creating_user(
        self, async_client, db_session
    ):
        before = await db_session.scalar(select(func.count(UserProfile.id)))

        resp = await async_client.get("/api/auth/me")

        after = await db_session.scalar(select(func.count(UserProfile.id)))
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Authentication required"
        assert after == before

    async def test_get_me_guest(self, async_client):
        resp = await async_client.get("/api/auth/me", headers=signed_guest_header())
        assert resp.status_code == 200
        data = resp.json()
        assert "id" in data
        assert data["is_guest"] is True
        assert data["display_name"] == "Guest"

    async def test_get_me_returns_profile_fields(self, async_client):
        resp = await async_client.get("/api/auth/me", headers=signed_guest_header())
        assert resp.status_code == 200
        data = resp.json()
        for key in ("id", "firebase_uid", "display_name", "email", "is_guest", "risk_tolerance"):
            assert key in data


class TestGuestIdSecurity:
    """Guest IDs must be HMAC-signed; raw/unsigned IDs are an impersonation vector."""

    def test_verify_helpers_accept_signed_only(self):
        raw = str(uuid.uuid4())
        signed = _sign_guest_id(raw)
        assert _verify_guest_id(signed) == raw
        assert verify_signed_guest_id(signed) == raw
        # Unsigned raw UUID is rejected (this was the vulnerability)
        assert _verify_guest_id(raw) is None
        assert verify_signed_guest_id(raw) is None
        # Tampered signature rejected
        assert _verify_guest_id(f"{raw}.deadbeefdeadbeef") is None
        # Valid signature but non-UUID payload rejected by the public helper
        assert verify_signed_guest_id(_sign_guest_id("not-a-uuid")) is None

    async def test_unsigned_guest_id_rejected(self, async_client):
        raw = str(uuid.uuid4())
        resp = await async_client.get("/api/auth/me", headers={"X-Guest-ID": raw})
        assert resp.status_code == 400

    async def test_signed_guest_id_accepted(self, async_client):
        resp = await async_client.get("/api/auth/me", headers=signed_guest_header())
        assert resp.status_code == 200
        assert resp.json()["is_guest"] is True

    async def test_production_rejects_default_signing_key(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("GUEST_SECRET_KEY", DEFAULT_GUEST_SECRET_KEY)
        monkeypatch.delenv("GUEST_SECRET_KEY_FALLBACK", raising=False)
        get_settings.cache_clear()
        try:
            with pytest.raises(RuntimeError, match="GUEST_SECRET_KEY"):
                get_settings()
        finally:
            get_settings.cache_clear()

    async def test_production_rejects_default_fallback_key(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("GUEST_SECRET_KEY", "a" * 64)
        monkeypatch.setenv("GUEST_SECRET_KEY_FALLBACK", DEFAULT_GUEST_SECRET_KEY)
        get_settings.cache_clear()
        try:
            with pytest.raises(RuntimeError, match="GUEST_SECRET_KEY_FALLBACK"):
                get_settings()
        finally:
            get_settings.cache_clear()

    async def test_production_accepts_strong_signing_key(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("GUEST_SECRET_KEY", "a" * 64)
        monkeypatch.delenv("GUEST_SECRET_KEY_FALLBACK", raising=False)
        get_settings.cache_clear()
        try:
            assert get_settings().GUEST_SECRET_KEY == "a" * 64
        finally:
            get_settings.cache_clear()

    async def test_hugging_face_space_is_detected_as_production(self, monkeypatch):
        monkeypatch.setenv("SPACE_ID", "mutual-fund-assessor")
        settings = Settings(
            GUEST_SECRET_KEY="a" * 64,
            GUEST_SECRET_KEY_FALLBACK="",
        )
        assert is_production_environment(settings) is True


class TestMigrate:
    async def test_migrate_with_guest_user_fails(self, async_client):
        """A guest cannot call migrate — must be Firebase-authenticated."""
        resp = await async_client.post(
            "/api/auth/migrate",
            json={"guest_id": _sign_guest_id(str(uuid.uuid4()))},
            headers=signed_guest_header(),
        )
        assert resp.status_code == 400

    async def test_migrate_missing_guest_id(self, async_client):
        """Missing guest_id in body should 400."""
        resp = await async_client.post(
            "/api/auth/migrate", json={}, headers=signed_guest_header()
        )
        assert resp.status_code == 400


class TestInvalidBearer:
    async def test_sse_token_invalid_bearer(self, async_client):
        h = {"Authorization": "Bearer invalidtoken123"}
        resp = await async_client.post("/api/auth/sse-token", headers=h)
        assert resp.status_code == 401

    async def test_me_invalid_bearer(self, async_client):
        h = {"Authorization": "Bearer invalidtoken123"}
        resp = await async_client.get("/api/auth/me", headers=h)
        assert resp.status_code == 401

    async def test_migrate_invalid_bearer(self, async_client):
        h = {"Authorization": "Bearer invalidtoken123"}
        resp = await async_client.post(
            "/api/auth/migrate", json={"guest_id": "aabb"}, headers=h
        )
        assert resp.status_code == 401
