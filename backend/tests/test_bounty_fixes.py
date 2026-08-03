"""Regression tests for the multi-model bug-bounty fixes.

Each test locks in a specific confirmed-and-fixed bug so it cannot silently
regress. Pure-function tests cover the SIP XIRR solver and the ML category
weight-profile matcher; the route tests cover the starter-portfolio age/tax
allocations, the fund screener ordering, direct-vs-regular truthfulness, and
smart-recommend verdict filtering.
"""

from datetime import datetime

from app.models.models import FundCache


# ---------------------------------------------------------------------------
# Pure-function fixes
# ---------------------------------------------------------------------------

class TestSipXirr:
    """backtester._sip_xirr: real money-weighted IRR, not a lump-sum proxy."""

    def test_flat_fund_is_zero(self):
        from app.services.analysis.backtester import _sip_xirr
        # 12 contributions of 1000, corpus == invested → ~0% return.
        assert abs(_sip_xirr(1000, 12, 12000)) < 0.5

    def test_recovers_known_monthly_rate(self):
        from app.services.analysis.backtester import _sip_xirr
        sip, n, r = 1000.0, 12, 0.01
        # Terminal value of contributions at t=0..n-1 each compounding to t=n-1.
        final = sum(sip * (1 + r) ** (n - 1 - t) for t in range(n))
        expected_annual = ((1 + r) ** 12 - 1) * 100  # ~12.68%
        assert abs(_sip_xirr(sip, n, final) - expected_annual) < 0.5

    def test_exceeds_lumpsum_money_multiple_for_growing_sip(self):
        from app.services.analysis.backtester import _sip_xirr
        sip, n, final = 1000.0, 60, 90000.0  # 1.5x money multiple over 5y
        invested = sip * n
        old_approx = ((final / invested) ** (12.0 / n) - 1) * 100
        real = _sip_xirr(sip, n, final)
        # A SIP's true IRR is materially higher than the day-one lump-sum proxy
        # because most rupees were invested for far less than the full horizon.
        assert real > old_approx > 0

    def test_degenerate_inputs_return_zero(self):
        from app.services.analysis.backtester import _sip_xirr
        assert _sip_xirr(0, 12, 1000) == 0.0
        assert _sip_xirr(1000, 0, 1000) == 0.0
        assert _sip_xirr(1000, 12, 0) == 0.0


class TestMlCategoryProfile:
    """ml.fund_scorer._get_category_weights: most-specific key wins."""

    def test_large_and_mid_not_shadowed_by_mid_cap(self):
        from app.services.ml.fund_scorer import _get_category_weights
        w = _get_category_weights("Equity Scheme - Large & Mid Cap Fund")
        # The "large & mid" profile is quality-dominated (0.65); the "mid cap"
        # profile it used to be shadowed by is not (quality 0.20, returns 0.10).
        assert w.get("quality") == 0.65
        assert w.get("returns") == 0.0

    def test_plain_mid_cap_still_maps_to_mid_cap(self):
        from app.services.ml.fund_scorer import _get_category_weights
        w = _get_category_weights("Equity Scheme - Mid Cap Fund")
        assert w.get("quality") == 0.20
        assert w.get("returns") == 0.10


# ---------------------------------------------------------------------------
# Route-level fixes
# ---------------------------------------------------------------------------

