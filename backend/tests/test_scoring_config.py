"""Integration tests for per-user Scoring Lab config persistence + rank-custom edges."""

import uuid

import pytest

from app.core.auth import _sign_guest_id
from app.models.models import FundCache

pytestmark = pytest.mark.asyncio(loop_scope="session")

CONFIG_URL = "/api/user/scoring-config"
RANK_URL = "/api/funds/rank-custom"


def guest_header() -> dict:
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


VALID_WEIGHTS = {"returns": 40, "risk_adjusted": 10, "downside": 10,
                 "cost": 20, "concentration": 5, "consistency": 15}


class TestScoringConfigCrud:
    async def test_default_is_unsaved(self, async_client):
        resp = await async_client.get(CONFIG_URL, headers=guest_header())
        assert resp.status_code == 200
        body = resp.json()
        assert body["saved"] is False
        assert body["weights"] is None

    async def test_save_then_load(self, async_client):
        h = guest_header()
        put = await async_client.put(CONFIG_URL, json={"weights": VALID_WEIGHTS, "category": "flexi_cap"}, headers=h)
        assert put.status_code == 200
        saved = put.json()
        assert saved["saved"] is True
        assert saved["weights"] == VALID_WEIGHTS
        assert saved["category"] == "flexi_cap"
        assert abs(sum(saved["normalized_weights"].values()) - 1.0) < 1e-6

        got = await async_client.get(CONFIG_URL, headers=h)
        assert got.status_code == 200
        assert got.json()["weights"] == VALID_WEIGHTS
        assert got.json()["category"] == "flexi_cap"

    async def test_update_overwrites(self, async_client):
        h = guest_header()
        await async_client.put(CONFIG_URL, json={"weights": VALID_WEIGHTS}, headers=h)
        new = {"cost": 100}
        put2 = await async_client.put(CONFIG_URL, json={"weights": new}, headers=h)
        assert put2.status_code == 200
        assert put2.json()["weights"] == {"cost": 100.0}
        # Only one row exists — reload confirms the update, not a duplicate
        got = await async_client.get(CONFIG_URL, headers=h)
        assert got.json()["weights"] == {"cost": 100.0}

    async def test_delete_resets(self, async_client):
        h = guest_header()
        await async_client.put(CONFIG_URL, json={"weights": VALID_WEIGHTS}, headers=h)
        dele = await async_client.delete(CONFIG_URL, headers=h)
        assert dele.status_code == 200
        assert dele.json()["saved"] is False
        got = await async_client.get(CONFIG_URL, headers=h)
        assert got.json()["saved"] is False

    async def test_configs_are_isolated_per_user(self, async_client):
        h1, h2 = guest_header(), guest_header()
        await async_client.put(CONFIG_URL, json={"weights": {"returns": 100}}, headers=h1)
        await async_client.put(CONFIG_URL, json={"weights": {"cost": 100}}, headers=h2)
        g1 = (await async_client.get(CONFIG_URL, headers=h1)).json()
        g2 = (await async_client.get(CONFIG_URL, headers=h2)).json()
        assert g1["weights"] == {"returns": 100.0}
        assert g2["weights"] == {"cost": 100.0}

    async def test_settings_saved_and_loaded(self, async_client):
        h = guest_header()
        put = await async_client.put(CONFIG_URL, json={
            "weights": VALID_WEIGHTS,
            "settings": {
                "min_aum": 500, "max_expense_ratio": 1.2,
                "min_track_record_years": 3, "verdict_strictness": 5,
                "returns_horizon": 40,
            },
        }, headers=h)
        assert put.status_code == 200
        s = put.json()["settings"]
        assert s["min_aum"] == 500.0
        assert s["max_expense_ratio"] == 1.2
        assert s["min_track_record_years"] == 3
        assert s["verdict_strictness"] == 5.0
        assert s["returns_horizon"] == 40.0
        # Reload round-trips the settings
        got = (await async_client.get(CONFIG_URL, headers=h)).json()
        assert got["settings"]["min_aum"] == 500.0
        assert got["settings"]["returns_horizon"] == 40.0

    async def test_settings_are_clamped_on_save(self, async_client):
        h = guest_header()
        put = await async_client.put(CONFIG_URL, json={
            "weights": VALID_WEIGHTS,
            "settings": {"verdict_strictness": 999, "min_aum": -10},
        }, headers=h)
        assert put.status_code == 200
        s = put.json()["settings"]
        assert s["verdict_strictness"] == 15.0
        assert s["min_aum"] == 0.0

    async def test_settings_optional(self, async_client):
        h = guest_header()
        put = await async_client.put(CONFIG_URL, json={"weights": VALID_WEIGHTS}, headers=h)
        assert put.status_code == 200
        assert put.json()["settings"] is None


