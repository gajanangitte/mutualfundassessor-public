import base64
import hashlib
import hmac
import json

import pytest
from sqlalchemy import select

from app.models.models import Donation


pytestmark = pytest.mark.asyncio(loop_scope="session")

_SECRET = "cashfree-test-secret"
_TIMESTAMP = "1784180000"


def _signed_request(payload: dict, secret: str = _SECRET):
    body = json.dumps(payload, separators=(",", ":")).encode()
    digest = hmac.new(
        secret.encode(),
        _TIMESTAMP.encode() + body,
        hashlib.sha256,
    ).digest()
    return body, {
        "content-type": "application/json",
        "x-webhook-timestamp": _TIMESTAMP,
        "x-webhook-signature": base64.b64encode(digest).decode(),
    }


def _payload(
    order_id: str = "mfa_test_order",
    status: str = "SUCCESS",
    amount: float = 49,
    currency: str = "INR",
):
    return {
        "type": "PAYMENT_SUCCESS_WEBHOOK",
        "data": {
            "order": {
                "order_id": order_id,
                "order_amount": amount,
                "order_currency": currency,
            },
            "payment": {"payment_status": status},
        },
    }


class TestCashfreeWebhookSecurity:
    async def test_rejects_missing_signature_headers(self, async_client, monkeypatch):
        monkeypatch.setenv("CASHFREE_SECRET_KEY", _SECRET)
        response = await async_client.post("/api/payments/webhook", json=_payload())
        assert response.status_code == 400
        assert response.json()["detail"] == "Missing webhook signature"

    async def test_rejects_invalid_signature(self, async_client, monkeypatch):
        monkeypatch.setenv("CASHFREE_SECRET_KEY", _SECRET)
        body, headers = _signed_request(_payload(), secret="wrong-secret")
        response = await async_client.post(
            "/api/payments/webhook",
            content=body,
            headers=headers,
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid webhook signature"

    async def test_rejects_when_webhook_secret_is_unset(
        self, async_client, monkeypatch
    ):
        monkeypatch.delenv("CASHFREE_SECRET_KEY", raising=False)
        body, headers = _signed_request(_payload())
        response = await async_client.post(
            "/api/payments/webhook",
            content=body,
            headers=headers,
        )
        assert response.status_code == 503

    async def test_valid_signature_marks_matching_order_paid(
        self, async_client, db_session, monkeypatch
    ):
        monkeypatch.setenv("CASHFREE_SECRET_KEY", _SECRET)
        donation = Donation(
            guest_id="payment-test-guest",
            amount=49,
            currency="INR",
            tier="monthly",
            cashfree_order_id="mfa_matching_order",
            status="PENDING",
        )
        db_session.add(donation)
        await db_session.commit()

        body, headers = _signed_request(_payload(order_id="mfa_matching_order"))
        response = await async_client.post(
            "/api/payments/webhook",
            content=body,
            headers=headers,
        )
        assert response.status_code == 200

        result = await db_session.execute(
            select(Donation).where(
                Donation.cashfree_order_id == "mfa_matching_order"
            )
        )
        stored = result.scalar_one()
        await db_session.refresh(stored)
        assert stored.status == "PAID"

    async def test_rejects_signed_amount_mismatch(
        self, async_client, db_session, monkeypatch
    ):
        monkeypatch.setenv("CASHFREE_SECRET_KEY", _SECRET)
        donation = Donation(
            guest_id="payment-test-guest",
            amount=49,
            currency="INR",
            tier="monthly",
            cashfree_order_id="mfa_amount_mismatch",
            status="PENDING",
        )
        db_session.add(donation)
        await db_session.commit()

        body, headers = _signed_request(
            _payload(order_id="mfa_amount_mismatch", amount=1)
        )
        response = await async_client.post(
            "/api/payments/webhook",
            content=body,
            headers=headers,
        )
        assert response.status_code == 400

        await db_session.refresh(donation)
        assert donation.status == "PENDING"

    async def test_failed_retry_cannot_downgrade_paid_order(
        self, async_client, db_session, monkeypatch
    ):
        monkeypatch.setenv("CASHFREE_SECRET_KEY", _SECRET)
        donation = Donation(
            guest_id="payment-test-guest",
            amount=49,
            currency="INR",
            tier="monthly",
            cashfree_order_id="mfa_paid_order",
            status="PAID",
        )
        db_session.add(donation)
        await db_session.commit()

        body, headers = _signed_request(
            _payload(order_id="mfa_paid_order", status="FAILED")
        )
        response = await async_client.post(
            "/api/payments/webhook",
            content=body,
            headers=headers,
        )
        assert response.status_code == 200

        await db_session.refresh(donation)
        assert donation.status == "PAID"
