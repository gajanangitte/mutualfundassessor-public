import asyncio
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED

from app.core.config import get_settings
from app.core.database import async_session
from app.services.data_sources.aggregator import DataAggregator

logger = logging.getLogger(__name__)

scheduler: AsyncIOScheduler | None = None


def _get_scheduler_session():
    """Use the application's async session on the application's event loop."""
    return async_session


def _clear_ranking_caches() -> None:
    """Invalidate in-memory ranking caches after fund NAV/metadata changes so
    the next request re-ranks against fresh data instead of waiting out the TTL.
    """
    try:
        from app.api.routes.funds import clear_rank_caches
        clear_rank_caches()
    except Exception:
        logger.exception("Failed to clear ranked-universe cache")
    try:
        from app.services.ml.top_picks import _top_picks_cache
        _top_picks_cache.clear()
    except Exception:
        logger.exception("Failed to clear top-picks cache")


def _time_with_offset(hour: int, minute: int, offset_minutes: int) -> tuple[int, int]:
    total_minutes = (hour * 60 + minute + offset_minutes) % (24 * 60)
    return divmod(total_minutes, 60)


async def _async_refresh() -> None:
    """Async implementation of the daily refresh.
    
    Three phases:
    1. BULK NAV UPDATE — download AMFI NAVAll.txt (single HTTP request)
       Updates ALL ~5,000 tracked funds' NAVs instantly
    2. Refresh portfolio fund metadata (risk metrics, holdings)
    3. Refresh stale universe funds for scoring accuracy
    """
    logger.info("Starting daily fund data refresh")
    async with async_session() as session:
        try:
            # Phase 1: Bulk NAV update from AMFI (covers ALL funds in 1 request)
            from app.services.data_sources.amfi_bulk_nav import bulk_update_navs
            bulk_result = await bulk_update_navs(session, source="daily_fund_refresh")
            logger.info("Phase 1 (bulk NAV): %s", bulk_result)
        except Exception:
            logger.exception("Phase 1 (bulk NAV) failed — continuing with fund-by-fund")

        try:
            aggregator = DataAggregator(session)
            
            # Phase 2: Refresh user portfolio fund METADATA (risk metrics, holdings)
            # NAV is already updated from Phase 1, but metadata needs per-fund API calls
            results = await aggregator.refresh_all_portfolio_funds()
            logger.info("Phase 2 (portfolio metadata) done: %s", results)

            # Phase 3: enrich current AMFI schemes selected by missing fields.
            # This includes rows missing return_1y, which the old query excluded.
            from app.services.data_sources.metadata_enrichment import (
                MetadataEnrichmentService,
            )

            service = MetadataEnrichmentService(session)
            try:
                enrichment = await service.enrich_batch(
                    limit=250,
                    field="all",
                    include_mfdata=True,
                )
            finally:
                await service.close()
            logger.info("Phase 3 (exact metadata enrichment): %s", enrichment)

            # Fund NAVs + metadata changed — bust the ranking caches.
            _clear_ranking_caches()

        except Exception:
            logger.exception("Daily refresh job failed")


async def _async_tracker() -> None:
    """Async implementation of SIP tracking + snapshot."""
    from app.services.tracker import process_sip_installments, take_portfolio_snapshot
    logger.info("Starting daily SIP tracking & snapshot")
    async with async_session() as session:
        try:
            sip_result = await process_sip_installments(session)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("SIP processing failed")
            sip_result = {"created": 0, "skipped": 0}

        try:
            snap_result = await take_portfolio_snapshot(session)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Portfolio snapshot failed")
            snap_result = {}

        logger.info("Tracker done: sip=%s, snapshot=%s", sip_result, snap_result)


