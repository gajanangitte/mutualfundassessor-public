"""Stress testing framework for mutual fund portfolios.

Replays historical crises and custom scenarios to assess portfolio resilience.
"""

from dataclasses import dataclass

import numpy as np

from .benchmark import CRISIS_PERIODS, get_benchmark_for_category
from .macro_scenarios import ForwardScenarioResult, run_forward_macro_scenarios


@dataclass
class StressTestResult:
    """Result of a single stress test scenario."""
    scenario_name: str
    description: str
    portfolio_impact_pct: float  # estimated portfolio drawdown
    recovery_estimate_months: int  # estimated months to recover
    per_fund_impact: list[dict]  # [{fund_name, impact_pct, beta_used}]
    severity: str  # "Low", "Medium", "High", "Critical"


@dataclass
class StressReport:
    """Complete stress testing report for a portfolio."""
    scenarios: list[StressTestResult]
    resilience_score: float  # 1-10
    worst_case_drawdown_pct: float
    best_case_drawdown_pct: float
    assessment: str
    recommendations: list[str]
    forward_scenarios: list[ForwardScenarioResult]


# Beta estimates by category (used when fund beta is unavailable)
CATEGORY_BETA_ESTIMATES: dict[str, float] = {
    "large cap": 0.95,
    "mid cap": 1.15,
    "small cap": 1.35,
    "flexi cap": 1.05,
    "multi cap": 1.05,
    "elss": 1.05,
    "index": 1.0,
    "sectoral": 1.20,
    "thematic": 1.15,
    "hybrid": 0.65,
    "balanced": 0.65,
    "aggressive hybrid": 0.75,
    "balanced advantage": 0.55,
    "conservative hybrid": 0.35,
    "equity savings": 0.45,
    "debt": 0.10,
    "liquid": 0.02,
    "overnight": 0.01,
    "ultra short": 0.05,
    "short duration": 0.08,
    "medium duration": 0.12,
    "long duration": 0.20,
    "corporate bond": 0.10,
    "gilt": 0.15,
    "gold": 0.30,
    "international": 0.90,
}


def _get_fund_beta(fund: dict) -> float:
    """Get beta for a fund, falling back to category estimate."""
    beta = fund.get("beta")
    if beta is not None and beta != 0:
        return float(beta)
    cat = (fund.get("category") or "").lower()
    return CATEGORY_BETA_ESTIMATES.get(cat, 1.0)


def _get_benchmark_drawdown(fund: dict, crisis: dict) -> float:
    """Get the benchmark drawdown for a fund's category during a crisis."""
    benchmark_id = get_benchmark_for_category(fund.get("category", ""))
    key = f"{benchmark_id}_drawdown"
    # Try exact match first, then fall back to nifty_50
    return crisis.get(key, crisis.get("nifty_50_drawdown", -0.30))