class TestScoringConfigValidation:
    @pytest.mark.parametrize("payload", [
        {"weights": {"bogus": 1}},                 # unknown key
        {"weights": {"returns": -1}},              # negative
        {"weights": {"returns": "abc"}},           # non-numeric
        {"weights": {}},                            # empty
        {"weights": {k: 0 for k in ("returns", "cost")}},  # all zero
        {"weights": [1, 2, 3]},                    # not an object
        {},                                         # missing weights
    ])
    async def test_invalid_payloads_rejected(self, async_client, payload):
        resp = await async_client.put(CONFIG_URL, json=payload, headers=guest_header())
        assert resp.status_code == 400

    async def test_category_too_long_rejected(self, async_client):
        resp = await async_client.put(CONFIG_URL, json={"weights": {"returns": 1}, "category": "x" * 60}, headers=guest_header())
        assert resp.status_code == 400


class TestRankCustomEdges:
    async def _seed(self, db_session):
        for code, name, r1, er in [
            ("910001", "Aaa Flexi Cap Fund - Direct Plan - Growth", 12, 0.4),
            ("910002", "Bbb Flexi Cap Fund - Direct Plan - Growth", 25, 1.7),
        ]:
            db_session.add(FundCache(
                scheme_code=code, scheme_name=name,
                category="Equity Scheme - Flexi Cap Fund",
                return_1y=r1, return_3y=r1 + 2, return_5y=12,
                expense_ratio=er, sharpe_ratio=1.0, aum_cr=5000, fund_status="active",
            ))
        await db_session.commit()

    async def test_invalid_weights_type_400(self, async_client):
        resp = await async_client.post(RANK_URL, json={"weights": [1, 2]})
        assert resp.status_code == 400

    async def test_top_is_clamped(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.post(RANK_URL, json={"weights": {"returns": 1}, "top": 9999})
        assert resp.status_code == 200  # 9999 clamped to 30, no error

    async def test_category_filter_returns_only_that_category(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.post(RANK_URL, json={"weights": {"returns": 1}, "category": "flexi_cap"})
        assert resp.status_code == 200
        picks = resp.json()["top_picks"]
        assert set(picks.keys()) <= {"flexi_cap"}

    async def test_missing_weights_uses_default(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.post(RANK_URL, json={})
        assert resp.status_code == 200
        assert abs(sum(resp.json()["weights"].values()) - 1.0) < 1e-6

    async def test_non_numeric_top_returns_400_not_500(self, async_client):
        # Regression: int("abc") used to raise ValueError -> 500.
        resp = await async_client.post(RANK_URL, json={"weights": {"returns": 1}, "top": "abc"})
        assert resp.status_code == 400

    async def test_non_numeric_weight_value_returns_400_not_500(self, async_client):
        # Regression: float("abc") in normalize_weights used to raise -> 500.
        resp = await async_client.post(RANK_URL, json={"weights": {"returns": "abc"}})
        assert resp.status_code == 400

    async def test_non_object_body_returns_400(self, async_client):
        resp = await async_client.post(RANK_URL, json=[1, 2, 3])
        assert resp.status_code == 400

    async def test_smart_recommend_reachable_not_shadowed(self, async_client, db_session):
        # Regression: /smart-recommend was registered AFTER /{scheme_code} and
        # was permanently shadowed (returned fund-detail for code "smart-recommend").
        await self._seed(db_session)
        resp = await async_client.get("/api/funds/smart-recommend")
        assert resp.status_code == 200
        body = resp.json()
        assert "recommendations" in body and "total_funds_scored" in body


class TestUserConfigDoesNotAffectSystemDefault:
    """A user's saved config must never change the shared /top-funds ranking."""

    async def _seed(self, db_session):
        for code, name, r1, er in [
            ("920001", "Sys Alpha Flexi Cap Fund - Direct Plan - Growth", 12, 0.4),
            ("920002", "Sys Beta Flexi Cap Fund - Direct Plan - Growth", 26, 1.9),
        ]:
            db_session.add(FundCache(
                scheme_code=code, scheme_name=name,
                category="Equity Scheme - Flexi Cap Fund",
                return_1y=r1, return_3y=r1 + 1, return_5y=12,
                expense_ratio=er, sharpe_ratio=1.0, aum_cr=5000, fund_status="active",
            ))
        await db_session.commit()

    async def test_top_funds_unchanged_after_user_saves_config(self, async_client, db_session):
        await self._seed(db_session)
        before = (await async_client.get("/api/funds/top-funds")).json()

        # A user saves a wild config that would completely reorder their own view
        h = guest_header()
        await async_client.put(CONFIG_URL, json={"weights": {"cost": 100}, "category": "flexi_cap"}, headers=h)

        after = (await async_client.get("/api/funds/top-funds")).json()
        # System default output is byte-for-byte identical — user config is ignored here
        assert before["top_picks"] == after["top_picks"]
        assert before["total_scored"] == after["total_scored"]