async def _async_startup_refresh() -> None:
    """Always reconcile tracked NAVs once after boot."""
    async with async_session() as session:
        try:
            logger.info("Startup refresh: running bulk NAV update...")
            from app.services.data_sources.amfi_bulk_nav import bulk_update_navs
            bulk_result = await bulk_update_navs(session, source="startup_refresh")
            logger.info("Startup bulk NAV: %s", bulk_result)

            _clear_ranking_caches()
        except Exception:
            logger.exception("Startup refresh failed")

    async with async_session() as session:
        try:
            from app.services.data_sources.metadata_enrichment import (
                MetadataEnrichmentService,
            )

            service = MetadataEnrichmentService(session)
            try:
                result = await service.enrich_batch(
                    limit=50,
                    field="all",
                    include_mfdata=False,
                )
            finally:
                await service.close()
            logger.info("Startup metadata catch-up: %s", result)
        except Exception:
            logger.exception("Startup metadata catch-up failed")


async def _async_nav_sync() -> None:
    """Run the lightweight post-publication AMFI NAV synchronization."""
    async with async_session() as session:
        from app.services.data_sources.amfi_bulk_nav import bulk_update_navs

        result = await bulk_update_navs(session, source="scheduled_nav_sync")
        logger.info("Scheduled AMFI NAV sync: %s", result)
        if result.get("status") in {"success", "partial"}:
            _clear_ranking_caches()


async def _async_check_watchlist_alerts() -> None:
    """Compare current NAVs against watchlist targets, trigger email alerts."""
    from app.models.models import WatchlistItem, FundCache, UserProfile
    from app.services.email_service import send_price_alert, is_email_enabled
    from sqlalchemy import select, and_

    if not is_email_enabled():
        logger.debug("Email not configured — skipping watchlist alert check")
        return

    logger.info("Starting watchlist alert check")
    async with async_session() as session:
        try:
            # Get all un-triggered alerts that have a target
            result = await session.execute(
                select(WatchlistItem).where(
                    and_(
                        WatchlistItem.target_nav.isnot(None),
                        WatchlistItem.is_triggered.is_(False),
                    )
                )
            )
            items = result.scalars().all()
            if not items:
                logger.info("No active watchlist alerts to check")
                return

            triggered = 0
            for item in items:
                # Get current NAV
                fund = await session.execute(
                    select(FundCache).where(FundCache.scheme_code == item.scheme_code)
                )
                fund = fund.scalar_one_or_none()
                if not fund or not fund.latest_nav:
                    continue

                current_nav = float(fund.latest_nav)
                target = float(item.target_nav)
                direction = item.alert_direction or "below"

                hit = (direction == "below" and current_nav <= target) or \
                      (direction == "above" and current_nav >= target)

                if hit:
                    from datetime import datetime
                    item.is_triggered = True
                    item.triggered_at = datetime.utcnow()

                    # Get user email
                    user = await session.execute(
                        select(UserProfile).where(UserProfile.id == item.user_id)
                    )
                    user = user.scalar_one_or_none()

                    if user and user.email:
                        if user.nav_alerts_enabled is not False:
                            sent = await send_price_alert(
                                to_email=user.email,
                                fund_name=item.scheme_name,
                                scheme_code=item.scheme_code,
                                direction=direction,
                                target_nav=target,
                                current_nav=current_nav,
                                nav_at_add=item.nav_at_add or current_nav,
                            )
                            item.email_sent = sent
                    triggered += 1

            await session.commit()
            logger.info("Watchlist alert check complete — %d alerts triggered", triggered)
        except Exception:
            logger.exception("Watchlist alert check failed")


async def _async_weekly_digest_job() -> None:
    sent = await _async_send_weekly_digests()
    logger.info("Weekly digest job complete — %d sent", sent)


