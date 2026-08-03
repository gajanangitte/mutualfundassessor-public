"""Email service using Resend for transactional emails."""
import os
import logging

logger = logging.getLogger(__name__)

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
FROM_EMAIL = os.environ.get("FROM_EMAIL", "MF Assessor <alerts@mutualfundassessor.web.app>")
APP_URL = "https://mutualfundassessor.web.app"


def _get_resend():
    """Lazy import resend to avoid startup failures if not installed."""
    try:
        import resend
        resend.api_key = RESEND_API_KEY
        return resend
    except ImportError:
        logger.warning("resend package not installed — emails disabled")
        return None


def is_email_enabled() -> bool:
    return bool(RESEND_API_KEY)


async def send_price_alert(to_email: str, fund_name: str, scheme_code: str,
                           direction: str, target_nav: float, current_nav: float,
                           nav_at_add: float) -> bool:
    """Send price alert email when NAV hits target."""
    resend = _get_resend()
    if not resend or not to_email:
        return False

    change_pct = round(((current_nav - nav_at_add) / nav_at_add) * 100, 1) if nav_at_add else 0
    direction_text = "dropped below" if direction == "below" else "risen above"

    try:
        resend.Emails.send({
            "from": FROM_EMAIL,
            "to": [to_email],
            "subject": f"🔔 {fund_name} NAV has {direction_text} ₹{target_nav}",
            "html": f"""
            <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="background: linear-gradient(135deg, #4f46e5, #7c3aed); color: white; padding: 24px; border-radius: 16px 16px 0 0;">
                    <h1 style="margin: 0; font-size: 20px;">🔔 Price Alert Triggered</h1>
                </div>
                <div style="background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 16px 16px;">
                    <h2 style="margin: 0 0 8px; color: #1f2937;">{fund_name}</h2>
                    <p style="color: #6b7280; margin: 0 0 16px;">Scheme Code: {scheme_code}</p>

                    <div style="background: white; padding: 16px; border-radius: 12px; border: 1px solid #e5e7eb; margin-bottom: 16px;">
                        <table style="width: 100%; border-collapse: collapse;">
                            <tr>
                                <td style="padding: 8px 0; color: #6b7280;">Current NAV</td>
                                <td style="padding: 8px 0; text-align: right; font-weight: bold; font-size: 18px;">₹{current_nav}</td>
                            </tr>
                            <tr>
                                <td style="padding: 8px 0; color: #6b7280;">Your Target</td>
                                <td style="padding: 8px 0; text-align: right; font-weight: bold;">₹{target_nav}</td>
                            </tr>
                            <tr>
                                <td style="padding: 8px 0; color: #6b7280;">NAV When Added</td>
                                <td style="padding: 8px 0; text-align: right;">₹{nav_at_add}</td>
                            </tr>
                            <tr>
                                <td style="padding: 8px 0; color: #6b7280;">Change Since Added</td>
                                <td style="padding: 8px 0; text-align: right; color: {'#16a34a' if change_pct >= 0 else '#dc2626'}; font-weight: bold;">
                                    {'▲' if change_pct >= 0 else '▼'} {abs(change_pct)}%
                                </td>
                            </tr>
                        </table>
                    </div>

                    <a href="{APP_URL}/explorer?code={scheme_code}" style="display: inline-block; background: #4f46e5; color: white; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 600;">
                        View Fund Details →
                    </a>

                    <p style="color: #9ca3af; font-size: 12px; margin-top: 20px;">
                        This alert was set on your Mutual Fund Assessor watchlist. You can manage alerts at {APP_URL}.
                    </p>
                </div>
            </div>
            """,
        })
        logger.info("Price alert email sent to %s for %s", to_email, scheme_code)
        return True
    except Exception as e:
        logger.error("Failed to send price alert email: %s", e)
        return False


