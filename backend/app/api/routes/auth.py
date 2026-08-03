"""Auth endpoints: /api/auth/me, /api/auth/migrate, /api/auth/sse-token, /api/auth/guest-id."""

import asyncio
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, _sign_guest_id, verify_signed_guest_id
from app.core.database import get_db
from app.models.models import (
    PortfolioHolding,
    PortfolioSnapshot,
    UserGoal,
    UserProfile,
)

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


@router.post("/guest-id")
@limiter.limit("20/minute")
async def create_guest_id(request: Request):
    """Generate a new signed guest ID for anonymous users."""
    import uuid
    guest_uuid = str(uuid.uuid4())
    signed = _sign_guest_id(guest_uuid)
    return {"guest_id": signed}


# In-memory store for short-lived SSE tokens: {token: (user_id, expires_at)}
_sse_tokens: dict[str, tuple[int, float]] = {}
_SSE_TOKEN_TTL = 300  # 5 minutes — accounts for network latency, cold starts
_SSE_MAX_TOKENS = 100  # Global cap (was 1000 — reduced to limit memory)
_SSE_MAX_PER_USER = 4  # Per-user cap to prevent single-user abuse
_sse_lock = asyncio.Lock()


def _cleanup_expired_tokens():
    now = time.time()
    expired = [k for k, v in _sse_tokens.items() if v[1] < now]
    for k in expired:
        del _sse_tokens[k]


@router.post("/sse-token")
async def create_sse_token(user: UserProfile = Depends(get_current_user)):
    """Generate a short-lived single-use token for SSE connections.

    This avoids passing Firebase tokens in URL query params.
    Token is valid for 5 minutes and deleted after first use.
    """
    async with _sse_lock:
        _cleanup_expired_tokens()
        if len(_sse_tokens) >= _SSE_MAX_TOKENS:
            raise HTTPException(429, "Too many pending tokens. Try again shortly.")
        # Per-user limit to prevent abuse
        user_token_count = sum(1 for v in _sse_tokens.values() if v[0] == user.id)
        if user_token_count >= _SSE_MAX_PER_USER:
            raise HTTPException(429, "Too many active sessions. Close other tabs first.")
        token = secrets.token_urlsafe(32)
        _sse_tokens[token] = (user.id, time.time() + _SSE_TOKEN_TTL)
    return {"sse_token": token, "expires_in": _SSE_TOKEN_TTL}


def validate_sse_token(token: str) -> int | None:
    """Validate and consume an SSE token. Returns user_id or None.

    Note: called from sync context in SSE endpoints. The asyncio.Lock
    is not used here because dict.pop is atomic under the GIL for
    single operations. The lock protects multi-step create/cleanup.
    """
    entry = _sse_tokens.pop(token, None)  # single-use: delete on read
    if entry is None:
        return None
    user_id, expires_at = entry
    if time.time() > expires_at:
        return None
    return user_id


@router.get("/me")
async def get_me(user: UserProfile = Depends(get_current_user)):
    """Return current user profile (from Firebase token or guest ID)."""
    return {
        "id": user.id,
        "firebase_uid": user.firebase_uid,
        "display_name": user.display_name,
        "email": user.email,
        "photo_url": user.photo_url,
        "is_guest": (user.firebase_uid or "").startswith("guest:"),
        "monthly_salary": user.monthly_salary,
        "risk_tolerance": user.risk_tolerance.value if user.risk_tolerance else "moderate",
    }


@router.post("/migrate")
async def migrate_guest_to_user(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Migrate guest data to a logged-in Firebase user.

    Called after a guest signs in. Moves all holdings, goals, snapshots
    from the guest account to the Firebase-authenticated account.
    """
    body = await request.json()
    guest_id = body.get("guest_id")
    if not guest_id:
        raise HTTPException(400, "guest_id is required")

    # The current user must be Firebase-authenticated (not a guest)
    if (user.firebase_uid or "").startswith("guest:"):
        raise HTTPException(400, "You must be logged in with Firebase to migrate guest data")

    # SECURITY: require a valid HMAC-signed guest token. Without this, any
    # signed-in user who learned a guest's raw UUID (leaked via URLs/logs)
    # could claim and destroy that guest's entire portfolio. Forging the
    # signature requires the server secret, so only the true owner (who holds
    # the signed token in their browser) can migrate.
    raw_uuid = verify_signed_guest_id(guest_id)
    if not raw_uuid:
        raise HTTPException(400, "Invalid or unsigned guest ID")

    # Find the guest user
    guest_uid = f"guest:{raw_uuid}"
    guest_result = await db.execute(
        select(UserProfile).where(UserProfile.firebase_uid == guest_uid)
    )
    guest = guest_result.scalar_one_or_none()
    if not guest:
        return {"migrated": False, "message": "No guest data found to migrate"}

    if guest.id == user.id:
        return {"migrated": False, "message": "Same user — no migration needed"}

    # Transfer holdings
    await db.execute(
        update(PortfolioHolding)
        .where(PortfolioHolding.user_id == guest.id)
        .values(user_id=user.id)
    )

    # Transfer goals
    await db.execute(
        update(UserGoal)
        .where(UserGoal.user_id == guest.id)
        .values(user_id=user.id)
    )

    # Transfer snapshots
    await db.execute(
        update(PortfolioSnapshot)
        .where(PortfolioSnapshot.user_id == guest.id)
        .values(user_id=user.id)
    )

    # Transfer the saved Scoring Lab config — only if the logged-in user doesn't
    # already have one (the unique user_id constraint forbids duplicates).
    from app.models.models import ScoringConfig
    guest_cfg = (await db.execute(
        select(ScoringConfig).where(ScoringConfig.user_id == guest.id)
    )).scalar_one_or_none()
    if guest_cfg:
        existing = (await db.execute(
            select(ScoringConfig).where(ScoringConfig.user_id == user.id)
        )).scalar_one_or_none()
        if existing is None:
            guest_cfg.user_id = user.id
        else:
            await db.delete(guest_cfg)

    # Copy over profile data if the logged-in user has empty profile
    if not user.monthly_salary and guest.monthly_salary:
        user.monthly_salary = guest.monthly_salary
        user.monthly_commitment = guest.monthly_commitment
        user.risk_tolerance = guest.risk_tolerance

    # Delete the guest user profile
    await db.delete(guest)
    await db.flush()

    return {"migrated": True, "message": "Guest data successfully migrated to your account"}
