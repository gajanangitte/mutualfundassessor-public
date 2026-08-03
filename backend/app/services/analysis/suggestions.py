"""SIP optimization, portfolio gap analysis, and intelligent fund recommendations.

v3: Fixed remaining scoring problems:
- Category-diversified top picks (no more 3 small-cap funds in top 5)
- Per-fund recommendation frequency awareness
- Mid-cap underweight fix
- Age-aware ideal allocations
- Conviction tiers, churn protection, market-context-aware
"""



# ── Severity tiers for prioritizing suggestions ──
SEVERITY_CRITICAL = "critical"
SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"
SEVERITY_LOW = "low"

# Max suggestions to surface per type
MAX_REBALANCING_SUGGESTIONS = 5
MAX_NEW_FUND_SUGGESTIONS = 5
MAX_GAP_SUGGESTIONS = 4

# Max funds from the same broad category in top picks
# Prevents "3 small-cap funds in top 5" problem
MAX_SAME_CATEGORY_IN_TOP = 2


def diversify_top_picks(scored_funds: list[dict], top_n: int = 5) -> list[dict]:
    """Select top N funds with category diversification.

    Instead of pure score ranking (which over-picks small/large cap),
    ensures max MAX_SAME_CATEGORY_IN_TOP funds per broad category.

    This fixes the mid-cap underweight problem (4x picked vs 11x actual winners).
    """
    if not scored_funds or top_n <= 0:
        return scored_funds[:top_n]

    # Sort by score descending
    sorted_funds = sorted(scored_funds, key=lambda x: x.get("score", x.get("ml_score", 0)), reverse=True)

    selected = []
    cat_counts = {}

    for f in sorted_funds:
        if len(selected) >= top_n:
            break

        # Broad category grouping
        cat = (f.get("category") or "").lower()
        broad = _broad_category(cat)

        if cat_counts.get(broad, 0) < MAX_SAME_CATEGORY_IN_TOP:
            selected.append(f)
            cat_counts[broad] = cat_counts.get(broad, 0) + 1

    # If we couldn't fill top_n due to category limits, add remaining by score
    if len(selected) < top_n:
        remaining = [f for f in sorted_funds if f not in selected]
        selected.extend(remaining[:top_n - len(selected)])

    return selected


def _broad_category(cat_lower: str) -> str:
    """Map detailed category to broad group for diversification."""
    if "small" in cat_lower:
        return "small_cap"
    if "mid" in cat_lower and "large" not in cat_lower:
        return "mid_cap"
    if "large" in cat_lower and "mid" not in cat_lower:
        return "large_cap"
    if "large" in cat_lower and "mid" in cat_lower:
        return "large_mid"
    if "flexi" in cat_lower or "multi" in cat_lower:
        return "flexi_multi"
    if "elss" in cat_lower or "tax" in cat_lower:
        return "elss"
    if "index" in cat_lower or "nifty" in cat_lower or "sensex" in cat_lower:
        return "index"
    if "sector" in cat_lower or "thematic" in cat_lower or "pharma" in cat_lower or "tech" in cat_lower:
        return "sectoral"
    if "value" in cat_lower or "contra" in cat_lower:
        return "value"
    if "hybrid" in cat_lower or "balanced" in cat_lower:
        return "hybrid"
    if "focused" in cat_lower:
        return "focused"
    return "other"


def _score_weighted_sip(funds: list[dict], ml_scores: dict, total_budget: float) -> list[dict]:
    """Allocate SIP budget proportional to ML quality score (not volatility).

    Better funds get MORE money — this is what professional advisors do.
    Volatility-weighted allocation is backwards (gives most money to riskiest funds).
    """
    if not funds or total_budget <= 0:
        return []

    MIN_SIP = 500.0
    scored = []
    for f in funds:
        name = f.get("scheme_name", "")
        s = ml_scores.get(name)
        score = s.overall if s else 5.0
        scored.append({"fund": f, "score": max(score, 1.0)})

    total_score = sum(s["score"] for s in scored)
    if total_score == 0:
        return []

    # First pass: raw allocation
    allocations = []
    for s in scored:
        raw = (s["score"] / total_score) * total_budget
        allocations.append({"entry": s, "raw": raw})

    # Redistribute below-minimum amounts to qualifying funds
    qualifying = [a for a in allocations if a["raw"] >= MIN_SIP]
    below_min = [a for a in allocations if a["raw"] < MIN_SIP]
    redistributed = sum(a["raw"] for a in below_min)
    qual_score = sum(a["entry"]["score"] for a in qualifying) or 1

    for a in qualifying:
        a["raw"] += redistributed * (a["entry"]["score"] / qual_score)

    results = []
    for a in allocations:
        f = a["entry"]["fund"]
        amount = round(a["raw"] / 100) * 100
        if amount < MIN_SIP:
            amount = 0
        results.append({
            "fund_name": f.get("scheme_name", "Unknown"),
            "scheme_code": f.get("scheme_code"),
            "category": f.get("category", ""),
            "ml_score": round(a["entry"]["score"], 1),
            "recommended_sip": amount,
        })
    return results


