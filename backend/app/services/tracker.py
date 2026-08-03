"""Daily jobs for SIP auto-tracking and portfolio snapshots."""
import logging
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import PortfolioHolding, Transaction, PortfolioSnapshot, FundCache

logger = logging.getLogger(__name__)

MFAPI_BASE = "https://api.mfapi.in/mf"


async def fetch_nav_on_date(scheme_code: str, target_date: date) -> float | None:
    """Fetch the NAV for a scheme on (or closest business day before) a given date."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(f"{MFAPI_BASE}/{scheme_code}")
            if resp.status_code != 200:
                logger.warning(
                    "NAV provider returned %s for scheme %s",
                    resp.status_code,
                    scheme_code,
                )
                return None
            data = resp.json().get("data", [])
            # data is [{date: "DD-MM-YYYY", nav: "123.45"}, ...] newest first
            target_str = target_date.strftime("%d-%m-%Y")
            # Try exact match first
            for entry in data:
                if entry.get("date") == target_str:
                    try:
                        return float(entry["nav"])
                    except (ValueError, TypeError):
                        pass
            # Fall back to closest earlier date (within 5 days)
            for days_back in range(1, 6):
                check = (target_date - timedelta(days=days_back)).strftime("%d-%m-%Y")
                for entry in data:
                    if entry.get("date") == check:
                        try:
                            return float(entry["nav"])
                        except (ValueError, TypeError):
                            pass
    except httpx.HTTPError as exc:
        logger.warning("NAV fetch failed for scheme %s: %s", scheme_code, exc)
    return None


async def process_sip_installments(db: AsyncSession, user_id: int | None = None) -> dict:
    """Auto-create SIP transactions for active SIPs, including missed past months.

    When ``user_id`` is provided the work is scoped to that user's holdings; the
    scheduler omits it to process every tenant's SIPs in the nightly batch.
    """
    today = date.today()
    conditions = [
        PortfolioHolding.is_sip == True,
        PortfolioHolding.sip_active == True,
        PortfolioHolding.sip_amount > 0,
    ]
    if user_id is not None:
        conditions.append(PortfolioHolding.user_id == user_id)
    result = await db.execute(
        select(PortfolioHolding).where(and_(*conditions))
    )
    holdings = result.scalars().all()

    created = 0
    skipped = 0
    for h in holdings:
        sip_day = h.sip_day or 1
        if h.sip_end_date and h.sip_end_date.date() < today:
            h.sip_active = False
            continue

        # Only process SIP installments AFTER the holding was added to this app.
        # The user's initial units + invested_amount already includes everything
        # before they added it. Processing from sip_start_date would DOUBLE-COUNT.
        start_date = h.created_at.date() if h.created_at else today
        # Generate all SIP dates from holding creation to today
        check_year, check_month = start_date.year, start_date.month
        while True:
            try:
                sip_date = date(check_year, check_month, min(sip_day, 28))
            except ValueError:
                sip_date = date(check_year, check_month, 28)

            # Stop if SIP date is in the future
            if sip_date > today:
                break

            # Idempotency: skip if transaction already exists
            existing = await db.execute(
                select(Transaction).where(
                    and_(
                        Transaction.holding_id == h.id,
                        Transaction.txn_date == sip_date,
                        Transaction.txn_type == "buy",
                        Transaction.is_auto == True,
                    )
                )
            )
            if existing.scalar_one_or_none():
                skipped += 1
            else:
                # Fetch NAV on SIP date
                nav = await fetch_nav_on_date(h.scheme_code, sip_date)
                units = round(h.sip_amount / nav, 6) if nav and nav > 0 else None  # Keep 6 decimals for precision

                txn = Transaction(
                    holding_id=h.id,
                    txn_date=sip_date,
                    txn_type="buy",
                    amount=h.sip_amount,
                    nav=nav,
                    units=units,
                    is_auto=True,
                    status="completed",
                )
                db.add(txn)

                if units and units > 0:
                    h.units = round((h.units or 0) + units, 6)  # 6 decimals internally (AMFI uses 4, keep 2 extra for precision)
                    h.invested_amount = round((h.invested_amount or 0) + h.sip_amount, 2)  # Rupees are exact, 2 is fine

                created += 1

            # Move to next month
            check_month += 1
            if check_month > 12:
                check_month = 1
                check_year += 1

    logger.info("SIP tracker: created=%d, skipped=%d", created, skipped)
    return {"created": created, "skipped": skipped}


async def take_portfolio_snapshot(db: AsyncSession, user_id: int | None = None) -> dict | None:
    """Capture a daily snapshot of the portfolio's total value.
    
    If user_id is provided, snapshot for that user only.
    Otherwise, snapshot for ALL users with holdings.
    """
    today = date.today()

    if user_id:
        return await _snapshot_for_user(db, user_id, today)

    # Snapshot all users with holdings
    holdings_result = await db.execute(select(PortfolioHolding.user_id).distinct())
    user_ids = [r[0] for r in holdings_result.all()]
    results = {}
    for uid in user_ids:
        r = await _snapshot_for_user(db, uid, today)
        if r:
            results[uid] = r
    return results if results else None


async def _snapshot_for_user(db: AsyncSession, user_id: int, today: date) -> dict | None:
    """Take a snapshot for a single user."""
    existing_result = await db.execute(
        select(PortfolioSnapshot).where(
            PortfolioSnapshot.snapshot_date == today,
            PortfolioSnapshot.user_id == user_id,
        )
    )
    existing_snapshot = existing_result.scalar_one_or_none()

    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user_id)
    )
    holdings = holdings_result.scalars().all()
    if not holdings:
        return None

    # Get latest NAVs from fund_cache
    codes = [h.scheme_code for h in holdings]
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(codes))
    )
    nav_map = {f.scheme_code: f.latest_nav for f in cache_result.scalars().all()}

    total_invested = 0.0
    total_current = 0.0
    per_fund = []

    for h in holdings:
        invested = float(h.invested_amount or 0)
        nav = nav_map.get(h.scheme_code)
        current_val = (nav * h.units) if nav and h.units else (float(h.current_value) if h.current_value else invested)
        total_invested += invested
        total_current += current_val
        per_fund.append({
            "scheme_code": h.scheme_code,
            "scheme_name": h.scheme_name,
            "invested": round(invested, 2),
            "current_value": round(current_val, 2),
            "units": h.units,
            "nav": nav,
        })

    gain = total_current - total_invested
    gain_pct = (gain / total_invested * 100) if total_invested > 0 else 0.0

    # Update existing or create new snapshot
    if existing_snapshot:
        existing_snapshot.total_invested = round(total_invested, 2)
        existing_snapshot.total_current_value = round(total_current, 2)
        existing_snapshot.total_gain = round(gain, 2)
        existing_snapshot.total_gain_pct = round(gain_pct, 4)
        existing_snapshot.num_holdings = len(holdings)
        existing_snapshot.per_fund = per_fund
        logger.info("Updated snapshot for user %d: invested=%.2f, current=%.2f, gain=%.2f%%", user_id, total_invested, total_current, gain_pct)
    else:
        snapshot = PortfolioSnapshot(
            user_id=user_id,
            snapshot_date=today,
            total_invested=round(total_invested, 2),
            total_current_value=round(total_current, 2),
            total_gain=round(gain, 2),
            total_gain_pct=round(gain_pct, 4),
            num_holdings=len(holdings),
            per_fund=per_fund,
        )
        db.add(snapshot)
        logger.info("Snapshot for user %d: invested=%.2f, current=%.2f, gain=%.2f%%", user_id, total_invested, total_current, gain_pct)
    return {"invested": total_invested, "current": total_current, "gain_pct": gain_pct}


async def backfill_snapshots(db: AsyncSession, days: int = 30, user_id: int | None = None) -> int:
    """Backfill missing daily snapshots using historical NAV data from fund_cache."""
    query = select(PortfolioHolding)
    if user_id:
        query = query.where(PortfolioHolding.user_id == user_id)
    holdings_result = await db.execute(query)
    holdings = holdings_result.scalars().all()
    if not holdings:
        return 0

    # Group holdings by user
    from collections import defaultdict
    user_holdings: dict[int, list] = defaultdict(list)
    for h in holdings:
        user_holdings[h.user_id].append(h)

    all_codes = [h.scheme_code for h in holdings]
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(all_codes))
    )
    nav_histories = {}
    for f in cache_result.scalars().all():
        if f.historical_nav:
            nav_by_date = {}
            for entry in f.historical_nav:
                d = entry.get("date")
                n = entry.get("nav")
                if d and n:
                    nav_by_date[d] = float(n)
            nav_histories[f.scheme_code] = nav_by_date

    created = 0
    for uid, u_holdings in user_holdings.items():
        # Find existing snapshot dates for this user
        existing_result = await db.execute(
            select(PortfolioSnapshot.snapshot_date).where(
                PortfolioSnapshot.user_id == uid,
                PortfolioSnapshot.snapshot_date >= date.today() - timedelta(days=days)
            )
        )
        existing_dates = {r[0] for r in existing_result.all()}

        for days_ago in range(days, 0, -1):
            snap_date = date.today() - timedelta(days=days_ago)
            if snap_date in existing_dates:
                continue
            if snap_date.weekday() >= 5:
                continue

            date_str = snap_date.strftime("%d-%m-%Y")
            total_invested = 0.0
            total_current = 0.0
            per_fund = []
            has_data = False

            for h in u_holdings:
                invested = float(h.invested_amount or 0)
                nav_hist = nav_histories.get(h.scheme_code, {})
                nav = nav_hist.get(date_str)
                if nav is None:
                    for offset in range(1, 4):
                        alt_date = (snap_date - timedelta(days=offset)).strftime("%d-%m-%Y")
                        nav = nav_hist.get(alt_date)
                        if nav:
                            break
                current_val = (nav * h.units) if nav and h.units else invested
                if nav:
                    has_data = True
                total_invested += invested
                total_current += current_val
                per_fund.append({
                    "scheme_code": h.scheme_code,
                    "invested": round(invested, 2),
                    "current_value": round(current_val, 2),
                    "units": h.units,
                    "nav": nav,
                })

            if not has_data:
                continue

            gain = total_current - total_invested
            gain_pct = (gain / total_invested * 100) if total_invested > 0 else 0.0

            snapshot = PortfolioSnapshot(
                user_id=uid,
                snapshot_date=snap_date,
                total_invested=round(total_invested, 2),
                total_current_value=round(total_current, 2),
                total_gain=round(gain, 2),
                total_gain_pct=round(gain_pct, 4),
                num_holdings=len(u_holdings),
                per_fund=per_fund,
            )
            db.add(snapshot)
            created += 1

    logger.info("Backfilled %d snapshots", created)
    return created
