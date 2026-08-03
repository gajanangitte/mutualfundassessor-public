"""Email notification service for weekly digest and alerts.

Uses httpx to call email provider APIs (SendGrid/Resend).
Falls back to logging when no API key is configured.
"""

import logging
import os
from dataclasses import dataclass
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)

# Supported providers: sendgrid, resend
_PROVIDER = os.getenv("EMAIL_PROVIDER", "resend")
_API_KEY = os.getenv("EMAIL_API_KEY", "")
_FROM_EMAIL = os.getenv("EMAIL_FROM", "noreply@mutualfundassessor.web.app")
_FROM_NAME = "MF Assessor"


@dataclass
class EmailPayload:
    to: str
    subject: str
    html: str


async def send_email(payload: EmailPayload) -> bool:
    """Send an email via configured provider. Returns True on success."""
    if not _API_KEY:
        logger.info(f"Email not sent (no API key): to={payload.to}, subject={payload.subject}")
        return False

    try:
        if _PROVIDER == "resend":
            return await _send_resend(payload)
        elif _PROVIDER == "sendgrid":
            return await _send_sendgrid(payload)
        else:
            logger.warning(f"Unknown email provider: {_PROVIDER}")
            return False
    except Exception as e:
        logger.error(f"Email send failed: {e}")
        return False


async def _send_resend(payload: EmailPayload) -> bool:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {_API_KEY}"},
            json={
                "from": f"{_FROM_NAME} <{_FROM_EMAIL}>",
                "to": [payload.to],
                "subject": payload.subject,
                "html": payload.html,
            },
        )
        if resp.status_code in (200, 201):
            logger.info(f"Email sent via Resend to {payload.to}")
            return True
        logger.warning(f"Resend API error {resp.status_code}: {resp.text}")
        return False


async def _send_sendgrid(payload: EmailPayload) -> bool:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={
                "Authorization": f"Bearer {_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "personalizations": [{"to": [{"email": payload.to}]}],
                "from": {"email": _FROM_EMAIL, "name": _FROM_NAME},
                "subject": payload.subject,
                "content": [{"type": "text/html", "value": payload.html}],
            },
        )
        if resp.status_code in (200, 201, 202):
            logger.info(f"Email sent via SendGrid to {payload.to}")
            return True
        logger.warning(f"SendGrid API error {resp.status_code}: {resp.text}")
        return False


def build_weekly_digest_html(
    user_name: str,
    portfolio_summary: dict,
    top_movers: list[dict],
    action_items: list[str],
) -> str:
    """Build HTML for weekly portfolio digest email."""
    movers_html = ""
    for m in top_movers[:5]:
        color = "green" if m.get("change_pct", 0) >= 0 else "red"
        movers_html += f'<tr><td>{m.get("name", "")}</td><td style="color:{color}">{m.get("change_pct", 0):+.1f}%</td></tr>'

    actions_html = "".join(f"<li>{a}</li>" for a in action_items[:5])

    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
      <h2 style="color:#4f46e5">📊 Your Weekly Portfolio Digest</h2>
      <p>Hi {user_name},</p>
      <div style="background:#f3f4f6;padding:16px;border-radius:8px;margin:16px 0">
        <h3>Portfolio Summary</h3>
        <p>Total Value: ₹{portfolio_summary.get('total_value', 0):,.0f}</p>
        <p>Weekly Change: {portfolio_summary.get('weekly_change_pct', 0):+.1f}%</p>
      </div>
      {f'<h3>Top Movers</h3><table style="width:100%">{movers_html}</table>' if movers_html else ''}
      {f'<h3>Action Items</h3><ul>{actions_html}</ul>' if actions_html else ''}
      <hr style="margin:20px 0">
      <p style="font-size:12px;color:#9ca3af">This is an automated digest from MF Assessor. 
      Not financial advice. <a href="https://mutualfundassessor.web.app/profile">Manage preferences</a></p>
    </div>
    """


def build_alert_html(alert_type: str, fund_name: str, details: str) -> str:
    """Build HTML for alert emails (NAV drop, rebalancing needed, etc)."""
    emoji = {"nav_drop": "📉", "rebalance": "⚖️", "sip_reminder": "💰"}.get(alert_type, "🔔")
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
      <h2>{emoji} MF Assessor Alert</h2>
      <p><strong>{fund_name}</strong></p>
      <p>{details}</p>
      <a href="https://mutualfundassessor.web.app/explorer" 
         style="display:inline-block;padding:8px 16px;background:#4f46e5;color:white;border-radius:6px;text-decoration:none">
        View Details
      </a>
      <hr style="margin:20px 0">
      <p style="font-size:12px;color:#9ca3af">
        <a href="https://mutualfundassessor.web.app/profile">Unsubscribe from alerts</a>
      </p>
    </div>
    """