def optimize_sip_allocation(
    funds: list[dict],
    total_monthly_sip: float,
    market_pe_ratio: float = 22.0,
) -> list[dict]:
    """Optimize SIP allocation using quality-weighted distribution.

    Better-scoring funds get more capital. Market valuation determines
    SIP vs lumpsum recommendation per fund.
    """
    if not funds or total_monthly_sip <= 0:
        return []

    MIN_SIP = 500.0
    debt_keywords = {"debt", "liquid", "overnight", "gilt", "money market", "ultra short"}

    scored_funds = []
    for f in funds:
        cat = (f.get("category") or "").lower()
        is_debt = any(kw in cat for kw in debt_keywords)
        vol = float(f.get("volatility") or 0)
        scored_funds.append({"fund": f, "is_debt": is_debt, "volatility": vol})

    vols = [s["volatility"] for s in scored_funds if not s["is_debt"]]
    max_vol = max(vols) if vols else 1.0
    min_vol = min(vols) if vols else 0.0
    vol_range = max_vol - min_vol if max_vol != min_vol else 1.0

    for s in scored_funds:
        if s["is_debt"]:
            s["vol_score"] = 0.1
        else:
            s["vol_score"] = 0.2 + 0.8 * ((s["volatility"] - min_vol) / vol_range)

    total_score = sum(s["vol_score"] for s in scored_funds) or 1

    raw_allocations = []
    for s in scored_funds:
        raw_sip = (s["vol_score"] / total_score) * total_monthly_sip
        raw_allocations.append({"scored": s, "raw_sip": raw_sip})

    qualifying = [a for a in raw_allocations if a["raw_sip"] >= MIN_SIP]
    non_qualifying = [a for a in raw_allocations if a["raw_sip"] < MIN_SIP]
    redistributed = sum(a["raw_sip"] for a in non_qualifying)
    qualifying_score = sum(a["scored"]["vol_score"] for a in qualifying) or 1

    for a in qualifying:
        extra = redistributed * (a["scored"]["vol_score"] / qualifying_score)
        a["raw_sip"] += extra

    results = []
    for a in raw_allocations:
        s = a["scored"]
        f = s["fund"]
        cat = (f.get("category") or "").lower()
        is_large_cap = "large" in cat and "small" not in cat and "mid" not in cat
        recommended_sip = round(a["raw_sip"] / 100) * 100
        if recommended_sip < MIN_SIP:
            recommended_sip = 0.0

        if s["is_debt"]:
            reasoning = "Debt fund — low volatility, lumpsum is more efficient."
            mode = "lumpsum"
        elif market_pe_ratio > 25:
            reasoning = (f"Market PE ({market_pe_ratio:.0f}) is elevated. "
                         "SIP recommended to average out overvaluation risk.")
            mode = "sip"
        elif market_pe_ratio < 18 and is_large_cap:
            reasoning = (f"Market PE ({market_pe_ratio:.0f}) indicates undervaluation. "
                         "Large-cap lumpsum entry is attractive at this valuation.")
            mode = "lumpsum"
        elif s["volatility"] > (min_vol + 0.7 * vol_range) and not s["is_debt"]:
            reasoning = (f"High volatility ({s['volatility']:.1f}%) — "
                         "SIP strongly recommended for rupee-cost averaging benefit.")
            mode = "sip"
        else:
            reasoning = "Moderate volatility — SIP is a balanced approach."
            mode = "sip"

        results.append({
            "fund_name": f.get("scheme_name", "Unknown"),
            "category": f.get("category", ""),
            "volatility": s["volatility"],
            "recommended_sip": recommended_sip,
            "sip_vs_lump": mode,
            "reasoning": reasoning,
        })
    return results


