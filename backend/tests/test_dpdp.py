"""DPDP Act, 2023 — Data Principal rights endpoints.

Covers GET /api/user/export (right to access / portability) and
DELETE /api/user/account (right to erasure). Uses the signed-guest-header
auth path, which auto-provisions a profile on first authenticated request.
"""

import uuid

import pytest

from app.core.auth import _sign_guest_id
from app.api.routes.user import GRIEVANCE_CONTACT_EMAIL

pytestmark = pytest.mark.asyncio(loop_scope="session")

PROFILE_URL = "/api/user/profile"
GOALS_URL = "/api/user/goals"
HOLDINGS_URL = "/api/portfolio/holdings"
EXPORT_URL = "/api/user/export"
ACCOUNT_URL = "/api/user/account"

VALID_PROFILE = {
    "monthly_salary": 120000,
    "monthly_commitment": 25000,
    "risk_tolerance": "aggressive",
}

HOLDING = {
    "scheme_code": "122639",
    "scheme_name": "Parag Parikh Flexi Cap Fund Direct Growth",
    "units": 100.5,
    "invested_amount": 50000,
    "purchase_nav": 497.5,
}


def guest_header() -> dict:
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


async def _seed_account(client, headers):
    """Create a profile + goal + holding for the guest identified by headers."""
    await client.post(PROFILE_URL, json=VALID_PROFILE, headers=headers)
    await client.post(
        GOALS_URL,
        json={"goal_type": "retirement", "target_amount": 10000000, "timeline_years": 20},
        headers=headers,
    )
    await client.post(HOLDINGS_URL, json=HOLDING, headers=headers)


class TestExportMyData:
    async def test_export_returns_all_personal_data(self, async_client):
        h = guest_header()
        await _seed_account(async_client, h)

        resp = await async_client.get(EXPORT_URL, headers=h)
        assert resp.status_code == 200
        data = resp.json()

        # Account PII / financial profile is present.
        assert data["account"]["monthly_salary"] == 120000
        assert data["account"]["risk_tolerance"] == "aggressive"
        assert data["account"]["is_guest"] is True

        # Child records are included.
        assert len(data["goals"]) == 1
        assert data["goals"][0]["goal_type"] == "retirement"
        assert len(data["holdings"]) == 1
        assert data["holdings"][0]["scheme_code"] == "122639"
        assert data["holdings"][0]["invested_amount"] == 50000

        # Access-right notice + published grievance contact are surfaced.
        assert GRIEVANCE_CONTACT_EMAIL in data["notice"]
        assert data["export_generated_at"].endswith("Z")

    async def test_export_empty_for_fresh_guest(self, async_client):
        resp = await async_client.get(EXPORT_URL, headers=guest_header())
        assert resp.status_code == 200
        data = resp.json()
        assert data["account"]["monthly_salary"] == 0
        assert data["goals"] == []
        assert data["holdings"] == []


class TestDeleteMyAccount:
    async def test_delete_erases_all_personal_data(self, async_client):
        h = guest_header()
        await _seed_account(async_client, h)

        # Sanity: data exists before deletion.
        before = (await async_client.get(EXPORT_URL, headers=h)).json()
        assert len(before["holdings"]) == 1
        assert len(before["goals"]) == 1

        resp = await async_client.delete(ACCOUNT_URL, headers=h)
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted"] is True
        assert GRIEVANCE_CONTACT_EMAIL in body["message"]

        # Re-authenticating with the same guest id yields a fresh, empty profile:
        # the previously stored salary, goals and holdings are gone.
        after = (await async_client.get(EXPORT_URL, headers=h)).json()
        assert after["account"]["monthly_salary"] == 0
        assert after["goals"] == []
        assert after["holdings"] == []

    async def test_delete_only_affects_requesting_account(self, async_client):
        keep = guest_header()
        drop = guest_header()
        await _seed_account(async_client, keep)
        await _seed_account(async_client, drop)

        await async_client.delete(ACCOUNT_URL, headers=drop)

        # The other account's data is untouched.
        other = (await async_client.get(EXPORT_URL, headers=keep)).json()
        assert other["account"]["monthly_salary"] == 120000
        assert len(other["holdings"]) == 1
        assert len(other["goals"]) == 1
