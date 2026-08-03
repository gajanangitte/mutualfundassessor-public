"""Bulk NAV updater using AMFI's official NAVAll.txt file.

Downloads a single 1.6MB file containing ALL ~17,000 scheme NAVs
and updates the entire FundCache table in one pass.

This replaces the old fund-by-fund approach (500/day via MFApi)
with a single HTTP request that covers ALL funds instantly.

Usage:
    from app.services.data_sources.amfi_bulk_nav import bulk_update_navs
    updated = await bulk_update_navs(db_session)
"""
import asyncio
import logging
import threading
import time
from datetime import datetime

import requests

logger = logging.getLogger(__name__)

AMFI_NAV_URLS = (
    "https://portal.amfiindia.com/spages/NAVAll.txt",
    "https://www.amfiindia.com/spages/NAVAll.txt",
)
USER_AGENT = "MutualFundAssessor/2.0"
_feed_cache: dict[str, dict] = {}
_feed_cache_at = 0.0
_feed_failure_at = 0.0
_feed_cache_lock = threading.Lock()
_feed_fetch_lock = threading.Lock()
_bulk_update_lock = threading.Lock()


def _parse_amfi_nav_text(text: str) -> dict[str, dict]:
    """Parse AMFI's semicolon-delimited NAV feed."""
    nav_map = {}
    current_amc = None
    current_section = None
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if ";" not in line:
            if line.startswith("Scheme Code"):
                continue
            if "mutual fund" in line.lower():
                current_amc = line
            else:
                current_section = line
            continue

        parts = line.split(";")
        if len(parts) < 6:
            continue

        scheme_code = parts[0].strip()
        if not scheme_code.isdigit():
            continue

        nav_str = parts[4].strip()
        if not nav_str or nav_str in ("N.A.", "-"):
            continue

        try:
            nav_val = float(nav_str)
        except ValueError:
            continue
        if nav_val <= 0:
            continue

        nav_date = None
        for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                nav_date = datetime.strptime(parts[5].strip(), fmt)
                break
            except ValueError:
                continue
        if nav_date is None:
            continue

        section = current_section or ""
        scheme_type = section.split("(", 1)[0].strip() or None
        category = None
        if "(" in section and section.endswith(")"):
            category = section.split("(", 1)[1][:-1].strip() or None

        nav_map[scheme_code] = {
            "nav": nav_val,
            "date": nav_date,
            "scheme_name": parts[3].strip(),
            "isin": parts[1].strip() or None,
            "amc": current_amc,
            "amfi_scheme_type": scheme_type,
            "amfi_category": category,
        }
    return nav_map


def fetch_amfi_nav_all(cache_ttl_seconds: int = 0) -> dict[str, dict]:
    """Download and parse AMFI's NAVAll.txt file.

    Returns dict of scheme_code -> {nav, date, scheme_name, isin}.
    Single HTTP request, ~1.6MB, covers ALL ~17,000 schemes.
    """
    global _feed_cache, _feed_cache_at, _feed_failure_at

    now = time.monotonic()
    if cache_ttl_seconds > 0:
        with _feed_cache_lock:
            if _feed_cache and now - _feed_cache_at < cache_ttl_seconds:
                return _feed_cache
            if _feed_failure_at and now - _feed_failure_at < cache_ttl_seconds:
                return {}

    with _feed_fetch_lock:
        now = time.monotonic()
        if cache_ttl_seconds > 0:
            with _feed_cache_lock:
                if _feed_cache and now - _feed_cache_at < cache_ttl_seconds:
                    return _feed_cache
                if _feed_failure_at and now - _feed_failure_at < cache_ttl_seconds:
                    return {}

        last_error = None
        nav_map = {}
        for url in AMFI_NAV_URLS:
            try:
                response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
                response.raise_for_status()
                nav_map = _parse_amfi_nav_text(response.text)
                if nav_map:
                    break
                last_error = RuntimeError(f"AMFI returned no valid NAV rows from {url}")
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("AMFI NAV download failed from %s: %s", url, exc)

        if not nav_map:
            with _feed_cache_lock:
                _feed_failure_at = time.monotonic()
            logger.error("Failed to download AMFI NAVAll.txt: %s", last_error or "empty feed")
            return {}

        with _feed_cache_lock:
            _feed_cache = nav_map
            _feed_cache_at = time.monotonic()
            _feed_failure_at = 0.0

    latest_date = max(item["date"] for item in nav_map.values())
    logger.info(
        "Parsed %d scheme NAVs from AMFI NAVAll.txt (latest date: %s)",
        len(nav_map),
        latest_date.strftime("%Y-%m-%d"),
    )
    return nav_map