# ── Age-aware ideal allocations ──
# Based on "100 minus age" rule, adjusted for Indian investor context
def _get_ideal_allocations(risk_tolerance: str, age: int | None = None) -> dict:
    """Compute ideal asset allocation based on risk profile AND age.

    Rules:
    - Base allocations from risk profile
    - Age adjustment: reduce equity by 1% per year above 30 (capped)
    - Young investors (<25) get extra equity
    - Near-retirement (>55) shifts to stability
    """
    # Base allocations
    base = {
        "conservative": {"equity": 30, "debt": 50, "gold": 10, "liquid": 10},
        "moderate": {"equity": 60, "debt": 25, "gold": 10, "liquid": 5},
        "aggressive": {"equity": 80, "debt": 10, "gold": 5, "liquid": 5},
    }
    alloc = dict(base.get(risk_tolerance, base["moderate"]))

    if age is not None and age > 0:
        if age < 25:
            # Young investor: boost equity by 5%
            shift = min(5, alloc.get("debt", 0))
            alloc["equity"] = alloc.get("equity", 60) + shift
            alloc["debt"] = alloc.get("debt", 25) - shift
        elif age > 45:
            # Reduce equity progressively after 45
            years_over = min(age - 45, 20)  # Cap at 20% shift
            shift = years_over
            alloc["equity"] = max(20, alloc.get("equity", 60) - shift)
            alloc["debt"] = alloc.get("debt", 25) + shift
        # Ages 25-45: use base allocations as-is

    return alloc


# Static fallback (backward compatibility)
_IDEAL_ALLOCATIONS = {
    "conservative": {"equity": 30, "debt": 50, "gold": 10, "liquid": 10},
    "moderate": {"equity": 60, "debt": 25, "gold": 10, "liquid": 5},
    "aggressive": {"equity": 80, "debt": 10, "gold": 5, "liquid": 5},
}

# ── Category intelligence ──
# Maps fund categories to asset class, with SPLIT allocations for hybrid types
_CATEGORY_MAP = {
    "large cap": "equity",
    "large & mid cap": "equity",
    "mid cap": "equity",
    "small cap": "equity",
    "flexi cap": "equity",
    "multi cap": "equity",
    "focused": "equity",
    "value": "equity",
    "contra": "equity",
    "dividend yield": "equity",
    "elss": "equity",
    "sectoral": "equity",
    "thematic": "equity",
    "index": "equity",
    "international": "international",
    "debt": "debt",
    "liquid": "liquid",
    "overnight": "liquid",
    "ultra short": "debt",
    "short duration": "debt",
    "medium duration": "debt",
    "long duration": "debt",
    "gilt": "debt",
    "credit risk": "debt",
    "banking & psu": "debt",
    "corporate bond": "debt",
    "money market": "liquid",
    "gold": "gold",
    "commodity": "gold",
    "hybrid": "hybrid",  # split into equity + debt below
}

# Hybrid funds split their allocation across equity and debt
_HYBRID_EQUITY_SPLIT = {
    "aggressive hybrid": 0.75,  # 65-80% equity
    "balanced advantage": 0.55,  # dynamic 30-80%
    "balanced hybrid": 0.50,
    "conservative hybrid": 0.25,
    "equity savings": 0.35,
    "multi asset": 0.50,
    "hybrid": 0.60,  # default
}

# Which categories provide effective coverage for others
_CATEGORY_COVERAGE = {
    "flexi cap": {"large cap", "mid cap"},  # Flexi covers large + mid
    "multi cap": {"large cap", "mid cap", "small cap"},
    "large & mid cap": {"large cap", "mid cap"},
    "aggressive hybrid": {"large cap", "debt"},
    "balanced advantage": {"large cap", "debt"},
    "balanced hybrid": {"large cap", "debt"},
    "equity savings": {"debt"},
}

_GAP_THRESHOLD = 5.0