async def _async_send_weekly_digests(
    session_factory=None,
    send_digest=None,
    now: datetime | None = None,
) -> int:
    from sqlalchemy import func, select
    from app.models.models import (
        PortfolioHolding,
        PortfolioSnapshot,
        UserProfile,
        WatchlistItem,
    )

    session_factory = session_factory or _get_scheduler_session()
    if session_factory is None:
        logger.warning("Weekly digest: no DB session available")
        return 0

    if send_digest is None:
        from app.services.email_service import send_weekly_digest
        send_digest = send_weekly_digest

    now = now or datetime.now(UTC).replace(tzinfo=None)
    today = now.date()
    sent_count = 0

    async with session_factory() as session:
        users_result = await session.execute(
            select(UserProfile).where(
                UserProfile.weekly_digest_enabled.is_(True),
                UserProfile.email.isnot(None),
                UserProfile.email != "",
            )
        )
        users = users_result.scalars().all()

        for user in users:
            if (
                user.last_digest_sent_at
                and now - user.last_digest_sent_at < timedelta(days=6)
            ):
                continue

            holdings_result = await session.execute(
                select(PortfolioHolding).where(
                    PortfolioHolding.user_id == user.id
                )
            )
            holdings = holdings_result.scalars().all()
            if not holdings:
                continue

            latest_result = await session.execute(
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.user_id == user.id)
                .order_by(PortfolioSnapshot.snapshot_date.desc())
                .limit(1)
            )
            latest = latest_result.scalar_one_or_none()

            baseline_result = await session.execute(
                select(PortfolioSnapshot)
                .where(
                    PortfolioSnapshot.user_id == user.id,
                    PortfolioSnapshot.snapshot_date <= today - timedelta(days=7),
                )
                .order_by(PortfolioSnapshot.snapshot_date.desc())
                .limit(1)
            )
            baseline = baseline_result.scalar_one_or_none()

            portfolio_value = (
                latest.total_current_value
                if latest
                else sum(
                    holding.current_value
                    if holding.current_value is not None
                    else holding.invested_amount
                    for holding in holdings
                )
            )
            total_invested = (
                latest.total_invested
                if latest
                else sum(holding.invested_amount for holding in holdings)
            )
            weekly_change_pct = 0.0
            if baseline and baseline.total_current_value:
                weekly_change_pct = (
                    (portfolio_value - baseline.total_current_value)
                    / baseline.total_current_value
                    * 100
                )

            alerts_result = await session.execute(
                select(func.count(WatchlistItem.id)).where(
                    WatchlistItem.user_id == user.id,
                    WatchlistItem.is_triggered.is_(True),
                    WatchlistItem.triggered_at >= now - timedelta(days=7),
                )
            )
            alerts_triggered = alerts_result.scalar() or 0

            previous_sent_at = user.last_digest_sent_at
            user.last_digest_sent_at = now
            try:
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception(
                    "Weekly digest delivery claim failed for user_id=%s",
                    user.id,
                )
                continue

            try:
                sent = await send_digest(
                    to_email=user.email,
                    user_name=user.display_name or "Investor",
                    portfolio_value=float(portfolio_value),
                    total_invested=float(total_invested),
                    weekly_change_pct=float(weekly_change_pct),
                    fund_count=len(holdings),
                    alerts_triggered=int(alerts_triggered),
                )
            except Exception:
                logger.exception("Weekly digest failed for user_id=%s", user.id)
                sent = False

            if sent:
                sent_count += 1
            else:
                user.last_digest_sent_at = previous_sent_at
                try:
                    await session.commit()
                except Exception:
                    await session.rollback()
                    logger.exception(
                        "Weekly digest delivery claim could not be released for user_id=%s",
                        user.id,
                    )

    return sent_count


