"""Tax-smart suggestions for mutual fund portfolios (Indian tax rules).

Provides tax-loss harvesting, LTCG/STCG optimization, holding period alerts,
and annual tax projection.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np


@dataclass
class TaxAlert:
    """A tax-related alert for a fund holding."""
    fund_name: str
    alert_type: str  # "hold_for_ltcg", "harvest_loss", "ltcg_due", "stcg_due"
    severity: str  # "Info", "Warning", "Action"
    message: str
    potential_saving: float  # estimated tax saving in ₹
    days_remaining: int  # days until status changes (0 if N/A)


@dataclass
class TaxProjection:
    """Annual tax projection for the portfolio."""
    total_unrealized_gains: float
    total_unrealized_losses: float
    estimated_ltcg: float
    estimated_stcg: float
    estimated_ltcg_tax: float
    estimated_stcg_tax: float
    total_estimated_tax: float
    ltcg_exemption_used: float
    recommendations: list[str]


# Indian tax rules (as of FY 2024-25)
EQUITY_LTCG_RATE = 0.125  # 12.5% on gains > ₹1.25L (Budget 2024)
EQUITY_STCG_RATE = 0.20   # 20% (Budget 2024)
EQUITY_LTCG_EXEMPTION = 125_000  # ₹1.25 lakh exemption
EQUITY_LTCG_HOLDING_MONTHS = 12  # 12 months for LTCG


def analyze_tax_efficiency(
    holdings: list[dict],
    fund_type: str = "equity",
) -> dict:
    """Analyze tax efficiency of current holdings.

    Args:
        holdings: List of dicts with scheme_name, invested_amount,
                  current_value, purchase_date (str "DD-MM-YYYY"),
                  category, fund_type.

    Returns:
        Dict with alerts, projection, and harvesting_opportunities.
    """
    alerts = []
    harvesting = []

    total_unrealized_gains = 0.0
    total_unrealized_losses = 0.0
    ltcg_gains = 0.0
    stcg_gains = 0.0

    now = datetime.now()

    for h in holdings:
        name = h.get("scheme_name", "Unknown")
        invested = float(h.get("invested_amount", 0) or 0)
        current = float(h.get("current_value", invested) or invested)
        gain = current - invested

        # Parse purchase date
        purchase_str = h.get("purchase_date", "")
        holding_months = 0
        try:
            if purchase_str:
                purchase_date = datetime.strptime(purchase_str, "%d-%m-%Y")
                holding_months = int((now - purchase_date).days / 30.44)
        except (ValueError, TypeError):
            holding_months = 0

        ft = (h.get("fund_type") or fund_type or "equity").lower()
        is_equity = ft in ("equity", "hybrid", "elss")

        if gain > 0:
            total_unrealized_gains += gain
            if is_equity:
                if holding_months > EQUITY_LTCG_HOLDING_MONTHS:
                    ltcg_gains += gain
                else:
                    stcg_gains += gain
        else:
            total_unrealized_losses += abs(gain)

        # Hold-for-LTCG alert
        if is_equity and gain > 0 and 0 < holding_months < EQUITY_LTCG_HOLDING_MONTHS:
            days_left = max(0, EQUITY_LTCG_HOLDING_MONTHS * 30 - int((now - purchase_date).days))
            stcg_tax = gain * EQUITY_STCG_RATE
            ltcg_tax = max(gain - EQUITY_LTCG_EXEMPTION, 0) * EQUITY_LTCG_RATE
            saving = stcg_tax - ltcg_tax

            if saving > 100:
                alerts.append(TaxAlert(
                    fund_name=name,
                    alert_type="hold_for_ltcg",
                    severity="Warning",
                    message=(
                        f"Hold for {days_left} more days to qualify for LTCG "
                        f"(12.5%) instead of STCG (20%). Save ~₹{saving:,.0f} in taxes."
                    ),
                    potential_saving=round(saving, 2),
                    days_remaining=days_left,
                ))

        # Tax-loss harvesting opportunity
        if gain < 0 and abs(gain) > 500:
            tax_benefit = abs(gain) * EQUITY_STCG_RATE  # offset against STCG
            harvesting.append({
                "fund_name": name,
                "unrealized_loss": round(abs(gain), 2),
                "potential_tax_benefit": round(tax_benefit, 2),
                "suggestion": (
                    f"Consider selling {name} to book ₹{abs(gain):,.0f} loss "
                    f"and reinvesting in a similar fund to maintain exposure."
                ),
            })
            alerts.append(TaxAlert(
                fund_name=name,
                alert_type="harvest_loss",
                severity="Action",
                message=(
                    f"Tax-loss harvesting opportunity: Book ₹{abs(gain):,.0f} "
                    f"loss to offset gains. Potential tax benefit: ₹{tax_benefit:,.0f}."
                ),
                potential_saving=round(tax_benefit, 2),
                days_remaining=0,
            ))

    # Tax projection
    ltcg_exemption_used = min(ltcg_gains, EQUITY_LTCG_EXEMPTION)
    taxable_ltcg = max(ltcg_gains - EQUITY_LTCG_EXEMPTION, 0)
    ltcg_tax = taxable_ltcg * EQUITY_LTCG_RATE
    stcg_tax = stcg_gains * EQUITY_STCG_RATE

    recommendations = _generate_tax_recommendations(
        ltcg_gains, stcg_gains, total_unrealized_losses,
        holdings, ltcg_tax, stcg_tax,
    )

    projection = TaxProjection(
        total_unrealized_gains=round(total_unrealized_gains, 2),
        total_unrealized_losses=round(total_unrealized_losses, 2),
        estimated_ltcg=round(ltcg_gains, 2),
        estimated_stcg=round(stcg_gains, 2),
        estimated_ltcg_tax=round(ltcg_tax, 2),
        estimated_stcg_tax=round(stcg_tax, 2),
        total_estimated_tax=round(ltcg_tax + stcg_tax, 2),
        ltcg_exemption_used=round(ltcg_exemption_used, 2),
        recommendations=recommendations,
    )

    # Sort alerts by potential saving
    alerts.sort(key=lambda a: a.potential_saving, reverse=True)

    return {
        "alerts": [_alert_to_dict(a) for a in alerts],
        "projection": _projection_to_dict(projection),
        "harvesting_opportunities": harvesting,
    }


def _generate_tax_recommendations(
    ltcg_gains: float,
    stcg_gains: float,
    losses: float,
    holdings: list[dict],
    ltcg_tax: float,
    stcg_tax: float,
) -> list[str]:
    """Generate tax optimization recommendations."""
    recs = []

    if stcg_gains > 0 and losses > 0:
        offset = min(stcg_gains, losses)
        saving = offset * EQUITY_STCG_RATE
        recs.append(
            f"Offset ₹{offset:,.0f} in STCG with unrealized losses "
            f"to save ~₹{saving:,.0f} in taxes."
        )

    if ltcg_gains > EQUITY_LTCG_EXEMPTION:
        recs.append(
            f"Your LTCG of ₹{ltcg_gains:,.0f} exceeds the ₹{EQUITY_LTCG_EXEMPTION:,.0f} "
            f"exemption. Consider booking gains up to the exemption limit "
            f"each financial year to utilize the exemption fully."
        )
    elif ltcg_gains > 0 and ltcg_gains < EQUITY_LTCG_EXEMPTION * 0.5:
        remaining = EQUITY_LTCG_EXEMPTION - ltcg_gains
        recs.append(
            f"You have ₹{remaining:,.0f} remaining in LTCG exemption this year. "
            f"Consider booking some gains tax-free."
        )

    total_tax = ltcg_tax + stcg_tax
    if total_tax > 50000:
        recs.append(
            f"Estimated total tax liability: ₹{total_tax:,.0f}. "
            f"Consider investing in ELSS for Section 80C deduction."
        )

    # Index fund recommendation for tax efficiency
    active_expense = [
        h for h in holdings
        if float(h.get("expense_ratio", 0) or 0) > 1.0
    ]
    if len(active_expense) > len(holdings) * 0.6:
        recs.append(
            "Consider switching some active funds to index funds for "
            "lower expense ratios and better tax efficiency (lower churn)."
        )

    if not recs:
        recs.append("Your portfolio is reasonably tax-efficient.")

    return recs


def _alert_to_dict(alert: TaxAlert) -> dict:
    return {
        "fund_name": alert.fund_name,
        "alert_type": alert.alert_type,
        "severity": alert.severity,
        "message": alert.message,
        "potential_saving": alert.potential_saving,
        "days_remaining": alert.days_remaining,
    }


def _projection_to_dict(proj: TaxProjection) -> dict:
    return {
        "total_unrealized_gains": proj.total_unrealized_gains,
        "total_unrealized_losses": proj.total_unrealized_losses,
        "estimated_ltcg": proj.estimated_ltcg,
        "estimated_stcg": proj.estimated_stcg,
        "estimated_ltcg_tax": proj.estimated_ltcg_tax,
        "estimated_stcg_tax": proj.estimated_stcg_tax,
        "total_estimated_tax": proj.total_estimated_tax,
        "ltcg_exemption_used": proj.ltcg_exemption_used,
        "recommendations": proj.recommendations,
    }
