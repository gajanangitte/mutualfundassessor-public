"""Portfolio report generation.

Generates structured report data that can be rendered as PDF
by the frontend using browser print/CSS @media print.
"""

from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class ReportSection:
    title: str
    content: dict


@dataclass
class PortfolioReport:
    generated_at: str
    report_title: str
    sections: list[dict]


def generate_portfolio_report(
    holdings: list[dict],
    analysis_data: dict | None = None,
    user_profile: dict | None = None,
) -> dict:
    """Generate a comprehensive portfolio report.

    Args:
        holdings: List of fund holding dicts
        analysis_data: Optional ML analysis results
        user_profile: Optional user profile (salary, goals, risk)

    Returns:
        Structured report dict ready for frontend rendering.
    """
    now = datetime.now().strftime("%d %B %Y, %I:%M %p")
    sections = []

    # 1. Portfolio Summary
    total_invested = sum(h.get("invested_amount", 0) for h in holdings)
    total_current = sum(h.get("current_value", h.get("invested_amount", 0)) for h in holdings)
    total_gain = total_current - total_invested
    gain_pct = (total_gain / total_invested * 100) if total_invested > 0 else 0

    sections.append({
        "title": "Portfolio Summary",
        "type": "summary",
        "data": {
            "total_invested": round(total_invested, 2),
            "current_value": round(total_current, 2),
            "total_gain": round(total_gain, 2),
            "gain_pct": round(gain_pct, 2),
            "num_funds": len(holdings),
            "num_sips": sum(1 for h in holdings if h.get("is_sip")),
            "total_monthly_sip": sum(h.get("sip_amount", 0) for h in holdings if h.get("is_sip")),
        },
    })

    # 2. Holdings Table
    holdings_data = []
    for h in holdings:
        invested = h.get("invested_amount", 0)
        current = h.get("current_value", invested)
        gain = current - invested
        holdings_data.append({
            "fund_name": h.get("scheme_name", "Unknown"),
            "category": h.get("category", "—"),
            "invested": round(invested, 2),
            "current": round(current, 2),
            "gain": round(gain, 2),
            "gain_pct": round((gain / invested * 100) if invested > 0 else 0, 2),
            "is_sip": h.get("is_sip", False),
            "sip_amount": h.get("sip_amount", 0),
        })

    sections.append({
        "title": "Holdings",
        "type": "table",
        "columns": ["Fund", "Category", "Invested", "Current", "Gain", "Gain %", "SIP"],
        "data": holdings_data,
    })

    # 3. Category Allocation
    cat_alloc = {}
    for h in holdings:
        cat = h.get("category", "Other")
        cat_alloc[cat] = cat_alloc.get(cat, 0) + h.get("invested_amount", 0)

    if total_invested > 0:
        cat_pcts = {k: round(v / total_invested * 100, 1) for k, v in cat_alloc.items()}
    else:
        cat_pcts = {}

    sections.append({
        "title": "Category Allocation",
        "type": "allocation",
        "data": cat_pcts,
    })

    # 4. Analysis Results (if available)
    if analysis_data:
        if "portfolio_health_score" in analysis_data:
            sections.append({
                "title": "Portfolio Health",
                "type": "score",
                "data": {
                    "score": analysis_data["portfolio_health_score"],
                    "verdict": analysis_data.get("verdict", "—"),
                },
            })

        if "rebalancing" in analysis_data and analysis_data["rebalancing"]:
            sections.append({
                "title": "Rebalancing Suggestions",
                "type": "list",
                "data": [
                    {
                        "action": r.get("action", ""),
                        "fund": r.get("fund", r.get("fund_name", "")),
                        "reason": r.get("reason", ""),
                        "priority": r.get("priority", "medium"),
                    }
                    for r in analysis_data["rebalancing"][:10]
                ],
            })

    # 5. User Profile (if available)
    if user_profile:
        sections.append({
            "title": "Investor Profile",
            "type": "profile",
            "data": {
                "risk_tolerance": user_profile.get("risk_tolerance", "—"),
                "monthly_salary": user_profile.get("monthly_salary", 0),
                "monthly_commitment": user_profile.get("monthly_sip_commitment", 0),
                "goals_count": len(user_profile.get("goals", [])),
            },
        })

    # 6. Disclaimer
    sections.append({
        "title": "Disclaimer",
        "type": "text",
        "data": "This report is for informational purposes only. Mutual fund investments are subject to market risks. Past performance is not indicative of future results. Please consult a certified financial advisor before making investment decisions.",
    })

    return {
        "generated_at": now,
        "report_title": f"Portfolio Report — {now}",
        "sections": sections,
    }