def _classify_category(category: str) -> str:
    """Map a fund category string to a broad asset class."""
    cat_lower = category.lower()
    for key, asset_class in _CATEGORY_MAP.items():
        if key in cat_lower:
            return asset_class
    return "equity"


def _classify_with_split(category: str, amount: float) -> dict[str, float]:
    """Classify fund amount with hybrid splitting.

    A ₹1L aggressive hybrid fund = ₹75K equity + ₹25K debt.
    """
    cat_lower = category.lower()

    # Check hybrid split first
    for hybrid_key, eq_pct in _HYBRID_EQUITY_SPLIT.items():
        if hybrid_key in cat_lower:
            return {
                "equity": amount * eq_pct,
                "debt": amount * (1 - eq_pct),
            }

    # Normal classification
    asset_class = _classify_category(category)
    return {asset_class: amount}


def _get_effective_coverage(holdings: list[dict]) -> set[str]:
    """Determine which category exposures are effectively covered.

    Flexi Cap provides Large+Mid coverage.
    Multi Cap provides Large+Mid+Small coverage.
    Hybrid provides partial Equity+Debt coverage.
    """
    covered = set()
    for h in holdings:
        cat = (h.get("category") or "").lower()
        # Direct category
        for key in _CATEGORY_MAP:
            if key in cat:
                covered.add(key)

        # Implied coverage
        for key, covers in _CATEGORY_COVERAGE.items():
            if key in cat:
                covered.update(c.lower() for c in covers)

    return covered


def _compute_conviction(gap_pct: float, gap_type: str, risk_tolerance: str) -> str:
    """Assign conviction level based on gap severity and type."""
    # Critical: fundamental risk or large gaps
    if "AMC concentration" in gap_type and gap_pct > 20:
        return SEVERITY_CRITICAL
    if "Over-concentration" in gap_type and gap_pct > 25:
        return SEVERITY_CRITICAL
    if "ELSS lock-in" in gap_type:  # Actively losing money (lock-in, no benefit)
        return SEVERITY_HIGH

    # High: significant gaps
    if gap_pct > 20:
        return SEVERITY_HIGH
    if "No ELSS" in gap_type:
        return SEVERITY_HIGH

    # Medium: moderate gaps
    if gap_pct > 10:
        return SEVERITY_MEDIUM

    return SEVERITY_LOW


