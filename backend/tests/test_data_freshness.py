import inspect
from datetime import datetime, timedelta

import pytest
import requests
from sqlalchemy import select

from app.models.models import DataRefreshRun, FundCache
from app.services.data_sources.amfi_bulk_nav import (
    _parse_amfi_nav_text,
    bulk_update_navs,
)
from app.services.data_sources.metadata_enrichment import (
    MetadataEnrichmentService,
)


pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_amfi_parser_preserves_section_and_amc_identity():
    parsed = _parse_amfi_nav_text(
        """
Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

Example Mutual Fund

100001;INF000000001;;Example Flexi Cap Fund - Direct Growth;123.45;15-Jul-2026

Close Ended Schemes(Debt Scheme - Fixed Maturity Plans)

Example Mutual Fund

100002;INF000000002;;Example FMP;10.00;15-Jul-2026
"""
    )

    assert parsed["100001"]["amc"] == "Example Mutual Fund"
    assert parsed["100001"]["amfi_scheme_type"] == "Open Ended Schemes"
    assert parsed["100001"]["amfi_category"] == "Equity Scheme - Flexi Cap Fund"
    assert parsed["100002"]["amfi_scheme_type"] == "Close Ended Schemes"


async def test_amfi_feed_failure_is_cached(monkeypatch):
    from app.services.data_sources import amfi_bulk_nav

    calls = 0

    def failed_get(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(amfi_bulk_nav, "_feed_cache", {})
    monkeypatch.setattr(amfi_bulk_nav, "_feed_cache_at", 0.0)
    monkeypatch.setattr(amfi_bulk_nav, "_feed_failure_at", 0.0)
    monkeypatch.setattr(amfi_bulk_nav.requests, "get", failed_get)

    assert amfi_bulk_nav.fetch_amfi_nav_all(cache_ttl_seconds=900) == {}
    assert amfi_bulk_nav.fetch_amfi_nav_all(cache_ttl_seconds=900) == {}
    assert calls == len(amfi_bulk_nav.AMFI_NAV_URLS)


async def test_bulk_update_uses_official_dates_and_never_rolls_back_newer_nav(
    db_session,
    monkeypatch,
):
    db_session.add_all([
        FundCache(
            scheme_code="100001",
            scheme_name="Already Newer",
            latest_nav=110,
            nav_date=datetime(2026, 7, 16),
        ),
        FundCache(
            scheme_code="100002",
            scheme_name="Needs Update",
            latest_nav=90,
            nav_date=datetime(2026, 7, 14),
            last_refreshed=datetime(2026, 1, 1),
        ),
        FundCache(
            scheme_code="100003",
            scheme_name="Missing NAV",
        ),
    ])
    await db_session.commit()

    async def fake_feed(cache_ttl_seconds=0):
        return {
            "100001": {"nav": 100, "date": datetime(2026, 7, 15), "scheme_name": "A", "isin": None},
            "100002": {"nav": 101, "date": datetime(2026, 7, 15), "scheme_name": "B", "isin": None},
            "100003": {"nav": 102, "date": datetime(2026, 7, 15), "scheme_name": "C", "isin": None},
        }

    monkeypatch.setattr(
        "app.services.data_sources.amfi_bulk_nav.load_amfi_nav_all",
        fake_feed,
    )

    result = await bulk_update_navs(db_session, source="test")

    assert result["status"] == "success"
    assert result["matched"] == 3
    assert result["updated"] == 2
    assert result["skipped_newer"] == 1

    funds = {
        fund.scheme_code: fund
        for fund in (
            await db_session.execute(
                select(FundCache).order_by(FundCache.scheme_code)
            )
        ).scalars()
    }
    assert funds["100001"].latest_nav == 110
    assert funds["100001"].nav_date == datetime(2026, 7, 16)
    assert funds["100002"].latest_nav == 101
    assert funds["100002"].nav_date == datetime(2026, 7, 15)
    assert funds["100002"].last_refreshed == datetime(2026, 1, 1)
    assert funds["100003"].latest_nav == 102

    run = (
        await db_session.execute(
            select(DataRefreshRun).order_by(DataRefreshRun.id.desc()).limit(1)
        )
    ).scalar_one()
    assert run.status == "success"
    assert run.official_nav_date == datetime(2026, 7, 15)
    assert run.funds_updated == 2


async def test_data_freshness_compares_each_scheme_with_official_amfi(
    async_client,
    db_session,
    monkeypatch,
):
    db_session.add_all([
        FundCache(
            scheme_code="200001",
            scheme_name="Aligned",
            latest_nav=100,
            nav_date=datetime(2026, 7, 15),
        ),
        FundCache(
            scheme_code="200002",
            scheme_name="Stale",
            latest_nav=90,
            nav_date=datetime(2026, 7, 14),
        ),
        FundCache(
            scheme_code="200003",
            scheme_name="Mismatch",
            latest_nav=99,
            nav_date=datetime(2026, 7, 15),
        ),
        FundCache(
            scheme_code="LEGACY",
            scheme_name="Legacy Closed Fund",
            latest_nav=10,
            nav_date=datetime(2020, 1, 1),
        ),
    ])
    await db_session.commit()

    async def fake_feed(cache_ttl_seconds=0):
        return {
            "200001": {"nav": 100, "date": datetime(2026, 7, 15), "scheme_name": "A", "isin": None},
            "200002": {"nav": 95, "date": datetime(2026, 7, 15), "scheme_name": "B", "isin": None},
            "200003": {"nav": 100, "date": datetime(2026, 7, 15), "scheme_name": "C", "isin": None},
        }

    monkeypatch.setattr(
        "app.services.data_sources.amfi_bulk_nav.load_amfi_nav_all",
        fake_feed,
    )

    response = await async_client.get("/api/funds/data-freshness")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "stale"
    assert data["official_feed"]["latest_nav_date"] == "2026-07-15"
    assert data["nav_coverage"]["tracked_in_official_feed"] == 3
    assert data["nav_coverage"]["aligned"] == 1
    assert data["nav_coverage"]["stale"] == 1
    assert data["nav_coverage"]["same_date_nav_mismatch"] == 1
    assert data["nav_coverage"]["not_in_official_feed"] == 1
    assert data["nav_coverage"]["lag_days"] == {"1": 1}
    assert data["schedule"]["timezone"] == "Asia/Kolkata"


async def test_bulk_nav_refresh_requires_admin(async_client):
    response = await async_client.post("/api/funds/bulk-nav-refresh")
    assert response.status_code == 403


async def test_fix_risk_metrics_requires_admin(async_client):
    response = await async_client.post("/api/funds/admin/fix-risk-metrics")
    assert response.status_code == 403


async def test_admin_metadata_upsert_requires_source_identity_and_records_provenance(
    async_client,
    db_session,
    monkeypatch,
):
    from app.api.routes import funds as funds_routes

    monkeypatch.setattr(funds_routes, "_ADMIN_SECRET", "test-admin-secret")
    fund = FundCache(
        scheme_code="350001",
        scheme_name="Verified Source Fund",
    )
    db_session.add(fund)
    await db_session.commit()
    headers = {"X-Admin-Secret": "test-admin-secret"}

    missing_source = await async_client.post(
        "/api/funds/admin/upsert-metadata",
        headers=headers,
        json={"updates": []},
    )
    assert missing_source.status_code == 400

    wrong_field = await async_client.post(
        "/api/funds/admin/upsert-metadata",
        headers=headers,
        json={
            "source": "mfdata_exact",
            "as_of": "2026-07-16",
            "updates": [{
                "scheme_code": "350001",
                "source_scheme_code": "350001",
                "return_1y": 12,
            }],
        },
    )
    assert wrong_field.status_code == 400

    response = await async_client.post(
        "/api/funds/admin/upsert-metadata",
        headers=headers,
        json={
            "source": "mfdata_exact",
            "as_of": "2026-07-16",
            "updates": [{
                "scheme_code": "350001",
                "source_scheme_code": "350001",
                "aum_cr": 1000,
                "expense_ratio": 0.5,
            }],
        },
    )

    assert response.status_code == 200
    await db_session.refresh(fund)
    assert fund.aum_cr == 1000
    assert fund.expense_ratio == 0.5
    assert fund.metadata_provenance["aum_cr"]["source"] == "mfdata_exact"


async def test_data_freshness_reports_ahead_without_calling_it_stale(
    async_client,
    db_session,
    monkeypatch,
):
    db_session.add(FundCache(
        scheme_code="300001",
        scheme_name="Ahead",
        latest_nav=101,
        nav_date=datetime(2026, 7, 16),
    ))
    await db_session.commit()

    async def fake_feed(cache_ttl_seconds=0):
        return {
            "300001": {
                "nav": 100,
                "date": datetime(2026, 7, 15),
                "scheme_name": "Ahead",
                "isin": None,
            },
        }

    monkeypatch.setattr(
        "app.services.data_sources.amfi_bulk_nav.load_amfi_nav_all",
        fake_feed,
    )

    response = await async_client.get("/api/funds/data-freshness")

    assert response.status_code == 200
    assert response.json()["status"] == "ahead"
    assert response.json()["nav_coverage"]["ahead_of_feed"] == 1


async def test_data_freshness_separates_current_open_and_historical_metadata(
    async_client,
    db_session,
    monkeypatch,
):
    db_session.add_all([
        FundCache(
            scheme_code="400001",
            scheme_name="Current Open",
            latest_nav=100,
            nav_date=datetime(2026, 7, 15),
            category="flexi_cap",
            return_1y=10,
            aum_cr=1000,
            expense_ratio=0.5,
            sharpe_ratio=1.1,
            metadata_provenance={
                field: {"status": "verified", "source": "test"}
                for field in (
                    "category",
                    "return_1y",
                    "aum_cr",
                    "expense_ratio",
                    "sharpe_ratio",
                )
            },
        ),
        FundCache(
            scheme_code="400002",
            scheme_name="Current Closed",
            latest_nav=10,
            nav_date=datetime(2026, 7, 15),
        ),
        FundCache(
            scheme_code="HISTORICAL",
            scheme_name="Historical",
            latest_nav=10,
            nav_date=datetime(2020, 1, 1),
        ),
    ])
    await db_session.commit()

    async def fake_feed(cache_ttl_seconds=0):
        return {
            "400001": {
                "nav": 100,
                "date": datetime(2026, 7, 15),
                "scheme_name": "Current Open",
                "isin": None,
                "amfi_scheme_type": "Open Ended Schemes",
                "amfi_category": "Equity Scheme - Flexi Cap Fund",
            },
            "400002": {
                "nav": 10,
                "date": datetime(2026, 7, 15),
                "scheme_name": "Current Closed",
                "isin": None,
                "amfi_scheme_type": "Close Ended Schemes",
                "amfi_category": "Debt Scheme - Fixed Maturity Plans",
            },
        }

    monkeypatch.setattr(
        "app.services.data_sources.amfi_bulk_nav.load_amfi_nav_all",
        fake_feed,
    )

    response = await async_client.get("/api/funds/data-freshness")

    assert response.status_code == 200
    data = response.json()
    assert data["data_quality"]["scope"] == "current_open_amfi"
    assert data["data_quality"]["total_funds"] == 1
    assert data["data_quality"]["completeness_pct"] == 100
    assert data["metadata_scopes"]["current_amfi"]["total"] == 2
    assert data["metadata_scopes"]["current_open_amfi"]["total"] == 1
    assert data["metadata_scopes"]["current_close_or_interval_amfi"]["total"] == 1
    assert data["metadata_scopes"]["historical_not_in_current_amfi"]["total"] == 1
    assert (
        data["metadata_scopes"]["current_open_amfi"][
            "verified_completeness_pct"
        ]
        == 100
    )


async def test_metadata_enrichment_selects_fresh_rows_missing_returns(
    db_session,
    monkeypatch,
):
    fund = FundCache(
        scheme_code="500001",
        scheme_name="Exact Fund - Direct Plan - Growth",
        latest_nav=120,
        nav_date=datetime(2026, 7, 15),
        last_refreshed=datetime.utcnow(),
        amfi_last_seen_at=datetime(2026, 7, 16),
        fund_status="active",
    )
    db_session.add(fund)
    await db_session.commit()

    latest = datetime(2026, 7, 15)
    nav_data = [
        {
            "date": (latest - timedelta(days=day)).strftime("%d-%m-%Y"),
            "nav": str(120 - day * 0.05),
        }
        for day in range(401)
    ]
    service = MetadataEnrichmentService(db_session)

    async def fake_details(code):
        assert code == "500001"
        return {
            "status": "SUCCESS",
            "meta": {
                "scheme_code": 500001,
                "scheme_name": fund.scheme_name,
                "scheme_category": "Equity Scheme - Flexi Cap Fund",
                "scheme_type": "Open Ended Schemes",
                "fund_house": "Example Mutual Fund",
            },
            "data": nav_data,
        }

    async def mfdata_unavailable():
        return False

    monkeypatch.setattr(service._mfapi, "get_fund_details", fake_details)
    monkeypatch.setattr(service, "_mfdata_is_available", mfdata_unavailable)

    result = await service.enrich_batch(
        limit=1,
        current_feed={
            "500001": {
                "date": latest,
                "nav": 120,
                "amfi_scheme_type": "Open Ended Schemes",
            }
        },
    )

    await db_session.refresh(fund)
    assert result["processed"] == 1
    assert result["updated"] == 1
    assert fund.return_1y is not None
    assert fund.sharpe_ratio is not None
    assert fund.historical_nav
    assert fund.metadata_provenance["return_1y"]["status"] == "verified"
    assert fund.metadata_provenance["_mfdata"]["status"] == "source_unavailable"


async def test_metadata_enrichment_marks_short_history_not_applicable_yet(
    db_session,
    monkeypatch,
):
    fund = FundCache(
        scheme_code="500002",
        scheme_name="New Fund - Direct Plan - Growth",
        latest_nav=11,
        nav_date=datetime(2026, 7, 15),
        amfi_last_seen_at=datetime(2026, 7, 16),
        fund_status="active",
    )
    db_session.add(fund)
    await db_session.commit()

    latest = datetime(2026, 7, 15)
    service = MetadataEnrichmentService(db_session)

    async def fake_details(_code):
        return {
            "status": "SUCCESS",
            "meta": {
                "scheme_code": 500002,
                "scheme_category": "Equity Scheme - Flexi Cap Fund",
            },
            "data": [
                {
                    "date": (latest - timedelta(days=day)).strftime("%d-%m-%Y"),
                    "nav": str(11 - day * 0.005),
                }
                for day in range(100)
            ],
        }

    async def mfdata_unavailable():
        return False

    monkeypatch.setattr(service._mfapi, "get_fund_details", fake_details)
    monkeypatch.setattr(service, "_mfdata_is_available", mfdata_unavailable)

    await service.enrich_batch(
        limit=1,
        current_feed={
            "500002": {
                "date": latest,
                "nav": 11,
                "amfi_scheme_type": "Open Ended Schemes",
            }
        },
    )

    await db_session.refresh(fund)
    assert fund.return_1y is None
    assert (
        fund.metadata_provenance["return_1y"]["status"]
        == "not_applicable_yet"
    )


async def test_metadata_enrichment_rejects_malformed_bounded_provider_text(
    db_session,
    monkeypatch,
):
    fund = FundCache(
        scheme_code="500003",
        scheme_name="Example Gilt Fund - Direct Plan - Growth",
        latest_nav=20,
        nav_date=datetime(2026, 7, 15),
        amfi_last_seen_at=datetime(2026, 7, 16),
        fund_status="active",
    )
    db_session.add(fund)
    await db_session.commit()

    latest = datetime(2026, 7, 15)
    service = MetadataEnrichmentService(db_session)

    async def fake_details(_code):
        return {
            "status": "SUCCESS",
            "meta": {
                "scheme_code": 500003,
                "fund_house": "Example Mutual Fund",
                "scheme_type": (
                    "500003;INF000000001;-;EXAMPLE GILT FUND - Direct Plan"
                ),
                "scheme_category": "Debt Scheme - Gilt Fund",
            },
            "data": [
                {
                    "date": (latest - timedelta(days=day)).strftime("%d-%m-%Y"),
                    "nav": str(20 - day * 0.01),
                }
                for day in range(401)
            ],
        }

    async def mfdata_unavailable():
        return False

    monkeypatch.setattr(service._mfapi, "get_fund_details", fake_details)
    monkeypatch.setattr(service, "_mfdata_is_available", mfdata_unavailable)

    result = await service.enrich_batch(
        limit=1,
        current_feed={
            "500003": {
                "date": latest,
                "nav": 20,
                "amfi_scheme_type": "Open Ended Schemes",
            }
        },
    )

    await db_session.refresh(fund)
    assert result["status"] == "success"
    assert result["updated"] == 1
    assert fund.scheme_type is None
    assert fund.category == "Debt Scheme - Gilt Fund"
    assert fund.return_1y is not None
    assert (
        fund.metadata_provenance["scheme_type"]["status"]
        == "invalid_provider_value"
    )


async def test_metadata_enrichment_rejects_stale_exact_code_history(
    db_session,
    monkeypatch,
):
    fund = FundCache(
        scheme_code="500004",
        scheme_name="Current Fund - Direct Plan - Growth",
        latest_nav=30,
        nav_date=datetime(2026, 7, 15),
        amfi_last_seen_at=datetime(2026, 7, 16),
        fund_status="active",
    )
    db_session.add(fund)
    await db_session.commit()

    service = MetadataEnrichmentService(db_session)

    async def fake_details(_code):
        stale_latest = datetime(2018, 5, 25)
        return {
            "status": "SUCCESS",
            "meta": {
                "scheme_code": 500004,
                "fund_house": "Example Mutual Fund",
                "scheme_type": "Open Ended Schemes",
                "scheme_category": "Equity Scheme - Flexi Cap Fund",
            },
            "data": [
                {
                    "date": (stale_latest - timedelta(days=day)).strftime(
                        "%d-%m-%Y"
                    ),
                    "nav": str(20 - day * 0.01),
                }
                for day in range(401)
            ],
        }

    async def mfdata_unavailable():
        return False

    monkeypatch.setattr(service._mfapi, "get_fund_details", fake_details)
    monkeypatch.setattr(service, "_mfdata_is_available", mfdata_unavailable)

    result = await service.enrich_batch(
        limit=1,
        current_feed={
            "500004": {
                "date": datetime(2026, 7, 15),
                "nav": 30,
                "amfi_scheme_type": "Open Ended Schemes",
            }
        },
    )

    await db_session.refresh(fund)
    assert result["status"] == "partial"
    assert result["updated"] == 0
    assert fund.scheme_type is None
    assert fund.category is None
    assert fund.return_1y is None
    assert fund.metadata_provenance["_mfapi"]["status"] == "stale_history"


async def test_scheduler_jobs_run_on_application_loop_in_ist():
    from app.services import scheduler as scheduler_module

    scheduler_module.stop_scheduler()
    try:
        scheduler_module.start_scheduler()
        jobs = {
            job.id: job
            for job in scheduler_module.scheduler.get_jobs()
        }

        assert inspect.iscoroutinefunction(jobs["daily_fund_refresh"].func)
        assert inspect.iscoroutinefunction(jobs["daily_tracker"].func)
        assert inspect.iscoroutinefunction(jobs["amfi_nav_sync"].func)
        assert str(jobs["daily_fund_refresh"].trigger.timezone) == "Asia/Kolkata"
        assert str(jobs["amfi_nav_sync"].trigger.timezone) == "Asia/Kolkata"
        assert str(jobs["weekly_portfolio_digest"].trigger.timezone) == "Asia/Kolkata"
    finally:
        scheduler_module.stop_scheduler()
