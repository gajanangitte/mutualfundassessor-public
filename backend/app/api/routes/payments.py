"""Cashfree Payment Gateway integration for donations.

Secure flow:
1. POST /payments/create-order → creates Cashfree order + DB record
2. Frontend opens Cashfree checkout with payment_session_id
3. POST /payments/webhook → Cashfree notifies us, we verify signature + update DB
4. GET /payments/status/{order_id} → frontend polls for confirmation
5. GET /payments/check-access/{guest_id} → check if guest has active donation
"""
import base64
import hashlib
import hmac
import json
import logging
import math
import os
import uuid
from datetime import datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import Donation

logger = logging.getLogger(__name__)
router = APIRouter()

_CF_API_VERSION = "2025-01-01"

# Tier definitions: tier_id → (price, days, label)
TIERS = {
    "try":      {"amount": None, "days": 1,     "label": "1-Day Pass"},      # Any amount ₹1+
    "monthly":  {"amount": 49,   "days": 30,    "label": "Monthly"},
    "annual":   {"amount": 199,  "days": 365,   "label": "Annual"},
    "lifetime": {"amount": 499,  "days": 36500, "label": "Lifetime"},        # ~100 years
}


def _get_cf_config():
    """Read all Cashfree config at request time (KV references resolve after startup)."""
    app_id = os.getenv("CASHFREE_APP_ID", "")
    secret = os.getenv("CASHFREE_SECRET_KEY", "")
    env = os.getenv("CASHFREE_ENV", "production")
    base = "https://sandbox.cashfree.com/pg" if env == "sandbox" else "https://api.cashfree.com/pg"
    return app_id, secret, env, base


class CreateOrderBody(BaseModel):
    amount: float
    guest_id: str
    tier: str = "try"  # try, monthly, annual, lifetime
    name: str = "Supporter"
    email: str = ""
    phone: str = "9999999999"