class TestStarterPortfolioAgeAndTax:
    async def test_over_60_aggressive_is_de_risked_to_conservative(self, async_client):
        resp = await async_client.post(
            "/api/analysis/starter-portfolio",
            json={"age": 65, "risk_appetite": "aggressive", "monthly_sip": 10000},
        )
        assert resp.status_code == 200
        data = resp.json()
        # Bug was: age>50 aggressive branch caught 65yo first, leaving them at
        # "moderate" instead of the intended "conservative".
        assert data["risk_profile"] == "conservative"
        labels = " ".join(item["category"] for item in data["portfolio"]).lower()
        assert "debt" in labels or "liquid" in labels

    async def test_tax_saving_allocations_sum_to_100(self, async_client):
        resp = await async_client.post(
            "/api/analysis/starter-portfolio",
            json={
                "age": 30,
                "risk_appetite": "moderate",
                "monthly_sip": 10000,
                "goal": "tax_saving",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        total = sum(item["allocation"] for item in data["portfolio"])
        # int() truncation used to leave moderate/aggressive tax plans at 98%.
        assert total == 100
        assert data["portfolio"][0]["category"] == "ELSS Tax Saver"


class TestScreenerOrdering:
    async def _seed(self, db_session):
        now = datetime.utcnow()
        rows = [
            ("SCR-1", "Screen Alpha Fund - Direct Growth", 8.0),
            ("SCR-2", "Screen Beta Fund - Direct Growth", 25.0),
            ("SCR-3", "Screen Gamma Fund - Direct Growth", 15.0),
        ]
        for code, name, r1 in rows:
            db_session.add(FundCache(
                scheme_code=code, scheme_name=name,
                category="Equity Scheme - Flexi Cap Fund",
                return_1y=r1, return_3y=r1, return_5y=12,
                expense_ratio=0.5, sharpe_ratio=1.0, aum_cr=5000,
                latest_nav=100.0, nav_date=now, fund_status="active",
            ))
        await db_session.commit()

    async def test_sorted_by_return_desc_and_min_filter(self, async_client, db_session):
        await self._seed(db_session)
        resp = await async_client.get(
            "/api/funds/screener?sort_by=return_1y&min_return_1y=10&limit=50"
        )
        assert resp.status_code == 200
        funds = resp.json()["funds"]
        ours = [f for f in funds if f["scheme_code"] in {"SCR-1", "SCR-2", "SCR-3"}]
        codes = [f["scheme_code"] for f in ours]
        # min_return_1y=10 must drop SCR-1 (8%) — previously ignored in SQL.
        assert "SCR-1" not in codes
        # Highest 1Y return first.
        assert codes[0] == "SCR-2"

    async def test_min_score_param_removed_does_not_error(self, async_client, db_session):
        await self._seed(db_session)
        # The removed misleading param must be harmlessly ignored, not 500.
        resp = await async_client.get("/api/funds/screener?min_score=9&limit=10")
        assert resp.status_code == 200


class TestDirectVsRegularTruthfulness:
    async def test_already_direct_plan_does_not_claim_switch(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="DVR-DIRECT",
            scheme_name="Truthful Flexi Cap Fund - Direct Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            expense_ratio=0.5, fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.get("/api/funds/DVR-DIRECT/direct-vs-regular")
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_direct_plan"] is True
        # Must not tell someone already in Direct to "switch to Direct".
        assert data["switch_recommended"] is False
        assert data["direct_er"] <= data["regular_er"]
        assert "already" in data["note"].lower()

    async def test_regular_plan_recommends_switch(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="DVR-REGULAR",
            scheme_name="Truthful Flexi Cap Fund - Regular Plan - Growth",
            category="Equity Scheme - Flexi Cap Fund",
            expense_ratio=1.6, fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.get("/api/funds/DVR-REGULAR/direct-vs-regular")
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_direct_plan"] is False
        assert data["direct_er"] < data["regular_er"]
        assert data["switch_recommended"] is True


    async def test_multiple_sibling_matches_do_not_500(self, async_client, db_session):
        # A Direct plan plus TWO Regular-plan variants whose names both match the
        # truncated ilike. The lookup must take the first match, not raise
        # MultipleResultsFound (which surfaced as a 500 in production).
        db_session.add_all([
            FundCache(
                scheme_code="DVR-MULTI-D",
                scheme_name="Multi Sibling Flexi Cap Fund - Direct Plan - Growth",
                category="Equity Scheme - Flexi Cap Fund",
                expense_ratio=0.6, fund_status="active",
            ),
            FundCache(
                scheme_code="DVR-MULTI-R1",
                scheme_name="Multi Sibling Flexi Cap Fund - Regular Plan - Growth",
                category="Equity Scheme - Flexi Cap Fund",
                expense_ratio=1.5, fund_status="active",
            ),
            FundCache(
                scheme_code="DVR-MULTI-R2",
                scheme_name="Multi Sibling Flexi Cap fund - Regular Plan - Growth",
                category="Equity Scheme - Flexi Cap Fund",
                expense_ratio=1.6, fund_status="active",
            ),
        ])
        await db_session.commit()
        resp = await async_client.get("/api/funds/DVR-MULTI-D/direct-vs-regular")
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_direct_plan"] is True
        assert data["regular_er"] >= data["direct_er"]


class TestSmartRecommendFiltersAvoid:
    async def test_only_recommendable_verdicts_surface(self, async_client, db_session):
        # A strong fund and a clearly-bad fund in the same category.
        db_session.add_all([
            FundCache(
                scheme_code="SR-GOOD",
                scheme_name="SmartRec Good Flexi Cap Fund - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund",
                return_1y=18, return_3y=17, return_5y=15,
                expense_ratio=0.4, sharpe_ratio=1.4, aum_cr=20000, fund_status="active",
            ),
            FundCache(
                scheme_code="SR-BAD",
                scheme_name="SmartRec Bad Flexi Cap Fund - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund",
                return_1y=-38, return_3y=-18, return_5y=-6,
                expense_ratio=2.5, sharpe_ratio=-1.2, aum_cr=8, fund_status="active",
            ),
        ])
        await db_session.commit()
        resp = await async_client.get("/api/funds/smart-recommend?category=flexi_cap&top=20")
        assert resp.status_code == 200
        recs = resp.json()["recommendations"]
        codes = {r["scheme_code"] for r in recs}
        non_recommendable = {"Avoid", "Sell", "Strong Sell", "Underweight"}
        # The fix filters ranked lists through filter_recommendable, so no
        # non-recommendable verdict may be surfaced as a "recommendation".
        assert all(r["recommendation"] not in non_recommendable for r in recs)
        # The strong fund surfaces; the clearly-bad (Avoid) fund is excluded.
        assert "SR-GOOD" in codes
        assert "SR-BAD" not in codes


# ---------------------------------------------------------------------------
# NAV-chronology fixes (fleet perf/bug audit)
#
# ``historical_nav`` is stored DD-MM-YYYY and NEWEST-FIRST. Several tools wrongly
# treated it as oldest-first: ``navs[-1]`` as the latest point, ``date_str[:7]``
# as a month key, and ``split("-")[2]`` as the day-of-month (it is the year).
# ---------------------------------------------------------------------------

def _rising_nav_newest_first(n_days=1600, latest_nav=300.0, daily=0.0005,
                             jitter=0.0, phase=1.3, end=None):
    """Build a NAV history in the exact stored shape: newest-first,
    DD-MM-YYYY, rising over time (so index 0 is the latest and highest NAV).

    ``jitter`` adds a deterministic oscillation so daily returns have non-zero
    variance (needed for alpha/beta covariance to be well-defined).
    """
    import math
    from datetime import date, timedelta
    end = end or date(2026, 3, 20)
    out = []
    nav = latest_nav
    d = end
    for i in range(n_days):
        wobble = 1.0 + jitter * math.sin(i * phase)
        out.append({"date": d.strftime("%d-%m-%Y"), "nav": round(nav * wobble, 4)})
        nav = nav / (1 + daily)   # older entries are lower
        d = d - timedelta(days=1)
    return out


class TestNavPairsHelper:
    def test_orders_oldest_first_and_parses_day_from_dd(self):
        from app.api.routes.analysis import _nav_pairs_oldest_first
        stored = [
            {"date": "20-03-2026", "nav": 300.0},   # newest first in storage
            {"date": "20-03-2025", "nav": 200.0},
            {"date": "20-03-2024", "nav": 100.0},
            {"date": "bad-date", "nav": 50.0},       # unparseable -> skipped
            {"date": "20-03-2023", "nav": 0.0},      # nav<=0 -> skipped
        ]
        pairs = _nav_pairs_oldest_first(stored)
        # Ascending chronological order: oldest first, latest last.
        assert [p[2] for p in pairs] == [100.0, 200.0, 300.0]
        assert pairs[0][0].year == 2024 and pairs[-1][0].year == 2026
        # Day-of-month comes from the DD field (20), not the year.
        assert pairs[-1][0].day == 20 and pairs[-1][0].month == 3


class TestTimeMachineChronology:
    async def test_uses_recent_window_and_latest_nav(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="TM-1", scheme_name="Time Machine Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund",
            historical_nav=_rising_nav_newest_first(n_days=1600, latest_nav=300.0),
            fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.post(
            "/api/analysis/time-machine",
            json={"scheme_code": "TM-1", "monthly_sip": 10000, "years_ago": 3},
        )
        assert resp.status_code == 200
        data = resp.json()
        # A monotonically rising fund must show a gain, not a loss.
        assert data["current_value"] > data["total_invested"] > 0
        assert data["total_return_pct"] > 0
        # One buy per calendar month over the most-recent ~3 years (not the whole
        # history and not near-daily buys from the broken month key).
        months = data["total_invested"] // 10000
        assert 30 <= months <= 40
        # monthly_data must be chronological (ascending).
        dates = [datetime.strptime(m["date"], "%d-%m-%Y") for m in data["monthly_data"]]
        assert dates == sorted(dates)


class TestSipTimingChronology:
    async def test_returns_are_populated(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="ST-1", scheme_name="Sip Timing Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund",
            historical_nav=_rising_nav_newest_first(n_days=800, latest_nav=200.0),
            fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.get("/api/analysis/sip-timing-analysis?scheme_code=ST-1")
        assert resp.status_code == 200
        data = resp.json()
        # Previously the day was parsed from the YEAR, so nothing matched and the
        # map came back empty for every fund.
        assert data["sip_returns_by_date"]
        assert set(data["sip_returns_by_date"]) == {
            "day_1", "day_5", "day_10", "day_15", "day_20", "day_25",
        }


class TestFundFlowsChronology:
    async def test_1y_return_positive_for_rising_fund(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="FF-1", scheme_name="Fund Flows Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund",
            historical_nav=_rising_nav_newest_first(n_days=400, latest_nav=200.0),
            aum_cr=5000.0, fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.get("/api/funds/FF-1/fund-flows")
        assert resp.status_code == 200
        data = resp.json()
        assert data["flows_available"] is True
        # Latest NAV is the highest, so the trailing-1Y return must be positive.
        assert data["nav_return_1y"] > 0


class TestBenchmarkAlphaScale:
    async def test_alpha_not_double_converted(self, async_client, db_session):
        from app.services.analysis.benchmark import (
            get_benchmark_for_category, INDEX_FUND_CODES,
        )
        bench_id = get_benchmark_for_category("large cap")
        bench_code = INDEX_FUND_CODES[bench_id][0]
        db_session.add_all([
            FundCache(
                scheme_code="AL-FUND", scheme_name="Alpha Fund - Direct Growth",
                category="large cap",
                historical_nav=_rising_nav_newest_first(
                    n_days=400, latest_nav=300.0, daily=0.0007, jitter=0.01, phase=1.3),
                fund_status="active",
            ),
            FundCache(
                scheme_code=bench_code, scheme_name="Benchmark Index Fund - Direct Growth",
                category="index",
                historical_nav=_rising_nav_newest_first(
                    n_days=400, latest_nav=180.0, daily=0.0003, jitter=0.01, phase=0.7),
                fund_status="active",
            ),
        ])
        await db_session.commit()
        resp = await async_client.get("/api/funds/AL-FUND/benchmark-comparison")
        assert resp.status_code == 200
        data = resp.json()
        # compute_alpha_beta already returns alpha in percentage points; the route
        # must not run it through decimal_to_percent again (which yielded a
        # ~10000-scale alpha).
        assert abs(data["alpha"]) < 100


class TestPeerComparisonCrash:
    async def test_does_not_500(self, async_client, db_session):
        from app.main import app
        from app.core.auth import get_current_user
        from app.models.models import UserProfile, PortfolioHolding
        prof = UserProfile(firebase_uid="peer-uid", display_name="Peer Tester")
        db_session.add(prof)
        await db_session.commit()
        await db_session.refresh(prof)
        db_session.add(PortfolioHolding(
            user_id=prof.id, scheme_code="PC-1", scheme_name="Peer Fund",
            units=500.0, invested_amount=50000, current_value=60000, sip_amount=5000,
        ))
        await db_session.commit()
        app.dependency_overrides[get_current_user] = lambda: prof
        try:
            resp = await async_client.post("/api/analysis/peer-comparison", json={})
        finally:
            app.dependency_overrides.pop(get_current_user, None)
        # UserProfile has no ``user_id`` column; the old query raised a 500.
        assert resp.status_code == 200


class TestPortfolioVsBenchmarkChronology:
    async def test_1y_return_positive_for_rising_holding(self, async_client, db_session):
        from app.main import app
        from app.core.auth import get_current_user
        from app.models.models import UserProfile, PortfolioHolding
        prof = UserProfile(firebase_uid="pvb-uid", display_name="PVB Tester")
        db_session.add(prof)
        await db_session.commit()
        await db_session.refresh(prof)
        db_session.add_all([
            FundCache(
                scheme_code="PVB-1", scheme_name="PVB Fund - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund",
                historical_nav=_rising_nav_newest_first(n_days=400, latest_nav=200.0),
                fund_status="active",
            ),
            PortfolioHolding(
                user_id=prof.id, scheme_code="PVB-1", scheme_name="PVB Fund",
                units=650.0, invested_amount=100000, current_value=130000,
            ),
        ])
        await db_session.commit()
        app.dependency_overrides[get_current_user] = lambda: prof
        try:
            resp = await async_client.post("/api/analysis/portfolio-vs-benchmark", json={})
        finally:
            app.dependency_overrides.pop(get_current_user, None)
        assert resp.status_code == 200
        data = resp.json()
        # Rising holding -> positive trailing-1Y portfolio return.
        assert data["portfolio_return_1y"] > 0


class TestXirrIncludesCompletedSip:
    async def test_completed_sip_transactions_are_counted(self, async_client, db_session):
        from datetime import date
        from app.main import app
        from app.core.auth import get_current_user
        from app.models.models import UserProfile, PortfolioHolding, Transaction
        prof = UserProfile(firebase_uid="xirr-uid", display_name="Xirr Tester")
        db_session.add(prof)
        await db_session.commit()
        await db_session.refresh(prof)
        h = PortfolioHolding(
            user_id=prof.id, scheme_code="XI-1", scheme_name="Xirr Fund",
            units=100.0, invested_amount=30000, current_value=40000,
            purchase_date=datetime(2024, 1, 1),
        )
        db_session.add(h)
        await db_session.commit()
        await db_session.refresh(h)
        db_session.add(FundCache(
            scheme_code="XI-1", scheme_name="Xirr Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund", latest_nav=400.0,
            fund_status="active",
        ))
        # Three auto-SIP buys, written by the tracker as status="completed".
        for i in range(3):
            db_session.add(Transaction(
                holding_id=h.id, txn_date=date(2024, 6 + i, 1),
                txn_type="buy", amount=10000, nav=100.0, units=100.0,
                is_auto=True, status="completed",
            ))
        await db_session.commit()
        app.dependency_overrides[get_current_user] = lambda: prof
        try:
            resp = await async_client.get("/api/portfolio/xirr")
        finally:
            app.dependency_overrides.pop(get_current_user, None)
        assert resp.status_code == 200
        data = resp.json()
        # Pre-fix the status=="confirmed" filter dropped these SIP buys and the
        # endpoint fell back to a single holding-level cashflow.
        assert data.get("num_transactions") == 3


class TestSipInstallmentUserScoping:
    async def test_scoped_to_single_user(self, db_session):
        from unittest.mock import AsyncMock, patch
        import app.services.tracker as tracker
        from app.models.models import UserProfile, PortfolioHolding, Transaction
        from sqlalchemy import select as sa_select

        users = []
        for tag in ("A", "B"):
            u = UserProfile(firebase_uid=f"sip-scope-{tag}", display_name=f"User {tag}")
            db_session.add(u)
            await db_session.commit()
            await db_session.refresh(u)
            db_session.add(PortfolioHolding(
                user_id=u.id, scheme_code=f"SS-{tag}", scheme_name=f"SIP Fund {tag}",
                units=10.0, invested_amount=5000, is_sip=True, sip_active=True,
                sip_amount=5000, sip_day=1,
            ))
            await db_session.commit()
            users.append(u)

        # Scope the run to user A only (NAV fetch mocked so it stays offline).
        with patch.object(tracker, "fetch_nav_on_date", new=AsyncMock(return_value=100.0)):
            await tracker.process_sip_installments(db_session, user_id=users[0].id)

        rows = (await db_session.execute(sa_select(Transaction))).scalars().all()
        holding_ids_with_txns = {t.holding_id for t in rows}
        a_ids = {h.id for h in (await db_session.execute(
            sa_select(PortfolioHolding).where(PortfolioHolding.user_id == users[0].id)
        )).scalars().all()}
        b_ids = {h.id for h in (await db_session.execute(
            sa_select(PortfolioHolding).where(PortfolioHolding.user_id == users[1].id)
        )).scalars().all()}
        # Only user A's SIP produced installments; user B was untouched.
        assert holding_ids_with_txns and holding_ids_with_txns <= a_ids
        assert not (holding_ids_with_txns & b_ids)


class TestRankedUniverseCache:
    """Perf: the full-universe ranking is computed once and shared/cached across
    /top-funds and /smart-recommend, using a column projection (no historical_nav).
    """
    async def test_universe_ranked_once_shared_and_invalidated(self, db_session):
        import app.api.routes.funds as funds_route
        funds_route.clear_rank_caches()
        db_session.add_all([
            FundCache(
                scheme_code="RU-1", scheme_name="RU Fund One - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund", return_1y=18.0,
                return_3y=15.0, return_5y=14.0, expense_ratio=0.6, aum_cr=5000.0,
                fund_status="active",
            ),
            FundCache(
                scheme_code="RU-2", scheme_name="RU Fund Two - Direct Growth",
                category="Equity Scheme - Flexi Cap Fund", return_1y=12.0,
                return_3y=11.0, return_5y=10.0, expense_ratio=1.2, aum_cr=3000.0,
                fund_status="active",
            ),
        ])
        await db_session.commit()

        first = await funds_route._get_ranked_universe(db_session)
        assert funds_route._ranked_universe_cache["data"] is not None
        assert funds_route._ranked_universe_cache["ts"] > 0
        # A second call inside the TTL returns the identical cached object — the
        # expensive rank_funds_by_category runs once, not per request.
        second = await funds_route._get_ranked_universe(db_session)
        assert second is first
        # Explicit invalidation (used by the NAV-refresh scheduler) empties it.
        funds_route.clear_rank_caches()
        assert funds_route._ranked_universe_cache["data"] is None


class TestBenchmarkCategoryMapping:
    """The benchmark map keys were short labels ("large cap") but funds store
    full AMFI strings ("Equity Scheme - Large Cap Fund"), so nearly every fund
    fell through to the nifty_500 default. Inference must map them correctly.
    """
    def test_amfi_category_strings_map_to_correct_benchmark(self):
        from app.services.analysis.benchmark import get_benchmark_for_category as g
        assert g("Equity Scheme - Large Cap Fund") == "nifty_50"
        assert g("Equity Scheme - Mid Cap Fund") == "nifty_midcap_150"
        assert g("Equity Scheme - Small Cap Fund") == "nifty_smallcap_250"
        assert g("Equity Scheme - Large & Mid Cap Fund") == "nifty_largemidcap_250"
        assert g("Equity Scheme - Flexi Cap Fund") == "nifty_500"
        assert g("Equity Scheme - ELSS") == "nifty_500"
        assert g("Debt Scheme - Liquid Fund") == "crisil_liquid"
        assert g("Debt Scheme - Money Market Fund") == "crisil_liquid"
        assert g("Debt Scheme - Corporate Bond Fund") == "crisil_composite_bond"
        assert g("Debt Scheme - Banking and PSU Fund") == "crisil_composite_bond"
        assert g("Hybrid Scheme - Conservative Hybrid Fund") == "crisil_composite_bond"
        assert g("Hybrid Scheme - Balanced Advantage") == "nifty_50"

    def test_index_fund_codes_have_no_stale_placeholders(self):
        # The old table pointed at 404/wrong codes; the map must be non-empty
        # and every equity benchmark id must resolve to at least one code.
        from app.services.analysis.benchmark import INDEX_FUND_CODES
        for bid in ("nifty_50", "nifty_midcap_150", "nifty_smallcap_250",
                    "nifty_next_50", "sensex", "nifty_500"):
            assert INDEX_FUND_CODES.get(bid), bid


class TestBenchmarkDateAlignment:
    """Alpha/beta must be computed on date-aligned observations. The old route
    truncated both series to min(len) from the end, silently pairing mismatched
    trading calendars (funds skip market holidays) and collapsing beta ~0.
    """
    def test_date_alignment_recovers_true_beta_across_calendar_gaps(self):
        import numpy as np
        from datetime import date, timedelta
        from app.services.analysis.benchmark import (
            aligned_daily_returns, compute_alpha_beta, nav_values_oldest_first,
        )
        beta_true = 1.3
        rng = np.random.default_rng(42)
        # Benchmark: ~300 consecutive business days, oldest -> newest.
        bench = []
        d = date(2024, 1, 1)
        nav = 100.0
        while len(bench) < 300:
            if d.weekday() < 5:
                nav *= (1 + rng.normal(0.0004, 0.01))
                bench.append({"date": d.strftime("%d-%m-%Y"), "nav": round(nav, 4)})
            d += timedelta(days=1)
        base_nav = bench[0]["nav"]
        # Fund shares the SAME dates but skips ~1/13 (holidays). Its NAV is a
        # power-law transform of the benchmark so per-day log-returns scale by
        # beta_true exactly; date-aligned beta must recover ~1.3.
        fund = []
        for i, entry in enumerate(bench):
            if i % 13 == 7:
                continue
            ratio = entry["nav"] / base_nav
            fund.append({"date": entry["date"], "nav": round(100.0 * (ratio ** beta_true), 6)})
        bench_newest_first = list(reversed(bench))
        fund_newest_first = list(reversed(fund))

        fr, br, n_common = aligned_daily_returns(fund_newest_first, bench_newest_first)
        assert n_common == len(fund)          # intersection == fund's own dates
        aligned_beta = compute_alpha_beta(fr, br)["beta"]
        assert abs(aligned_beta - beta_true) < 0.15

        # Reproduce the OLD position-from-end alignment and show it is wrong.
        fv = np.array(nav_values_oldest_first(fund_newest_first))
        bv = np.array(nav_values_oldest_first(bench_newest_first))
        m = min(len(fv), len(bv))
        naive_fr = np.diff(fv[-m:]) / fv[-m:][:-1]
        naive_br = np.diff(bv[-m:]) / bv[-m:][:-1]
        naive_beta = compute_alpha_beta(naive_fr, naive_br)["beta"]
        assert abs(naive_beta - beta_true) > abs(aligned_beta - beta_true) + 0.2


class TestBenchmarkSyntheticMetricsUnavailable:
    """When no live index benchmark exists, the route must return HTTP 200 with
    metrics_available False (no synthetic-random-walk noise passed off as beta).
    """
    async def test_synthetic_benchmark_reports_metrics_unavailable(self, async_client, db_session):
        db_session.add(FundCache(
            scheme_code="SYNTH-1", scheme_name="Synth Flexi Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund",   # -> nifty_500, no seeded index fund
            historical_nav=_rising_nav_newest_first(n_days=400, jitter=0.01),
            fund_status="active",
        ))
        await db_session.commit()
        resp = await async_client.get("/api/funds/SYNTH-1/benchmark-comparison")
        assert resp.status_code == 200
        data = resp.json()
        assert data["metrics_available"] is False
        assert data["alpha"] is None and data["beta"] is None
        assert data["benchmark_name"]         # benchmark is still named
        assert data.get("metrics_note")       # explains why metrics are absent