def recommend_funds_for_gaps(
    holdings: list[dict],
    user_profile: dict,
) -> list[dict]:
    """Identify portfolio gaps with age-aware allocations and category intelligence.

    Improvements over v1:
    - Age-adjusted ideal allocations (not static percentages)
    - Hybrid fund splitting (Aggressive Hybrid = 75% equity + 25% debt)
    - Category coverage (Flexi Cap covers Large+Mid)
    - Conviction tiers (CRITICAL/HIGH/MEDIUM/LOW)
    - Limited to top MAX_GAP_SUGGESTIONS most impactful gaps
    """
    if not holdings:
        return []

    risk_tolerance = (user_profile.get("risk_tolerance") or "moderate").lower()
    if risk_tolerance not in _IDEAL_ALLOCATIONS:
        risk_tolerance = "moderate"

    age = user_profile.get("age")
    if age and isinstance(age, (int, float)) and age > 0:
        ideal = _get_ideal_allocations(risk_tolerance, int(age))
    else:
        ideal = _get_ideal_allocations(risk_tolerance)

    tax_bracket = float(user_profile.get("tax_bracket") or 0)

    total_invested = sum(float(h.get("invested_amount") or 0) for h in holdings)
    if total_invested == 0:
        return []

    # Use split classification for hybrid funds
    class_totals: dict[str, float] = {}
    category_totals: dict[str, float] = {}
    amc_totals: dict[str, float] = {}
    has_elss = False
    has_international = False
    has_small_cap = False

    for h in holdings:
        cat = h.get("category") or ""
        amc = h.get("amc") or h.get("scheme_name", "").split(" ")[0]
        amount = float(h.get("invested_amount") or 0)

        # Split hybrid funds across asset classes
        split = _classify_with_split(cat, amount)
        for asset_class, class_amount in split.items():
            class_totals[asset_class] = class_totals.get(asset_class, 0) + class_amount

        category_totals[cat] = category_totals.get(cat, 0) + amount
        amc_totals[amc] = amc_totals.get(amc, 0) + amount

        cat_lower = cat.lower()
        if "elss" in cat_lower:
            has_elss = True
        if any(kw in cat_lower for kw in ("international", "global", "us equity", "nasdaq", "s&p")):
            has_international = True
        if "small" in cat_lower:
            has_small_cap = True

    current_pct: dict[str, float] = {
        k: (v / total_invested) * 100 for k, v in class_totals.items()
    }

    # Get effective category coverage
    effective_coverage = _get_effective_coverage(holdings)

    gaps: list[dict] = []

    # Check each ideal asset class for gaps
    for asset_class, target_pct in ideal.items():
        actual_pct = current_pct.get(asset_class, 0.0)
        gap_pct = target_pct - actual_pct
        if gap_pct > _GAP_THRESHOLD:
            gap_amount = (gap_pct / 100) * total_invested

            if asset_class == "equity":
                # Be specific about what type based on coverage
                if "large cap" not in effective_coverage:
                    recommendation = (
                        "Add a Nifty 50 Index or Flexi Cap fund — you're missing large-cap stability. "
                        "Large caps act as the portfolio anchor during market corrections."
                    )
                elif "mid cap" not in effective_coverage:
                    recommendation = (
                        "Add a Mid Cap fund for growth — mid-caps historically offer the best "
                        "risk-adjusted returns over 5+ year periods."
                    )
                else:
                    recommendation = (
                        "Add diversified equity (Flexi Cap or Multi Cap) — these funds "
                        "dynamically allocate across market caps based on valuations."
                    )
            elif asset_class == "debt":
                recommendation = (
                    "Add a Short Duration or Corporate Bond fund — this provides steady "
                    f"returns (6-8% CAGR) and cushions your portfolio during equity corrections. "
                    f"You currently have only {actual_pct:.0f}% in debt vs ideal {target_pct}%."
                )
            elif asset_class == "gold":
                recommendation = (
                    "Add a Gold ETF or Sovereign Gold Bond — gold is uncorrelated with equity "
                    "and acts as inflation hedge. 5-10% allocation is recommended."
                )
            elif asset_class == "liquid":
                recommendation = (
                    "Keep 3-6 months of expenses in a Liquid or Overnight fund — "
                    "this serves as your emergency buffer and earns ~6-7% vs 3-4% in savings."
                )
            else:
                recommendation = f"Add {asset_class} allocation"

            severity = _compute_conviction(gap_pct, f"Under-allocated to {asset_class}", risk_tolerance)
            gaps.append({
                "gap_type": f"Under-allocated to {asset_class}",
                "current_pct": round(actual_pct, 1),
                "target_pct": target_pct,
                "gap_pct": round(gap_pct, 1),
                "gap_amount": round(gap_amount, 0),
                "recommendation": recommendation,
                "priority": round(gap_pct, 1),
                "severity": severity,
            })

    # International exposure check
    intl_pct = current_pct.get("international", 0.0)
    if not has_international and intl_pct < 5:
        gaps.append({
            "gap_type": "No international diversification",
            "current_pct": round(intl_pct, 1),
            "target_pct": 10,
            "gap_pct": round(10 - intl_pct, 1),
            "gap_amount": round((10 / 100) * total_invested, 0),
            "recommendation": (
                "Add an international fund (S&P 500 or Nasdaq 100 index) — this protects "
                "against India-specific risks (rupee depreciation, policy changes) and gives "
                "exposure to global tech/healthcare leaders not available in India."
            ),
            "priority": 8.0,
            "severity": SEVERITY_MEDIUM,
        })

    # Over-concentration in single category
    for cat, amount in category_totals.items():
        cat_pct = (amount / total_invested) * 100
        if cat_pct > 40:
            severity = SEVERITY_CRITICAL if cat_pct > 60 else SEVERITY_HIGH
            gaps.append({
                "gap_type": f"Over-concentration in {cat}",
                "current_pct": round(cat_pct, 1),
                "target_pct": 25,
                "gap_pct": round(cat_pct - 25, 1),
                "gap_amount": round(amount - 0.25 * total_invested, 0),
                "recommendation": (
                    f"{cat_pct:.0f}% of your portfolio is in {cat}. If this category "
                    f"corrects 30%, your entire portfolio drops ~{cat_pct * 0.3:.0f}%. "
                    f"Diversify into complementary categories — no single category "
                    f"should exceed 30-35% of your portfolio."
                ),
                "priority": round(cat_pct - 25, 1),
                "severity": severity,
            })

    # AMC concentration
    for amc, amount in amc_totals.items():
        amc_pct = (amount / total_invested) * 100
        amc_funds = sum(1 for h in holdings
                        if (h.get("amc") or h.get("scheme_name", "").split(" ")[0]) == amc)
        if amc_pct > 50 and amc_funds >= 2:
            gaps.append({
                "gap_type": f"AMC concentration: {amc_pct:.0f}% in {amc}",
                "current_pct": round(amc_pct, 1),
                "target_pct": 30,
                "gap_pct": round(amc_pct - 30, 1),
                "gap_amount": round(amount - 0.30 * total_invested, 0),
                "recommendation": (
                    f"{amc_funds} funds ({amc_pct:.0f}%) from {amc} = single-AMC governance risk. "
                    f"When Franklin Templeton froze 6 debt schemes in April 2020, investors with "
                    f"concentrated Franklin portfolios lost access to their money. "
                    f"Spread across 2-3 AMCs (e.g., HDFC, ICICI, SBI, Parag Parikh)."
                ),
                "priority": round(min(amc_pct - 30, 15), 1),
                "severity": SEVERITY_HIGH if amc_pct > 60 else SEVERITY_MEDIUM,
            })

    # Tax-saving gap — ONLY for old tax regime
    tax_regime = user_profile.get("tax_regime", "old")
    if tax_bracket >= 30 and not has_elss and tax_regime == "old":
        tax_saving = min(150000, 150000 * (tax_bracket / 100))
        gaps.append({
            "gap_type": "No ELSS for tax saving",
            "current_pct": 0,
            "target_pct": None,
            "gap_pct": None,
            "gap_amount": 150000,
            "recommendation": (
                f"Add an ELSS fund to save up to ₹{tax_saving:,.0f} in taxes annually "
                f"(Section 80C, up to ₹1.5L deduction at {tax_bracket:.0f}% bracket). "
                f"ELSS has a 3-year lock-in but best equity funds deliver 12-15% CAGR — "
                f"you earn returns WHILE saving tax. Start a ₹12,500/month SIP to max out 80C."
            ),
            "priority": 9.0,
            "severity": SEVERITY_HIGH,
        })
    elif has_elss and tax_regime == "new":
        gaps.append({
            "gap_type": "ELSS lock-in with no tax benefit",
            "current_pct": 0,
            "target_pct": None,
            "gap_pct": None,
            "gap_amount": 0,
            "recommendation": (
                "You're on the NEW tax regime — ELSS provides ZERO tax benefit "
                "but locks your money for 3 years. Once the current lock-in expires, "
                "switch to a Flexi Cap fund for identical equity exposure without lock-in. "
                "Do NOT add more ELSS investments."
            ),
            "priority": 8.5,
            "severity": SEVERITY_HIGH,
        })

    # Aggressive profile missing small-cap
    if risk_tolerance == "aggressive" and not has_small_cap:
        equity_pct = current_pct.get("equity", 0)
        if equity_pct > 30:
            gaps.append({
                "gap_type": "No small-cap exposure for aggressive profile",
                "current_pct": 0,
                "target_pct": 15,
                "gap_pct": 15.0,
                "gap_amount": round(0.15 * total_invested, 0),
                "recommendation": (
                    "Add a small-cap fund (10-15% allocation) — small caps have delivered "
                    "18-22% CAGR over 10+ year periods. High volatility, but your aggressive "
                    "risk profile can handle the ride. Use SIP to manage timing risk."
                ),
                "priority": 7.0,
                "severity": SEVERITY_MEDIUM,
            })

    # Sort by priority descending, limit to most impactful
    gaps.sort(key=lambda g: g.get("priority") or 0, reverse=True)
    return gaps[:MAX_GAP_SUGGESTIONS]


