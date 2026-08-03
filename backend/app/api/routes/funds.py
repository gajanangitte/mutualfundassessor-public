from fastapi import APIRouter, Depends, Query, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, nullslast
from datetime import datetime, timedelta
from app.core.config import get_settings
from app.core.database import get_db, async_session
from app.core.auth import get_current_user
from app.models.models import DataRefreshRun, FundCache
from app.models.schemas import (
    FundSearchResult,
    FundDetailResponse,
    FundRatingResponse,
    MetricRating,
    FundManagerAssessmentResponse,
)
from app.services.data_sources.aggregator import DataAggregator
from app.services.ai.engine import AIEngine
from app.services.analysis.performance import PerformanceCalculator
from app.services.analysis.units import (
    decimal_metrics_to_percent,
)
from app.services.analysis.benchmark import (
    get_benchmark_for_category,
    get_benchmark_data_for_fund_async,
    compute_alpha_beta,
    nav_values_oldest_first,
    aligned_daily_returns,
)
from app.services.ml.fund_scorer import score_fund
from slowapi import Limiter
from slowapi.util import get_remote_address
import logging
import os

logger = logging.getLogger(__name__)

_ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "")

def _check_admin(request: Request):
    """Verify admin access via X-Admin-Secret header."""
    if not _ADMIN_SECRET:
        raise HTTPException(403, "Admin operations disabled (no ADMIN_SECRET configured)")
    if request.headers.get("X-Admin-Secret") != _ADMIN_SECRET:
        raise HTTPException(403, "Forbidden — admin access required")

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


_search_cache = {}  # {query: (timestamp, results)}
_SEARCH_CACHE_TTL = 300  # 5 minutes

@limiter.limit("30/minute")
@router.get("/search", response_model=list[FundSearchResult])
async def search_funds(
    request: Request,
    q: str = Query(min_length=2, max_length=100, description="Search by fund name or AMC"),
    db: AsyncSession = Depends(get_db),
):
    import time
    cache_key = q.lower().strip()

    # Check in-memory cache
    if cache_key in _search_cache:
        ts, cached = _search_cache[cache_key]
        if time.time() - ts < _SEARCH_CACHE_TTL:
            return cached

    safe_q = q.replace('%', r'\%').replace('_', r'\_')

    # Split multi-word queries — each word must appear in name or AMC
    # e.g. "axis bluechip" matches "Axis Bluechip Fund" but not "Axis Small Cap"
    words = safe_q.strip().split()
    from sqlalchemy import and_
    if len(words) > 1:
        word_conditions = []
        for w in words:
            word_conditions.append(
                FundCache.scheme_name.ilike(f"%{w}%", escape='\\')
                | FundCache.amc.ilike(f"%{w}%", escape='\\')
            )
        name_filter = and_(*word_conditions)
    else:
        name_filter = (
            FundCache.scheme_name.ilike(f"%{safe_q}%", escape='\\')
            | FundCache.amc.ilike(f"%{safe_q}%", escape='\\')
        )

    result = await db.execute(
        select(
            FundCache.scheme_code, FundCache.scheme_name, FundCache.amc,
            FundCache.category, FundCache.latest_nav, FundCache.nav_date,
            FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
            FundCache.rating_value_research, FundCache.expense_ratio,
        ).where(
            name_filter
            & or_(
                FundCache.fund_status.is_(None),
                FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
            )
        ).limit(20)
    )
    funds = result.all()
    results = [FundSearchResult(
        scheme_code=f.scheme_code, scheme_name=f.scheme_name, amc=f.amc,
        category=f.category, latest_nav=f.latest_nav, nav_date=f.nav_date,
        return_1y=f.return_1y, return_3y=f.return_3y, return_5y=f.return_5y,
        rating_value_research=f.rating_value_research, expense_ratio=f.expense_ratio,
    ) for f in funds]

    # Cache for 5 minutes
    _search_cache[cache_key] = (time.time(), results)
    # Evict old entries
    if len(_search_cache) > 200:
        cutoff = time.time() - _SEARCH_CACHE_TTL
        expired = [k for k, (ts, _) in _search_cache.items() if ts < cutoff]
        for k in expired:
            del _search_cache[k]

    return results