async def send_weekly_digest(to_email: str, user_name: str,
                             portfolio_value: float, total_invested: float,
                             weekly_change_pct: float, fund_count: int,
                             top_gainer: dict | None = None,
                             top_loser: dict | None = None,
                             alerts_triggered: int = 0) -> bool:
    """Send weekly portfolio digest email."""
    resend = _get_resend()
    if not resend or not to_email:
        return False

    gain = portfolio_value - total_invested
    gain_pct = round((gain / total_invested) * 100, 1) if total_invested else 0

    gainer_html = ""
    if top_gainer:
        gainer_html = f"""
        <div style="background: #ecfdf5; padding: 12px; border-radius: 8px; margin-bottom: 8px;">
            <span style="color: #16a34a; font-weight: bold;">▲ Top Gainer:</span>
            {top_gainer.get('name', 'N/A')} ({top_gainer.get('change', 0):+.1f}%)
        </div>"""

    loser_html = ""
    if top_loser:
        loser_html = f"""
        <div style="background: #fef2f2; padding: 12px; border-radius: 8px; margin-bottom: 8px;">
            <span style="color: #dc2626; font-weight: bold;">▼ Top Loser:</span>
            {top_loser.get('name', 'N/A')} ({top_loser.get('change', 0):+.1f}%)
        </div>"""

    alerts_html = ""
    if alerts_triggered > 0:
        alerts_html = f"""
        <div style="background: #fefce8; padding: 12px; border-radius: 8px; margin-bottom: 16px;">
            🔔 <b>{alerts_triggered} watchlist alert{'s' if alerts_triggered > 1 else ''}</b> triggered this week
        </div>"""

    try:
        resend.Emails.send({
            "from": FROM_EMAIL,
            "to": [to_email],
            "subject": f"📊 Your Weekly Portfolio Digest — {'▲' if weekly_change_pct >= 0 else '▼'}{abs(weekly_change_pct):.1f}%",
            "html": f"""
            <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="background: linear-gradient(135deg, #4f46e5, #7c3aed); color: white; padding: 24px; border-radius: 16px 16px 0 0;">
                    <h1 style="margin: 0; font-size: 20px;">📊 Weekly Portfolio Digest</h1>
                    <p style="margin: 8px 0 0; opacity: 0.9;">Hi {user_name or 'Investor'}, here's your weekly summary</p>
                </div>
                <div style="background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 16px 16px;">
                    <div style="display: flex; gap: 12px; margin-bottom: 20px;">
                        <div style="flex: 1; background: white; padding: 16px; border-radius: 12px; border: 1px solid #e5e7eb; text-align: center;">
                            <div style="color: #6b7280; font-size: 12px;">Portfolio Value</div>
                            <div style="font-size: 22px; font-weight: bold; color: #1f2937;">₹{portfolio_value:,.0f}</div>
                        </div>
                        <div style="flex: 1; background: white; padding: 16px; border-radius: 12px; border: 1px solid #e5e7eb; text-align: center;">
                            <div style="color: #6b7280; font-size: 12px;">Overall Gain</div>
                            <div style="font-size: 22px; font-weight: bold; color: {'#16a34a' if gain >= 0 else '#dc2626'};">
                                {'▲' if gain >= 0 else '▼'} {abs(gain_pct)}%
                            </div>
                        </div>
                    </div>

                    <div style="background: white; padding: 16px; border-radius: 12px; border: 1px solid #e5e7eb; margin-bottom: 16px;">
                        <div style="font-size: 14px; color: #6b7280; margin-bottom: 8px;">This Week: <b style="color: {'#16a34a' if weekly_change_pct >= 0 else '#dc2626'};">{'▲' if weekly_change_pct >= 0 else '▼'}{abs(weekly_change_pct):.1f}%</b> · {fund_count} fund{'s' if fund_count != 1 else ''}</div>
                    </div>

                    {alerts_html}
                    {gainer_html}
                    {loser_html}

                    <a href="{APP_URL}" style="display: inline-block; background: #4f46e5; color: white; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 600;">
                        View Full Dashboard →
                    </a>

                    <p style="color: #9ca3af; font-size: 12px; margin-top: 20px;">
                        Sent weekly from Mutual Fund Assessor. Manage preferences at {APP_URL}/profile.
                    </p>
                </div>
            </div>
            """,
        })
        logger.info("Weekly digest sent to %s", to_email)
        return True
    except Exception as e:
        logger.error("Failed to send weekly digest: %s", e)
        return False


async def send_sip_confirmation(to_email: str, fund_name: str, scheme_code: str,
                                sip_amount: float, units_bought: float, nav: float,
                                total_invested: float) -> bool:
    """Send SIP processing confirmation email."""
    resend = _get_resend()
    if not resend or not to_email:
        return False

    try:
        resend.Emails.send({
            "from": FROM_EMAIL,
            "to": [to_email],
            "subject": f"✅ SIP Processed — ₹{sip_amount:,.0f} invested in {fund_name}",
            "html": f"""
            <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="background: #16a34a; color: white; padding: 24px; border-radius: 16px 16px 0 0;">
                    <h1 style="margin: 0; font-size: 20px;">✅ SIP Processed</h1>
                </div>
                <div style="background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 16px 16px;">
                    <h2 style="margin: 0 0 16px; color: #1f2937;">{fund_name}</h2>
                    <div style="background: white; padding: 16px; border-radius: 12px; border: 1px solid #e5e7eb;">
                        <table style="width: 100%; border-collapse: collapse;">
                            <tr><td style="padding: 8px 0; color: #6b7280;">Amount</td><td style="text-align: right; font-weight: bold;">₹{sip_amount:,.0f}</td></tr>
                            <tr><td style="padding: 8px 0; color: #6b7280;">NAV</td><td style="text-align: right;">₹{nav:.4f}</td></tr>
                            <tr><td style="padding: 8px 0; color: #6b7280;">Units Bought</td><td style="text-align: right;">{units_bought:.4f}</td></tr>
                            <tr><td style="padding: 8px 0; color: #6b7280;">Total Invested</td><td style="text-align: right; font-weight: bold;">₹{total_invested:,.0f}</td></tr>
                        </table>
                    </div>
                    <a href="{APP_URL}/portfolio" style="display: inline-block; margin-top: 16px; background: #16a34a; color: white; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 600;">
                        View Portfolio →
                    </a>
                </div>
            </div>
            """,
        })
        logger.info("SIP confirmation sent to %s for %s", to_email, scheme_code)
        return True
    except Exception as e:
        logger.error("Failed to send SIP confirmation: %s", e)
        return False