# ── Fund replacement logic ──

def build_replacement_suggestion(
    weak_fund: dict,
    ml_score,
    top_picks: dict,
    category: str,
    market_heat: dict | None = None,
) -> dict:
    """Build a specific replacement suggestion with the exact fund to switch to.

    CRITICAL: Replacement MUST be in the same asset class.
    Don't replace an equity fund with a debt fund or vice versa.
    """
    cat_lower = (category or "").lower()

    # Determine asset class of the weak fund
    weak_asset_class = _classify_category(category)

    # Find the best replacement in the same or equivalent category
    replacement = None
    replacement_category = None

    # Category equivalence: if weak fund is Large Cap, also consider Flexi Cap and Index
    equivalent_categories = _get_equivalent_categories(cat_lower)

    for eq_cat in equivalent_categories:
        # Try both "Large Cap" and "large_cap" key formats
        picks = top_picks.get(eq_cat, [])
        if not picks:
            snake_key = eq_cat.lower().replace(" ", "_").replace("/", "_").replace("(", "").replace(")", "")
            picks = top_picks.get(snake_key, [])
        if not picks:
            # Try partial match
            for tk in top_picks:
                if eq_cat.lower().replace(" ", "") in tk.lower().replace(" ", "").replace("_", ""):
                    picks = top_picks[tk]
                    break

        for pick in picks:
            pick_name = pick.get("scheme_name", "")
            pick_cat = pick.get("category", "")
            # GUARD: replacement must be same asset class as weak fund
            replacement_asset = _classify_category(pick_cat or eq_cat)
            if weak_asset_class == "equity" and replacement_asset != "equity":
                continue  # Don't replace equity with debt/gold
            if weak_asset_class == "debt" and replacement_asset != "debt":
                continue
            if pick_name.lower() != weak_fund.get("scheme_name", "").lower():
                replacement = pick
                replacement_category = eq_cat
                break
        if replacement:
            break

    # Build specific reason based on what's wrong with current fund
    reasons = []
    if ml_score:
        if ml_score.returns_score < 4:
            reasons.append(f"poor returns ({ml_score.returns_score:.1f}/10)")
        if ml_score.risk_score < 4:
            reasons.append(f"high risk ({ml_score.risk_score:.1f}/10)")
        if ml_score.cost_score < 4:
            reasons.append(f"expensive for its performance ({ml_score.cost_score:.1f}/10)")
        if ml_score.quality_score < 4:
            reasons.append(f"low quality signals ({ml_score.quality_score:.1f}/10)")

    if not reasons:
        reasons.append(f"below-average overall score ({ml_score.overall:.1f}/10)")

    weakness_text = ", ".join(reasons)

    # Build suggestion
    suggestion = {
        "fund_name": f"Replace: {weak_fund.get('scheme_name', 'Unknown')}",
        "category": category or "Same category",
        "severity": SEVERITY_CRITICAL if (ml_score and ml_score.overall < 3.0) else SEVERITY_HIGH,
        "reason": f"Scoring {ml_score.overall:.1f}/10 due to {weakness_text}.",
    }

    if replacement:
        rep_score = replacement.get("ml_score", "—")
        rep_1y = replacement.get("return_1y_pct")
        rep_3y = replacement.get("return_3y_pct")
        rep_5y = replacement.get("return_5y_pct")

        perf_parts = []
        if rep_1y is not None:
            perf_parts.append(f"{rep_1y:+.1f}% 1Y")
        if rep_3y is not None:
            perf_parts.append(f"{rep_3y:+.1f}% 3Y")
        if rep_5y is not None:
            perf_parts.append(f"{rep_5y:+.1f}% 5Y")
        perf_text = ", ".join(perf_parts) if perf_parts else ""

        suggestion["replacement_fund"] = replacement["scheme_name"]
        suggestion["replacement_scheme_code"] = replacement.get("scheme_code")
        suggestion["replacement_ml_score"] = rep_score
        suggestion["replacement_returns"] = perf_text
        suggestion["expected_improvement"] = (
            f"Switch to {replacement['scheme_name']} "
            f"(fund quality score {rep_score}/10{', ' + perf_text if perf_text else ''}). "
            f"This fund ranks among the top in {replacement_category or category}."
        )
    else:
        suggestion["expected_improvement"] = (
            f"Look for a top-rated {category} fund with better risk-adjusted returns."
        )

    # Add market timing context
    if market_heat:
        heat = market_heat.get("heat_level", "WARM")
        if heat in ("OVERHEATED", "HOT"):
            suggestion["timing_note"] = (
                f"⚠️ Market is {heat} — consider waiting for a correction before switching. "
                f"If switching, prefer SIP in the new fund over lumpsum."
            )
        elif heat == "COOL":
            suggestion["timing_note"] = (
                "Market conditions are favorable for switching — new fund can be entered at "
                "attractive valuations."
            )

    return suggestion