def run_historical_stress_test(
    funds: list[dict],
) -> StressReport:
    """Run all historical crisis scenarios on the portfolio.

    Args:
        funds: List of fund dicts with scheme_name, category, invested_amount,
               and optionally beta.

    Returns:
        StressReport with per-scenario results and overall resilience.
    """
    if not funds:
        return StressReport(
            scenarios=[], resilience_score=5.0,
            worst_case_drawdown_pct=0.0, best_case_drawdown_pct=0.0,
            assessment="No funds to stress test.",
            recommendations=[],
            forward_scenarios=[],
        )

    total_invested = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
    if total_invested <= 0:
        total_invested = 1.0

    scenarios: list[StressTestResult] = []

    for crisis_id, crisis in CRISIS_PERIODS.items():
        per_fund = []
        weighted_impact = 0.0

        for fund in funds:
            beta = _get_fund_beta(fund)
            benchmark_dd = _get_benchmark_drawdown(fund, crisis)
            fund_impact = beta * benchmark_dd
            fund_impact = max(fund_impact, -1.0)  # cap at -100%

            amount = float(fund.get("invested_amount", 0) or 0)
            weight = amount / total_invested
            weighted_impact += fund_impact * weight

            per_fund.append({
                "fund_name": fund.get("scheme_name", "Unknown"),
                "impact_pct": round(fund_impact * 100, 2),
                "beta_used": round(beta, 2),
            })

        portfolio_impact = weighted_impact * 100

        # Estimate recovery based on severity
        if abs(portfolio_impact) > 40:
            recovery_months = 24
        elif abs(portfolio_impact) > 25:
            recovery_months = 15
        elif abs(portfolio_impact) > 15:
            recovery_months = 9
        elif abs(portfolio_impact) > 8:
            recovery_months = 5
        else:
            recovery_months = 2

        if abs(portfolio_impact) > 35:
            severity = "Critical"
        elif abs(portfolio_impact) > 20:
            severity = "High"
        elif abs(portfolio_impact) > 10:
            severity = "Medium"
        else:
            severity = "Low"

        scenarios.append(StressTestResult(
            scenario_name=crisis["name"],
            description=crisis["description"],
            portfolio_impact_pct=round(portfolio_impact, 2),
            recovery_estimate_months=recovery_months,
            per_fund_impact=per_fund,
            severity=severity,
        ))

    # Add custom scenarios
    custom_scenarios = _run_custom_scenarios(funds, total_invested)
    scenarios.extend(custom_scenarios)

    # Calculate resilience score
    impacts = [abs(s.portfolio_impact_pct) for s in scenarios]
    worst = max(impacts) if impacts else 0
    best = min(impacts) if impacts else 0
    avg_impact = float(np.mean(impacts)) if impacts else 0

    # Score: 10 = very resilient (low impact), 1 = very fragile
    resilience = max(1.0, min(10.0, 10.0 - avg_impact / 5))

    # Assessment
    if resilience >= 8:
        assessment = (
            "Your portfolio is highly resilient to market stress. "
            "The defensive allocation limits drawdowns effectively."
        )
    elif resilience >= 6:
        assessment = (
            "Your portfolio has moderate resilience. It would face "
            "significant but manageable drawdowns in a major crisis."
        )
    elif resilience >= 4:
        assessment = (
            "Your portfolio is vulnerable to market stress. Consider "
            "adding defensive assets (debt, gold) to improve resilience."
        )
    else:
        assessment = (
            "Your portfolio is highly vulnerable to market downturns. "
            "A major crisis could cause severe drawdowns. Urgent "
            "rebalancing towards defensive assets is recommended."
        )

    # Recommendations
    recommendations = _generate_stress_recommendations(
        funds, scenarios, resilience, total_invested,
    )

    return StressReport(
        scenarios=scenarios,
        resilience_score=round(resilience, 1),
        worst_case_drawdown_pct=round(worst, 2),
        best_case_drawdown_pct=round(best, 2),
        assessment=assessment,
        recommendations=recommendations,
        forward_scenarios=run_forward_macro_scenarios(funds),
    )