async def load_amfi_nav_all(cache_ttl_seconds: int = 0) -> dict[str, dict]:
    """Load the official feed without blocking the application event loop."""
    return await asyncio.to_thread(fetch_amfi_nav_all, cache_ttl_seconds)


async def _finish_refresh_run(db, run, status: str, stats: dict, error: str | None = None) -> None:
    run.status = status
    run.completed_at = datetime.utcnow()
    official_date = stats.get("official_nav_date")
    if official_date:
        run.official_nav_date = datetime.fromisoformat(official_date)
    run.funds_in_db = stats.get("funds_in_db")
    run.funds_matched = stats.get("matched")
    run.funds_updated = stats.get("updated")
    run.coverage_pct = stats.get("coverage_pct")
    run.details = stats
    run.error = error
    await db.commit()


async def bulk_update_navs(db, source: str = "unspecified") -> dict:
    """Bulk-update tracked NAVs from AMFI without overwriting newer data."""
    from app.models.models import DataRefreshRun, FundCache
    from sqlalchemy import select, text

    if not _bulk_update_lock.acquire(blocking=False):
        return {"status": "already_running", "source": source}

    run = DataRefreshRun(
        source=source,
        status="running",
        started_at=datetime.utcnow(),
    )
    try:
        db.add(run)
        await db.commit()
        await db.refresh(run)

        nav_map = await load_amfi_nav_all(cache_ttl_seconds=0)
        if not nav_map:
            stats = {
                "status": "failed",
                "source": source,
                "error": "Could not download AMFI NAVAll.txt",
            }
            await _finish_refresh_run(db, run, "failed", stats, stats["error"])
            return stats

        result = await db.execute(select(FundCache.scheme_code, FundCache.nav_date))
        existing = {code: nav_date for code, nav_date in result.all()}
        matched_codes = set(existing) & set(nav_map)
        matched_code_list = sorted(matched_codes)
        codes_to_update = [
            code
            for code in matched_code_list
            if existing[code] is None or nav_map[code]["date"] >= existing[code]
        ]
        skipped_newer = len(matched_codes) - len(codes_to_update)

        updated = 0
        failed = 0
        membership_updated = 0
        membership_failed = 0
        batch_size = 500
        observed_at = datetime.utcnow()
        membership_statement = text(
            """
            UPDATE fund_cache
            SET scheme_name = :scheme_name,
                amc = COALESCE(:amc, amc),
                amfi_last_seen_at = :observed_at,
                amfi_scheme_type = :amfi_scheme_type,
                amfi_category = :amfi_category,
                fund_status = 'active',
                fund_status_note = NULL
            WHERE scheme_code = :code
            """
        )
        update_statement = text(
            """
            UPDATE fund_cache
            SET latest_nav = :nav,
                nav_date = :nav_date
            WHERE scheme_code = :code
              AND (nav_date IS NULL OR nav_date <= :nav_date)
            """
        )

        for i in range(0, len(matched_code_list), batch_size):
            batch_codes = matched_code_list[i:i + batch_size]
            params = [
                {
                    "scheme_name": nav_map[code]["scheme_name"],
                    "amc": nav_map[code].get("amc"),
                    "observed_at": observed_at,
                    "amfi_scheme_type": nav_map[code].get("amfi_scheme_type"),
                    "amfi_category": nav_map[code].get("amfi_category"),
                    "code": code,
                }
                for code in batch_codes
            ]
            try:
                result = await db.execute(membership_statement, params)
                await db.commit()
                membership_updated += (
                    result.rowcount
                    if result.rowcount is not None and result.rowcount >= 0
                    else len(batch_codes)
                )
            except Exception:
                await db.rollback()
                membership_failed += len(batch_codes)
                logger.exception(
                    "AMFI membership batch update failed at offset %d",
                    i,
                )

        for i in range(0, len(codes_to_update), batch_size):
            batch_codes = codes_to_update[i:i + batch_size]
            params = [
                {
                    "nav": nav_map[code]["nav"],
                    "nav_date": nav_map[code]["date"],
                    "code": code,
                }
                for code in batch_codes
            ]
            try:
                result = await db.execute(update_statement, params)
                await db.commit()
                updated += (
                    result.rowcount
                    if result.rowcount is not None and result.rowcount >= 0
                    else len(batch_codes)
                )
            except Exception:
                await db.rollback()
                failed += len(batch_codes)
                logger.exception("AMFI NAV batch update failed at offset %d", i)

        official_latest = max(item["date"] for item in nav_map.values())
        status = (
            "success"
            if failed == 0 and membership_failed == 0
            else "partial"
        )
        stats = {
            "status": status,
            "source": source,
            "official_nav_date": official_latest.strftime("%Y-%m-%d"),
            "total_amfi_schemes": len(nav_map),
            "funds_in_db": len(existing),
            "matched": len(matched_codes),
            "updated": updated,
            "membership_updated": membership_updated,
            "failed": failed + membership_failed,
            "nav_failed": failed,
            "membership_failed": membership_failed,
            "skipped_newer": skipped_newer,
            "coverage_pct": round(len(matched_codes) / len(existing) * 100, 1) if existing else 0,
        }
        await _finish_refresh_run(
            db,
            run,
            status,
            stats,
            (
                f"{failed} NAV and {membership_failed} membership rows failed"
                if failed or membership_failed
                else None
            ),
        )
        logger.info(
            "Bulk NAV update: %d/%d matched funds updated (%.1f%% DB coverage), official date: %s",
            updated,
            len(matched_codes),
            stats["coverage_pct"],
            stats["official_nav_date"],
        )
        return stats
    except Exception as exc:
        await db.rollback()
        logger.exception("Bulk AMFI NAV update failed")
        stats = {
            "status": "failed",
            "source": source,
            "error": type(exc).__name__,
        }
        try:
            await _finish_refresh_run(db, run, "failed", stats, str(exc)[:1000])
        except Exception:
            await db.rollback()
            logger.exception("Could not persist failed AMFI refresh status")
        return stats
    finally:
        _bulk_update_lock.release()