@router.post("/create-order")
async def create_donation_order(body: CreateOrderBody, db: AsyncSession = Depends(get_db)):
    """Create a Cashfree order for a tiered donation. No login required."""
    app_id, secret, env, api_base = _get_cf_config()
    if not app_id or not secret:
        raise HTTPException(503, "Payment gateway not configured.")

    # Validate tier
    tier = TIERS.get(body.tier)
    if not tier:
        raise HTTPException(400, f"Invalid tier. Choose: {', '.join(TIERS.keys())}")

    # Validate amount matches tier (or any amount for "try")
    amount = body.amount
    if tier["amount"] is not None:
        amount = tier["amount"]  # Override with fixed tier price
    if amount < 1 or amount > 50000:
        raise HTTPException(400, "Amount must be between ₹1 and ₹50,000.")

    order_id = f"mfa_{uuid.uuid4().hex[:16]}"

    payload = {
        "order_id": order_id,
        "order_amount": round(float(amount), 2),
        "order_currency": "INR",
        "order_note": f"MF Assessor {tier['label']}",
        "customer_details": {
            "customer_id": body.guest_id[:50],
            "customer_name": body.name[:50],
            "customer_email": body.email[:100] or "supporter@mfassessor.app",
            "customer_phone": body.phone[:15],
        },
        "order_meta": {
            "return_url": f"{os.getenv('FRONTEND_URL', 'http://localhost:5173')}/payment-success?order_id={{order_id}}",
            "notify_url": f"{os.getenv('API_BASE_URL', 'http://localhost:8000')}/api/payments/webhook",
        },
    }

    headers = {
        "x-client-id": app_id,
        "x-client-secret": secret,
        "x-api-version": _CF_API_VERSION,
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(f"{api_base}/orders", json=payload, headers=headers)

        if resp.status_code not in (200, 201):
            logger.error("Cashfree order failed: %s %s", resp.status_code, resp.text[:500])
            raise HTTPException(502, f"Cashfree: {resp.status_code} {resp.text[:200]}")

        data = resp.json()

        # Save to DB
        donation = Donation(
            guest_id=body.guest_id,
            amount=amount,
            tier=body.tier,
            cashfree_order_id=order_id,
            payment_session_id=data.get("payment_session_id", ""),
            status="PENDING",
        )
        db.add(donation)
        await db.commit()

        return {
            "order_id": data.get("order_id", order_id),
            "payment_session_id": data.get("payment_session_id"),
            "order_amount": body.amount,
            "environment": env,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Cashfree API error: %s", e, exc_info=True)
        raise HTTPException(502, f"Gateway error: {str(e)[:150]}")


@router.post("/webhook")
async def cashfree_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Receive + verify payment status from Cashfree webhook."""
    body_bytes = await request.body()
    timestamp = request.headers.get("x-webhook-timestamp", "")
    signature = request.headers.get("x-webhook-signature", "")

    # Verify webhook signature (HMAC-SHA256)
    cf_secret = _get_cf_config()[1]
    if not cf_secret:
        logger.error("Cashfree webhook rejected because CASHFREE_SECRET_KEY is not configured")
        raise HTTPException(503, "Payment webhook is not configured")
    if not timestamp or not signature:
        logger.warning("Cashfree webhook missing authentication headers")
        raise HTTPException(400, "Missing webhook signature")

    data_to_sign = timestamp.encode() + body_bytes
    computed = hmac.new(cf_secret.encode(), data_to_sign, hashlib.sha256).digest()
    computed_sig = base64.b64encode(computed).decode()
    if not hmac.compare_digest(computed_sig, signature):
        logger.warning("Cashfree webhook signature mismatch")
        raise HTTPException(400, "Invalid webhook signature")

    try:
        payload = json.loads(body_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid webhook payload")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid webhook payload")

    event_data = payload.get("data", {})
    if not isinstance(event_data, dict):
        raise HTTPException(400, "Invalid webhook payload")
    order_data = event_data.get("order", {})
    payment_data = event_data.get("payment", {})
    if not isinstance(order_data, dict) or not isinstance(payment_data, dict):
        raise HTTPException(400, "Invalid webhook payload")
    order_id = order_data.get("order_id", "")
    payment_status = str(payment_data.get("payment_status", "")).upper()

    if not order_id:
        raise HTTPException(400, "Missing Cashfree order ID")

    result = await db.execute(
        select(Donation).where(Donation.cashfree_order_id == order_id)
    )
    donation = result.scalar_one_or_none()
    if not donation:
        logger.warning("Webhook for unknown order: %s", order_id)
        return {"status": "ignored"}

    if payment_status == "SUCCESS" and donation.status != "PAID":
        order_amount = order_data.get("order_amount")
        order_currency = str(order_data.get("order_currency", "")).upper()
        try:
            amount_matches = math.isclose(
                float(order_amount),
                float(donation.amount),
                rel_tol=0,
                abs_tol=0.01,
            )
        except (TypeError, ValueError):
            amount_matches = False
        if not amount_matches or order_currency != (donation.currency or "INR").upper():
            logger.warning("Cashfree webhook order details mismatch for %s", order_id)
            raise HTTPException(400, "Payment details do not match the order")

        donation.status = "PAID"
        donation.paid_at = datetime.utcnow()
        donation.donated_until = datetime.utcnow() + timedelta(days=TIERS.get(donation.tier or "try", TIERS["try"])["days"])
        await db.commit()
        logger.info("Donation PAID: %s ₹%.0f guest=%s", order_id, donation.amount, donation.guest_id)
    elif (
        donation.status != "PAID"
        and payment_status in ("FAILED", "CANCELLED", "VOID", "USER_DROPPED")
    ):
        await db.execute(
            update(Donation)
            .where(
                Donation.id == donation.id,
                Donation.status != "PAID",
            )
            .values(status="FAILED")
        )
        await db.commit()

    return {"status": "ok"}


@router.get("/status/{order_id}")
async def check_payment_status(order_id: str, db: AsyncSession = Depends(get_db)):
    """Check payment status — frontend polls this after checkout."""
    result = await db.execute(
        select(Donation).where(Donation.cashfree_order_id == order_id)
    )
    donation = result.scalar_one_or_none()
    if not donation:
        raise HTTPException(404, "Order not found")

    # If still pending, verify with Cashfree API directly
    app_id, secret, env, api_base = _get_cf_config()
    if donation.status == "PENDING" and app_id:
        try:
            headers = {
                "x-client-id": app_id,
                "x-client-secret": secret,
                "x-api-version": _CF_API_VERSION,
            }
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"{api_base}/orders/{order_id}/payments", headers=headers)
            if resp.status_code == 200:
                for p in resp.json():
                    if p.get("payment_status") == "SUCCESS":
                        donation.status = "PAID"
                        donation.paid_at = datetime.utcnow()
                        donation.donated_until = datetime.utcnow() + timedelta(days=TIERS.get(donation.tier or "try", TIERS["try"])["days"])
                        await db.commit()
                        break
        except Exception as e:
            logger.warning("Status check failed for %s: %s", order_id, e)

    return {
        "order_id": donation.cashfree_order_id,
        "status": donation.status.lower(),
        "amount": donation.amount,
        "donated_until": donation.donated_until.isoformat() if donation.donated_until else None,
    }


@router.get("/check-access/{guest_id}")
async def check_guest_access(guest_id: str, db: AsyncSession = Depends(get_db)):
    """Check if a guest has active paid access. Frontend syncs localStorage with this."""
    result = await db.execute(
        select(Donation).where(
            Donation.guest_id == guest_id,
            Donation.status == "PAID",
            Donation.donated_until > datetime.utcnow(),
        ).order_by(Donation.donated_until.desc()).limit(1)
    )
    donation = result.scalar_one_or_none()

    return {
        "has_access": donation is not None,
        "donated_until": donation.donated_until.isoformat() if donation else None,
    }


@router.get("/config")
async def payment_config():
    """Return public config for frontend including tier pricing."""
    app_id, _, env, _ = _get_cf_config()
    return {
        "enabled": bool(app_id),
        "environment": env,
        "tiers": {
            k: {"amount": v["amount"], "days": v["days"], "label": v["label"]}
            for k, v in TIERS.items()
        },
    }
