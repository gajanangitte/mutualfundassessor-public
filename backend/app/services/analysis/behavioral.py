"""Behavioral analysis for mutual fund investors.

Detects common behavioral biases: excessive churn, loss aversion,
performance chasing, and recency bias.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from collections import Counter

import numpy as np


@dataclass
class BehavioralInsight:
    """A detected behavioral pattern."""
    bias_type: str  # "churn", "loss_aversion", "performance_chasing", "recency_bias"
    severity: str  # "Low", "Medium", "High"
    score: float  # 0-10 (higher = worse bias)
    title: str
    description: str
    recommendation: str
    evidence: list[str]


def analyze_behavior(
    holdings: list[dict],
    transactions: list[dict] = None,
    portfolio_age_months: int = 0,
) -> dict:
    """Run behavioral analysis on investor's portfolio and transactions.

    Args:
        holdings: Current holdings with scheme_name, invested_amount,
                  current_value, purchase_date, category, return_1y.
        transactions: Optional list of buy/sell transactions.
        portfolio_age_months: Age of portfolio in months.

    Returns:
        Dict with insights list, overall_score, and summary.
    """
    insights = []

    # 1. Portfolio age analysis
    age_insight = _analyze_portfolio_age(holdings)
    if age_insight:
        insights.append(age_insight)

    # 2. Churn detection
    churn_insight = _detect_churn(holdings, transactions, portfolio_age_months)
    if churn_insight:
        insights.append(churn_insight)

    # 3. Loss aversion (disposition effect)
    loss_insight = _detect_loss_aversion(holdings)
    if loss_insight:
        insights.append(loss_insight)

    # 4. Performance chasing
    perf_insight = _detect_performance_chasing(holdings)
    if perf_insight:
        insights.append(perf_insight)

    # 5. Concentration bias
    conc_insight = _detect_concentration_bias(holdings)
    if conc_insight:
        insights.append(conc_insight)

    # 6. Recency bias
    recency_insight = _detect_recency_bias(holdings)
    if recency_insight:
        insights.append(recency_insight)

    # Overall behavioral score (lower is better — fewer biases)
    if insights:
        scores = [i.score for i in insights]
        overall = float(np.mean(scores))
    else:
        overall = 2.0  # good behavior

    if overall <= 3:
        summary = "Excellent investment behavior. You show disciplined, long-term thinking."
    elif overall <= 5:
        summary = "Generally good behavior with some areas to watch."
    elif overall <= 7:
        summary = "Several behavioral patterns detected that may be hurting returns."
    else:
        summary = "Significant behavioral biases detected. These patterns typically reduce long-term returns by 2-4% annually."

    return {
        "insights": [_insight_to_dict(i) for i in insights],
        "overall_behavioral_score": round(overall, 1),
        "summary": summary,
    }


def _analyze_portfolio_age(holdings: list[dict]) -> BehavioralInsight | None:
    """Check if portfolio skews towards recent purchases."""
    now = datetime.now()
    ages_months = []

    for h in holdings:
        try:
            pd_str = h.get("purchase_date", "")
            if pd_str:
                pd = datetime.strptime(pd_str, "%d-%m-%Y")
                ages_months.append((now - pd).days / 30.44)
        except (ValueError, TypeError):
            continue

    if not ages_months:
        return None

    avg_age = float(np.mean(ages_months))
    pct_under_1y = sum(1 for a in ages_months if a < 12) / max(len(ages_months), 1) * 100

    if pct_under_1y > 70:
        return BehavioralInsight(
            bias_type="recency_bias",
            severity="High",
            score=8.0,
            title="Most holdings are very recent",
            description=(
                f"{pct_under_1y:.0f}% of your holdings are less than 1 year old. "
                f"Average holding age is {avg_age:.0f} months."
            ),
            recommendation=(
                "Long-term investing (5+ years) typically outperforms frequent "
                "buying/selling. Give your investments time to compound."
            ),
            evidence=[
                f"{pct_under_1y:.0f}% holdings under 1 year old",
                f"Average holding age: {avg_age:.0f} months",
            ],
        )
    elif pct_under_1y > 50:
        return BehavioralInsight(
            bias_type="recency_bias",
            severity="Medium",
            score=5.0,
            title="Portfolio skews towards recent purchases",
            description=(
                f"{pct_under_1y:.0f}% of holdings are under 1 year old. "
                f"Consider whether recent purchases were well-planned."
            ),
            recommendation=(
                "Ensure new purchases fit your long-term plan rather than "
                "chasing recent trends."
            ),
            evidence=[f"{pct_under_1y:.0f}% holdings under 1 year old"],
        )
    return None


def _detect_churn(
    holdings: list[dict],
    transactions: list[dict] = None,
    portfolio_age_months: int = 0,
) -> BehavioralInsight | None:
    """Detect excessive buying/selling activity."""
    if not transactions:
        # Estimate from number of holdings vs portfolio age
        n = len(holdings)
        if portfolio_age_months > 0:
            funds_per_year = n / max(portfolio_age_months / 12, 0.5)
            if funds_per_year > 10:
                return BehavioralInsight(
                    bias_type="churn",
                    severity="High",
                    score=7.5,
                    title="High portfolio churn detected",
                    description=(
                        f"You hold {n} funds added over {portfolio_age_months} months. "
                        f"That's ~{funds_per_year:.0f} funds/year — excessive churning."
                    ),
                    recommendation=(
                        "Reduce trading frequency. Each transaction incurs costs "
                        "(exit loads, taxes, spread). Pick 6-10 quality funds and hold."
                    ),
                    evidence=[f"{funds_per_year:.0f} funds added per year"],
                )
        return None

    sells = [t for t in transactions if (t.get("type") or "").lower() in ("sell", "redeem", "switch")]
    buys = [t for t in transactions if (t.get("type") or "").lower() in ("buy", "purchase")]

    if len(sells) + len(buys) > 0 and portfolio_age_months > 0:
        txn_per_month = (len(sells) + len(buys)) / max(portfolio_age_months, 1)
        if txn_per_month > 3:
            return BehavioralInsight(
                bias_type="churn",
                severity="High",
                score=8.0,
                title="Excessive trading detected",
                description=(
                    f"{len(sells) + len(buys)} transactions in {portfolio_age_months} months "
                    f"({txn_per_month:.1f}/month). This erodes returns through costs."
                ),
                recommendation="Limit changes to quarterly rebalancing at most.",
                evidence=[f"{txn_per_month:.1f} transactions per month"],
            )

    return None


def _detect_loss_aversion(holdings: list[dict]) -> BehavioralInsight | None:
    """Detect disposition effect: holding losers, selling winners."""
    losers = []
    winners = []

    for h in holdings:
        invested = float(h.get("invested_amount", 0) or 0)
        current = float(h.get("current_value", invested) or invested)
        if invested > 0:
            ret = (current - invested) / invested
            if ret < -0.10:
                losers.append(h.get("scheme_name", "Unknown"))
            elif ret > 0.20:
                winners.append(h.get("scheme_name", "Unknown"))

    if len(losers) >= 2:
        return BehavioralInsight(
            bias_type="loss_aversion",
            severity="Medium" if len(losers) < 4 else "High",
            score=min(8.0, 4.0 + len(losers)),
            title="Holding underperforming funds (loss aversion)",
            description=(
                f"You're holding {len(losers)} fund(s) with >10% losses. "
                f"This is a common bias — investors hold losers hoping they'll recover."
            ),
            recommendation=(
                "Evaluate each loss objectively: Would you buy this fund today? "
                "If not, consider switching to a better alternative. "
                "Past losses shouldn't drive future decisions."
            ),
            evidence=[f"Funds with >10% loss: {', '.join(losers[:5])}"],
        )
    return None


def _detect_performance_chasing(holdings: list[dict]) -> BehavioralInsight | None:
    """Detect if investor tends to buy recent top performers."""
    high_return = []
    for h in holdings:
        ret_1y = h.get("return_1y")
        if ret_1y is not None and float(ret_1y) > 0.30:
            high_return.append(h.get("scheme_name", "Unknown"))

    if len(high_return) > len(holdings) * 0.5 and len(high_return) >= 3:
        return BehavioralInsight(
            bias_type="performance_chasing",
            severity="Medium",
            score=6.0,
            title="Possible performance chasing",
            description=(
                f"{len(high_return)} of your {len(holdings)} funds had >30% "
                f"1-year returns at purchase. Past performance doesn't predict future results."
            ),
            recommendation=(
                "Diversify across market cycles. Funds that outperformed recently "
                "often mean-revert. Balance high-flyers with steady performers."
            ),
            evidence=[f"High recent-return funds: {', '.join(high_return[:5])}"],
        )
    return None


def _detect_concentration_bias(holdings: list[dict]) -> BehavioralInsight | None:
    """Detect over-concentration in a single category or AMC."""
    cats = Counter(h.get("category", "Unknown") for h in holdings)
    total = len(holdings)

    if total < 2:
        return None

    most_common = cats.most_common(1)[0] if cats else ("Unknown", 0)
    pct = most_common[1] / total * 100

    if pct > 60 and most_common[1] >= 3:
        return BehavioralInsight(
            bias_type="concentration_bias",
            severity="Medium",
            score=5.5,
            title=f"Over-concentration in {most_common[0]}",
            description=(
                f"{pct:.0f}% of your funds ({most_common[1]}/{total}) are in "
                f"{most_common[0]}. This limits diversification benefits."
            ),
            recommendation=(
                "Spread investments across different categories: large-cap, "
                "mid-cap, debt, international, and gold for true diversification."
            ),
            evidence=[f"{pct:.0f}% in {most_common[0]}"],
        )
    return None


def _detect_recency_bias(holdings: list[dict]) -> BehavioralInsight | None:
    """Detect if portfolio construction reflects recency bias."""
    # Check if holdings are concentrated in currently trending categories
    trending_cats = {"small cap", "mid cap", "sectoral", "thematic"}
    trending_count = sum(
        1 for h in holdings
        if (h.get("category") or "").lower() in trending_cats
    )

    if len(holdings) >= 3 and trending_count / len(holdings) > 0.6:
        return BehavioralInsight(
            bias_type="recency_bias",
            severity="Medium",
            score=5.0,
            title="Portfolio may reflect recency bias",
            description=(
                f"{trending_count}/{len(holdings)} funds are in trending categories "
                f"(small-cap, mid-cap, sectoral/thematic). These may underperform "
                f"when market sentiment shifts."
            ),
            recommendation=(
                "Include stable, diversified options like large-cap, flexi-cap, "
                "and debt funds for all-weather portfolio construction."
            ),
            evidence=[f"{trending_count} funds in trending categories"],
        )
    return None


def _insight_to_dict(insight: BehavioralInsight) -> dict:
    return {
        "bias_type": insight.bias_type,
        "severity": insight.severity,
        "score": insight.score,
        "title": insight.title,
        "description": insight.description,
        "recommendation": insight.recommendation,
        "evidence": insight.evidence,
    }
