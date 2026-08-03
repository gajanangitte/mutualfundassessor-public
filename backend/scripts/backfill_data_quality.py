"""Backfill data quality for the curated fund universe.

Fixes the root cause of bad recommendations: most FundCache rows have NULL
historical_nav, NULL category, and bad scraped Sharpe values. This script
walks the curated universe (top_picks.CATEGORY_FUNDS), refreshes each fund
through the data aggregator (which now ALWAYS recomputes Sharpe locally),
and reports what was filled.

Run from the backend directory:

    cd backend
    python -m scripts.backfill_data_quality                  # full universe
    python -m scripts.backfill_data_quality --limit 20       # smoke test
    python -m scripts.backfill_data_quality --category equity_largecap
    python -m scripts.backfill_data_quality --code 122639    # single fund
    python -m scripts.backfill_data_quality --force          # ignore staleness window

The script is idempotent. Safe to run repeatedly.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from typing import Optional

from sqlalchemy import select

from app.core.database import async_session
from app.models.models import FundCache
from app.services.data_sources.aggregator import DataAggregator
from app.services.ml.top_picks import CATEGORY_FUNDS


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("backfill")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("aggregator").setLevel(logging.WARNING)


def _summarise(fund: Optional[FundCache]) -> dict:
    if fund is None:
        return {"present": False}
    nav_count = len(fund.historical_nav or []) if fund.historical_nav else 0
    return {
        "present": True,
        "name": fund.scheme_name,
        "category": fund.category,
        "nav_count": nav_count,
        "return_1y": fund.return_1y,
        "return_3y": fund.return_3y,
        "return_5y": fund.return_5y,
        "sharpe": fund.sharpe_ratio,
        "expense_ratio": fund.expense_ratio,
        "aum_cr": fund.aum_cr,
    }


def _diff_summary(before: dict, after: dict) -> str:
    parts: list[str] = []
    for key in ("category", "nav_count", "return_1y", "return_3y",
                "sharpe", "expense_ratio", "aum_cr"):
        b = before.get(key)
        a = after.get(key)
        if b != a:
            parts.append(f"{key}: {b!r} -> {a!r}")
    return ", ".join(parts) if parts else "no change"


def _select_funds(args: argparse.Namespace) -> list[tuple[str, str]]:
    if args.code:
        for cat_funds in CATEGORY_FUNDS.values():
            for code, name in cat_funds:
                if code == args.code:
                    return [(code, name)]
        return [(args.code, "")]

    if args.category:
        if args.category not in CATEGORY_FUNDS:
            raise SystemExit(
                f"Unknown category {args.category!r}. "
                f"Available: {', '.join(sorted(CATEGORY_FUNDS.keys()))}"
            )
        return list(CATEGORY_FUNDS[args.category])

    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for cat in sorted(CATEGORY_FUNDS.keys()):
        for code, name in CATEGORY_FUNDS[cat]:
            if code in seen:
                continue
            seen.add(code)
            out.append((code, name))

    if args.limit:
        out = out[: args.limit]
    return out


async def _refresh_one(
    aggregator: DataAggregator, code: str, name: str, force: bool,
) -> tuple[dict, dict]:
    existing = await aggregator.db.execute(
        select(FundCache).where(FundCache.scheme_code == code)
    )
    before = _summarise(existing.scalar_one_or_none())

    try:
        fund = await aggregator.refresh_fund(
            scheme_code=code,
            scheme_name=name or None,
            force=force,
        )
        after = _summarise(fund)
    except Exception as exc:
        logger.warning("  X %s (%s): %s", code, name or "?", exc)
        return before, {"present": False, "error": str(exc)}

    return before, after


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--limit", type=int, default=None,
                        help="Process at most N funds (smoke test)")
    parser.add_argument("--category", type=str, default=None,
                        help="Only process this category key from CATEGORY_FUNDS")
    parser.add_argument("--code", type=str, default=None,
                        help="Process a single scheme code")
    parser.add_argument("--force", action="store_true",
                        help="Ignore staleness window - always re-fetch")
    parser.add_argument("--concurrency", type=int, default=4,
                        help="Number of funds to refresh in parallel (default 4)")
    args = parser.parse_args()

    funds = _select_funds(args)
    logger.info("Processing %d fund(s)", len(funds))

    started_at = datetime.utcnow()
    stats = {
        "total": len(funds),
        "ok": 0,
        "failed": 0,
        "filled_navs": 0,
        "filled_category": 0,
        "fixed_sharpe": 0,
    }

    sem = asyncio.Semaphore(max(1, args.concurrency))

    async def _bounded(code: str, name: str) -> None:
        async with sem:
            async with async_session() as db:
                aggregator = DataAggregator(db)
                before, after = await _refresh_one(aggregator, code, name, args.force)

            if not after.get("present"):
                stats["failed"] += 1
                return

            stats["ok"] += 1
            if not before.get("nav_count") and after.get("nav_count"):
                stats["filled_navs"] += 1
            if not before.get("category") and after.get("category"):
                stats["filled_category"] += 1
            if (before.get("sharpe") or 0) != (after.get("sharpe") or 0):
                stats["fixed_sharpe"] += 1

            diff = _diff_summary(before, after)
            logger.info("  OK %s (%s): %s", code, after.get("name") or name, diff)

    await asyncio.gather(*[_bounded(c, n) for c, n in funds])

    elapsed = (datetime.utcnow() - started_at).total_seconds()
    logger.info(
        "Done in %.1fs - total=%d ok=%d failed=%d filled_navs=%d "
        "filled_category=%d fixed_sharpe=%d",
        elapsed,
        stats["total"], stats["ok"], stats["failed"],
        stats["filled_navs"], stats["filled_category"], stats["fixed_sharpe"],
    )
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