async def _async_seed_popular() -> None:
    """Seed top Indian mutual funds into FundCache."""
    from app.api.routes.funds import POPULAR_FUNDS
    from app.models.models import FundCache
    from sqlalchemy import select, func

    session_factory = _get_scheduler_session()
    if session_factory is None:
        logger.warning("Seed popular: no DB session available")
        return

    async with session_factory() as session:
        try:
            existing = await session.execute(select(func.count(FundCache.scheme_code)))
            count = existing.scalar() or 0
            if count >= 200:
                logger.info("DB already has %d funds, skipping seed", count)
                return

            aggregator = DataAggregator(session)
            seeded = 0
            for code in POPULAR_FUNDS[:50]:
                check = await session.execute(
                    select(FundCache.scheme_code).where(FundCache.scheme_code == code)
                )
                if check.scalar_one_or_none():
                    continue
                try:
                    result = await aggregator.refresh_fund(code)
                    if result:
                        seeded += 1
                except Exception:
                    logger.debug("Seed failed for %s", code)
            logger.info("Phase 1: Seeded %d popular funds", seeded)

            # Phase 2: AMFI universe expansion
            try:
                from app.services.data_sources.amfi_universe import fetch_amfi_universe, get_seed_codes
                universe = await fetch_amfi_universe()
                result = await session.execute(select(FundCache.scheme_code))
                existing_codes = set(r[0] for r in result.fetchall())
                new_codes = get_seed_codes(universe, existing_codes)[:200]
                phase2 = 0
                for code in new_codes:
                    try:
                        await aggregator.refresh_fund(code)
                        phase2 += 1
                    except Exception:
                        pass
                    if phase2 % 20 == 0 and phase2 > 0:
                        await session.commit()
                await session.commit()
                logger.info("Phase 2: Seeded %d from AMFI universe", phase2)
            except Exception:
                logger.warning("AMFI universe expansion failed")
        except Exception as e:
            logger.warning("Seed popular failed: %s", str(e)[:100])


async def _async_universe_expansion() -> None:
    """Expand fund cache with AMFI universe for full-universe scoring.

    Fetches all ~2,500 Direct Growth schemes from AMFI and seeds any
    that aren't already in our cache. This ensures suggestions compare
    against the full universe, not just the popular 120 funds.
    """
    from app.services.data_sources.amfi_universe import fetch_amfi_universe, get_seed_codes
    from app.models.models import FundCache
    from sqlalchemy import select

    logger.info("Starting weekly AMFI universe expansion")
    async with async_session() as session:
        try:
            # Get current cached codes
            existing = await session.execute(select(FundCache.scheme_code))
            existing_codes = set(row[0] for row in existing.all())
            logger.info("Currently cached: %d funds", len(existing_codes))

            # Fetch full AMFI universe
            universe = await fetch_amfi_universe()
            seed_codes = get_seed_codes(universe, existing_codes)
            logger.info("AMFI universe: %d new funds to seed", len(seed_codes))

            if not seed_codes:
                logger.info("No new funds to add — universe is complete")
                return

            # Seed in batches of 50 to avoid overwhelming APIs
            aggregator = DataAggregator(session)
            total_seeded = 0
            batch_size = 50
            for i in range(0, min(len(seed_codes), 500), batch_size):
                batch = seed_codes[i:i + batch_size]
                for code in batch:
                    try:
                        await aggregator.refresh_fund(code, max_age_hours=168)  # 7-day TTL for universe
                        total_seeded += 1
                    except Exception:
                        continue
                await session.commit()
                logger.info("Universe expansion: batch %d/%d complete (%d seeded)",
                            i // batch_size + 1,
                            min(len(seed_codes), 500) // batch_size,
                            total_seeded)
                await asyncio.sleep(2)  # Rate limiting

            logger.info("Universe expansion complete: %d new funds (total: %d)",
                        total_seeded, len(existing_codes) + total_seeded)
        except Exception:
            logger.exception("Universe expansion failed")