def _run_custom_scenarios(
    funds: list[dict], total_invested: float,
) -> list[StressTestResult]:
    """Run custom what-if scenarios."""
    custom = []

    # Scenario: Nifty drops 30%
    nifty_30_per_fund = []
    weighted_impact = 0.0
    for fund in funds:
        beta = _get_fund_beta(fund)
        impact = beta * (-0.30)
        amount = float(fund.get("invested_amount", 0) or 0)
        weight = amount / total_invested
        weighted_impact += impact * weight
        nifty_30_per_fund.append({
            "fund_name": fund.get("scheme_name", "Unknown"),
            "impact_pct": round(impact * 100, 2),
            "beta_used": round(beta, 2),
        })

    portfolio_impact = weighted_impact * 100
    custom.append(StressTestResult(
        scenario_name="Nifty 50 drops 30%",
        description="Hypothetical 30% market correction",
        portfolio_impact_pct=round(portfolio_impact, 2),
        recovery_estimate_months=12 if abs(portfolio_impact) > 15 else 6,
        per_fund_impact=nifty_30_per_fund,
        severity="High" if abs(portfolio_impact) > 20 else "Medium",
    ))

    # Scenario: Interest rates rise 200bps
    rate_per_fund = []
    weighted_impact = 0.0
    for fund in funds:
        cat = (fund.get("category") or "").lower()
        # Duration-based sensitivity for debt funds
        if any(k in cat for k in ("debt", "bond", "gilt", "duration", "liquid", "overnight")):
            duration = {"long duration": 7, "gilt": 6, "medium duration": 4,
                        "corporate bond": 3, "short duration": 2,
                        "ultra short": 0.5, "liquid": 0.1, "overnight": 0.01,
                        "money market": 0.2}
            mod_dur = 3.0  # default
            for key, val in duration.items():
                if key in cat:
                    mod_dur = val
                    break
            impact = -(mod_dur * 0.02)  # 200bps × duration
        else:
            impact = -0.03  # equity slight negative impact from rate hikes
        amount = float(fund.get("invested_amount", 0) or 0)
        weight = amount / total_invested
        weighted_impact += impact * weight
        rate_per_fund.append({
            "fund_name": fund.get("scheme_name", "Unknown"),
            "impact_pct": round(impact * 100, 2),
            "beta_used": 0,
        })

    portfolio_impact = weighted_impact * 100
    custom.append(StressTestResult(
        scenario_name="Interest rates rise 200bps",
        description="RBI hikes repo rate by 2%, impacting debt fund NAVs",
        portfolio_impact_pct=round(portfolio_impact, 2),
        recovery_estimate_months=6,
        per_fund_impact=rate_per_fund,
        severity="Medium" if abs(portfolio_impact) > 5 else "Low",
    ))

    return custom


def _generate_stress_recommendations(
    funds: list[dict],
    scenarios: list[StressTestResult],
    resilience: float,
    total_invested: float,
) -> list[str]:
    """Generate actionable recommendations from stress test results."""
    recs = []

    # Check if portfolio is equity-heavy
    equity_cats = {"large cap", "mid cap", "small cap", "flexi cap", "multi cap",
                   "elss", "index", "sectoral", "thematic"}
    equity_pct = sum(
        float(f.get("invested_amount", 0) or 0) / total_invested * 100
        for f in funds
        if (f.get("category") or "").lower() in equity_cats
    )

    if equity_pct > 85:
        recs.append(
            f"Your portfolio is {equity_pct:.0f}% equity. Add 15-20% allocation "
            f"to debt/gold for better crisis protection."
        )

    # Check for small-cap dominance
    smallcap_pct = sum(
        float(f.get("invested_amount", 0) or 0) / total_invested * 100
        for f in funds
        if "small" in (f.get("category") or "").lower()
    )
    if smallcap_pct > 30:
        recs.append(
            f"Small-cap allocation is {smallcap_pct:.0f}%. In a crisis, "
            f"small-caps can fall 40-70%. Consider capping at 20%."
        )

    # Worst scenario check
    worst = max(scenarios, key=lambda s: abs(s.portfolio_impact_pct), default=None)
    if worst and abs(worst.portfolio_impact_pct) > 30:
        recs.append(
            f"In {worst.scenario_name}, your portfolio could drop "
            f"{abs(worst.portfolio_impact_pct):.1f}%. Ensure you have "
            f"6 months' expenses in liquid/overnight funds."
        )

    if resilience < 5:
        recs.append(
            "Consider adding Balanced Advantage or Conservative Hybrid funds "
            "which dynamically reduce equity exposure in downturns."
        )

    if not recs:
        recs.append("Your portfolio shows good stress resilience across scenarios.")

    return recs