async def bulk_seed_from_amfi(db, direct_growth_only: bool = True) -> dict:
    """Seed the entire fund universe from AMFI NAVAll.txt into an empty DB.

    Downloads ~14,000 scheme NAVs and inserts Direct Plan Growth funds
    into FundCache. Used for initial database population or recovery.
    """
    from app.models.models import FundCache
    from sqlalchemy import select, text

    nav_map = await load_amfi_nav_all(cache_ttl_seconds=0)
    if not nav_map:
        return {"status": "failed", "error": "Could not download AMFI NAVAll.txt"}

    # Get existing codes to avoid duplicates
    result = await db.execute(select(FundCache.scheme_code))
    existing_codes = {row[0] for row in result.all()}

    now = datetime.utcnow()
    inserted = 0
    skipped = 0

    for code, data in nav_map.items():
        if code in existing_codes:
            skipped += 1
            continue

        name = data["scheme_name"]
        name_lower = name.lower()

        # Filter to Direct Plan Growth only (skip Regular, IDCW, Dividend, Bonus)
        if direct_growth_only:
            if "direct" not in name_lower:
                continue
            if any(kw in name_lower for kw in ["idcw", "dividend", "bonus", "payout"]):
                continue

        try:
            await db.execute(
                text("""INSERT INTO fund_cache (
                            scheme_code, scheme_name, amc, latest_nav, nav_date,
                            amfi_last_seen_at, amfi_scheme_type, amfi_category, fund_status
                         )
                         VALUES (
                            :code, :name, :amc, :nav, :nav_date,
                            :now, :amfi_scheme_type, :amfi_category, 'active'
                         )
                         ON CONFLICT (scheme_code) DO UPDATE SET
                            scheme_name = :name,
                            amc = COALESCE(:amc, fund_cache.amc),
                            latest_nav = CASE
                                WHEN fund_cache.nav_date IS NULL OR fund_cache.nav_date <= :nav_date
                                THEN :nav ELSE fund_cache.latest_nav
                            END,
                            nav_date = CASE
                                WHEN fund_cache.nav_date IS NULL OR fund_cache.nav_date <= :nav_date
                                THEN :nav_date ELSE fund_cache.nav_date
                            END,
                            amfi_last_seen_at = :now,
                            amfi_scheme_type = :amfi_scheme_type,
                            amfi_category = :amfi_category,
                            fund_status = 'active',
                            fund_status_note = NULL"""),
                {"code": code, "name": name, "nav": data["nav"],
                 "nav_date": data["date"], "now": now, "amc": data.get("amc"),
                 "amfi_scheme_type": data.get("amfi_scheme_type"),
                 "amfi_category": data.get("amfi_category")}
            )
            inserted += 1
        except Exception as e:
            logger.debug("Insert failed for %s: %s", code, e)

        # Commit every 500
        if inserted % 500 == 0 and inserted > 0:
            try:
                await db.commit()
                logger.info("Bulk seed progress: %d inserted", inserted)
            except Exception:
                await db.rollback()

    # Final commit
    try:
        await db.commit()
    except Exception:
        await db.rollback()

    stats = {
        "status": "success",
        "total_amfi_schemes": len(nav_map),
        "inserted": inserted,
        "skipped_existing": skipped,
        "nav_date": max(item["date"] for item in nav_map.values()).strftime("%Y-%m-%d") if nav_map else None,
    }
    logger.info("Bulk seed: %d Direct Growth funds inserted from AMFI", inserted)
    return stats
