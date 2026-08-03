import uuid

import pytest

from app.core.auth import _sign_guest_id

pytestmark = pytest.mark.asyncio(loop_scope="session")

PROFILE_URL = "/api/user/profile"
GOALS_URL = "/api/user/goals"


def signed_guest_header() -> dict:
    """A fresh, HMAC-signed guest ID header (the only kind the API accepts)."""
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


GUEST_HEADERS = signed_guest_header()

VALID_PROFILE = {
    "monthly_salary": 100000,
    "monthly_commitment": 20000,
    "risk_tolerance": "moderate",
}


class TestCreateProfile:
    async def test_create_profile_success(self, async_client):
        resp = await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=GUEST_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["monthly_salary"] == 100000
        assert data["monthly_commitment"] == 20000
        assert data["risk_tolerance"] == "moderate"

    async def test_create_duplicate_profile_fails(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        resp = await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        assert resp.status_code == 400

    async def test_create_profile_missing_salary(self, async_client):
        resp = await async_client.post(PROFILE_URL, json={"monthly_commitment": 0}, headers=GUEST_HEADERS)
        assert resp.status_code == 422

    async def test_create_profile_invalid_risk_tolerance(self, async_client):
        bad = {**VALID_PROFILE, "risk_tolerance": "yolo"}
        resp = await async_client.post(PROFILE_URL, json=bad, headers=GUEST_HEADERS)
        assert resp.status_code == 422


class TestGetProfile:
    async def test_get_profile_auto_creates_guest(self, async_client):
        """With auth, GET /profile auto-creates a guest user."""
        h = signed_guest_header()
        resp = await async_client.get(PROFILE_URL, headers=h)
        assert resp.status_code == 200
        data = resp.json()
        assert data["monthly_salary"] == 0  # Guest default

    async def test_get_profile_after_create(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        resp = await async_client.get(PROFILE_URL, headers=h)
        assert resp.status_code == 200
        assert resp.json()["monthly_salary"] == 100000


class TestUpdateProfile:
    async def test_update_profile_success(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        resp = await async_client.put(PROFILE_URL, json={"monthly_salary": 150000}, headers=h)
        assert resp.status_code == 200
        assert resp.json()["monthly_salary"] == 150000
        # unchanged field preserved
        assert resp.json()["risk_tolerance"] == "moderate"

    async def test_update_auto_created_profile(self, async_client):
        """Can update the auto-created guest profile directly."""
        h = signed_guest_header()
        resp = await async_client.put(PROFILE_URL, json={"monthly_salary": 150000}, headers=h)
        assert resp.status_code == 200
        assert resp.json()["monthly_salary"] == 150000


class TestGoals:
    async def test_add_goal(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        goal = {
            "goal_type": "retirement",
            "target_amount": 10000000,
            "timeline_years": 20,
        }
        resp = await async_client.post(GOALS_URL, json=goal, headers=h)
        assert resp.status_code == 200
        data = resp.json()
        assert data["goal_type"] == "retirement"
        assert data["target_amount"] == 10000000
        assert "id" in data

    async def test_add_goal_invalid_type(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        goal = {"goal_type": "buy_lambo", "target_amount": 5000000, "timeline_years": 5}
        resp = await async_client.post(GOALS_URL, json=goal, headers=h)
        assert resp.status_code == 422

    async def test_delete_goal(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        goal = {"goal_type": "emergency_fund", "target_amount": 500000, "timeline_years": 2}
        create_resp = await async_client.post(GOALS_URL, json=goal, headers=h)
        goal_id = create_resp.json()["id"]
        resp = await async_client.delete(f"{GOALS_URL}/{goal_id}", headers=h)
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True

    async def test_delete_nonexistent_goal(self, async_client):
        resp = await async_client.delete(f"{GOALS_URL}/9999", headers=GUEST_HEADERS)
        assert resp.status_code == 404

    async def test_goals_listed_in_profile(self, async_client):
        h = signed_guest_header()
        await async_client.post(PROFILE_URL, json=VALID_PROFILE, headers=h)
        await async_client.post(GOALS_URL, json={
            "goal_type": "tax_saving", "target_amount": 150000, "timeline_years": 1,
        }, headers=h)
        resp = await async_client.get(PROFILE_URL, headers=h)
        assert len(resp.json()["goals"]) == 1