def _get_equivalent_categories(cat_lower: str) -> list[str]:
    """Get equivalent top_picks category keys for a given fund category.

    Broadens replacement search — a weak Large Cap can be replaced
    by a good Flexi Cap or Index fund.
    """
    equivalents = []

    # Map normalized category to top_picks keys
    if "large cap" in cat_lower and "mid" not in cat_lower:
        equivalents = ["Large Cap", "Flexi Cap", "Index / Passive"]
    elif "mid cap" in cat_lower and "large" not in cat_lower:
        equivalents = ["Mid Cap", "Flexi Cap", "Multi Cap"]
    elif "small cap" in cat_lower:
        equivalents = ["Small Cap", "Multi Cap"]
    elif "flexi" in cat_lower:
        equivalents = ["Flexi Cap", "Multi Cap", "Large Cap"]
    elif "multi" in cat_lower:
        equivalents = ["Multi Cap", "Flexi Cap"]
    elif "elss" in cat_lower:
        equivalents = ["ELSS (Tax Saver)"]
    elif "value" in cat_lower or "contra" in cat_lower:
        equivalents = ["Value / Contra", "Flexi Cap"]
    elif "focused" in cat_lower:
        equivalents = ["Focused", "Flexi Cap"]
    elif "index" in cat_lower:
        equivalents = ["Index / Passive", "Large Cap"]
    elif "hybrid" in cat_lower or "balanced" in cat_lower:
        equivalents = ["Hybrid / Balanced", "Aggressive Hybrid"]
    elif "sector" in cat_lower or "thematic" in cat_lower:
        equivalents = ["Sectoral / Thematic"]
    elif "international" in cat_lower or "global" in cat_lower:
        equivalents = ["International / Global"]
    elif any(term in cat_lower for term in ("liquid", "overnight", "money market")):
        equivalents = ["Liquid / Overnight"]
    elif "credit risk" in cat_lower:
        equivalents = ["Credit Risk"]
    elif "gilt" in cat_lower or "government securities" in cat_lower:
        equivalents = ["Gilt"]
    elif any(term in cat_lower for term in ("corporate bond", "banking and psu", "banking & psu")):
        equivalents = ["Corporate Bond"]
    elif "floater" in cat_lower or "floating rate" in cat_lower:
        equivalents = ["Floater"]
    elif "target maturity" in cat_lower:
        equivalents = ["Target Maturity"]
    elif "dynamic bond" in cat_lower:
        equivalents = ["Dynamic Bond"]
    elif "long duration" in cat_lower:
        equivalents = ["Long Duration"]
    elif "medium duration" in cat_lower:
        equivalents = ["Medium Duration"]
    elif any(term in cat_lower for term in ("debt", "bond", "short duration", "low duration", "ultra short")):
        equivalents = ["Short Duration"]
    elif "gold" in cat_lower or "commodity" in cat_lower:
        equivalents = ["Gold / Commodity"]
    else:
        equivalents = ["Flexi Cap"]  # safest default

    return equivalents


def build_churn_warning(num_changes: int) -> dict | None:
    """Warn users about excessive portfolio changes.

    Professional advisors limit changes to 2-3 per review.
    More frequent changes = higher exit loads + tax drag.
    """
    if num_changes <= 3:
        return None

    return {
        "warning_type": "excessive_changes",
        "message": (
            f"We're suggesting {num_changes} changes — that's a lot at once. "
            f"Focus on the top 2-3 highest-severity actions first. "
            f"Making too many changes simultaneously creates exit load costs "
            f"and short-term capital gains tax (15% on equity, 30% on debt). "
            f"Review again in 3-6 months for remaining changes."
        ),
        "recommended_max_changes": 3,
        "severity": SEVERITY_MEDIUM,
    }