def start_scheduler() -> None:
    """Initialize scheduler jobs on FastAPI's running asyncio loop."""
    global scheduler
    settings = get_settings()
    timezone = ZoneInfo(settings.SCHEDULER_TIMEZONE)
    event_loop = asyncio.get_running_loop()
    scheduler = AsyncIOScheduler(event_loop=event_loop, timezone=timezone)
    tracker_hour, tracker_minute = _time_with_offset(
        settings.DAILY_REFRESH_HOUR,
        settings.DAILY_REFRESH_MINUTE,
        30,
    )
    alerts_hour, alerts_minute = _time_with_offset(
        settings.DAILY_REFRESH_HOUR,
        settings.DAILY_REFRESH_MINUTE,
        60,
    )

    def _job_error_listener(event):
        if event.exception:
            logger.error(
                "Scheduler job %s crashed: %s",
                event.job_id,
                event.exception,
                exc_info=(
                    type(event.exception),
                    event.exception,
                    event.exception.__traceback__,
                ),
            )
        else:
            logger.warning("Scheduler job %s missed", event.job_id)

    scheduler.add_listener(_job_error_listener, EVENT_JOB_ERROR | EVENT_JOB_MISSED)

    scheduler.add_job(
        _async_refresh,
        trigger=CronTrigger(
            hour=settings.DAILY_REFRESH_HOUR,
            minute=settings.DAILY_REFRESH_MINUTE,
            timezone=timezone,
        ),
        id="daily_fund_refresh",
        name="Daily fund data refresh",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        _async_nav_sync,
        trigger=CronTrigger(
            hour=settings.AMFI_NAV_SYNC_HOUR,
            minute=settings.AMFI_NAV_SYNC_MINUTE,
            timezone=timezone,
        ),
        id="amfi_nav_sync",
        name="Official AMFI NAV synchronization",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    # SIP tracker + snapshot runs 30 min after refresh
    scheduler.add_job(
        _async_tracker,
        trigger=CronTrigger(
            hour=tracker_hour,
            minute=tracker_minute,
            timezone=timezone,
        ),
        id="daily_tracker",
        name="Daily SIP tracking & portfolio snapshot",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    # Always reconcile against AMFI after boot; the feed download is lightweight.
    scheduler.add_job(
        _async_startup_refresh,
        trigger="date",
        id="startup_refresh",
        name="Startup AMFI NAV reconciliation",
        replace_existing=True,
        run_date=datetime.now(timezone) + timedelta(minutes=2),
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    # Seed popular funds after 5 minutes (not immediately — let space start first)
    scheduler.add_job(
        _async_seed_popular,
        trigger="date",
        id="seed_popular",
        name="One-time popular fund seeding",
        replace_existing=True,
        run_date=datetime.now(timezone) + timedelta(minutes=5),
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    # Watchlist alert check — runs 1 hour after daily refresh
    scheduler.add_job(
        _async_check_watchlist_alerts,
        trigger=CronTrigger(
            hour=alerts_hour,
            minute=alerts_minute,
            timezone=timezone,
        ),
        id="watchlist_alerts",
        name="Watchlist alert checking & email notifications",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        _async_weekly_digest_job,
        trigger=CronTrigger(
            day_of_week="sun",
            hour=9,
            minute=0,
            timezone=timezone,
        ),
        id="weekly_portfolio_digest",
        name="Weekly opted-in portfolio digest",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    # Weekly universe expansion — seed more funds from AMFI to build full scoring universe
    scheduler.add_job(
        _async_universe_expansion,
        trigger=CronTrigger(
            day_of_week="sun",
            hour=3,
            minute=0,
            timezone=timezone,
        ),
        id="universe_expansion",
        name="Weekly AMFI universe expansion",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.start()
    logger.info(
        "Scheduler started in %s — NAV sync at %02d:%02d, daily refresh at %02d:%02d, tracker at %02d:%02d",
        settings.SCHEDULER_TIMEZONE,
        settings.AMFI_NAV_SYNC_HOUR,
        settings.AMFI_NAV_SYNC_MINUTE,
        settings.DAILY_REFRESH_HOUR,
        settings.DAILY_REFRESH_MINUTE,
        tracker_hour,
        tracker_minute,
    )


def stop_scheduler() -> None:
    """Shutdown the scheduler if running."""
    global scheduler
    if scheduler is not None:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
        scheduler = None
