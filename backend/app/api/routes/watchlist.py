from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from app.core.database import get_db
from app.core.auth import get_current_user
from app.models.models import FundCache, WatchlistItem
from slowapi import Limiter
from slowapi.util import get_remote_address
from datetime import datetime

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


@limiter.limit("60/minute")
@router.get("")
async def get_watchlist(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        result = await db.execute(
            select(WatchlistItem).where(WatchlistItem.user_id == user.id).order_by(WatchlistItem.added_at.desc())
        )
        items = result.scalars().all()
    except Exception:
        # Table may not exist yet — return empty
        return []

    # Enrich with current NAV from cache
    enriched = []
    for w in items:
        fund = await db.execute(select(FundCache).where(FundCache.scheme_code == w.scheme_code))
        fund = fund.scalar_one_or_none()
        current_nav = float(fund.latest_nav) if fund and fund.latest_nav else w.nav_at_add
        nav_change = round(((current_nav - w.nav_at_add) / w.nav_at_add) * 100, 2) if w.nav_at_add and w.nav_at_add > 0 else 0

        enriched.append({
            "scheme_code": w.scheme_code,
            "scheme_name": w.scheme_name,
            "nav_at_add": w.nav_at_add,
            "current_nav": current_nav,
            "nav_change_pct": nav_change,
            "category": w.category,
            "target_nav": w.target_nav,
            "alert_direction": w.alert_direction,
            "is_triggered": w.is_triggered,
            "triggered_at": w.triggered_at.isoformat() if w.triggered_at else None,
            "note": w.note,
            "added_at": w.added_at.isoformat() if w.added_at else None,
        })

    return {"items": enriched, "count": len(enriched)}


@limiter.limit("30/minute")
@router.post("")
async def add_to_watchlist(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    body = await request.json()
    scheme_code = body.get("scheme_code", "")
    target_nav = body.get("target_nav")
    alert_direction = body.get("alert_direction", "below")
    note = body.get("note", "")

    if not scheme_code:
        raise HTTPException(400, "scheme_code required")
    if alert_direction not in ("below", "above", None):
        raise HTTPException(400, "alert_direction must be 'below' or 'above'")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found in our database. Try searching first.")

    existing = await db.execute(
        select(WatchlistItem).where(and_(WatchlistItem.user_id == user.id, WatchlistItem.scheme_code == scheme_code))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(400, "Fund already in watchlist")

    item = WatchlistItem(
        user_id=user.id,
        scheme_code=scheme_code,
        scheme_name=fund.scheme_name,
        category=fund.category,
        nav_at_add=float(fund.latest_nav or 0),
        target_nav=target_nav,
        alert_direction=alert_direction if target_nav else None,
        note=note,
    )
    db.add(item)
    await db.commit()
    return {
        "message": "Added to watchlist",
        "item": {
            "scheme_code": item.scheme_code,
            "scheme_name": item.scheme_name,
            "current_nav": item.nav_at_add,
            "category": item.category,
            "target_nav": item.target_nav,
            "alert_direction": item.alert_direction,
            "added_at": item.added_at.isoformat() if item.added_at else None,
        },
    }


@limiter.limit("30/minute")
@router.put("/{scheme_code}")
async def update_watchlist_alert(request: Request, scheme_code: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Update alert target for a watchlist item."""
    body = await request.json()
    result = await db.execute(
        select(WatchlistItem).where(and_(WatchlistItem.user_id == user.id, WatchlistItem.scheme_code == scheme_code))
    )
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(404, "Fund not in watchlist")

    if "target_nav" in body:
        item.target_nav = body["target_nav"]
    if "alert_direction" in body:
        item.alert_direction = body["alert_direction"]
    if "note" in body:
        item.note = body["note"]
    # Reset trigger if target changed
    if "target_nav" in body or "alert_direction" in body:
        item.is_triggered = False
        item.triggered_at = None
        item.email_sent = False

    await db.commit()
    return {"message": "Alert updated"}


@limiter.limit("30/minute")
@router.delete("/{scheme_code}")
async def remove_from_watchlist(request: Request, scheme_code: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(WatchlistItem).where(and_(WatchlistItem.user_id == user.id, WatchlistItem.scheme_code == scheme_code))
    )
    item = result.scalar_one_or_none()
    if item:
        await db.delete(item)
        await db.commit()
    return {"message": "Removed from watchlist"}
