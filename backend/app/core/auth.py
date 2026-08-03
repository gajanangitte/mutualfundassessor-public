"""Firebase Auth middleware + guest fallback.

Auth flow:
1. If Authorization: Bearer <token> header → verify Firebase ID token → get/create user by firebase_uid
2. If X-Guest-ID: <uuid> header → verify HMAC signature → get/create guest user
3. No header → reject; clients must first obtain a signed guest ID
"""

import hashlib
import hmac
import json
import logging
import os
import re
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.config import get_settings
from app.models.models import UserProfile

logger = logging.getLogger(__name__)


def _sign_guest_id(guest_uuid: str) -> str:
    """Create HMAC signature for a guest ID to prevent replay attacks."""
    secret = get_settings().GUEST_SECRET_KEY.encode()
    sig = hmac.new(secret, guest_uuid.encode(), hashlib.sha256).hexdigest()[:16]
    return f"{guest_uuid}.{sig}"


def _verify_guest_id(signed_id: str) -> str | None:
    """Verify HMAC signature and return the raw UUID, or None if invalid.

    A valid signed guest ID has the form ``<uuid>.<hmac16>``. Unsigned IDs are
    REJECTED — accepting them would let anyone impersonate a guest by supplying
    a known/leaked raw UUID (guest UUIDs travel in URLs and are recoverable
    from any signed token), turning the credential into a plaintext bearer id.
    """
    if not signed_id or "." not in signed_id:
        return None
    parts = signed_id.rsplit(".", 1)
    if len(parts) != 2:
        return None
    guest_uuid, sig = parts
    settings = get_settings()
    # Accept the current key or an optional rotation-fallback key (verify only).
    for secret in (settings.GUEST_SECRET_KEY, getattr(settings, "GUEST_SECRET_KEY_FALLBACK", "")):
        if not secret:
            continue
        expected = hmac.new(secret.encode(), guest_uuid.encode(), hashlib.sha256).hexdigest()[:16]
        if hmac.compare_digest(sig, expected):
            return guest_uuid
    return None


_GUEST_UUID_RE = re.compile(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    re.IGNORECASE,
)


def verify_signed_guest_id(signed_id: str) -> str | None:
    """Return the validated raw guest UUID from a signed ID, or None.

    Verifies BOTH the HMAC signature and the v4 UUID format. This is the single
    trusted entry point for turning an X-Guest-ID header / guest_id parameter
    into a user identity — used by get_current_user, the SSE streams, and the
    guest→account migration endpoint so none of them can be fed a raw UUID.
    """
    raw = _verify_guest_id(signed_id)
    if not raw or not _GUEST_UUID_RE.match(raw):
        return None
    return raw


_firebase_initialized = False


def _init_firebase():
    """Initialize Firebase Admin SDK (once)."""
    global _firebase_initialized
    if _firebase_initialized:
        return True

    try:
        import firebase_admin
        from firebase_admin import credentials

        # Already initialized by another module
        try:
            firebase_admin.get_app()
            _firebase_initialized = True
            return True
        except ValueError:
            pass

        from app.core.config import get_settings
        settings = get_settings()
        key = settings.FIREBASE_SERVICE_ACCOUNT_KEY

        if not key:
            logger.warning("FIREBASE_SERVICE_ACCOUNT_KEY not set — Firebase auth disabled, guest-only mode")
            return False

        # Key can be a file path or a JSON string
        if os.path.isfile(key):
            cred = credentials.Certificate(key)
        else:
            try:
                cred = credentials.Certificate(json.loads(key))
            except (json.JSONDecodeError, ValueError):
                logger.error("Invalid FIREBASE_SERVICE_ACCOUNT_KEY — must be file path or JSON string")
                return False

        firebase_admin.initialize_app(cred)
        _firebase_initialized = True
        logger.info("Firebase Admin SDK initialized")
        return True
    except ImportError:
        logger.warning("firebase-admin not installed — guest-only mode")
        return False
    except Exception as e:
        logger.error(f"Firebase init failed: {e}")
        return False


def _verify_firebase_token(token: str) -> Optional[dict]:
    """Verify a Firebase ID token and return decoded claims."""
    if not _init_firebase():
        return None
    try:
        from firebase_admin import auth
        decoded = auth.verify_id_token(token)
        return decoded
    except Exception as e:
        logger.warning(f"Firebase token verification failed: {e}")
        return None


async def _get_or_create_user(
    db: AsyncSession,
    firebase_uid: str,
    display_name: str = None,
    email: str = None,
    photo_url: str = None,
) -> UserProfile:
    """Find existing user by firebase_uid or create a new one."""
    result = await db.execute(
        select(UserProfile)
        .where(UserProfile.firebase_uid == firebase_uid)
        .options(selectinload(UserProfile.goals), selectinload(UserProfile.holdings))
    )
    user = result.scalar_one_or_none()

    if user:
        # Update profile info if changed
        changed = False
        if display_name and user.display_name != display_name:
            user.display_name = display_name
            changed = True
        if email and user.email != email:
            user.email = email
            changed = True
        if photo_url and user.photo_url != photo_url:
            user.photo_url = photo_url
            changed = True
        if changed:
            await db.flush()
        return user

    # Create new user — use sensible defaults; handle race condition
    user = UserProfile(
        firebase_uid=firebase_uid,
        display_name=display_name or "Guest",
        email=email,
        photo_url=photo_url,
        monthly_salary=0,
        monthly_commitment=0,
    )
    try:
        db.add(user)
        await db.flush()
        await db.refresh(user, attribute_names=["goals", "holdings"])
        return user
    except IntegrityError:
        await db.rollback()
        # Another request created the user concurrently — fetch it
        result = await db.execute(
            select(UserProfile)
            .where(UserProfile.firebase_uid == firebase_uid)
            .options(selectinload(UserProfile.goals), selectinload(UserProfile.holdings))
        )
        user = result.scalar_one_or_none()
        if user:
            return user
        raise


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    """FastAPI dependency: extract user from Firebase token or guest header.

    Priority:
    1. Authorization: Bearer <firebase_id_token>
    2. X-Guest-ID: <signed UUID>
    3. Reject requests without an identity
    """
    auth_header = request.headers.get("authorization", "")
    guest_id = request.headers.get("x-guest-id", "")

    # 1. Try Firebase token
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        claims = _verify_firebase_token(token)
        if claims:
            uid = claims.get("uid")
            if not uid:
                raise HTTPException(401, "Invalid token: missing user ID")
            return await _get_or_create_user(
                db,
                firebase_uid=uid,
                display_name=claims.get("name"),
                email=claims.get("email"),
                photo_url=claims.get("picture"),
            )
        # Token provided but invalid — don't fall through to guest
        raise HTTPException(401, "Invalid or expired authentication token")

    # 2. Try guest ID — MUST be a valid HMAC-signed token (raw/unsigned rejected)
    if guest_id:
        raw_uuid = verify_signed_guest_id(guest_id)
        if not raw_uuid:
            logger.warning("Rejected invalid/unsigned guest ID: %s...", guest_id[:12])
            raise HTTPException(400, "Invalid guest ID")
        guest_uid = f"guest:{raw_uuid}"
        return await _get_or_create_user(db, firebase_uid=guest_uid, display_name="Guest")

    # 3. Protected endpoints never mint hidden database-backed identities.
    # Clients must call /api/auth/guest-id first, then resend the signed token.
    raise HTTPException(401, "Authentication required")
