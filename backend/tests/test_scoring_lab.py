"""Integration tests for the transparent, user-controllable Scoring Lab."""

import pytest

from app.models.models import FundCache

pytestmark = pytest.mark.asyncio(loop_scope="session")

METHODOLOGY_URL = "/api/funds/scoring-methodology"
RANK_URL = "/api/funds/rank-custom"


class TestScoringMethodology:
    async def test_methodology_is_public_and_complete(self, async_client):
        resp = await async_client.get(METHODOLOGY_URL)
        assert resp.status_code == 200
        data = resp.json()
        # Six scoring dimensions
        assert len(data["dimensions"]) == 6
        keys = {d["key"] for d in data["dimensions"]}
        assert keys == {"returns", "risk_adjusted", "downside", "cost",
                        "concentration", "consistency"}
        # Every default weight profile sums to 1.0
        for name, w in data["default_weight_profiles"].items():
            assert abs(sum(w.values()) - 1.0) < 1e-6, name
        # Verdict thresholds present and ordered
        assert data["verdict_thresholds"][0]["verdict"] == "Strong Buy"
        assert "strongest_band" in data["ranking_rules"]
        assert data["ranking_rules"]["peer_tiers"]["Top Tier"]
        assert any("not investment advice" in n.lower() for n in data["notes"])


class TestRankCustom:
    async def _seed(self, db_session):
        # Two flexi-cap funds with different profiles: one cheap steady, one hot pricey
        db_session.add(FundCache(
            scheme_code="900001",
            scheme_name="Alpha Flexi Cap Fund - Direct Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            return_1y=10, return_3y=14, return_5y=13,
            expense_ratio=0.4, sharpe_ratio=1.1, aum_cr=20000,
            fund_status="active",
        ))
        db_session.add(FundCache(
            scheme_code="900002",
            scheme_name="Beta Flexi Cap Fund - Direct Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            return_1y=30, return_3y=22, return_5y=12,
            expense_ratio=1.8, sharpe_ratio=0.7, aum_cr=800,
            fund_status="active",
        ))
        await db_session.commit()

    async def test_rank_custom_normalizes_weights(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.post(RANK_URL, json={
            "weights": {"returns": 2, "cost": 2},  # unnormalized, missing keys
            "category": "flexi_cap",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert abs(sum(data["weights"].values()) - 1.0) < 1e-6
        assert data["total_scored"] >= 2
        pick = data["top_picks"]["flexi_cap"][0]
        assert pick["peer_rank"] >= 1
        assert pick["peer_count"] >= 2
        assert pick["peer_tier"]
        assert pick["data_confidence"] in {"Low", "Medium", "High"}
        assert 0 <= pick["data_coverage"] <= 100
        assert isinstance(pick["missing_factors"], list)
        assert "return_5y_pct" in pick

    async def test_weights_change_ranking(self, async_client, db_session):
        await self._seed(db_session)

        async def top_code(weights):
            r = await async_client.post(RANK_URL, json={"weights": weights, "category": "flexi_cap", "top": 5})
            picks = r.json()["top_picks"].get("flexi_cap", [])
            return picks[0]["scheme_code"] if picks else None

        # Cost-only weighting should favour the cheap fund (900001, ER 0.4)
        cost_leader = await top_code({"cost": 1})
        # Returns-only weighting should favour the hot fund (900002, higher CAGR)
        returns_leader = await top_code({"returns": 1})
        assert cost_leader == "900001"
        assert returns_leader == "900002"

    async def test_concentration_weight_uses_fund_holdings(self, async_client, db_session):
        diversified = [{"name": f"Stock {i}", "percentage": 3.0} for i in range(25)]
        concentrated = [
            {"name": "Large Position", "percentage": 12.0},
            {"name": "Second Position", "percentage": 10.0},
            {"name": "Third Position", "percentage": 9.0},
        ]
        for code, name, holdings in [
            ("900011", "Diversified Large Cap Fund - Direct Plan - Growth", diversified),
            ("900012", "Concentrated Large Cap Fund - Direct Plan - Growth", concentrated),
        ]:
            db_session.add(FundCache(
                scheme_code=code,
                scheme_name=name,
                category="Equity Scheme - Large Cap Fund",
                return_1y=12,
                return_3y=14,
                return_5y=15,
                expense_ratio=0.8,
                sharpe_ratio=1.0,
                aum_cr=5000,
                top_holdings=holdings,
                fund_status="active",
            ))
        await db_session.commit()

        resp = await async_client.post(RANK_URL, json={
            "weights": {"concentration": 1},
            "category": "large_cap",
            "top": 5,
        })
        assert resp.status_code == 200
        picks = resp.json()["top_picks"]["large_cap"]
        assert picks[0]["scheme_code"] == "900011"
        assert picks[0]["scores"]["concentration"] > 7

    async def test_empty_weights_falls_back(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.post(RANK_URL, json={"weights": {}})
        assert resp.status_code == 200
        # Falls back to default equity profile (sums to 1)
        assert abs(sum(resp.json()["weights"].values()) - 1.0) < 1e-6


class TestRankCustomSettings:
    """The extra Scoring-Engine knobs (filters + behaviour) on rank-custom."""

    async def _seed(self, db_session):
        db_session.add(FundCache(
            scheme_code="910001", scheme_name="Big Cheap Flexi Cap Fund - Direct Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            return_1y=10, return_3y=14, return_5y=13, expense_ratio=0.4,
            sharpe_ratio=1.1, aum_cr=20000, fund_status="active",
        ))
        db_session.add(FundCache(
            scheme_code="910002", scheme_name="Small Pricey Flexi Cap Fund - Direct Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            return_1y=30, return_3y=22, return_5y=12, expense_ratio=1.9,
            sharpe_ratio=0.7, aum_cr=150, fund_status="active",
        ))
        await db_session.commit()

    async def _codes(self, async_client, settings):
        r = await async_client.post(RANK_URL, json={
            "weights": {"returns": 1, "cost": 1}, "category": "flexi_cap",
            "top": 10, "settings": settings,
        })
        assert r.status_code == 200, r.text
        return {p["scheme_code"] for p in r.json()["top_picks"].get("flexi_cap", [])}, r.json()

    async def test_min_aum_filters_out_small_fund(self, async_client, db_session):
        await self._seed(db_session)
        codes, body = await self._codes(async_client, {"min_aum": 1000})
        assert "910002" not in codes  # small AUM excluded
        assert "910001" in codes
        assert body["settings"]["min_aum"] == 1000.0

    async def test_max_expense_ratio_filters(self, async_client, db_session):
        await self._seed(db_session)
        codes, _ = await self._codes(async_client, {"max_expense_ratio": 1.0})
        assert "910002" not in codes  # ER 1.9 excluded

    async def test_returns_horizon_echoed_and_valid(self, async_client, db_session):
        await self._seed(db_session)
        _, body = await self._codes(async_client, {"returns_horizon": 100})
        assert body["settings"]["returns_horizon"] == 100.0

    async def test_bad_settings_do_not_break_ranking(self, async_client, db_session):
        await self._seed(db_session)
        codes, body = await self._codes(async_client, {"min_aum": "junk", "verdict_strictness": "x"})
        assert body["settings"]["min_aum"] is None
        assert body["settings"]["verdict_strictness"] == 0.0

    async def test_methodology_documents_knobs(self, async_client):
        resp = await async_client.get(METHODOLOGY_URL)
        assert resp.status_code == 200
        knobs = resp.json().get("adjustable_knobs", {})
        for k in ("min_aum", "max_expense_ratio", "min_track_record_years",
                  "verdict_strictness", "returns_horizon"):
            assert k in knobs