@router.get("/list", response_model=list[FundSearchResult])
async def list_funds(
    category: str | None = Query(None, description="Filter by category"),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List cached funds, optionally filtered by category. Excludes discontinued funds."""
    stmt = select(
        FundCache.scheme_code, FundCache.scheme_name, FundCache.amc,
        FundCache.category, FundCache.latest_nav, FundCache.nav_date,
        FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
        FundCache.rating_value_research, FundCache.expense_ratio,
    ).where(
        or_(
            FundCache.fund_status.is_(None),
            FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
        )
    )
    if category:
        # Map clean display names to AMFI category patterns
        CAT_PATTERNS = {
            "Large Cap": "Large Cap Fund", "Mid Cap": "Mid Cap Fund",
            "Small Cap": "Small Cap Fund", "Flexi Cap": "Flexi Cap Fund",
            "Multi Cap": "Multi Cap Fund", "Large & Mid Cap": "Large & Mid Cap",
            "ELSS (Tax Saver)": "ELSS", "Value / Contra": "%Value%",
            "Focused": "Focused Fund", "Sectoral / Thematic": "Sectoral",
            "Dividend Yield": "Dividend Yield", "Index / Passive": "Index Fund%",
            "International / Global": "FoF Overseas",
            "Hybrid / Balanced": "Balanced%", "Multi Asset": "Multi Asset",
            "Aggressive Hybrid": "Aggressive Hybrid",
            "Arbitrage": "Arbitrage", "Equity Savings": "Equity Savings",
            "Debt — Liquid": "Liquid Fund", "Debt — Short Duration": "Short Duration",
            "Debt — Corporate Bond": "Corporate Bond",
            "Debt — Gilt": "Gilt Fund", "Debt — Money Market": "Money Market",
            "Gold / Silver / Commodity": "%Gold%",
        }
        pattern = CAT_PATTERNS.get(category, category)
        if "%" in pattern:
            stmt = stmt.where(FundCache.category.like(pattern))
        else:
            stmt = stmt.where(FundCache.category.contains(pattern))
    stmt = stmt.order_by(FundCache.scheme_name).limit(limit)
    result = await db.execute(stmt)
    funds = result.all()
    return [FundSearchResult(
        scheme_code=f.scheme_code, scheme_name=f.scheme_name, amc=f.amc,
        category=f.category, latest_nav=f.latest_nav, nav_date=f.nav_date,
        return_1y=f.return_1y, return_3y=f.return_3y, return_5y=f.return_5y,
        rating_value_research=f.rating_value_research, expense_ratio=f.expense_ratio,
    ) for f in funds]


@limiter.limit("10/minute")
@router.get("/search-live")
async def search_funds_live(
    request: Request,
    q: str = Query(min_length=2, max_length=100, description="Search funds via MFApi and cache"),
    db: AsyncSession = Depends(get_db),
):
    aggregator = DataAggregator(db)
    results = await aggregator.search_funds(q)
    return results


@router.get("/categories")
async def list_categories(db: AsyncSession = Depends(get_db)):
    """Return clean, user-friendly fund categories for filtering."""
    # Map raw AMFI categories to clean display names
    CLEAN_CATEGORIES = [
        "Large Cap", "Mid Cap", "Small Cap", "Flexi Cap", "Multi Cap",
        "Large & Mid Cap", "ELSS (Tax Saver)", "Value / Contra",
        "Focused", "Sectoral / Thematic", "Dividend Yield",
        "Index / Passive", "International / Global",
        "Hybrid / Balanced", "Multi Asset", "Aggressive Hybrid",
        "Arbitrage", "Equity Savings",
        "Debt — Liquid", "Debt — Short Duration", "Debt — Corporate Bond",
        "Debt — Gilt", "Debt — Money Market",
        "Gold / Silver / Commodity",
    ]
    return CLEAN_CATEGORIES


@router.get("/data-freshness")
async def data_freshness(db: AsyncSession = Depends(get_db)):
    """Compare every tracked NAV with the current official AMFI feed."""
    import math

    fund_rows_result = await db.execute(
        select(
            FundCache.scheme_code,
            FundCache.latest_nav,
            FundCache.nav_date,
            FundCache.category,
            FundCache.return_1y,
            FundCache.aum_cr,
            FundCache.expense_ratio,
            FundCache.sharpe_ratio,
            FundCache.metadata_provenance,
            FundCache.last_refreshed,
        )
    )
    fund_rows = fund_rows_result.all()

    from app.services.data_sources.amfi_bulk_nav import load_amfi_nav_all
    from app.services.data_sources.metadata_enrichment import core_metadata_counts

    official_navs = await load_amfi_nav_all(cache_ttl_seconds=900)
    nav_coverage = {
        "official_feed_available": bool(official_navs),
        "tracked_in_official_feed": 0,
        "aligned": 0,
        "stale": 0,
        "same_date_nav_mismatch": 0,
        "missing_nav": 0,
        "ahead_of_feed": 0,
        "not_in_official_feed": 0,
        "aligned_pct": 0,
        "lag_days": {},
    }
    official_latest = None
    production_latest = None
    status = "unknown"

    production_dates = [row.nav_date for row in fund_rows if row.nav_date]
    if production_dates:
        production_latest = max(production_dates)

    if official_navs:
        official_latest = max(item["date"] for item in official_navs.values())
        lag_days: dict[str, int] = {}

        for row in fund_rows:
            official = official_navs.get(row.scheme_code)
            if official is None:
                nav_coverage["not_in_official_feed"] += 1
                continue

            nav_coverage["tracked_in_official_feed"] += 1
            if row.nav_date is None or row.latest_nav is None:
                nav_coverage["missing_nav"] += 1
                continue

            production_date = row.nav_date.date()
            official_date = official["date"].date()
            if production_date < official_date:
                nav_coverage["stale"] += 1
                lag = str((official_date - production_date).days)
                lag_days[lag] = lag_days.get(lag, 0) + 1
            elif production_date > official_date:
                nav_coverage["ahead_of_feed"] += 1
            elif not math.isclose(
                float(row.latest_nav),
                float(official["nav"]),
                rel_tol=0,
                abs_tol=1e-6,
            ):
                nav_coverage["same_date_nav_mismatch"] += 1
            else:
                nav_coverage["aligned"] += 1

        nav_coverage["lag_days"] = lag_days
        matched = nav_coverage["tracked_in_official_feed"]
        nav_coverage["aligned_pct"] = (
            round(nav_coverage["aligned"] / matched * 100, 1) if matched else 0
        )
        has_stale_or_invalid_nav = (
            nav_coverage["stale"] > 0
            or nav_coverage["same_date_nav_mismatch"] > 0
            or nav_coverage["missing_nav"] > 0
        )
        if not matched:
            status = "unknown"
        elif has_stale_or_invalid_nav:
            status = "stale"
        elif nav_coverage["ahead_of_feed"] > 0:
            status = "ahead"
        else:
            status = "fresh"

    if official_navs:
        current_rows = [
            row for row in fund_rows if row.scheme_code in official_navs
        ]
        current_open_rows = [
            row
            for row in current_rows
            if str(
                official_navs[row.scheme_code].get("amfi_scheme_type") or ""
            ).lower().startswith("open ended")
        ]
        current_open_codes = {row.scheme_code for row in current_open_rows}
        current_close_interval_rows = [
            row
            for row in current_rows
            if row.scheme_code not in current_open_codes
        ]
        historical_rows = [
            row for row in fund_rows if row.scheme_code not in official_navs
        ]
    else:
        current_rows = list(fund_rows)
        current_open_rows = []
        current_close_interval_rows = []
        historical_rows = []

    current_metadata = core_metadata_counts(current_rows)
    current_open_metadata = core_metadata_counts(current_open_rows)
    current_close_interval_metadata = core_metadata_counts(
        current_close_interval_rows
    )
    historical_metadata = core_metadata_counts(historical_rows)
    quality_scope = current_open_metadata if current_open_rows else current_metadata
    quality_scope_name = (
        "current_open_amfi"
        if current_open_rows
        else "current_amfi"
        if official_navs
        else "all_tracked_feed_unavailable"
    )
    quality_total = quality_scope["total"]
    quality_missing = quality_scope["missing"]
    three_axis_denominator = quality_total * 3
    three_axis_missing = (
        quality_missing["aum_cr"]
        + quality_missing["expense_ratio"]
        + quality_missing["return_1y"]
    )
    completeness = (
        round(
            (three_axis_denominator - three_axis_missing)
            / three_axis_denominator
            * 100,
            1,
        )
        if three_axis_denominator
        else 0.0
    )
    refresh_dates = [row.last_refreshed for row in fund_rows if row.last_refreshed]
    latest = max(refresh_dates) if refresh_dates else None
    total = len(fund_rows)

    latest_run_result = await db.execute(
        select(DataRefreshRun)
        .where(DataRefreshRun.source != "metadata_enrichment")
        .order_by(DataRefreshRun.started_at.desc())
        .limit(1)
    )
    latest_run = latest_run_result.scalar_one_or_none()
    latest_metadata_run_result = await db.execute(
        select(DataRefreshRun)
        .where(DataRefreshRun.source == "metadata_enrichment")
        .order_by(DataRefreshRun.started_at.desc())
        .limit(1)
    )
    latest_metadata_run = latest_metadata_run_result.scalar_one_or_none()
    settings = get_settings()

    return {
        "last_updated": latest.isoformat() if latest else None,
        "hours_ago": round((datetime.utcnow() - latest).total_seconds() / 3600, 1) if latest else None,
        "total_funds": total,
        "status": status,
        "official_feed": {
            "latest_nav_date": official_latest.date().isoformat() if official_latest else None,
            "production_latest_nav_date": production_latest.date().isoformat() if production_latest else None,
            "checked_at": datetime.utcnow().isoformat(),
        },
        "nav_coverage": nav_coverage,
        "last_refresh_run": {
            "source": latest_run.source,
            "status": latest_run.status,
            "started_at": latest_run.started_at.isoformat(),
            "completed_at": latest_run.completed_at.isoformat() if latest_run.completed_at else None,
            "official_nav_date": latest_run.official_nav_date.date().isoformat()
            if latest_run.official_nav_date
            else None,
            "funds_matched": latest_run.funds_matched,
            "funds_updated": latest_run.funds_updated,
            "coverage_pct": latest_run.coverage_pct,
        } if latest_run else None,
        "last_metadata_run": {
            "status": latest_metadata_run.status,
            "started_at": latest_metadata_run.started_at.isoformat(),
            "completed_at": latest_metadata_run.completed_at.isoformat()
            if latest_metadata_run.completed_at
            else None,
            "funds_processed": latest_metadata_run.funds_matched,
            "funds_updated": latest_metadata_run.funds_updated,
            "coverage_pct": latest_metadata_run.coverage_pct,
            "details": latest_metadata_run.details,
        } if latest_metadata_run else None,
        "schedule": {
            "timezone": settings.SCHEDULER_TIMEZONE,
            "amfi_nav_sync": f"{settings.AMFI_NAV_SYNC_HOUR:02d}:{settings.AMFI_NAV_SYNC_MINUTE:02d}",
            "daily_metadata_refresh": f"{settings.DAILY_REFRESH_HOUR:02d}:{settings.DAILY_REFRESH_MINUTE:02d}",
        },
        "data_quality": {
            "scope": quality_scope_name,
            "total_funds": quality_total,
            "missing_aum": quality_missing["aum_cr"],
            "missing_expense_ratio": quality_missing["expense_ratio"],
            "missing_return_1y": quality_missing["return_1y"],
            "completeness_pct": completeness,
            "verified_completeness_pct": quality_scope[
                "verified_completeness_pct"
            ],
        },
        "metadata_scopes": {
            "current_amfi": current_metadata,
            "current_open_amfi": current_open_metadata,
            "current_close_or_interval_amfi": current_close_interval_metadata,
            "historical_not_in_current_amfi": historical_metadata,
        },
    }


@limiter.limit("2/hour")
@router.post("/bulk-nav-refresh")
async def bulk_nav_refresh(request: Request, db: AsyncSession = Depends(get_db)):
    """Bulk-update ALL fund NAVs from AMFI's official daily file.

    If the DB is empty, seeds Direct Growth funds first, then updates NAVs.
    Runs in background — returns immediately.
    """
    _check_admin(request)
    import asyncio
    from app.core.database import async_session as _session_factory

    async def _run_bulk():
        try:
            from app.services.data_sources.amfi_bulk_nav import bulk_update_navs, bulk_seed_from_amfi
            async with _session_factory() as session:
                # Check if DB is empty — seed first if needed
                from app.models.models import FundCache
                count_result = await session.execute(select(func.count(FundCache.scheme_code)))
                fund_count = count_result.scalar() or 0

                if fund_count < 100:
                    logger.info("DB has only %d funds — running bulk seed from AMFI first", fund_count)
                    seed_result = await bulk_seed_from_amfi(session)
                    logger.info("Bulk seed result: %s", seed_result)

                result = await bulk_update_navs(session, source="manual_api")
                logger.info("Bulk NAV refresh result: %s", result)
            _top_funds_cache.clear()
        except Exception as e:
            logger.error("Bulk NAV refresh failed: %s", e)

    asyncio.create_task(_run_bulk())
    return {"status": "started", "message": "Bulk seed + NAV refresh running in background. Check /data-freshness for results."}


@router.get("/screener")
async def fund_screener(
    request: Request,
    category: str = Query("", description="Filter by category"),
    min_return_1y: float = Query(None, description="Min 1Y return %"),
    max_expense_ratio: float = Query(None, description="Max expense ratio %"),
    min_aum: float = Query(None, description="Min AUM in Cr"),
    sort_by: str = Query("return_1y"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Screen funds with multiple filters."""
    query = select(
        FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
        FundCache.amc, FundCache.expense_ratio, FundCache.aum_cr,
        FundCache.sharpe_ratio, FundCache.fund_manager,
        FundCache.return_1y, FundCache.return_3y, FundCache.latest_nav,
        FundCache.max_drawdown, FundCache.risk_label,
    )

    # Exclude dead funds: must have NAV and NAV date within last 60 days
    query = query.where(
        FundCache.latest_nav.isnot(None),
        FundCache.latest_nav > 0,
        FundCache.nav_date.isnot(None),
        FundCache.nav_date >= datetime.utcnow() - timedelta(days=60),
    )

    if category:
        query = query.where(FundCache.category.ilike(f"%{category}%"))
    if max_expense_ratio is not None:
        query = query.where(FundCache.expense_ratio <= max_expense_ratio)
    if min_aum is not None:
        query = query.where(FundCache.aum_cr >= min_aum)
    if min_return_1y is not None:
        query = query.where(
            FundCache.return_1y.isnot(None),
            FundCache.return_1y >= min_return_1y,
        )

    # Order in SQL so the row cap keeps the most relevant funds. The old
    # unordered LIMIT sliced an arbitrary window, so the Python sort below only
    # reordered a random subset and could miss the genuine top funds.
    order_map = {
        "return_1y": nullslast(FundCache.return_1y.desc()),
        "return_3y": nullslast(FundCache.return_3y.desc()),
        "expense_ratio": nullslast(FundCache.expense_ratio.asc()),
        "aum": nullslast(FundCache.aum_cr.desc()),
        "sharpe": nullslast(FundCache.sharpe_ratio.desc()),
    }
    query = query.order_by(order_map.get(sort_by, order_map["return_1y"]))

    result = await db.execute(query.limit(2000))
    rows = result.all()

    # Post-filter on computed fields
    screened = []
    seen_names = set()
    for f in rows:
        # Deduplicate by scheme_name (some funds appear twice with same data)
        name_key = (f.scheme_name or "").strip().lower()
        if name_key in seen_names:
            continue
        seen_names.add(name_key)

        # Use DB-stored returns
        returns = {}
        if f.return_1y is not None:
            returns["1Y"] = round(f.return_1y, 2)
        if f.return_3y is not None:
            returns["3Y"] = round(f.return_3y, 2)

        if min_return_1y is not None and returns.get("1Y", -999) < min_return_1y:
            continue

        # Data completeness score — prefer funds with more data
        completeness = sum([
            bool(f.aum_cr and f.aum_cr > 0),
            bool(f.expense_ratio and f.expense_ratio > 0),
            bool(f.sharpe_ratio is not None),
            bool(returns.get("1Y")),
            bool(returns.get("3Y")),
        ])

        screened.append({
            "scheme_code": f.scheme_code,
            "scheme_name": f.scheme_name,
            "category": f.category,
            "amc": f.amc,
            "expense_ratio": f.expense_ratio,
            "aum_cr": f.aum_cr,
            "returns": returns,
            "sharpe_ratio": f.sharpe_ratio,
            "max_drawdown": round(f.max_drawdown, 1) if f.max_drawdown is not None else None,
            "risk_label": f.risk_label,
            "fund_manager": f.fund_manager,
            "_completeness": completeness,
        })

    # Sort — primary by chosen field, secondary by data completeness
    sort_map = {
        "return_1y": lambda x: (x["returns"].get("1Y", -999), x["_completeness"]),
        "return_3y": lambda x: (x["returns"].get("3Y", -999), x["_completeness"]),
        "expense_ratio": lambda x: (-(x.get("expense_ratio") or 99), x["_completeness"]),
        "aum": lambda x: (x.get("aum_cr") or 0, x["_completeness"]),
        "sharpe": lambda x: (x.get("sharpe_ratio") or 0, x["_completeness"]),
    }
    screened.sort(key=sort_map.get(sort_by, sort_map["return_1y"]), reverse=True)

    # Strip internal fields before returning
    for item in screened:
        item.pop("_completeness", None)

    return {"funds": screened[offset : offset + limit], "total_matches": len(screened), "filters_applied": {
        "category": category or "All", "min_return_1y": min_return_1y, "max_expense_ratio": max_expense_ratio, "min_aum": min_aum,
    }}


# Popular Indian mutual funds (scheme codes) for seeding
POPULAR_FUNDS = [
    # --- Large Cap (13 funds) ---
    "119551",  # SBI Blue Chip - Direct Growth
    "120503",  # Axis Bluechip - Direct Growth
    "118834",  # ICICI Pru Bluechip - Direct Growth
    "120587",  # Kotak Bluechip - Direct Growth
    "118825",  # HDFC Top 100 - Direct Growth
    "119028",  # Mirae Asset Large Cap - Direct Growth
    "100356",  # HDFC Large Cap - Regular Growth
    "119598",  # SBI Large Cap - Regular Growth
    "118989",  # HDFC Mid Cap - Direct Growth (kept for compatibility)
    "105374",  # UTI Mastershare - Regular Growth
    "100311",  # Aditya Birla Frontline Equity - Regular
    "119775",  # Canara Robeco Bluechip - Direct Growth
    "106235",  # Nippon India Large Cap - Direct Growth

    # --- Mid Cap (10 funds) ---
    "147578",  # Kotak Emerging Equity - Direct Growth
    "135781",  # Axis Midcap - Direct Growth
    "120505",  # SBI Magnum Midcap - Direct Growth
    "122639",  # HDFC Mid-Cap Opportunities - Direct Growth
    "135782",  # Axis Midcap - Regular Growth
    "125354",  # DSP Midcap - Direct Growth
    "117012",  # Kotak Midcap - Regular Growth
    "129047",  # Motilal Oswal Midcap - Direct Growth
    "125497",  # Invesco Midcap - Direct Growth
    "119093",  # Edelweiss Midcap - Direct Growth

    # --- Small Cap (8 funds) ---
    "144525",  # SBI Small Cap - Direct Growth
    "149470",  # Nippon Small Cap - Direct Growth
    "120847",  # Axis Small Cap - Direct Growth
    "130503",  # Kotak Small Cap - Direct Growth
    "133324",  # HDFC Small Cap - Direct Growth
    "143539",  # DSP Small Cap - Direct Growth
    "134263",  # Canara Robeco Small Cap - Direct Growth
    "116725",  # Bandhan Small Cap - Direct Growth

    # --- Flexi Cap / Multi Cap (8 funds) ---
    "118550",  # Parag Parikh Flexi Cap - Direct Growth
    "119062",  # Quant Active - Direct Growth
    "120506",  # SBI Flexi Cap - Direct Growth
    "145552",  # UTI Flexi Cap - Direct Growth
    "149366",  # HDFC Multi Cap - Growth
    "143537",  # PGIM Flexi Cap - Direct Growth
    "112400",  # Kotak Flexi Cap - Direct Growth
    "127042",  # Canara Robeco Flexi Cap - Direct Growth

    # --- Large & Mid Cap (6 funds) ---
    "108466",  # SBI Large & Mid Cap - Direct Growth
    "104963",  # Mirae Asset Emerging Bluechip - Direct Growth
    "120716",  # Kotak Large & Midcap - Direct Growth
    "101141",  # Tata Large & Midcap - Regular Growth
    "103249",  # Canara Robeco Emerging Equities - Regular
    "101785",  # DSP Equity Opportunities - Regular Growth

    # --- ELSS Tax Saver (8 funds) ---
    "140330",  # Quant Tax Plan - Direct Growth
    "114470",  # Mirae Asset Tax Saver - Direct Growth
    "103504",  # Axis Long Term Equity (ELSS) - Regular Growth
    "106523",  # DSP Tax Saver - Direct Growth
    "105291",  # Motilal Oswal ELSS - Regular Growth
    "118835",  # ICICI Pru Long Term Equity - Direct Growth
    "121938",  # SBI Long Term Equity - Direct Growth
    "100188",  # Canara Robeco ELSS - Regular Growth

    # --- Index / Passive (8 funds) ---
    "152100",  # UTI Nifty 50 Index - Direct Growth
    "152797",  # HDFC Nifty 50 Index - Direct Growth
    "150490",  # Nippon India Nifty 50 Index - Direct Growth
    "152178",  # ICICI Pru Nifty 50 Index - Direct Growth
    "152238",  # Motilal Oswal Nifty 50 Index - Direct Growth
    "148747",  # Motilal Oswal Nasdaq 100 FoF - Direct Growth
    "150492",  # Nippon India Nifty Next 50 Index - Direct Growth

    # --- Sectoral / Thematic (6 funds) ---
    "135783",  # ICICI Pru Technology - Direct Growth
    "144526",  # SBI PSU Fund - Direct Growth
    "143538",  # Quant Infrastructure - Direct Growth
    "143540",  # Nippon India Pharma - Direct Growth
    "145553",  # ICICI Pru Banking & Financial Services - Direct Growth
    "135784",  # Aditya Birla Digital India - Direct Growth

    # --- Value / Contra (4 funds) ---
    "120714",  # SBI Contra - Direct Growth
    "102885",  # Invesco India Contra - Regular Growth
    "108464",  # ICICI Pru Value Discovery - Direct Growth
    "118826",  # Tata Equity PE - Direct Growth

    # --- Hybrid / Balanced Advantage (7 funds) ---
    "118828",  # ICICI Pru Balanced Advantage - Direct Growth
    "118827",  # HDFC Balanced Advantage - Direct Growth
    "130502",  # Kotak Balanced Advantage - Direct Growth
    "143536",  # SBI Balanced Advantage - Direct Growth
    "112323",  # HDFC Short Term Debt - Direct Growth
    "133325",  # HDFC Aggressive Hybrid - Direct Growth
    "120715",  # SBI Equity Hybrid - Direct Growth

    # --- Debt / Short Duration / Liquid (14 funds) ---
    "118830",  # HDFC Short Term Debt - Direct Growth
    "118831",  # ICICI Pru Short Term - Direct Growth
    "119068",  # Axis Short Term - Direct Growth
    "118829",  # SBI Short Term Debt - Direct Growth
    "118832",  # HDFC Corporate Bond - Direct Growth
    "118833",  # ICICI Pru Corporate Bond - Direct Growth
    "120717",  # Kotak Corporate Bond - Direct Growth
    "143541",  # HDFC Gilt - Direct Growth
    "119069",  # Axis Banking & PSU Debt - Direct Growth
    "118836",  # HDFC Liquid - Direct Growth
    "119070",  # Axis Liquid - Direct Growth
    "119071",  # SBI Liquid - Direct Growth
    "120718",  # Kotak Liquid - Direct Growth
    "118837",  # ICICI Pru Liquid - Direct Growth

    # --- Gold / Commodity (3 funds) ---
    "120837",  # SBI Gold Fund - Direct Growth
    "100474",  # HDFC Gold Fund - Regular Growth
    "148748",  # Nippon India Gold ETF FoF - Direct Growth

    # --- International / Global (5 funds) ---
    "149041",  # PGIM India Global Equity Opp - Direct Growth
    "148128",  # Motilal Oswal S&P 500 Index Fund - Direct Growth
    "146130",  # Franklin India Feeder - US Opportunities - Direct Growth
    "145163",  # Edelweiss Greater China Equity Off-shore - Direct Growth
    "148749",  # DSP Global Innovation FoF - Direct Growth

    # --- Multi Asset (3 funds) ---
    "118838",  # ICICI Pru Multi Asset - Direct Growth
    "145554",  # HDFC Multi Asset - Direct Growth
    "120719",  # Quant Multi Asset - Direct Growth

    # --- Focused / Concentrated (5 funds) ---
    "118839",  # SBI Focused Equity - Direct Growth
    "120720",  # Axis Focused 25 - Direct Growth
    "130504",  # Mirae Asset Focused - Direct Growth
    "119072",  # ICICI Pru Focused Equity - Direct Growth
    "145555",  # HDFC Focused 30 - Direct Growth

    # --- Dividend Yield (3 funds) ---
    "112401",  # ICICI Pru Dividend Yield Equity - Direct Growth
    "120721",  # UTI Dividend Yield - Direct Growth
    "143542",  # HDFC Dividend Yield - Direct Growth

    # --- Aggressive Hybrid (4 funds) ---
    "118840",  # SBI Equity Hybrid - Direct Growth
    "130505",  # Canara Robeco Equity Hybrid - Direct Growth
    "119073",  # Mirae Asset Hybrid Equity - Direct Growth
    "143543",  # Quant Absolute - Direct Growth

    # --- Dynamic Bond / Medium Duration (4 funds) ---
    "118841",  # ICICI Pru All Seasons Bond - Direct Growth
    "119074",  # Kotak Dynamic Bond - Direct Growth
    "120722",  # SBI Dynamic Bond - Direct Growth
    "143544",  # HDFC Dynamic Debt - Direct Growth

    # --- Overnight / Ultra Short (3 funds) ---
    "149042",  # HDFC Overnight - Direct Growth
    "149043",  # ICICI Pru Overnight - Direct Growth
    "149044",  # SBI Overnight - Direct Growth
]


@router.post("/seed-popular")
@limiter.limit("2/hour")
async def seed_popular_funds(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Seed the database with popular Indian mutual funds. Admin only."""
    _check_admin(request)
    # Check how many we already have
    existing = await db.execute(select(func.count(FundCache.scheme_code)))
    count = existing.scalar() or 0

    aggregator = DataAggregator(db)
    seeded = 0
    errors = 0
    for code in POPULAR_FUNDS:
        # Skip if already cached
        check = await db.execute(select(FundCache.scheme_code).where(FundCache.scheme_code == code))
        if check.scalar_one_or_none():
            continue
        try:
            result = await aggregator.refresh_fund(code, lightweight=True)
            if result:
                seeded += 1
        except Exception:
            errors += 1
            logger.warning("Failed to seed fund %s", code)

    return {
        "seeded": seeded,
        "errors": errors,
        "total_before": count,
        "total_after": count + seeded,
        "message": f"Seeded {seeded} new funds. DB now has {count + seeded} funds.",
    }


@router.post("/seed-universe")
@limiter.limit("2/hour")
async def seed_full_universe(
    request: Request,
    max_funds: int = Query(400, ge=50, le=2000),
    db: AsyncSession = Depends(get_db),
):
    """Seed ALL investable Indian mutual funds from AMFI. Admin only."""
    _check_admin(request)
    from app.services.data_sources.amfi_universe import (
        fetch_amfi_universe, get_seed_codes
    )

    # Fetch full universe
    universe = await fetch_amfi_universe()
    total_available = universe["total_schemes"]

    # Get existing codes from DB
    result = await db.execute(select(FundCache.scheme_code))
    existing_codes = set(r[0] for r in result.fetchall())

    # Select codes to seed
    codes_to_seed = get_seed_codes(universe, existing_codes)[:max_funds]

    # Seed in batches
    aggregator = DataAggregator(db)
    seeded = 0
    errors = 0
    batch_size = 10

    for i in range(0, len(codes_to_seed), batch_size):
        batch = codes_to_seed[i:i + batch_size]
        for code in batch:
            try:
                result = await aggregator.refresh_fund(code, lightweight=True)
                if result:
                    seeded += 1
            except Exception as e:
                errors += 1
                logger.debug("Seed failed for %s: %s", code, e)

        # Commit after each batch
        await db.commit()
        logger.info("Seeded batch %d/%d (%d done)", i // batch_size + 1,
                     len(codes_to_seed) // batch_size + 1, seeded)

    # Category breakdown
    cat_breakdown = {}
    for cat, funds in universe["categories"].items():
        in_db = sum(1 for f in funds if f["code"] in existing_codes or f["code"] in set(codes_to_seed[:seeded]))
        cat_breakdown[cat] = {"total_available": len(funds), "in_db": in_db}

    return {
        "seeded": seeded,
        "errors": errors,
        "existing": len(existing_codes),
        "total_after": len(existing_codes) + seeded,
        "amfi_universe": total_available,
        "categories": len(universe["categories"]),
        "category_breakdown": cat_breakdown,
        "message": f"Seeded {seeded} new funds from AMFI universe ({total_available} available). "
                   f"DB now has {len(existing_codes) + seeded} funds across {len(universe['categories'])} categories.",
    }


@router.get("/universe-stats")
async def universe_stats(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Show fund universe coverage — how many funds we have vs AMFI total.

    No authentication required. Useful for understanding data completeness.
    """
    from app.services.data_sources.amfi_universe import fetch_amfi_universe

    result = await db.execute(select(func.count(FundCache.scheme_code)))
    db_count = result.scalar() or 0

    try:
        universe = await fetch_amfi_universe()
        amfi_total = universe["total_schemes"]

        result = await db.execute(select(FundCache.scheme_code))
        existing_codes = {row[0] for row in result.fetchall()}
        amfi_codes = {
            fund["code"]
            for funds in universe["categories"].values()
            for fund in funds
        }
        covered_codes = existing_codes & amfi_codes
        overall_coverage_pct = (
            round(len(covered_codes) / amfi_total * 100, 1)
            if amfi_total
            else None
        )

        coverage = {}
        for category, funds in sorted(universe["categories"].items()):
            in_db = sum(1 for fund in funds if fund["code"] in existing_codes)
            coverage[category] = {
                "available": len(funds),
                "in_db": in_db,
                "coverage_pct": (
                    round(in_db / len(funds) * 100, 1)
                    if funds
                    else 0
                ),
            }
    except Exception as exc:
        amfi_total = None
        overall_coverage_pct = None
        coverage = {}
        logger.warning("AMFI fetch failed: %s", exc)

    return {
        "db_funds": db_count,
        "amfi_total": amfi_total,
        "coverage_pct": overall_coverage_pct,
        "category_coverage": coverage,
    }


@router.post("/bulk-seed")
@limiter.limit("5/hour")
async def bulk_seed_funds(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Seed multiple funds from MFApi by scheme codes. Admin only.

    Body: {"codes": ["119551", "120503", ...]}
    Fetches basic data from MFApi and inserts directly into FundCache.
    Skips scrapers for speed. Max 100 per call.
    """
    _check_admin(request)
    body = await request.json()
    codes = body.get("codes", [])[:100]  # Max 100 per call

    from app.services.data_sources.mfapi_client import MFApiClient
    mfapi = MFApiClient()

    seeded = 0
    errors = 0
    error_details = []
    for code in codes:
        # Skip if already exists
        existing = await db.execute(select(FundCache.scheme_code).where(FundCache.scheme_code == str(code)))
        if existing.scalar_one_or_none():
            continue

        try:
            data = await mfapi.get_fund_details(str(code))
            if not data:
                errors += 1
                error_details.append(f"{code}: MFApi returned empty")
                continue

            # MFApi returns {"meta": {...}, "data": [...]}
            meta = data.get("meta", {})
            scheme_name = meta.get("scheme_name") or data.get("scheme_name")
            if not scheme_name:
                errors += 1
                error_details.append(f"{code}: no scheme_name in response")
                continue

            # Build minimal FundCache entry from MFApi data
            nav_data = data.get("data", [])
            latest_nav = float(nav_data[0]["nav"]) if nav_data else None
            nav_date = None
            if nav_data:
                try:
                    nav_date = datetime.strptime(nav_data[0]["date"], "%d-%m-%Y")
                except Exception:
                    pass

            historical = [{"date": e.get("date"), "nav": float(e.get("nav", 0))}
                          for e in nav_data[:1095] if e.get("nav")] or None

            # Compute basic returns
            returns = {}
            if nav_data and len(nav_data) > 252:
                try:
                    cur = float(nav_data[0]["nav"])
                    for label, days in [("return_1y", 365), ("return_3y", 1095)]:
                        if len(nav_data) >= days:
                            old = float(nav_data[min(days, len(nav_data)-1)]["nav"])
                            if old > 0:
                                returns[label] = round(((cur/old)**(365.0/days) - 1) * 100, 2)
                except Exception:
                    pass

            fund = FundCache(
                scheme_code=str(code),
                scheme_name=scheme_name,
                amc=meta.get("fund_house") or data.get("fund_house"),
                category=meta.get("scheme_category") or data.get("scheme_category"),
                scheme_type=meta.get("scheme_type") or data.get("scheme_type"),
                latest_nav=latest_nav,
                nav_date=nav_date,
                return_1y=returns.get("return_1y"),
                return_3y=returns.get("return_3y"),
                historical_nav=historical,
                last_refreshed=datetime.utcnow(),
                data_sources="mfapi",
            )
            db.add(fund)
            seeded += 1

            if seeded % 10 == 0:
                await db.commit()

        except Exception as e:
            errors += 1
            error_details.append(f"{code}: {str(e)[:80]}")
            logger.warning("bulk-seed failed for %s: %s", code, e)

    await db.commit()
    total = (await db.execute(select(func.count(FundCache.scheme_code)))).scalar() or 0
    return {"seeded": seeded, "errors": errors, "total_in_db": total,
            "error_samples": error_details[:5]}


_top_funds_cache = {}  # {"data": ..., "ts": float}
_TOP_FUNDS_CACHE_TTL = 600  # 10 minutes

# Shared, TTL-cached ranking of the whole scoreable universe. Ranking the full
# ~1.7k-fund universe across six factors with peer comparison is the single most
# expensive thing the API does (tens of seconds cold), and it is IDENTICAL for
# every /top-funds and /smart-recommend request. Compute it once, reuse it for
# the TTL window, and (critically) load it with a column projection that drops
# the heavy per-fund ``historical_nav`` JSON the scorer never reads.
_ranked_universe_cache = {"data": None, "ts": 0.0}
_RANKED_UNIVERSE_TTL = 600  # 10 minutes

# The 17 columns the scorer actually consumes — everything except historical_nav.
_UNIVERSE_COLUMNS = (
    FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
    FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
    FundCache.expense_ratio, FundCache.sharpe_ratio, FundCache.sortino_ratio,
    FundCache.alpha, FundCache.beta, FundCache.max_drawdown,
    FundCache.aum_cr, FundCache.std_deviation, FundCache.portfolio_turnover,
    FundCache.top_holdings, FundCache.consistency_metrics,
)


def clear_rank_caches():
    """Invalidate the shared ranked-universe and top-funds caches.

    Called by the scheduler right after a NAV/metadata refresh so freshly
    updated funds are re-ranked instead of waiting out the TTL, and by the test
    harness between cases so module state does not leak across tests.
    """
    _ranked_universe_cache["data"] = None
    _ranked_universe_cache["ts"] = 0.0
    _top_funds_cache.clear()


async def _get_ranked_universe(db: AsyncSession):
    """Return the ``{category: [FundScore, ...]}`` ranking of the scoreable
    universe, cached across /top-funds and /smart-recommend for the TTL window.

    The returned structure is shared and must be treated as read-only.
    """
    import time
    cached = _ranked_universe_cache
    if cached["data"] is not None and time.time() - cached["ts"] < _RANKED_UNIVERSE_TTL:
        return cached["data"]

    from app.services.analysis.fund_scorer import rank_funds_by_category
    result = await db.execute(
        select(*_UNIVERSE_COLUMNS).where(
            or_(
                FundCache.return_1y.isnot(None),
                FundCache.return_3y.isnot(None),
                FundCache.return_5y.isnot(None),
            ),
            or_(
                FundCache.fund_status.is_(None),
                FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
            ),
        )
    )
    fund_dicts = [{
        "scheme_code": f.scheme_code, "scheme_name": f.scheme_name, "category": f.category,
        "return_1y": f.return_1y, "return_3y": f.return_3y, "return_5y": f.return_5y,
        "expense_ratio": f.expense_ratio, "sharpe_ratio": f.sharpe_ratio,
        "sortino_ratio": f.sortino_ratio, "alpha": f.alpha, "beta": f.beta,
        "max_drawdown": f.max_drawdown, "aum_cr": f.aum_cr,
        "std_deviation": f.std_deviation, "portfolio_turnover": f.portfolio_turnover,
        "top_holdings": f.top_holdings, "consistency_metrics": f.consistency_metrics,
    } for f in result.all()]

    ranked = rank_funds_by_category(fund_dicts)
    if ranked:
        _ranked_universe_cache["data"] = ranked
        _ranked_universe_cache["ts"] = time.time()
    return ranked


def _serialize_ranked_fund(score) -> dict:
    from app.services.analysis.fund_scorer import display_consistent_verdict
    return {
        "scheme_code": score.scheme_code,
        "scheme_name": score.scheme_name,
        "category": score.category,
        "verdict": display_consistent_verdict(score.composite, score.recommendation),
        "composite_score": round(score.composite / 10, 1),
        "return_1y_pct": (
            round(score.return_1y_pct, 2) if score.return_1y_pct is not None else None
        ),
        "return_3y_pct": (
            round(score.return_3y_pct, 2) if score.return_3y_pct is not None else None
        ),
        "return_5y_pct": (
            round(score.return_5y_pct, 2) if score.return_5y_pct is not None else None
        ),
        "scores": {
            "returns": round(score.returns_score, 1),
            "risk_adjusted": round(score.risk_adjusted_score, 1),
            "downside": round(score.downside_score, 1),
            "cost": round(score.cost_score, 1),
            "concentration": round(score.concentration_score, 1),
            "consistency": round(score.consistency_score, 1),
        },
        "peer_rank": score.peer_rank,
        "peer_count": score.peer_count,
        "peer_percentile": score.peer_percentile,
        "peer_tier": score.peer_tier,
        "data_coverage": score.data_coverage,
        "data_confidence": score.data_confidence,
        "missing_factors": list(score.missing_factors),
        "flags": score.flags,
    }


@router.get("/top-funds")
async def top_funds_by_category(
    request: Request,
    top: int = Query(10, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
):
    """Get top-rated funds grouped by category. No authentication required."""
    import time
    cache_key = f"top_{top}"
    if cache_key in _top_funds_cache:
        cached = _top_funds_cache[cache_key]
        if time.time() - cached["ts"] < _TOP_FUNDS_CACHE_TTL:
            return cached["data"]

    from app.services.analysis.fund_scorer import RECOMMENDATION_DISCLAIMER

    ranked = await _get_ranked_universe(db)
    if not ranked:
        return {"top_picks": {}, "total_scored": 0}

    top_picks = {}
    for cat, scores in ranked.items():
        # Filter out Avoid/Underweight — top picks should only show recommendable funds
        eligible = [s for s in scores if s.recommendation in ("Strong Buy", "Buy", "Hold")]
        top_picks[cat] = [_serialize_ranked_fund(s) for s in eligible[:top]]

    response = {
        "top_picks": top_picks,
        "total_scored": sum(len(scores) for scores in ranked.values()),
        "disclaimer": RECOMMENDATION_DISCLAIMER,
    }
    _top_funds_cache[cache_key] = {"data": response, "ts": time.time()}
    return response


@router.get("/scoring-methodology")
async def scoring_methodology():
    """Open, human-readable description of exactly how funds are scored & ranked.

    Powers the transparent "Scoring Lab" — no auth. Everything here is the real
    source of truth, imported straight from the scoring engine so it can never
    drift from the actual math.
    """
    from app.services.analysis.fund_scorer import (
        SCORING_DIMENSIONS, WEIGHT_PROFILES, VERDICT_THRESHOLDS,
    )
    return {
        "summary": (
            "Each fund earns six 0-10 factor scores from its own data. The composite "
            "is a weighted average scaled to 0-100, then funds are ranked only against "
            "comparable category peers. Peer tier and data confidence are shown "
            "separately so a high raw score is not presented without context."
        ),
        "dimensions": [
            {"key": k, "label": k.replace("_", " ").title(), "description": v}
            for k, v in SCORING_DIMENSIONS.items()
        ],
        "returns_blend": {
            "description": "The returns sub-score blends trailing CAGR, weighting longer horizons more (5Y is the best backtested predictor).",
            "with_5y": {"1Y": 0.10, "3Y": 0.40, "5Y": 0.50},
            "without_5y": {"1Y": 0.30, "3Y": 0.70},
        },
        "default_weight_profiles": WEIGHT_PROFILES,
        "category_profiles": {
            "equity": "Default for active equity (large/mid/small/flexi/multi-cap, ELSS).",
            "value_focused": "Value & Focused funds — more weight on track record.",
            "sectoral": "Sectoral/Thematic — cyclical, so less downside weight.",
            "index": "Index/passive — cost dominates (40%); low-ER trackers get a bonus.",
            "debt": "Debt funds — downside protection weighted highest.",
            "low_risk_hybrid": "Arbitrage, Equity Savings, Conservative Hybrid.",
            "commodity": "Gold/Silver — cost matters most (same underlying asset).",
            "multi_asset": "Multi-Asset & Balanced Advantage — risk-adjusted + downside.",
        },
        "verdict_thresholds": [
            {"min_composite": t, "verdict": v} for t, v in VERDICT_THRESHOLDS
        ],
        "ranking_rules": {
            "strongest_band": (
                "Requires the 7.0/10 score threshold, a top-20% category rank, high "
                "data confidence, at least five peers, and no critical warning."
            ),
            "positive_band": (
                "Requires the 5.5/10 score threshold and at least a top-60% category rank."
            ),
            "peer_tiers": {
                "Top Tier": "Top 20% of category peers.",
                "Above Peers": "60th-80th peer percentile.",
                "Around Average": "40th-60th peer percentile.",
                "Lower Tier": "Below the 40th peer percentile.",
            },
        },
        "adjustable_knobs": {
            "weights": "Per-dimension weights (the six sliders) — normalised to 100%.",
            "min_aum": "Eligibility floor: hide funds with AUM below ₹N Cr (liquidity).",
            "max_expense_ratio": "Eligibility ceiling: hide funds with expense ratio above N%.",
            "min_track_record_years": "Eligibility: require ≥N years of history (0/1/3/5).",
            "verdict_strictness": "Shift every Buy/Hold cutoff by ±N composite points (stricter/looser).",
            "returns_horizon": "Blend the returns sub-score from long-term (5Y, default) to recent (1Y).",
        },
        "notes": [
            "Composite is on a 0-100 scale (shown in the UI as /10).",
            "Missing factors use conservative neutral inputs and reduce the displayed data confidence.",
            "Funds without either a 3-year or 5-year track record are capped at 7.2/10.",
            "Closed-end schemes (FMPs, series, segregated portfolios) are excluded from rankings.",
            "Category rankings use this six-dimension engine; fund-detail health ratings also use NAV time-series metrics and may differ.",
            "This is an educational, algorithmic tool — not investment advice, and not SEBI-registered.",
        ],
    }


@router.post("/rank-custom")
@limiter.limit("20/minute")
async def rank_custom(request: Request, db: AsyncSession = Depends(get_db)):
    """Re-rank the fund universe using USER-supplied dimension weights.

    Body: {"weights": {returns, risk_adjusted, downside, cost, concentration,
    consistency}, "category": <optional normalized category>, "top": <1-30>}.
    Weights are normalised to sum to 1. No auth — fully transparent, read-only.
    """
    from app.services.analysis.fund_scorer import (
        rank_funds_by_category, normalize_weights, normalize_settings, blend_from_horizon,
    )
    from sqlalchemy import or_

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Request body must be valid JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Request body must be a JSON object.")
    raw_weights = body.get("weights") or {}
    if not isinstance(raw_weights, dict):
        raise HTTPException(400, "weights must be an object of dimension->number")
    category = body.get("category")
    if category is not None and not isinstance(category, str):
        raise HTTPException(400, "category must be a string.")
    try:
        weights = normalize_weights(raw_weights)
        top = max(1, min(int(body.get("top", 10) or 10), 30))
        # Optional Scoring-Engine knobs (filters + behaviour). Validated/clamped.
        settings = normalize_settings(body.get("settings") or body.get("filters"))
    except (ValueError, TypeError):
        raise HTTPException(400, "weights, top, and settings must be valid numbers.")
    returns_blend = blend_from_horizon(settings["returns_horizon"])

    result = await db.execute(
        select(
            FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
            FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
            FundCache.expense_ratio, FundCache.sharpe_ratio, FundCache.sortino_ratio,
            FundCache.alpha, FundCache.beta, FundCache.max_drawdown,
            FundCache.aum_cr, FundCache.std_deviation, FundCache.portfolio_turnover,
            FundCache.top_holdings, FundCache.consistency_metrics,
        ).where(
            or_(
                FundCache.return_1y.isnot(None),
                FundCache.return_3y.isnot(None),
                FundCache.return_5y.isnot(None),
            ),
            or_(
                FundCache.fund_status.is_(None),
                FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
            ),
        )
    )
    all_funds = result.all()
    if not all_funds:
        return {"top_picks": {}, "total_scored": 0, "weights": weights, "settings": settings}

    fund_dicts = [{
        "scheme_code": f.scheme_code, "scheme_name": f.scheme_name, "category": f.category,
        "return_1y": f.return_1y, "return_3y": f.return_3y, "return_5y": f.return_5y,
        "expense_ratio": f.expense_ratio, "sharpe_ratio": f.sharpe_ratio,
        "sortino_ratio": f.sortino_ratio, "alpha": f.alpha, "beta": f.beta,
        "max_drawdown": f.max_drawdown, "aum_cr": f.aum_cr,
        "std_deviation": f.std_deviation, "portfolio_turnover": f.portfolio_turnover,
        "top_holdings": f.top_holdings,
        "consistency_metrics": f.consistency_metrics,
    } for f in all_funds]

    ranked = rank_funds_by_category(
        fund_dicts, weight_override=weights,
        min_aum=settings["min_aum"],
        max_expense_ratio=settings["max_expense_ratio"],
        min_track_record_years=settings["min_track_record_years"],
        verdict_offset=settings["verdict_strictness"],
        returns_blend=returns_blend,
    )

    top_picks = {}
    for cat, scores in ranked.items():
        if category and cat != category:
            continue
        eligible = [s for s in scores if s.recommendation in ("Strong Buy", "Buy", "Hold")]
        top_picks[cat] = [_serialize_ranked_fund(s) for s in eligible[:top]]

    return {
        "top_picks": top_picks,
        "total_scored": sum(len(scores) for scores in ranked.values()),
        "weights": weights,
        "settings": settings,
    }


@router.get("/smart-recommend")
async def smart_recommend(
    request: Request,
    category: str = Query(None, description="Filter by category like 'large_cap', 'mid_cap', 'flexi_cap'"),
    top: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """Get top fund recommendations ranked by risk-aware composite score.

    Scores funds across 6 dimensions: returns, risk-adjusted, downside protection,
    cost efficiency, concentration risk, and consistency. Returns the best funds
    per category with detailed scoring breakdowns and warning flags.
    """
    from app.services.analysis.fund_scorer import _normalize_category, display_consistent_verdict, RECOMMENDATION_DISCLAIMER, filter_recommendable

    # Shared, TTL-cached full-universe ranking (projection load, no historical_nav).
    ranked = await _get_ranked_universe(db)
    total_scored = sum(len(scores) for scores in ranked.values())

    if category:
        cat_key = _normalize_category(category) if category not in ranked else category
        if cat_key in ranked:
            results = filter_recommendable(ranked[cat_key])[:top]
        else:
            results = []
    else:
        # Return top across all equity categories
        results = []
        equity_cats = ["large_cap", "flexi_cap", "mid_cap", "small_cap", "large_mid_cap", "elss", "index"]
        for cat in equity_cats:
            if cat in ranked:
                results.extend(filter_recommendable(ranked[cat])[:top])
        results.sort(key=lambda s: s.composite, reverse=True)
        results = results[:top * 3]

    return {
        "recommendations": [
            {
                "scheme_code": s.scheme_code,
                "scheme_name": s.scheme_name,
                "category": s.category,
                "composite_score": round(s.composite / 10, 1),  # Normalize 0-100 → 0-10
                "recommendation": display_consistent_verdict(s.composite, s.recommendation),
                "scores": {
                    "returns": s.returns_score,
                    "risk_adjusted": s.risk_adjusted_score,
                    "downside": s.downside_score,
                    "cost": s.cost_score,
                    "concentration": s.concentration_score,
                    "consistency": s.consistency_score,
                },
                "flags": s.flags,
            }
            for s in results
        ],
        "total_funds_scored": total_scored,
        "categories_available": list(ranked.keys()),
        "disclaimer": RECOMMENDATION_DISCLAIMER,
    }


@router.get("/{scheme_code}", response_model=FundDetailResponse | None)
async def get_fund(scheme_code: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if fund:
        # Schedule background refresh if NAV is stale (>48 hours old)
        # Don't block the response — return stale data immediately
        if fund.last_refreshed:
            age_hours = (datetime.utcnow() - fund.last_refreshed).total_seconds() / 3600
            if age_hours > 48:
                import asyncio
                async def _bg_refresh():
                    try:
                        async with async_session() as bg_session:
                            agg = DataAggregator(bg_session)
                            await agg.refresh_fund(scheme_code, max_age_hours=24)
                    except Exception:
                        pass
                asyncio.create_task(_bg_refresh())
        return FundDetailResponse.model_validate(fund)
    raise HTTPException(404, f"Fund with scheme code '{scheme_code}' not found")


@router.post("/{scheme_code}/refresh")
@limiter.limit("1/minute")
async def refresh_fund(request: Request, scheme_code: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        aggregator = DataAggregator(db)
        fund = await aggregator.refresh_fund(scheme_code, force=True)
        if not fund:
            raise HTTPException(404, f"Fund {scheme_code} not found or could not be refreshed")
        return {"status": "refreshed", "scheme_code": fund.scheme_code, "scheme_name": fund.scheme_name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Fund refresh failed for %s: %s", scheme_code, e)
        raise HTTPException(500, f"Refresh failed: {type(e).__name__}: {str(e)[:100]}")


@router.post("/fill-managers")
@limiter.limit("1/hour")
async def fill_fund_managers(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Fill missing fund manager names using AI. Admin only."""
    _check_admin(request)
    aggregator = DataAggregator(db)
    result = await aggregator.fill_missing_fund_managers()
    return result


# ------------------------------------------------------------------
# Fund quality scoring helpers
# ------------------------------------------------------------------

def _rate(value, thresholds, higher_is_better=True):
    """Return (verdict, color) for a metric value against thresholds.

    thresholds is a list of (boundary, verdict) pairs ordered from best to worst.
    """
    if value is None:
        return "N/A", "gray"
    for boundary, verdict in thresholds:
        if higher_is_better and value > boundary:
            return verdict, _color(verdict)
        if not higher_is_better and value < boundary:
            return verdict, _color(verdict)
    # last resort: worst verdict
    return thresholds[-1][1], _color(thresholds[-1][1])


def _color(verdict: str) -> str:
    return {
        "Excellent": "green",
        "Good": "green",
        "Average": "yellow",
        "Below Average": "orange",
        "Poor": "red",
        "Short": "yellow",
        "Low": "yellow",
        "N/A": "gray",
    }.get(verdict, "gray")


def _score_from_verdict(verdict: str) -> float:
    return {"Excellent": 10, "Good": 8, "Average": 6, "Below Average": 4, "Poor": 2,
            "Short": 4, "Low": 4, "N/A": 0}.get(verdict, 0)


def _rate_beta(value):
    if value is None:
        return "N/A", "gray"
    if 0.8 <= value <= 1.0:
        return "Good", "green"
    if (0.5 <= value < 0.8) or (1.0 < value <= 1.2):
        return "Average", "yellow"
    return "Below Average", "orange"


_METRIC_CONFIG = {
    "return_1y":  {"thresholds": [(15, "Excellent"), (10, "Good"), (5, "Average"), (0, "Below Average")], "higher": True, "worst": "Poor"},
    "return_3y":  {"thresholds": [(15, "Excellent"), (12, "Good"), (8, "Average"), (5, "Below Average")], "higher": True, "worst": "Poor"},
    "expense_ratio": {"thresholds": [(0.5, "Excellent"), (1, "Good"), (1.5, "Average"), (2, "Below Average")], "higher": False, "worst": "Poor"},
    "sharpe_ratio": {"thresholds": [(2, "Excellent"), (1.5, "Good"), (1, "Average"), (0.5, "Below Average")], "higher": True, "worst": "Poor"},
    "sortino_ratio": {"thresholds": [(2.5, "Excellent"), (1.5, "Good"), (1, "Average"), (0.5, "Below Average")], "higher": True, "worst": "Poor"},
    "alpha": {"thresholds": [(5, "Excellent"), (2, "Good"), (0, "Average"), (-2, "Below Average")], "higher": True, "worst": "Poor"},
    "std_deviation": {"thresholds": [(10, "Excellent"), (15, "Good"), (20, "Average"), (25, "Below Average")], "higher": False, "worst": "Poor"},
    "aum_cr": {"thresholds": [(10000, "Excellent"), (5000, "Good"), (1000, "Average"), (500, "Below Average")], "higher": True, "worst": "Low"},
    "fund_manager_tenure": {"thresholds": [(10, "Excellent"), (5, "Good"), (3, "Average"), (1, "Below Average")], "higher": True, "worst": "Poor"},
}

# Weight groups: returns 40%, risk 30%, cost 15%, quality 15%
_WEIGHT_MAP = {
    "return_1y": ("returns", 0.5),
    "return_3y": ("returns", 0.5),
    "sharpe_ratio": ("risk", 0.25),
    "sortino_ratio": ("risk", 0.25),
    "alpha": ("risk", 0.2),
    "beta": ("risk", 0.15),
    "std_deviation": ("risk", 0.15),
    "expense_ratio": ("cost", 1.0),
    "aum_cr": ("quality", 0.5),
    "fund_manager_tenure": ("quality", 0.5),
}

_GROUP_WEIGHTS = {"returns": 0.40, "risk": 0.30, "cost": 0.15, "quality": 0.15}


# ------------------------------------------------------------------
# Fund quality scoring — delegates to the unified ML scorer
# ------------------------------------------------------------------

def _compute_rating(fund: FundCache) -> dict:
    """Compute fund rating using the unified sigmoid scorer.

    Falls back to the legacy 6-bucket scorer (which uses cached metrics
    rather than NAV history) when historical_nav is too short to feed the
    ML scorer. This prevents the detail page from showing 0/10
    "Insufficient Data" for popular funds whose historical_nav was never
    backfilled into the DB.
    """
    nav_history = fund.historical_nav or []

    meta = {
        "expense_ratio": fund.expense_ratio,
        "aum_cr": fund.aum_cr,
        "category": fund.category,
        "fund_manager_tenure_years": getattr(fund, 'fund_manager_tenure_years', None),
    }

    # Path A: prefer the unified ML scorer when we have enough NAV history
    if len(nav_history) >= 30:
        try:
            result = score_fund(nav_history, meta)
            # ML scorer returns overall=0/Insufficient Data for borderline cases —
            # fall through to the cached-metrics scorer instead of showing 0/10
            if result.overall and result.overall > 0:
                metrics = {}
                for metric_key, mv in result.metric_verdicts.items():
                    metrics[metric_key] = MetricRating(
                        metric=metric_key,
                        value=mv.get("value"),
                        verdict=mv.get("verdict", "N/A"),
                        color=_color(mv.get("verdict", "N/A")),
                        score=mv.get("score", 0),
                    )
                return {
                    "overall_score": result.overall,
                    "verdict": result.verdict,
                    "metrics": metrics,
                    "group_scores": {
                        "returns": result.returns_score,
                        "risk": result.risk_score,
                        "consistency": result.consistency_score,
                        "cost": result.cost_score,
                        "quality": result.quality_score,
                    },
                }
        except Exception:
            logger.warning("ML scorer failed for %s — falling back to cached scorer",
                           fund.scheme_code, exc_info=True)

    # Path B: fall back to the cached-metrics scorer (Top Funds path).
    # This works whenever return_1y/3y are populated, even with no NAV history.
    if (fund.return_1y is None and fund.return_3y is None
            and fund.return_5y is None):
        return {
            "overall_score": 0,
            "verdict": "Insufficient Data",
            "metrics": {},
            "group_scores": {},
        }

    from app.services.analysis.fund_scorer import score_fund as legacy_score_fund

    fund_dict = {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "category": fund.category,
        "return_1y": fund.return_1y,
        "return_3y": fund.return_3y,
        "return_5y": fund.return_5y,
        "expense_ratio": fund.expense_ratio,
        "sharpe_ratio": fund.sharpe_ratio,
        "sortino_ratio": fund.sortino_ratio,
        "alpha": fund.alpha,
        "beta": fund.beta,
        "max_drawdown": fund.max_drawdown,
        "aum_cr": fund.aum_cr,
        "std_deviation": fund.std_deviation,
        "portfolio_turnover": fund.portfolio_turnover,
        "consistency_metrics": getattr(fund, 'consistency_metrics', None),
        "top_holdings": fund.top_holdings,
    }
    legacy = legacy_score_fund(fund_dict)
    overall_score = round(legacy.composite / 10, 2)  # composite is 0-100, scale to 0-10

    # Map legacy "Strong Buy"/"Buy"/"Hold"/"Avoid" → ML verdict scale
    # ("Excellent"/"Good"/"Average"/"Below Average"/"Poor") so callers and
    # tests get a consistent verdict vocabulary regardless of which scoring
    # path was taken.
    if overall_score >= 8:
        verdict = "Excellent"
    elif overall_score >= 6.5:
        verdict = "Good"
    elif overall_score >= 5:
        verdict = "Average"
    elif overall_score >= 3.5:
        verdict = "Below Average"
    else:
        verdict = "Poor"

    # Build metric verdicts from the cached fields directly so the UI can
    # show per-metric ratings even though the ML scorer didn't run.
    metrics: dict[str, MetricRating] = {}
    for metric_key, raw_value in (
        ("return_1y", fund.return_1y),
        ("return_3y", fund.return_3y),
        ("sharpe_ratio", fund.sharpe_ratio),
        ("sortino_ratio", fund.sortino_ratio),
        ("alpha", fund.alpha),
        ("expense_ratio", fund.expense_ratio),
        ("aum_cr", fund.aum_cr),
        ("std_deviation", fund.std_deviation),
    ):
        if raw_value is None:
            continue
        cfg = _METRIC_CONFIG.get(metric_key)
        if not cfg:
            continue
        verdict_str, color = _rate(
            raw_value,
            cfg["thresholds"] + [(0 if cfg["higher"] else float("inf"), cfg["worst"])],
            higher_is_better=cfg["higher"],
        )
        metrics[metric_key] = MetricRating(
            metric=metric_key,
            value=raw_value,
            verdict=verdict_str,
            color=color,
            score=_score_from_verdict(verdict_str),
        )

    return {
        "overall_score": overall_score,
        "verdict": verdict,
        "metrics": metrics,
        "group_scores": {
            "returns": legacy.returns_score,
            "risk": legacy.risk_adjusted_score,
            "consistency": legacy.consistency_score,
            "cost": legacy.cost_score,
            "quality": legacy.concentration_score,  # closest analogue
        },
    }


@router.get("/{scheme_code}/rating", response_model=FundRatingResponse)
async def get_fund_rating(scheme_code: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")
    try:
        return _compute_rating(fund)
    except Exception as e:
        import traceback
        logger.error("Rating crashed for %s: %s\n%s", scheme_code, e, traceback.format_exc())
        raise HTTPException(500, detail=f"Rating failed: {type(e).__name__}: {str(e)[:200]}")


@router.get("/{scheme_code}/manager-assessment", response_model=FundManagerAssessmentResponse)
@limiter.limit("3/minute")
async def get_manager_assessment(request: Request, scheme_code: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")

    if not fund.fund_manager:
        return FundManagerAssessmentResponse(
            verdict="Insufficient Data",
            summary="No fund manager information available.",
            concerns=[],
            strengths=[],
            cached=False,
        )

    # Return cached assessment if fresh (<24h)
    if (
        fund.fund_manager_ai_assessment
        and fund.fund_manager_ai_assessment_at
        and datetime.utcnow() - fund.fund_manager_ai_assessment_at < timedelta(hours=24)
    ):
        data = fund.fund_manager_ai_assessment
        return FundManagerAssessmentResponse(
            verdict=data.get("verdict", "Insufficient Data"),
            summary=data.get("summary", ""),
            concerns=data.get("concerns", []),
            strengths=data.get("strengths", []),
            cached=True,
        )

    # Call AI
    engine = AIEngine()
    assessment = await engine.assess_fund_manager(
        fund_name=fund.scheme_name,
        manager_name=fund.fund_manager,
        tenure_years=fund.fund_manager_tenure_years,
        category=fund.category,
    )

    # Cache result on model (auto-committed by get_db)
    fund.fund_manager_ai_assessment = assessment
    fund.fund_manager_ai_assessment_at = datetime.utcnow()

    return FundManagerAssessmentResponse(
        verdict=assessment.get("verdict", "Insufficient Data"),
        summary=assessment.get("summary", ""),
        concerns=assessment.get("concerns", []),
        strengths=assessment.get("strengths", []),
        cached=False,
    )


# --- ML-powered endpoints ---

@router.get("/{scheme_code}/ml-score")
@limiter.limit("10/minute")
async def get_ml_score(request: Request, scheme_code: str, db: AsyncSession = Depends(get_db)):
    """Get ML-computed fund score with feature breakdown."""
    from app.services.ml.fund_scorer import score_fund

    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")

    nav_history = fund.historical_nav or []
    if len(nav_history) < 10:
        # Not enough data to score at all
        return {
            "scheme_code": fund.scheme_code,
            "scheme_name": fund.scheme_name,
            "overall_score": 0,
            "verdict": "Insufficient Data",
            "returns_score": 0, "risk_score": 0, "consistency_score": 0,
            "cost_score": 0, "quality_score": 0, "percentile": 0,
            "metric_verdicts": {"_warning": {
                "score": 0, "verdict": "Insufficient Data",
                "value": f"Only {len(nav_history)} NAV entries. Need 60+ for basic scoring.",
            }},
            "features": {},
        }

    meta = {
        "expense_ratio": fund.expense_ratio,
        "aum_cr": fund.aum_cr,
        "fund_manager_tenure_years": fund.fund_manager_tenure_years,
        "category": fund.category,
    }
    result = score_fund(nav_history, meta)

    return {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "overall_score": result.overall,
        "verdict": result.verdict,
        "returns_score": result.returns_score,
        "risk_score": result.risk_score,
        "consistency_score": result.consistency_score,
        "cost_score": result.cost_score,
        "quality_score": result.quality_score,
        "percentile": result.percentile,
        "metric_verdicts": result.metric_verdicts,
        "features": result.feature_vector,
        "methodology": {
            "description": "Score computed using sigmoid curves and category-relative Z-score normalization",
            "weights": {
                "returns": "20% — 1Y/3Y CAGR performance vs category peers",
                "risk_adjusted": "35% — Sharpe ratio, Sortino ratio, VaR, max drawdown",
                "consistency": "15% — return consistency and positive day ratio",
                "cost": "20% — expense ratio (alpha-adjusted: high ER forgiven if alpha justifies it)",
                "quality": "10% — AUM stability and fund manager tenure",
            },
            "not_considered": [
                "Lock-in periods and exit loads",
                "Tax implications specific to your regime (Old vs New)",
                "Your personal risk tolerance or financial goals",
                "Market timing or macro conditions",
            ],
            "data_source": f"Based on {len(nav_history)} days of NAV history",
        },
    }


@router.get("/{scheme_code}/ml-risk")
@limiter.limit("10/minute")
async def get_ml_risk(request: Request, scheme_code: str, db: AsyncSession = Depends(get_db)):
    """Get ML-computed risk classification."""
    from app.services.ml.risk_classifier import classify_risk

    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")

    risk = classify_risk(fund.historical_nav or [])

    return {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "classification": risk.classification,
        "risk_score": risk.risk_score,
        "volatility_regime": risk.volatility_regime,
        "tail_risk": risk.tail_risk,
        "drawdown_risk": risk.drawdown_risk,
        "var_95": risk.var_95,
        "cvar_95": risk.cvar_95,
        "max_drawdown_pct": risk.max_drawdown_pct,
        "recovery_days_avg": risk.recovery_days_avg,
    }


@router.get("/{scheme_code}/ml-forecast")
@limiter.limit("10/minute")
async def get_ml_forecast(request: Request, scheme_code: str, db: AsyncSession = Depends(get_db)):
    """Get experimental NAV projections for 1M/3M/6M/1Y horizons."""
    from app.services.ml.return_predictor import forecast_returns

    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")

    forecasts = forecast_returns(fund.historical_nav or [], category=fund.category)

    return {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "model_card": {
            "label": "Experimental statistical projection",
            "method": "Holt/EMA/SMA trend ensemble with mean reversion",
            "interval_type": "Uncalibrated historical simulation range",
            "validation_status": "Not validated for future-return accuracy",
            "uses_macro_events": False,
            "is_investment_forecast": False,
        },
        "forecasts": [
            {
                "horizon": f.horizon,
                "predicted_return_pct": f.predicted_return_pct,
                "confidence_low_pct": f.confidence_low_pct,
                "confidence_high_pct": f.confidence_high_pct,
                "trend": f.trend,
                "method": f.method,
                "interval_type": f.interval_type,
                "calibration_status": f.calibration_status,
            }
            for f in forecasts
        ],
    }


@router.get("/{scheme_code}/ml-anomalies")
@limiter.limit("10/minute")
async def get_ml_anomalies(request: Request, scheme_code: str, db: AsyncSession = Depends(get_db)):
    """Detect anomalies in fund NAV behavior."""
    from app.services.ml.anomaly_detector import detect_anomalies

    result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    fund = result.scalar_one_or_none()
    if not fund:
        raise HTTPException(status_code=404, detail="Fund not found")

    anomalies = detect_anomalies(fund.historical_nav or [])

    return {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "anomalies": [
            {
                "type": a.type,
                "severity": a.severity,
                "date": a.date,
                "description": a.description,
                "z_score": a.z_score,
            }
            for a in anomalies
        ],
    }


# ------------------------------------------------------------------
# F01 — Rolling Returns
# ------------------------------------------------------------------

@router.get("/{scheme_code}/rolling-returns")
@limiter.limit("10/minute")
async def get_rolling_returns(
    scheme_code: str,
    period: str = Query("3Y", pattern="^(1Y|3Y|5Y)$"),
    request: Request = None,
    db: AsyncSession = Depends(get_db),
):
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")
    nav_history = fund.historical_nav or []
    if len(nav_history) < 30:
        raise HTTPException(400, "Insufficient NAV history")

    period_map = {"1Y": 1, "3Y": 3, "5Y": 5}
    calc = PerformanceCalculator()
    rolling = calc.calculate_rolling_returns(nav_history, period_map[period])

    bench_id = get_benchmark_for_category(fund.category or "")

    return {
        "scheme_code": scheme_code,
        "period": period,
        "rolling_returns": rolling,
        "benchmark_id": bench_id,
        "fund_name": fund.scheme_name,
    }


# ------------------------------------------------------------------
# F03 — Fund Comparison
# ------------------------------------------------------------------

_RETURN_PERIOD_FIELDS = {
    "1Y": "return_1y",
    "3Y": "return_3y",
    "5Y": "return_5y",
}


def _merge_comparison_returns(
    computed_returns: dict,
    cached_returns: dict,
) -> dict:
    """Merge calculator decimals with cached percentage-point returns."""
    computed_pct = decimal_metrics_to_percent(
        computed_returns,
        tuple(_RETURN_PERIOD_FIELDS.values()),
    )
    return {
        label: (
            computed_pct.get(field)
            if computed_pct.get(field) is not None
            else cached_returns.get(field)
        )
        for label, field in _RETURN_PERIOD_FIELDS.items()
    }


@router.post("/compare")
@limiter.limit("10/minute")
async def compare_funds(
    request: Request,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Compare 2-5 funds side by side."""
    codes = body.get("scheme_codes", [])
    if not 2 <= len(codes) <= 5:
        raise HTTPException(400, "Provide 2-5 scheme codes")

    # Auto-refresh any uncached funds
    result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(codes)))
    cached = {f.scheme_code: f for f in result.scalars().all()}
    missing = [c for c in codes if c not in cached]
    if missing:
        aggregator = DataAggregator(db)
        for code in missing:
            try:
                refreshed = await aggregator.refresh_fund(code)
                if refreshed:
                    cached[code] = refreshed
            except Exception:
                logger.warning("Could not refresh fund %s for compare", code)

    funds = [cached[c] for c in codes if c in cached]

    if len(funds) < 2:
        raise HTTPException(404, "Not enough funds found. Try different funds.")

    comparison = []
    for f in funds:
        nav_history = f.historical_nav or []
        calc = PerformanceCalculator()
        computed_returns = calc.calculate_returns(nav_history) if len(nav_history) > 30 else {}

        # Calculators return decimals; cached columns already use percentage points.
        returns = _merge_comparison_returns(
            computed_returns,
            {
                "return_1y": f.return_1y,
                "return_3y": f.return_3y,
                "return_5y": f.return_5y,
            },
        )

        meta = {
            "expense_ratio": f.expense_ratio,
            "aum_cr": f.aum_cr,
            "category": f.category,
            "fund_manager_tenure_years": f.fund_manager_tenure_years,
        }
        score = score_fund(nav_history, meta) if len(nav_history) > 30 else None

        comparison.append({
            "scheme_code": f.scheme_code,
            "scheme_name": f.scheme_name,
            "category": f.category,
            "amc": f.amc,
            "nav": f.latest_nav,
            "expense_ratio": f.expense_ratio,
            "aum_cr": f.aum_cr,
            "fund_manager": f.fund_manager,
            "fund_manager_tenure_years": f.fund_manager_tenure_years,
            "returns": returns,
            "risk_metrics": {
                "sharpe_ratio": f.sharpe_ratio,
                "sortino_ratio": f.sortino_ratio,
                "beta": f.beta,
                "alpha": f.alpha,
                "max_drawdown": f.max_drawdown,
                "volatility": f.std_deviation,
            },
            "score": {
                "overall": score.overall if score else None,
                "returns": score.returns_score if score else None,
                "risk": score.risk_score if score else None,
                "consistency": score.consistency_score if score else None,
                "cost": score.cost_score if score else None,
                "verdict": score.verdict if score else None,
            } if score else None,
            "top_holdings": (f.top_holdings or [])[:10],
        })

    return {"funds": comparison, "count": len(comparison)}


# ------------------------------------------------------------------
# F04 — Benchmark Comparison
# ------------------------------------------------------------------

@router.get("/{scheme_code}/benchmark-comparison")
@limiter.limit("10/minute")
async def benchmark_comparison(
    scheme_code: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Get fund performance relative to its benchmark."""
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")

    nav_history = fund.historical_nav or []
    if len(nav_history) < 60:
        raise HTTPException(400, "Insufficient NAV history for benchmark comparison")

    bench_data = await get_benchmark_data_for_fund_async(fund.category or "", nav_history, db)

    calc = PerformanceCalculator()
    return_keys = ("return_1y", "return_3y", "return_5y", "return_10y")
    fund_returns = decimal_metrics_to_percent(
        calc.calculate_returns(nav_history),
        return_keys,
    )

    # Date-align fund and benchmark on common trading days before computing
    # daily returns. Alpha/beta/capture are only meaningful against a REAL
    # (live) index benchmark; the synthetic random-walk fallback is not
    # comparable to a specific fund, so we surface the benchmark returns but
    # mark the risk metrics unavailable rather than emitting noise.
    navs_source = bench_data.get("benchmark_navs_source", "synthetic")
    fund_rets, bench_rets, aligned_points = aligned_daily_returns(
        nav_history, bench_data.get("benchmark_navs", [])
    )
    metrics_available = navs_source == "live" and aligned_points > 60

    ab = {}
    if metrics_available:
        ab = compute_alpha_beta(fund_rets, bench_rets)

    def _round_or_none(value, ndigits):
        return round(float(value), ndigits) if value is not None else None

    up_cap = ab.get("upside_capture") if metrics_available else None
    down_cap = ab.get("downside_capture") if metrics_available else None
    capture_ratio = (
        round(up_cap / down_cap, 2)
        if metrics_available and up_cap is not None and down_cap
        else None
    )

    return {
        "scheme_code": scheme_code,
        "fund_name": fund.scheme_name,
        "benchmark": bench_data.get("benchmark_id", "nifty_500"),
        "benchmark_name": bench_data.get("benchmark_name"),
        "data_source": bench_data.get("data_source"),
        "metrics_available": metrics_available,
        "metrics_note": (
            None
            if metrics_available
            else (
                "Alpha, beta and capture ratios need a live index benchmark "
                "with overlapping NAV history. Showing category benchmark "
                "returns only for this fund."
            )
        ),
        "aligned_points": aligned_points,
        "fund_returns": fund_returns,
        "benchmark_returns": decimal_metrics_to_percent(
            bench_data.get("benchmark_returns", {}),
            return_keys + ("volatility",),
        ),
        "alpha": _round_or_none(ab.get("alpha"), 2) if metrics_available else None,
        "beta": _round_or_none(ab.get("beta"), 2) if metrics_available else None,
        "r_squared": _round_or_none(ab.get("r_squared"), 1) if metrics_available else None,
        "upside_capture": _round_or_none(up_cap, 1),
        "downside_capture": _round_or_none(down_cap, 1),
        "capture_ratio": capture_ratio,
        "tracking_error": _round_or_none(ab.get("tracking_error"), 2) if metrics_available else None,
        "information_ratio": _round_or_none(ab.get("information_ratio"), 2) if metrics_available else None,
    }


# ------------------------------------------------------------------
# F05 — Direct vs Regular Comparison
# ------------------------------------------------------------------

@router.get("/{scheme_code}/direct-vs-regular")
@limiter.limit("10/minute")
async def direct_vs_regular(
    scheme_code: str,
    invested_amount: float = Query(100000),
    request: Request = None,
    db: AsyncSession = Depends(get_db),
):
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")

    name = fund.scheme_name or ""
    name_lower = name.lower()
    is_direct_plan = "direct" in name_lower

    if is_direct_plan:
        # The fund IS the Direct plan, so its expense ratio already is the
        # direct ER. Do not fabricate an even lower one or claim switching
        # savings that don't exist — instead show what the investor already
        # saves versus the Regular plan of the same fund.
        direct_er = fund.expense_ratio or 0.75
        regular_er = round(direct_er + 0.75, 2)  # typical distributor commission
        regular_name = name_lower.replace("direct", "regular")
        reg_fund = await db.execute(
            select(FundCache)
            .where(FundCache.scheme_name.ilike(f"%{regular_name[:40]}%"))
            .limit(1)
        )
        reg_fund = reg_fund.scalars().first()
        if reg_fund and reg_fund.expense_ratio and reg_fund.expense_ratio > direct_er:
            regular_er = reg_fund.expense_ratio
    else:
        regular_er = fund.expense_ratio or 1.5
        direct_er = max(regular_er - 0.75, 0.05)
        # Try to find the direct plan counterpart for a real ER
        if "regular" in name_lower:
            direct_name = name_lower.replace("regular", "direct")
            direct_fund = await db.execute(
                select(FundCache)
                .where(FundCache.scheme_name.ilike(f"%{direct_name[:40]}%"))
                .limit(1)
            )
            direct_fund = direct_fund.scalars().first()
            if direct_fund and direct_fund.expense_ratio:
                direct_er = direct_fund.expense_ratio

    er_diff = regular_er - direct_er
    savings = {}
    for years in [5, 10, 20]:
        value_regular = invested_amount * ((1 + (12.0 - regular_er) / 100) ** years)
        value_direct = invested_amount * ((1 + (12.0 - direct_er) / 100) ** years)
        savings[f"savings_{years}yr"] = round(value_direct - value_regular, 0)

    if is_direct_plan:
        note = (
            "This is already a Direct plan, so you're already getting the lower "
            "expense ratio. The figures show roughly what you save versus the "
            "Regular plan of the same fund."
        )
    else:
        note = (
            "Switching from a Regular plan to the Direct plan of the same fund "
            "avoids distributor commissions and keeps more of your returns."
        )

    return {
        "scheme_code": scheme_code,
        "fund_name": fund.scheme_name,
        "is_direct_plan": is_direct_plan,
        "regular_er": round(regular_er, 2),
        "direct_er": round(direct_er, 2),
        "er_difference": round(er_diff, 2),
        **savings,
        "switch_recommended": (not is_direct_plan) and er_diff > 0.3,
        "note": note,
    }


# ------------------------------------------------------------------
# F07 — Debt Fund Credit Quality
# ------------------------------------------------------------------

@router.get("/{scheme_code}/credit-quality")
async def credit_quality(scheme_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")
    category = (fund.category or "").lower()
    if not any(k in category for k in ("debt", "liquid", "gilt", "bond", "money market", "overnight", "ultra short", "short", "medium", "long", "dynamic bond", "credit risk", "banking", "corporate")):
        return {"scheme_code": scheme_code, "is_debt": False, "message": "Not a debt fund"}

    top_holdings = fund.top_holdings or []
    credit_dist = {"AAA/SOV": 0, "AA": 0, "A_and_below": 0, "unrated": 0}
    for h in top_holdings:
        name = (h.get("name", "") or "").upper()
        weight = float(h.get("weight", h.get("percentage", 0)) or 0)
        if any(k in name for k in ("GOI", "GOVERNMENT", "SOV", "TREASURY", "SDL", "GSEC", "RBI")):
            credit_dist["AAA/SOV"] += weight
        elif "AAA" in name or any(k in name for k in ("SBI", "HDFC", "ICICI", "RELIANCE", "TCS", "INFOSYS")):
            credit_dist["AAA/SOV"] += weight
        elif "AA" in name:
            credit_dist["AA"] += weight
        else:
            credit_dist["unrated"] += weight

    duration_map = {"overnight": 0.01, "liquid": 0.1, "ultra short": 0.3, "low duration": 0.5, "money market": 0.3,
                    "short": 1.5, "short duration": 1.5, "medium": 3.0, "medium duration": 3.0,
                    "medium to long": 5.0, "long": 7.0, "long duration": 7.0, "gilt": 8.0, "dynamic bond": 5.0,
                    "corporate bond": 2.5, "credit risk": 2.0, "banking": 1.5}
    est_duration = 3.0
    for key, dur in duration_map.items():
        if key in category:
            est_duration = dur
            break

    rate_sensitivity = round(est_duration * 1.0, 2)

    return {
        "scheme_code": scheme_code, "fund_name": fund.scheme_name, "is_debt": True,
        "credit_distribution": credit_dist,
        "estimated_duration_years": est_duration,
        "rate_sensitivity_1pct": rate_sensitivity,
        "quality_score": round(credit_dist["AAA/SOV"] / max(sum(credit_dist.values()), 1) * 10, 1),
        "risk_assessment": "Low" if credit_dist["AAA/SOV"] > 70 else "Medium" if credit_dist["A_and_below"] < 10 else "High",
    }


# ------------------------------------------------------------------
# F09 — Fund Flow Estimation
# ------------------------------------------------------------------

@router.get("/{scheme_code}/fund-flows")
async def fund_flows(scheme_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")
    nav_history = fund.historical_nav or []
    aum = fund.aum_cr or 0
    if len(nav_history) < 60 or aum <= 0:
        return {"scheme_code": scheme_code, "flows_available": False}

    navs = nav_values_oldest_first(nav_history)
    if len(navs) < 60:
        return {"scheme_code": scheme_code, "flows_available": False}
    recent = navs[-252:]
    nav_return = (recent[-1] / recent[0] - 1) * 100 if recent[0] > 0 else 0
    return {
        "scheme_code": scheme_code, "fund_name": fund.scheme_name,
        "flows_available": True,
        "current_aum_cr": aum,
        "aum_category": "Large" if aum > 10000 else "Medium" if aum > 1000 else "Small",
        "nav_return_1y": round(nav_return, 2),
        "aum_signal": "Strong" if aum > 5000 else "Moderate" if aum > 500 else "Monitor",
        "note": "AUM above ₹5000Cr indicates strong institutional confidence",
    }


# ------------------------------------------------------------------
# F18 — Style Drift Detection
# ------------------------------------------------------------------

@router.get("/{scheme_code}/style-drift")
async def style_drift(scheme_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    import numpy as np

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")

    category = (fund.category or "").lower()
    mandate = {}
    if "large cap" in category and "mid" not in category:
        mandate = {"large_cap": 80, "mid_cap": 15, "small_cap": 5}
    elif "mid cap" in category and "large" not in category and "small" not in category:
        mandate = {"large_cap": 20, "mid_cap": 65, "small_cap": 15}
    elif "small cap" in category:
        mandate = {"large_cap": 10, "mid_cap": 25, "small_cap": 65}
    elif "large & mid" in category or "large and mid" in category:
        mandate = {"large_cap": 50, "mid_cap": 35, "small_cap": 15}
    elif "multi" in category or "flexi" in category:
        mandate = {"large_cap": 40, "mid_cap": 30, "small_cap": 30}
    elif "elss" in category:
        mandate = {"large_cap": 50, "mid_cap": 30, "small_cap": 20}
    else:
        return {"scheme_code": scheme_code, "drift_detected": False, "message": "No mandate data for this category"}

    # Actual allocation from market_cap_allocation JSON
    cap_alloc = fund.market_cap_allocation or {}
    actual = {
        "large_cap": float(cap_alloc.get("large_cap", 0) or 0),
        "mid_cap": float(cap_alloc.get("mid_cap", 0) or 0),
        "small_cap": float(cap_alloc.get("small_cap", 0) or 0),
    }

    # If no actual data, estimate from NAV volatility
    if sum(actual.values()) == 0:
        nav_history = fund.historical_nav or []
        if len(nav_history) > 60:
            navs = [float(n.get("nav", 0)) for n in nav_history[-252:] if n.get("nav")]
            if len(navs) > 30:
                vol = float(np.std(np.diff(navs) / np.array(navs[:-1])) * np.sqrt(252) * 100)
                if vol < 12:
                    actual = {"large_cap": 75, "mid_cap": 15, "small_cap": 10}
                elif vol < 18:
                    actual = {"large_cap": 45, "mid_cap": 35, "small_cap": 20}
                else:
                    actual = {"large_cap": 20, "mid_cap": 30, "small_cap": 50}

    drift = {}
    total_drift = 0
    for key in mandate:
        d = actual.get(key, 0) - mandate.get(key, 0)
        drift[key] = round(d, 1)
        total_drift += abs(d)

    return {
        "scheme_code": scheme_code, "fund_name": fund.scheme_name,
        "category": fund.category,
        "mandate": mandate, "actual": actual, "drift": drift,
        "total_drift_pct": round(total_drift / 2, 1),
        "drift_detected": total_drift / 2 > 10,
        "severity": "High" if total_drift / 2 > 20 else "Medium" if total_drift / 2 > 10 else "Low",
        "warning": f"Fund has drifted {round(total_drift/2, 1)}% from its {fund.category} mandate" if total_drift / 2 > 10 else None,
    }


@router.get("/{scheme_code}/drawdown-recovery")
async def drawdown_recovery(scheme_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")
    nav_history = fund.historical_nav or []
    if len(nav_history) < 30:
        raise HTTPException(400, "Insufficient NAV history")
    from app.services.analysis.risk import calculate_drawdown_recovery
    events = calculate_drawdown_recovery(nav_history)
    avg_recovery = sum(e.get("recovery_months", 0) for e in events if not e.get("still_recovering")) / max(len([e for e in events if not e.get("still_recovering")]), 1)
    return {"scheme_code": scheme_code, "fund_name": fund.scheme_name, "drawdown_events": events, "avg_recovery_months": round(avg_recovery, 1), "total_events": len(events)}


# ------------------------------------------------------------------
# Smart Recommendations (risk-aware scoring)
# ------------------------------------------------------------------

@router.post("/admin/fix-risk-metrics")
async def admin_fix_risk_metrics(
    request: Request,
    limit: int = Query(100, ge=1, le=250),
    db: AsyncSession = Depends(get_db),
):
    """Backfill exact-code and locally computed risk metadata."""
    _check_admin(request)
    from app.services.data_sources.metadata_enrichment import (
        MetadataEnrichmentService,
    )

    service = MetadataEnrichmentService(db)
    try:
        return await service.enrich_batch(
            limit=limit,
            field="risk_metrics",
            include_mfdata=True,
        )
    finally:
        await service.close()


# ──────────────────────────────────────────────────────────────────────────
# BULK METADATA BACKFILL — fixes NULL category / return_1y / historical_nav
# for the ~3000 funds inserted by bulk_seed_from_amfi (NAV-only stubs).
# ──────────────────────────────────────────────────────────────────────────
@router.post("/admin/backfill-metadata")
@limiter.limit("20/hour")
async def admin_backfill_metadata(
    request: Request,
    limit: int = Query(100, ge=1, le=250),
    only_missing: str = Query("category", pattern="^(category|return_1y|either|all)$"),
    db: AsyncSession = Depends(get_db),
):
    """Enrich current AMFI schemes from exact-code sources only."""
    _check_admin(request)
    from app.services.data_sources.metadata_enrichment import (
        MetadataEnrichmentService,
    )

    field = {
        "category": "category",
        "return_1y": "return_1y",
        "either": "all",
        "all": "all",
    }[only_missing]
    service = MetadataEnrichmentService(db)
    try:
        result = await service.enrich_batch(
            limit=limit,
            field=field,
            include_mfdata=True,
        )
    finally:
        await service.close()
    return {"mode": only_missing, **result}


# ──────────────────────────────────────────────────────────────────────────
# LOCAL-DRIVEN BACKFILL HELPERS
#   /admin/incomplete-codes — list codes missing category/return_1y
#   /admin/upsert-metadata  — bulk apply pre-computed metadata to many funds
# Workflow: local script lists incomplete codes, fetches MFApi locally
# (which is reliable from non-Azure IPs), POSTs results back in bulk.
# ──────────────────────────────────────────────────────────────────────────
@router.get("/admin/incomplete-codes")
async def admin_incomplete_codes(
    request: Request,
    missing: str = Query("category", pattern="^(category|return_1y|either|aum|expense_ratio|sharpe|risk_metrics|all)$"),
    scope: str = Query("current", pattern="^(current|all)$"),
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List scheme_codes with missing metadata. Required header: X-Admin-Secret.

    missing values:
      - category: NULL category
      - return_1y: NULL return_1y
      - either: NULL category OR return_1y
      - aum: NULL or 0 aum_cr
      - expense_ratio: NULL or 0 expense_ratio
      - sharpe: NULL sharpe_ratio
      - risk_metrics: NULL aum_cr OR expense_ratio OR sharpe_ratio
      - all: ANY of (category, return_1y, aum_cr, expense_ratio, sharpe_ratio) is NULL
    """
    _check_admin(request)
    from app.models.models import FundCache as FC

    if missing == "category":
        cond = FC.category.is_(None)
    elif missing == "return_1y":
        cond = FC.return_1y.is_(None)
    elif missing == "either":
        cond = or_(FC.category.is_(None), FC.return_1y.is_(None))
    elif missing == "aum":
        cond = or_(FC.aum_cr.is_(None), FC.aum_cr == 0)
    elif missing == "expense_ratio":
        cond = or_(FC.expense_ratio.is_(None), FC.expense_ratio == 0)
    elif missing == "sharpe":
        cond = FC.sharpe_ratio.is_(None)
    elif missing == "risk_metrics":
        cond = or_(
            FC.aum_cr.is_(None), FC.aum_cr == 0,
            FC.expense_ratio.is_(None), FC.expense_ratio == 0,
            FC.sharpe_ratio.is_(None),
        )
    else:  # all
        cond = or_(
            FC.category.is_(None), FC.return_1y.is_(None),
            FC.aum_cr.is_(None), FC.aum_cr == 0,
            FC.expense_ratio.is_(None), FC.expense_ratio == 0,
            FC.sharpe_ratio.is_(None),
        )

    active_status = or_(
        FC.fund_status.is_(None),
        FC.fund_status.notin_(["discontinued", "likely_closed", "metadata_unavailable"]),
    )
    filters = [
        active_status,
        FC.latest_nav.isnot(None),
        cond,
    ]
    if scope == "current":
        latest_membership = (
            await db.execute(select(func.max(FC.amfi_last_seen_at)))
        ).scalar_one()
        if latest_membership is None:
            raise HTTPException(
                status_code=503,
                detail="Current AMFI membership has not been synchronized",
            )
        filters.append(FC.amfi_last_seen_at == latest_membership)

    stmt = (
        select(FC.scheme_code, FC.scheme_name)
        .where(*filters)
        .order_by(FC.scheme_code)
        .offset(offset)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()

    # Total count for progress reporting
    cnt_stmt = (
        select(func.count(FC.scheme_code))
        .where(*filters)
    )
    total = (await db.execute(cnt_stmt)).scalar() or 0

    return {
        "total_missing": total,
        "returned": len(rows),
        "missing": missing,
        "scope": scope,
        "items": [{"scheme_code": r[0], "scheme_name": r[1]} for r in rows],
    }


@router.post("/admin/upsert-metadata")
@limiter.limit("600/hour")
async def admin_upsert_metadata(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Bulk-apply pre-computed metadata to many funds.

    Required header: ``X-Admin-Secret``.

    Body:
        {"source": "mfapi_exact",
         "as_of": "2026-07-16",
         "updates": [
            {"scheme_code": "122639",
             "source_scheme_code": "122639",
             "category": "Equity Scheme - Flexi Cap Fund",  # optional
             "sub_category": "Flexi Cap Fund",              # optional
             "amc": "PPFAS Mutual Fund",                    # optional
             "scheme_type": "Open Ended Schemes",           # optional
             "fund_manager": "Rajeev Thakkar",              # optional
             "risk_label": "Very High",                     # optional
             "return_1y": 12.45,                            # optional
             "return_3y": 18.20, "return_5y": 22.5,         # optional
             "aum_cr": 128966.0,                            # optional
             "expense_ratio": 0.77,                         # optional
             "sharpe_ratio": 1.16, "sortino_ratio": 1.55,   # optional
             "std_deviation": 11.6, "beta": 0.95,           # optional
             "alpha": 1.5, "max_drawdown": -17.5,           # optional
             "historical_nav": [...up to 1095 entries...]   # optional
            },
            ...
        ]}

    Source-specific field allowlists prevent a fuzzy or unrelated source from
    populating financial metrics. Max 500 updates per call.
    """
    _check_admin(request)
    import math

    from app.models.models import FundCache as FC

    body = await request.json()
    source = body.get("source")
    allowed_fields = {
        "mfapi_exact": {
            "category", "sub_category", "amc", "scheme_type",
            "return_1y", "return_3y", "return_5y", "return_10y",
            "sharpe_ratio", "sortino_ratio", "std_deviation", "max_drawdown",
            "historical_nav",
        },
        "mfdata_exact": {"aum_cr", "expense_ratio", "risk_label"},
        "official_amc_disclosure": {
            "aum_cr", "expense_ratio", "fund_manager", "risk_label",
        },
        "amfi_official": {
            "category", "sub_category", "amc", "scheme_type",
            "latest_nav", "nav_date",
        },
    }
    if source not in allowed_fields:
        raise HTTPException(400, "unsupported or missing metadata source")
    as_of_raw = body.get("as_of")
    try:
        as_of = datetime.fromisoformat(str(as_of_raw)[:10])
    except (TypeError, ValueError):
        raise HTTPException(400, "as_of must be an ISO date") from None

    updates = body.get("updates") or []
    if not isinstance(updates, list):
        raise HTTPException(400, "updates must be a list")
    if len(updates) > 500:
        raise HTTPException(400, "max 500 updates per call")

    applied = 0
    not_found = 0
    sample = []

    for upd in updates:
        code = upd.get("scheme_code")
        if not code:
            continue
        if str(upd.get("source_scheme_code") or "") != str(code):
            raise HTTPException(
                400,
                f"{code}: source_scheme_code must match scheme_code",
            )
        supplied_fields = set(upd) - {"scheme_code", "source_scheme_code"}
        disallowed = supplied_fields - allowed_fields[source]
        if disallowed:
            raise HTTPException(
                400,
                f"{code}: fields not allowed for {source}: {sorted(disallowed)}",
            )
        fund_obj = (await db.execute(
            select(FC).where(FC.scheme_code == str(code))
        )).scalar_one_or_none()
        if not fund_obj:
            not_found += 1
            continue

        changed = {}

        # String fields — only fill if NULL
        for field in ("category", "sub_category", "amc", "scheme_type", "fund_manager", "risk_label"):
            v = upd.get(field)
            if v and not getattr(fund_obj, field, None):
                setattr(fund_obj, field, v)
                changed[field] = v

        # Numeric fields — only fill if NULL
        for field in ("return_1y", "return_3y", "return_5y", "return_10y",
                      "aum_cr", "expense_ratio", "sharpe_ratio", "sortino_ratio",
                      "std_deviation", "beta", "alpha", "max_drawdown"):
            if field not in allowed_fields[source]:
                continue
            v = upd.get(field)
            current = getattr(fund_obj, field, None)
            is_missing = current is None or (
                field in {"aum_cr", "expense_ratio"} and current <= 0
            )
            if v is None or not is_missing:
                continue
            try:
                parsed = float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{code}: invalid numeric {field}") from None
            if not math.isfinite(parsed):
                raise HTTPException(400, f"{code}: non-finite {field}")
            if field == "aum_cr" and parsed <= 0:
                raise HTTPException(400, f"{code}: aum_cr must be positive")
            if field == "expense_ratio" and not 0 < parsed <= 3:
                raise HTTPException(400, f"{code}: expense_ratio outside 0-3%")
            setattr(fund_obj, field, parsed)
            changed[field] = parsed

        nav = upd.get("historical_nav")
        if nav and isinstance(nav, list) and len(nav) >= 30:
            cur_len = len(fund_obj.historical_nav) if isinstance(fund_obj.historical_nav, list) else 0
            if cur_len < len(nav):
                fund_obj.historical_nav = nav[:1095]
                changed["historical_nav_len"] = len(fund_obj.historical_nav)

        latest_nav = upd.get("latest_nav") if source == "amfi_official" else None
        latest_nav_date = upd.get("nav_date")
        if latest_nav is not None and latest_nav_date:
            try:
                from datetime import datetime as _dt
                if isinstance(latest_nav_date, str):
                    new_dt = _dt.strptime(latest_nav_date[:10], "%Y-%m-%d")
                else:
                    new_dt = latest_nav_date
                if not fund_obj.nav_date or new_dt >= fund_obj.nav_date:
                    fund_obj.latest_nav = float(latest_nav)
                    fund_obj.nav_date = new_dt
                    changed["latest_nav"] = float(latest_nav)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{code}: invalid NAV observation") from None

        if changed:
            observed_at = datetime.utcnow()
            provenance = dict(fund_obj.metadata_provenance or {})
            for field in changed:
                provenance[field] = {
                    "source": source,
                    "status": "verified",
                    "observed_at": observed_at.isoformat(),
                    "as_of": as_of.date().isoformat(),
                }
            fund_obj.metadata_provenance = provenance
            fund_obj.metadata_attempted_at = observed_at
            fund_obj.metadata_refreshed_at = observed_at
            fund_obj.last_refreshed = observed_at
            sources = fund_obj.data_sources
            if isinstance(sources, str):
                sources = [sources]
            elif not isinstance(sources, list):
                sources = []
            fund_obj.data_sources = sorted(set(sources) | {source})
            applied += 1
            if len(sample) < 5:
                sample.append({"code": code, "changed": list(changed.keys())})

    try:
        await db.commit()
    except Exception as e:
        await db.rollback()
        raise HTTPException(500, f"commit failed: {e}")

    return {
        "applied": applied,
        "not_found": not_found,
        "received": len(updates),
        "source": source,
        "as_of": as_of.date().isoformat(),
        "sample_updates": sample,
    }
