import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, or_, select, update
from app.core.database import get_db
from app.core.auth import get_current_user
from app.models.models import (
    AnalysisHistory,
    DashboardVisit,
    Donation,
    GoalFundMapping,
    Portfolio,
    PortfolioHolding,
    PortfolioSnapshot,
    Review,
    ScoringConfig,
    SharedReport,
    Transaction,
    UserGoal,
    UserProfile,
    WatchlistItem,
)

# Published grievance / data-rights contact (DPDP Act, 2023 §13).
GRIEVANCE_CONTACT_EMAIL = os.getenv(
    "GRIEVANCE_CONTACT_EMAIL", "privacy@example.com"
)
from app.services.analysis.fund_scorer import _WEIGHT_KEYS, normalize_weights
from app.models.schemas import (
    UserProfileCreate, UserProfileUpdate, UserProfileResponse,
    GoalCreate, GoalResponse,
)

router = APIRouter()


@router.get("/profile", response_model=UserProfileResponse | None)
async def get_profile(user: UserProfile = Depends(get_current_user)):
    return user


@router.post("/profile", response_model=UserProfileResponse)
async def create_profile(
    data: UserProfileCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # User already exists via get_current_user — just update it
    if user.monthly_salary > 0:
        raise HTTPException(400, "Profile already exists. Use PUT to update.")
    for key, val in data.model_dump().items():
        setattr(user, key, val)
    await db.flush()
    await db.refresh(user, attribute_names=["goals", "holdings"])
    return user


@router.put("/profile", response_model=UserProfileResponse)
async def update_profile(
    data: UserProfileUpdate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    for key, val in data.model_dump(exclude_unset=True).items():
        setattr(user, key, val)
    await db.flush()
    await db.refresh(user, attribute_names=["goals", "holdings"])
    return user


@router.post("/goals", response_model=GoalResponse)
async def add_goal(
    data: GoalCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = UserGoal(user_id=user.id, **data.model_dump())
    db.add(goal)
    await db.flush()
    await db.refresh(goal)
    return goal


@router.delete("/goals/{goal_id}")
async def delete_goal(
    goal_id: int,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(UserGoal).where(UserGoal.id == goal_id, UserGoal.user_id == user.id)
    )
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(404, "Goal not found")
    await db.delete(goal)
    await db.commit()
    return {"deleted": True}


# ------------------------------------------------------------------
# F12 — Goal-Fund Mapping  (DB-persisted)
# ------------------------------------------------------------------


@router.post("/goals/{goal_id}/funds")
async def map_funds_to_goal(goal_id: str, request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    body = await request.json()
    holding_ids = body.get("holding_ids", [])
    gid = int(goal_id)
    # Remove old mappings
    old = await db.execute(select(GoalFundMapping).where(GoalFundMapping.user_id == user.id, GoalFundMapping.goal_id == gid))
    for row in old.scalars().all():
        await db.delete(row)
    # Insert new
    for hid in holding_ids:
        db.add(GoalFundMapping(user_id=user.id, goal_id=gid, holding_id=int(hid)))
    await db.commit()
    return {"message": f"Mapped {len(holding_ids)} funds to goal", "goal_id": goal_id, "holding_ids": holding_ids}


@router.get("/goals/{goal_id}/funds")
async def get_goal_funds(goal_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    gid = int(goal_id)
    result = await db.execute(select(GoalFundMapping).where(GoalFundMapping.user_id == user.id, GoalFundMapping.goal_id == gid))
    mappings = result.scalars().all()
    holding_ids = [m.holding_id for m in mappings]
    return {"goal_id": goal_id, "holding_ids": holding_ids}


# ------------------------------------------------------------------
# Email notification preferences
# ------------------------------------------------------------------


def _notification_preferences(user: UserProfile) -> dict:
    from app.services.email_service import is_email_enabled

    return {
        "weekly_digest": bool(user.weekly_digest_enabled),
        "nav_alerts": user.nav_alerts_enabled is not False,
        "email": user.email,
        "email_available": bool(user.email),
        "delivery_available": is_email_enabled(),
        "last_digest_sent_at": (
            user.last_digest_sent_at.isoformat()
            if user.last_digest_sent_at
            else None
        ),
    }


@router.get("/notification-preferences")
async def get_notifications(user: UserProfile = Depends(get_current_user)):
    return _notification_preferences(user)


@router.put("/notification-preferences")
async def update_notifications(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    for field in ("weekly_digest", "nav_alerts"):
        if field in body and not isinstance(body[field], bool):
            raise HTTPException(400, f"{field} must be true or false.")
    weekly_digest = body.get(
        "weekly_digest",
        bool(user.weekly_digest_enabled),
    )
    nav_alerts = body.get(
        "nav_alerts",
        user.nav_alerts_enabled is not False,
    )

    enabling_without_email = any(
        body.get(field) is True
        for field in ("weekly_digest", "nav_alerts")
    ) and not user.email
    if enabling_without_email:
        raise HTTPException(
            400,
            "Sign in with an email account before enabling email reminders.",
        )

    user.weekly_digest_enabled = weekly_digest
    user.nav_alerts_enabled = nav_alerts
    await db.flush()
    return {
        "message": "Email reminder preferences saved",
        **_notification_preferences(user),
    }


# ------------------------------------------------------------------
# i16 — Hindi localization (stub endpoint)
# ------------------------------------------------------------------

@router.get("/locale/{lang}")
async def get_locale(lang: str):
    """Get UI strings for localization."""
    locales = {
        "hi": {
            "dashboard": "डैशबोर्ड", "portfolio": "पोर्टफोलियो", "analysis": "विश्लेषण",
            "suggestions": "सुझाव", "explorer": "एक्सप्लोरर", "profile": "प्रोफ़ाइल",
            "glossary": "शब्दावली", "compare": "तुलना करें", "top_funds": "शीर्ष फंड",
            "add_fund": "फंड जोड़ें", "search": "खोजें", "monthly_salary": "मासिक वेतन",
            "risk_tolerance": "जोखिम सहनशीलता", "conservative": "रूढ़िवादी",
            "moderate": "मध्यम", "aggressive": "आक्रामक", "invested": "निवेशित",
            "current_value": "वर्तमान मूल्य", "returns": "रिटर्न", "score": "स्कोर",
            "loading": "लोड हो रहा है...", "error": "कुछ गलत हो गया",
        },
        "en": {}  # Default
    }
    return locales.get(lang, locales["en"])


# ------------------------------------------------------------------
# Returning-user summary
# ------------------------------------------------------------------


def _next_sip_date(sip_day: int, today: date) -> date:
    day = max(1, min(int(sip_day), 28))
    candidate = date(today.year, today.month, day)
    if candidate >= today:
        return candidate
    if today.month == 12:
        return date(today.year + 1, 1, day)
    return date(today.year, today.month + 1, day)


@router.get("/return-summary")
async def get_return_summary(
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Summarize portfolio activity and next actions for the current user."""
    now = datetime.utcnow()

    visit_result = await db.execute(
        select(DashboardVisit).where(DashboardVisit.user_id == user.id)
    )
    visit = visit_result.scalar_one_or_none()
    if visit is None:
        visit = DashboardVisit(user_id=user.id, last_visit_at=now)
        db.add(visit)
    elif now - visit.last_visit_at >= timedelta(hours=6):
        visit.previous_visit_at = visit.last_visit_at
        visit.last_visit_at = now
    previous_visit = visit.previous_visit_at

    history_result = await db.execute(
        select(AnalysisHistory)
        .where(
            AnalysisHistory.user_id == user.id,
            AnalysisHistory.analysis_type.in_(("portfolio", "suggestions")),
        )
        .order_by(AnalysisHistory.created_at.desc())
    )
    latest_by_type = {}
    for item in history_result.scalars().all():
        latest_by_type.setdefault(item.analysis_type, item)

    def _history_payload(kind: str):
        item = latest_by_type.get(kind)
        if not item or not item.created_at:
            return None
        return {
            "created_at": item.created_at.isoformat(),
            "age_days": max(0, (now - item.created_at).days),
        }

    portfolio_analysis = _history_payload("portfolio")
    suggestions_analysis = _history_payload("suggestions")

    sip_result = await db.execute(
        select(PortfolioHolding).where(
            PortfolioHolding.user_id == user.id,
            PortfolioHolding.is_sip.is_(True),
            PortfolioHolding.sip_day.isnot(None),
            or_(
                PortfolioHolding.sip_active.is_(True),
                PortfolioHolding.sip_active.is_(None),
            ),
        )
    )
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    upcoming_sips = []
    for holding in sip_result.scalars().all():
        next_date = _next_sip_date(holding.sip_day, today)
        upcoming_sips.append({
            "scheme_code": holding.scheme_code,
            "scheme_name": holding.scheme_name,
            "amount": holding.sip_amount,
            "date": next_date.isoformat(),
            "days_until": (next_date - today).days,
        })
    upcoming_sips.sort(key=lambda item: (item["days_until"], item["scheme_name"]))

    alert_result = await db.execute(
        select(WatchlistItem)
        .where(
            WatchlistItem.user_id == user.id,
            WatchlistItem.is_triggered.is_(True),
        )
        .order_by(WatchlistItem.triggered_at.desc(), WatchlistItem.added_at.desc())
    )
    alerts = alert_result.scalars().all()

    latest_snapshot_result = await db.execute(
        select(PortfolioSnapshot)
        .where(PortfolioSnapshot.user_id == user.id)
        .order_by(PortfolioSnapshot.snapshot_date.desc())
        .limit(1)
    )
    latest_snapshot = latest_snapshot_result.scalar_one_or_none()
    portfolio_change = None
    if previous_visit and latest_snapshot:
        baseline_result = await db.execute(
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.user_id == user.id,
                PortfolioSnapshot.snapshot_date <= previous_visit.date(),
            )
            .order_by(PortfolioSnapshot.snapshot_date.desc())
            .limit(1)
        )
        baseline = baseline_result.scalar_one_or_none()
        if baseline:
            amount = latest_snapshot.total_current_value - baseline.total_current_value
            pct = (
                amount / baseline.total_current_value * 100
                if baseline.total_current_value
                else 0.0
            )
            portfolio_change = {
                "amount": round(amount, 2),
                "pct": round(pct, 2),
                "from_date": baseline.snapshot_date.isoformat(),
                "to_date": latest_snapshot.snapshot_date.isoformat(),
            }

    await db.flush()
    return {
        "previous_visit": previous_visit.isoformat() if previous_visit else None,
        "current_visit": visit.last_visit_at.isoformat(),
        "portfolio_change": portfolio_change,
        "latest_analysis": {
            "portfolio": portfolio_analysis,
            "suggestions": suggestions_analysis,
        },
        "analysis_is_stale": (
            portfolio_analysis is None or portfolio_analysis["age_days"] >= 7
        ),
        "active_sip_count": len(upcoming_sips),
        "sips_due_within_7_days": sum(
            1 for item in upcoming_sips if item["days_until"] <= 7
        ),
        "upcoming_sips": upcoming_sips[:3],
        "triggered_watchlist_count": len(alerts),
        "triggered_watchlist": [
            {
                "scheme_code": item.scheme_code,
                "scheme_name": item.scheme_name,
                "triggered_at": (
                    item.triggered_at.isoformat() if item.triggered_at else None
                ),
            }
            for item in alerts[:3]
        ],
    }


# ------------------------------------------------------------------
# i23 — WhatsApp alerts stub
# ------------------------------------------------------------------

@router.put("/alert-channels")
async def update_alert_channels(request: Request, user=Depends(get_current_user)):
    body = await request.json()
    return {
        "message": "Alert channel preferences saved",
        "channels": {
            "email": body.get("email", True),
            "whatsapp": body.get("whatsapp", False),
            "push": body.get("push", False),
        },
        "note": "WhatsApp alerts coming soon. Email alerts are active.",
    }


# ---------------------------------------------------------------------------
# Scoring Lab — per-user saved ranking configuration
# ---------------------------------------------------------------------------

def _validate_weights(raw: dict) -> dict:
    """Validate a weights payload: keys ⊆ the 6 dimensions, values non-negative
    numbers, at least one positive. Returns the cleaned raw weights (not yet
    normalised — normalisation happens at scoring time)."""
    if not isinstance(raw, dict) or not raw:
        raise HTTPException(400, "weights must be a non-empty object")
    unknown = set(raw) - set(_WEIGHT_KEYS)
    if unknown:
        raise HTTPException(400, f"unknown weight keys: {', '.join(sorted(unknown))}")
    cleaned = {}
    for k, v in raw.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"weight '{k}' must be a number")
        if fv < 0:
            raise HTTPException(400, f"weight '{k}' must be non-negative")
        cleaned[k] = fv
    if sum(cleaned.values()) <= 0:
        raise HTTPException(400, "at least one weight must be greater than zero")
    return cleaned


def _config_payload(cfg: ScoringConfig | None) -> dict:
    if not cfg:
        return {"saved": False, "weights": None, "category": None, "settings": None, "updated_at": None}
    return {
        "saved": True,
        "weights": cfg.weights,
        "normalized_weights": normalize_weights(cfg.weights),
        "category": cfg.category,
        "settings": cfg.settings or None,
        "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
    }


@router.get("/scoring-config")
async def get_scoring_config(
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the current user's saved Scoring Lab config (or saved=false)."""
    result = await db.execute(select(ScoringConfig).where(ScoringConfig.user_id == user.id))
    return _config_payload(result.scalar_one_or_none())


@router.put("/scoring-config")
async def save_scoring_config(
    body: dict,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create or update the current user's saved ranking weights (upsert)."""
    weights = _validate_weights(body.get("weights"))
    category = body.get("category")
    if category is not None and (not isinstance(category, str) or len(category) > 50):
        raise HTTPException(400, "category must be a string ≤ 50 chars")
    # Optional Scoring-Engine knobs (filters + behaviour) — validated/clamped.
    settings = None
    if body.get("settings") is not None:
        from app.services.analysis.fund_scorer import normalize_settings
        settings = normalize_settings(body.get("settings"))

    result = await db.execute(select(ScoringConfig).where(ScoringConfig.user_id == user.id))
    cfg = result.scalar_one_or_none()
    if cfg:
        cfg.weights = weights
        cfg.category = category
        cfg.settings = settings
    else:
        cfg = ScoringConfig(user_id=user.id, weights=weights, category=category, settings=settings)
        db.add(cfg)
    await db.flush()
    await db.refresh(cfg)
    return _config_payload(cfg)


@router.delete("/scoring-config")
async def delete_scoring_config(
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reset (delete) the user's saved config."""
    result = await db.execute(select(ScoringConfig).where(ScoringConfig.user_id == user.id))
    cfg = result.scalar_one_or_none()
    if cfg:
        await db.delete(cfg)
        await db.flush()
    return {"saved": False, "message": "Config reset to default"}


# ---------------------------------------------------------------------------
# DPDP Act, 2023 — Data Principal rights
#   GET    /api/user/export   → right to access / data portability (§11)
#   DELETE /api/user/account  → right to erasure (§12)
# ---------------------------------------------------------------------------


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


@router.get("/export")
async def export_my_data(
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return a machine-readable copy of all personal data held for this account.

    Fulfils the Data Principal's right to access information (DPDP Act, 2023).
    Only the requesting account's own data is returned.
    """
    uid = user.id

    goals = (await db.execute(
        select(UserGoal).where(UserGoal.user_id == uid).order_by(UserGoal.created_at)
    )).scalars().all()

    holdings = (await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == uid)
        .order_by(PortfolioHolding.created_at)
    )).scalars().all()

    holding_ids = [h.id for h in holdings]
    txns = []
    if holding_ids:
        txns = (await db.execute(
            select(Transaction).where(Transaction.holding_id.in_(holding_ids))
            .order_by(Transaction.txn_date)
        )).scalars().all()

    snapshots = (await db.execute(
        select(PortfolioSnapshot).where(PortfolioSnapshot.user_id == uid)
        .order_by(PortfolioSnapshot.snapshot_date)
    )).scalars().all()

    watchlist = (await db.execute(
        select(WatchlistItem).where(WatchlistItem.user_id == uid)
        .order_by(WatchlistItem.added_at)
    )).scalars().all()

    cfg = (await db.execute(
        select(ScoringConfig).where(ScoringConfig.user_id == uid)
    )).scalar_one_or_none()

    return {
        "export_generated_at": datetime.utcnow().isoformat() + "Z",
        "notice": (
            "This is a copy of the personal data Mutual Fund Assessor holds about "
            "your account, provided under your right to access personal data "
            "(Digital Personal Data Protection Act, 2023). For any question or "
            f"grievance, contact {GRIEVANCE_CONTACT_EMAIL}."
        ),
        "account": {
            "id": user.id,
            "display_name": user.display_name,
            "email": user.email,
            "photo_url": user.photo_url,
            "is_guest": (user.firebase_uid or "").startswith("guest:"),
            "monthly_salary": user.monthly_salary,
            "monthly_commitment": user.monthly_commitment,
            "risk_tolerance": user.risk_tolerance.value if user.risk_tolerance else None,
            "tax_regime": user.tax_regime,
            "weekly_digest_enabled": bool(user.weekly_digest_enabled),
            "nav_alerts_enabled": user.nav_alerts_enabled is not False,
            "created_at": _iso(user.created_at),
            "updated_at": _iso(user.updated_at),
        },
        "goals": [
            {
                "goal_type": g.goal_type.value if g.goal_type else None,
                "target_amount": g.target_amount,
                "timeline_years": g.timeline_years,
                "description": g.description,
                "created_at": _iso(g.created_at),
            }
            for g in goals
        ],
        "holdings": [
            {
                "scheme_code": h.scheme_code,
                "scheme_name": h.scheme_name,
                "units": h.units,
                "purchase_date": _iso(h.purchase_date),
                "purchase_nav": h.purchase_nav,
                "invested_amount": h.invested_amount,
                "current_value": h.current_value,
                "is_sip": bool(h.is_sip),
                "sip_amount": h.sip_amount,
                "sip_day": h.sip_day,
                "sip_active": h.sip_active,
                "created_at": _iso(h.created_at),
            }
            for h in holdings
        ],
        "transactions": [
            {
                "scheme_code": next(
                    (h.scheme_code for h in holdings if h.id == t.holding_id), None
                ),
                "txn_date": _iso(t.txn_date),
                "txn_type": t.txn_type,
                "amount": t.amount,
                "nav": t.nav,
                "units": t.units,
                "is_auto": bool(t.is_auto),
                "status": t.status,
            }
            for t in txns
        ],
        "portfolio_snapshots": [
            {
                "snapshot_date": _iso(s.snapshot_date),
                "total_invested": s.total_invested,
                "total_current_value": s.total_current_value,
                "total_gain": s.total_gain,
                "total_gain_pct": s.total_gain_pct,
                "num_holdings": s.num_holdings,
            }
            for s in snapshots
        ],
        "watchlist": [
            {
                "scheme_code": w.scheme_code,
                "scheme_name": w.scheme_name,
                "category": w.category,
                "target_nav": w.target_nav,
                "alert_direction": w.alert_direction,
                "is_triggered": bool(w.is_triggered),
                "note": w.note,
                "added_at": _iso(w.added_at),
            }
            for w in watchlist
        ],
        "scoring_lab_config": (
            {
                "weights": cfg.weights,
                "category": cfg.category,
                "settings": cfg.settings,
                "updated_at": _iso(cfg.updated_at),
            }
            if cfg
            else None
        ),
    }


@router.delete("/account")
async def delete_my_account(
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Permanently erase this account and all associated personal data.

    Fulfils the Data Principal's right to erasure (DPDP Act, 2023). Child rows
    are deleted explicitly (SQLite does not enforce ON DELETE CASCADE), so the
    behaviour is identical on SQLite and PostgreSQL. Payment records are retained
    for statutory/tax purposes but de-linked from the person.
    """
    uid = user.id

    holding_ids_subq = select(PortfolioHolding.id).where(PortfolioHolding.user_id == uid)
    await db.execute(delete(Transaction).where(Transaction.holding_id.in_(holding_ids_subq)))
    await db.execute(delete(GoalFundMapping).where(GoalFundMapping.user_id == uid))
    await db.execute(delete(PortfolioHolding).where(PortfolioHolding.user_id == uid))
    await db.execute(delete(UserGoal).where(UserGoal.user_id == uid))
    await db.execute(delete(PortfolioSnapshot).where(PortfolioSnapshot.user_id == uid))
    await db.execute(delete(WatchlistItem).where(WatchlistItem.user_id == uid))
    await db.execute(delete(AnalysisHistory).where(AnalysisHistory.user_id == uid))
    await db.execute(delete(DashboardVisit).where(DashboardVisit.user_id == uid))
    await db.execute(delete(Portfolio).where(Portfolio.user_id == uid))
    await db.execute(delete(Review).where(Review.user_id == uid))
    await db.execute(delete(SharedReport).where(SharedReport.user_id == uid))
    await db.execute(delete(ScoringConfig).where(ScoringConfig.user_id == uid))
    # Retain payment records for legal/tax compliance, but sever the personal link.
    await db.execute(update(Donation).where(Donation.user_id == uid).values(user_id=None))
    # Finally, the profile itself (email, name, salary, risk profile).
    await db.execute(delete(UserProfile).where(UserProfile.id == uid))
    await db.commit()

    return {
        "deleted": True,
        "message": (
            "Your account and all associated personal data have been permanently "
            "deleted. If you also signed in with Google or email, sign-in has been "
            "removed from this device. For confirmation or any grievance, contact "
            f"{GRIEVANCE_CONTACT_EMAIL}."
        ),
    }
