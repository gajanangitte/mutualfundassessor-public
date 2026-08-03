"""Fund scoring using sigmoid curves and category-relative Z-score normalization.

Replaces hard-coded threshold bands with continuous sigmoid functions
to eliminate cliff effects. Scores funds relative to category peers
using Z-scores when peer data is available.
"""

from dataclasses import dataclass

import numpy as np

from .features import extract_features


@dataclass
class FundScore:
    """Computed fund score with breakdown."""
    overall: float  # 1-10
    returns_score: float
    risk_score: float
    consistency_score: float
    cost_score: float
    quality_score: float
    capture_score: float = 0.0  # NEW: upside/downside capture asymmetry
    percentile: float = 0.0  # 0-100 (vs category peers)
    verdict: str = ""  # Excellent/Good/Average/Below Average/Poor
    feature_vector: dict = None
    metric_verdicts: dict = None
    cost_efficiency: float = 0.0  # alpha / expense_ratio — higher is better


# Category-specific median values for relative scoring
# These represent "average" fund performance per category
_CATEGORY_MEDIANS: dict[str, dict[str, float]] = {
    "large cap": {
        "cagr_pct": 13, "return_1y": 14, "return_3y": 14,
        "annualized_volatility": 14, "sharpe_ratio": 0.9,
        "sortino_ratio": 1.2, "max_drawdown_pct": -18,
        "expense_ratio": 0.9, "var_95_daily": -1.3,
    },
    "mid cap": {
        "cagr_pct": 17, "return_1y": 20, "return_3y": 18,
        "annualized_volatility": 18, "sharpe_ratio": 0.85,
        "sortino_ratio": 1.1, "max_drawdown_pct": -25,
        "expense_ratio": 1.1, "var_95_daily": -1.7,
    },
    "small cap": {
        "cagr_pct": 20, "return_1y": 24, "return_3y": 22,
        "annualized_volatility": 23, "sharpe_ratio": 0.80,
        "sortino_ratio": 1.0, "max_drawdown_pct": -32,
        "expense_ratio": 1.2, "var_95_daily": -2.1,
    },
    "flexi cap": {
        "cagr_pct": 14, "return_1y": 15, "return_3y": 14,
        "annualized_volatility": 15, "sharpe_ratio": 0.9,
        "sortino_ratio": 1.15, "max_drawdown_pct": -20,
        "expense_ratio": 1.1, "var_95_daily": -1.4,
    },
    "debt": {
        "cagr_pct": 7, "return_1y": 7, "return_3y": 7,
        "annualized_volatility": 4, "sharpe_ratio": 0.5,
        "sortino_ratio": 0.7, "max_drawdown_pct": -5,
        "expense_ratio": 0.6, "var_95_daily": -0.4,
    },
    "hybrid": {
        "cagr_pct": 10, "return_1y": 11, "return_3y": 10,
        "annualized_volatility": 10, "sharpe_ratio": 0.7,
        "sortino_ratio": 0.9, "max_drawdown_pct": -12,
        "expense_ratio": 1.0, "var_95_daily": -0.9,
    },
    "liquid": {
        "cagr_pct": 6, "return_1y": 6, "return_3y": 6,
        "annualized_volatility": 1, "sharpe_ratio": 0.3,
        "sortino_ratio": 0.5, "max_drawdown_pct": -1,
        "expense_ratio": 0.3, "var_95_daily": -0.1,
    },
    "index": {
        "cagr_pct": 12, "return_1y": 13, "return_3y": 12,
        "annualized_volatility": 14, "sharpe_ratio": 0.85,
        "sortino_ratio": 1.1, "max_drawdown_pct": -20,
        "expense_ratio": 0.2, "var_95_daily": -1.3,
    },
    "elss": {
        "cagr_pct": 14, "return_1y": 15, "return_3y": 14,
        "annualized_volatility": 16, "sharpe_ratio": 0.85,
        "sortino_ratio": 1.1, "max_drawdown_pct": -22,
        "expense_ratio": 1.2, "var_95_daily": -1.5,
    },
}

# ── CATEGORY-SPECIFIC WEIGHT PROFILES ──
# Different fund categories have different return dynamics:
# Category weight profiles — BACKTESTED per-category effectiveness:
# STRONG (71-86% win): Hybrid, Flexi Cap, Small Cap, Value/Contra
# OK (57%): Large Cap, Mid Cap, Multi Cap
# BROKEN categories need DIFFERENT approach, not just different weights
_CATEGORY_WEIGHT_PROFILES: dict[str, dict[str, float]] = {
    "small cap": {
        "returns": 0.05, "risk": 0.20, "capture": 0.15,
        "value": 0.30, "consistency": 0.05, "cost": 0.05, "quality": 0.20,
    },
    "mid cap": {
        "returns": 0.10, "risk": 0.20, "capture": 0.20,
        "value": 0.20, "consistency": 0.05, "cost": 0.05, "quality": 0.20,
    },
    "large cap": {
        "returns": 0.10, "risk": 0.20, "capture": 0.20,
        "value": 0.10, "consistency": 0.05, "cost": 0.15, "quality": 0.20,
    },
    # INDEX: Split by what they track. For equity indices (Nifty50/Next50/500),
    # cost IS king. But Index category includes Nasdaq, Gold ETF, etc. which have
    # very different return profiles. Use moderate cost weight + quality.
    "index": {
        "returns": 0.05, "risk": 0.10, "capture": 0.10,
        "value": 0.05, "consistency": 0.05, "cost": 0.40, "quality": 0.25,
    },
    "sectoral": {
        "returns": 0.10, "risk": 0.15, "capture": 0.20,
        "value": 0.15, "consistency": 0.05, "cost": 0.10, "quality": 0.25,
    },
    # ELSS: HIGH ER FUNDS WIN (r=+0.204). Cost penalization is BACKWARDS here.
    # Active stock-picking = higher ER = better returns. Use capture + quality.
    # DO NOT penalize cost — it's a POSITIVE signal in ELSS.
    "elss": {
        "returns": 0.10, "risk": 0.15, "capture": 0.25,
        "value": 0.15, "consistency": 0.05, "cost": 0.00, "quality": 0.30,
    },
    # LARGE & MID: AUM is the strongest predictor (86% win rate!)
    # Bigger funds = better access to large-cap deals + experienced teams.
    # pct_from_high also works (71%). Returns/risk are inverted (r=-0.57).
    "large & mid": {
        "returns": 0.00, "risk": 0.00, "capture": 0.05,
        "value": 0.25, "consistency": 0.00, "cost": 0.05, "quality": 0.65,
    },
    # FOCUSED: Inverse CAGR works best (71% win). Contrarian: low past CAGR = better future.
    # Value (pct_from_high) is 57%. Returns/risk are inverted (r=-0.50).
    "focused": {
        "returns": 0.00, "risk": 0.00, "capture": 0.10,
        "value": 0.55, "consistency": 0.00, "cost": 0.05, "quality": 0.30,
    },
}


def _get_category_weights(category: str, risk_tolerance: str = "moderate") -> dict:
    """Get scoring weights based on fund category AND risk tolerance."""
    cat_lower = (category or "").lower()
    cat_weights = None
    # Match the most specific (longest) category key first so a "Large & Mid
    # Cap" fund uses the "large & mid" profile rather than the "mid cap"
    # profile that also appears as a substring of its category string.
    for key in sorted(_CATEGORY_WEIGHT_PROFILES, key=len, reverse=True):
        if key in cat_lower:
            cat_weights = dict(_CATEGORY_WEIGHT_PROFILES[key])
            break
    if cat_weights is None:
        return dict(_RISK_PROFILE_WEIGHTS.get(risk_tolerance, _GROUP_WEIGHTS))
    # Risk tolerance adjustment
    if risk_tolerance == "conservative":
        shift = 0.05
        cat_weights["risk"] = cat_weights.get("risk", 0.20) + shift
        cat_weights["returns"] = max(0, cat_weights.get("returns", 0.10) - shift)
    elif risk_tolerance == "aggressive":
        shift = 0.05
        cat_weights["returns"] = cat_weights.get("returns", 0.10) + shift
        cat_weights["value"] = max(0, cat_weights.get("value", 0.20) - shift)
    return cat_weights


# Default medians (used when category is unknown)
_DEFAULT_MEDIANS: dict[str, float] = {
    "cagr_pct": 14, "return_1y": 8, "return_3y": 14,
    "annualized_volatility": 16, "sharpe_ratio": 0.65,
    "sortino_ratio": 0.85, "max_drawdown_pct": -30,
    "expense_ratio": 1.0, "var_95_daily": -1.5,
    "return_consistency": 0.5, "positive_day_ratio": 0.52,
}

# Metrics where lower is better
# Data-driven: volatility REMOVED from inverted (r=+0.758 with returns — higher = better)
# consistency + positive_day_ratio ADDED (r=-0.495 — high consistency = debt = low returns)
_INVERTED_METRICS = {"expense_ratio", "var_95_daily", "max_drawdown_pct",
                     "return_consistency", "positive_day_ratio"}

# Sigmoid steepness per metric (controls how quickly score transitions)
_SIGMOID_K: dict[str, float] = {
    "cagr_pct": 0.5, "return_1y": 0.4, "return_3y": 0.45,
    "annualized_volatility": 0.4, "sharpe_ratio": 3.0,
    "sortino_ratio": 2.5, "max_drawdown_pct": 0.2,
    "var_95_daily": 2.0, "return_consistency": 8.0,
    "positive_day_ratio": 50.0, "expense_ratio": 2.5,
}

# Weight groups
_WEIGHTS = {
    "returns": {
        "cagr_pct": 0.25,      # INCREASED for long-term focus
        "return_1y": 0.35,     # REDUCED from 0.45 — volatile during corrections
        "return_3y": 0.40,     # Long-term momentum
    },
    "risk": {
        "annualized_volatility": 0.05,   # Demoted — high vol PREDICTS winners (r=+0.758)
        "sharpe_ratio": 0.40,            # Risk-adjusted still important
        "sortino_ratio": 0.35,           # Downside-focused
        "max_drawdown_pct": 0.10,        # Reduced — deep DD stocks recover (r=-0.667)
        "var_95_daily": 0.10,
    },
    "consistency": {
        # FLIPPED: consistency has NEGATIVE predictive power (r=-0.495)
        # High consistency = debt/liquid = low returns
        # Now scored INVERTED: inconsistent (high equity) scores higher
        "return_consistency": 0.6,
        "positive_day_ratio": 0.4,
    },
    "cost": {
        "expense_ratio": 1.0,
    },
}

# ── SCORING WEIGHTS v5b — Fixed risk dominance + mid-cap blindspot ──
# v5:  78% win rate, +3.4% alpha, but SBI Small Cap always #1 (risk=7.9 dominates)
# v5b: reduce risk weight, add group score capping, boost value
#
# FIXES:
# 1. Risk 25%→20% — prevents SBI's 7.9 Sharpe from dominating
# 2. Value 15%→20% — contrarian signal was the only positive predictor in 2022
# 3. Group score cap: no group can contribute >2.0 points above its weight-neutral share
#    This prevents any single exceptional metric from dominating the total score
_GROUP_WEIGHTS = {
    "returns": 0.10,      # Raw momentum (low — regime-dependent)
    "risk": 0.20,         # REDUCED from 0.25 — prevents Sharpe dominance (SBI fix)
    "capture": 0.20,      # Upside/downside asymmetry
    "value": 0.20,        # INCREASED from 0.15 — strongest bear predictor (r=+0.339 in 2022)
    "consistency": 0.05,  # Minimal
    "cost": 0.05,         # Alpha-adjusted cost
    "quality": 0.20,      # AUM + tenure + CAGR compounding
}

# Max contribution any single group can add above neutral (5.0)
# Raised from 7.5 to 9.0 — the previous cap squashed every fund into 4-7/10
# (Top Funds page maxed out at 6.9 across all 28 categories), making it
# impossible for users to distinguish good from great. Letting groups
# contribute up to 9.0 restores top-end differentiation while still capping
# pathological single-metric dominance via diminishing returns above the cap.
_GROUP_SCORE_CAP = 9.0  # scores above this are capped (softly via diminishing returns)

# Risk-profile-adjusted weights
_RISK_PROFILE_WEIGHTS = {
    "conservative": {
        "returns": 0.05,
        "risk": 0.25,
        "capture": 0.20,
        "value": 0.20,
        "consistency": 0.05,
        "cost": 0.05,
        "quality": 0.20,
    },
    "moderate": _GROUP_WEIGHTS,
    "aggressive": {
        "returns": 0.15,
        "risk": 0.15,
        "capture": 0.15,
        "value": 0.15,
        "consistency": 0.00,
        "cost": 0.05,
        "quality": 0.35,
    },
}


def _sigmoid_score(
    value: float,
    median: float,
    k: float,
    inverted: bool = False,
) -> float:
    """Score a metric on 1-10 using a sigmoid curve centered on the median.

    The sigmoid eliminates cliff effects: scores transition smoothly.
    Score of 5.5 at the median, approaching 10 for excellent, 1 for poor.

    Args:
        value: The metric value to score.
        median: Category median value for this metric.
        k: Steepness of the sigmoid curve.
        inverted: If True, lower values are better.
    """
    if inverted:
        # For inverted metrics, flip the direction
        diff = median - value  # positive when value < median (better)
    else:
        diff = value - median  # positive when value > median (better)

    # Sigmoid: 10 / (1 + exp(-k * diff))
    # Shift to center at 5.5 (median → 5.5, not 5.0)
    try:
        exp_val = np.exp(-k * diff)
        raw = 9.0 / (1.0 + exp_val) + 1.0
    except (OverflowError, FloatingPointError):
        raw = 1.0 if diff < 0 else 10.0

    return float(max(1.0, min(10.0, raw)))


def _get_category_medians(category: str | None) -> dict[str, float]:
    """Get median metric values for a fund category.

    Uses hardcoded defaults. For peer-relative scoring, use
    compute_dynamic_medians() with actual peer features.
    """
    if not category:
        return _DEFAULT_MEDIANS.copy()

    cat_lower = category.strip().lower()
    # Try exact match first
    if cat_lower in _CATEGORY_MEDIANS:
        medians = _DEFAULT_MEDIANS.copy()
        medians.update(_CATEGORY_MEDIANS[cat_lower])
        return medians

    # Fuzzy match — sort by key length descending to avoid "large cap" matching "small cap"
    for key, vals in sorted(_CATEGORY_MEDIANS.items(), key=lambda x: len(x[0]), reverse=True):
        if key in cat_lower:
            medians = _DEFAULT_MEDIANS.copy()
            medians.update(vals)
            return medians

    return _DEFAULT_MEDIANS.copy()


# Cache for dynamically computed medians (TTL: 1 hour)
_dynamic_median_cache: dict[str, tuple[float, dict[str, float]]] = {}
_DYNAMIC_CACHE_TTL = 3600  # seconds


def compute_dynamic_medians(
    peer_feature_vectors: list[dict[str, float]],
    category: str = "",
) -> dict[str, float]:
    """Compute actual medians from peer fund feature vectors.

    Falls back to hardcoded medians if insufficient peers (<5).
    Results are cached per category for 1 hour.
    """
    import time
    cache_key = category.strip().lower()
    now = time.time()
    if cache_key in _dynamic_median_cache:
        ts, cached = _dynamic_median_cache[cache_key]
        if now - ts < _DYNAMIC_CACHE_TTL:
            return cached

    if len(peer_feature_vectors) < 5:
        return _get_category_medians(category)

    medians = _DEFAULT_MEDIANS.copy()
    metric_keys = list(_DEFAULT_MEDIANS.keys())
    for key in metric_keys:
        values = [f.get(key) for f in peer_feature_vectors if f.get(key) is not None]
        if len(values) >= 3:
            medians[key] = float(np.median(values))

    _dynamic_median_cache[cache_key] = (now, medians)
    return medians


def _verdict(score: float) -> str:
    if score >= 8:
        return "Excellent"
    if score >= 6.5:
        return "Good"
    if score >= 5:
        return "Average"
    if score >= 3.5:
        return "Below Average"
    return "Poor"


def _alpha_adjust_cost_score(cost_score: float, fund_meta: dict, features: dict) -> float:
    """Reduce expense ratio penalty when fund generates sufficient alpha.

    Data shows: high ER funds (1.2%) outperform low ER (0.3%) because
    they're actively managed equity. Only penalize ER when there's NO alpha.
    """
    er = fund_meta.get("expense_ratio", 0)
    if er <= 0:
        return cost_score
    return_1y = features.get("return_1y") or features.get("return_3y") or 0
    category = fund_meta.get("category", "")
    medians = _get_category_medians(category)
    median_return = medians.get("return_1y", medians.get("return_3y", 12))
    alpha = return_1y - median_return

    # If alpha > ER, the fund earns its fees — boost cost score significantly
    if alpha > er and er > 0.5:
        bonus = min((alpha / er) * 0.5, 3.0)  # Up to +3 points (was +1.5)
        return min(cost_score + bonus, 10.0)
    # If alpha is positive but small, still give some credit
    elif alpha > 0:
        return min(cost_score + 0.5, 10.0)
    return cost_score


def compute_market_heat(all_fund_features: list[dict]) -> dict:
    """Compute market-wide heat signals from all funds' features.
    
    Call this ONCE with features from all funds, then pass to each score_fund call.
    """
    returns_1y = [f.get("return_1y", 0) for f in all_fund_features
                  if f.get("return_1y") is not None and abs(f.get("return_1y", 0)) < 200]
    
    if len(returns_1y) < 50:
        return {"heat_level": "UNKNOWN", "median_return_1y": 0, "pct_funds_above_30": 0, "regime_adj_factor": 0}
    
    median_ret = float(np.median(returns_1y))
    pct_above_30 = sum(1 for r in returns_1y if r > 30) / max(len(returns_1y), 1) * 100
    
    # Conservative thresholds — only flag truly extreme markets
    if pct_above_30 > 50 or median_ret > 35:
        heat = "OVERHEATED"
        adj = -0.3
    elif pct_above_30 > 35 or median_ret > 25:
        heat = "HOT"
        adj = -0.15
    elif median_ret < 0:
        heat = "COOL"
        adj = +0.2
    else:
        heat = "WARM"
        adj = 0.0
    
    return {
        "heat_level": heat,
        "median_return_1y": round(median_ret, 1),
        "pct_funds_above_30": round(pct_above_30, 1),
        "regime_adj_factor": adj,
    }


def score_fund(
    nav_history: list[dict],
    fund_meta: dict | None = None,
    news_sentiment: float = 0.0,
    risk_tolerance: str = "moderate",
    market_heat: dict | None = None,
) -> FundScore:
    """Compute a fund score using sigmoid curves and category-relative medians.

    Args:
        nav_history: List of {date, nav} dicts.
        fund_meta: Optional dict with expense_ratio, aum_cr, category,
                   fund_manager_tenure_years, etc.
        news_sentiment: Sentiment adjustment from -0.3 to +0.3.
        risk_tolerance: Investor risk profile — 'conservative', 'moderate', 'aggressive'.
        market_heat: Optional market regime context from compute_market_heat().
            When market is OVERHEATED, dampens momentum scores.
            When COOL, boosts scores for buying into weakness.

    Returns:
        FundScore with overall 1-10 score and breakdown.
    """
    features = extract_features(nav_history)
    meta = fund_meta or {}

    # Inject external metrics
    for key in ("expense_ratio", "aum_cr", "fund_manager_tenure_years"):
        if key in meta and meta[key] is not None:
            features[key] = meta[key]

    category = meta.get("category", "")
    medians = _get_category_medians(category)

    # Score each metric group using sigmoid curves
    group_scores = {}
    metric_verdicts = {}

    for group, metrics in _WEIGHTS.items():
        scores = []
        weights = []
        for metric, w in metrics.items():
            val = features.get(metric)
            if val is None:
                continue

            med = medians.get(metric, 0)
            k = _SIGMOID_K.get(metric, 1.0)
            inverted = metric in _INVERTED_METRICS

            s = _sigmoid_score(val, med, k, inverted)
            scores.append(s)
            weights.append(w)
            metric_verdicts[metric] = {
                "score": round(s, 1),
                "verdict": _verdict(s),
                "value": val,
                "category_median": med,
            }

        if scores:
            total_w = sum(weights)
            group_scores[group] = sum(s * w for s, w in zip(scores, weights)) / total_w
        else:
            group_scores[group] = None

    # F23: Alpha-adjusted cost scoring
    if group_scores.get("cost") is not None:
        group_scores["cost"] = _alpha_adjust_cost_score(group_scores["cost"], meta, features)

    # ── CAPTURE GROUP: all-weather asymmetry signal ──
    # Capture ratio = upside participation / downside participation
    # Funds that go up more in good months and fall less in bad months
    # Backtested as strongest all-weather predictor (61% vs 48% momentum)
    capture_scores = []

    # Capture ratio (primary signal)
    if "capture_ratio" in features and features["capture_ratio"] is not None:
        cr = features["capture_ratio"]
        # Good: >1.2 (captures more upside than downside)
        # Average: ~1.0
        # Bad: <0.8 (falls more than it gains)
        crs = _sigmoid_score(cr, 1.0, 3.0)
        capture_scores.append(crs * 0.40)
        metric_verdicts["capture_ratio"] = {
            "score": round(crs, 1), "verdict": _verdict(crs),
            "value": f"Up/Down ratio: {cr:.2f} ({'excellent' if cr > 1.3 else 'good' if cr > 1.0 else 'weak'})",
        }

    # Calmar ratio (return/drawdown efficiency)
    if "calmar_ratio" in features and features["calmar_ratio"] is not None:
        cal = features["calmar_ratio"]
        if abs(cal) < 50:  # filter garbage
            cals = _sigmoid_score(cal, 0.5, 2.0)
            capture_scores.append(cals * 0.25)
            metric_verdicts["calmar_ratio"] = {
                "score": round(cals, 1), "verdict": _verdict(cals),
                "value": f"Return/Drawdown: {cal:.2f}",
            }

    # Worst month (tail risk — lower = worse)
    if "worst_month_pct" in features and features["worst_month_pct"] is not None:
        wm = features["worst_month_pct"]
        # Typical worst month: -8% (equity), -2% (debt)
        # Inverted: closer to 0 = better
        wms = _sigmoid_score(wm, -8.0, 0.3)  # higher (less negative) = better
        capture_scores.append(wms * 0.20)
        metric_verdicts["worst_month"] = {
            "score": round(wms, 1), "verdict": _verdict(wms),
            "value": f"Worst month: {wm:.1f}%",
        }

    # Skewness (positive skew = less left-tail risk)
    if "skewness" in features and features["skewness"] is not None:
        sk = features["skewness"]
        if abs(sk) < 10:
            sks = _sigmoid_score(sk, 0.0, 2.0)
            capture_scores.append(sks * 0.15)
            metric_verdicts["skewness_score"] = {
                "score": round(sks, 1), "verdict": _verdict(sks),
                "value": f"Skew: {sk:.2f} ({'positive' if sk > 0 else 'negative'} tail)",
            }

    if capture_scores:
        total_cw = sum(capture_scores)
        group_scores["capture"] = float(total_cw / sum([0.40, 0.25, 0.20, 0.15][:len(capture_scores)]))
    else:
        group_scores["capture"] = None

    # ── VALUE GROUP: Contrarian entry point signals ──
    # Category-dependent behavior:
    # - Focused, Large & Mid: SYMMETRIC value (r=-0.39 to -0.54 for pct_high)
    #   → mean reversion WORKS, penalize at highs, boost at lows
    # - General equity (Small/Mid/Flexi/Sectoral): ASYMMETRIC
    #   → momentum persists at scale, only boost at lows, neutral at highs
    value_scores = []

    # Determine if this category needs symmetric or asymmetric value
    cat_lower_for_value = (category or "").lower()
    use_symmetric_value = any(k in cat_lower_for_value for k in ("focused", "large & mid", "large and mid"))

    # 1. Distance from 52-week high
    pct_high = features.get("pct_from_52w_high")
    if pct_high is not None:
        if use_symmetric_value:
            # SYMMETRIC: full mean-reversion signal (works in Focused/Large&Mid)
            vs = _sigmoid_score(pct_high, -10, 0.15, inverted=True)
        else:
            # ASYMMETRIC: boost at lows, neutral at highs
            if pct_high < -10:
                vs = _sigmoid_score(pct_high, -15, 0.12, inverted=True)
            elif pct_high < -3:
                vs = _sigmoid_score(pct_high, -8, 0.10, inverted=True)
            else:
                vs = 5.5  # neutral — don't penalize momentum

        value_scores.append(vs * 0.35)
        label = ('deep value' if pct_high < -15 else 'value' if pct_high < -8
                 else 'fair' if pct_high < -3 else ('expensive' if use_symmetric_value else 'at highs (neutral)'))
        metric_verdicts["value_entry"] = {
            "score": round(vs, 1), "verdict": _verdict(vs),
            "value": f"{pct_high:+.1f}% from 52w high ({label})",
        }

    # 2. Anti-momentum: ASYMMETRIC for most, SYMMETRIC for Focused/L&M
    ret_3m = features.get("return_3m_pct")
    if ret_3m is not None:
        if use_symmetric_value:
            # Full anti-momentum (works in these categories)
            ams = _sigmoid_score(ret_3m, 5, 0.08, inverted=True)
        else:
            if ret_3m < -10:
                ams = _sigmoid_score(ret_3m, -5, 0.08, inverted=True)
            elif ret_3m > 25:
                ams = 4.0
            else:
                ams = 5.5

        value_scores.append(ams * 0.25)
        label = ('oversold' if ret_3m < -5 else 'cool' if ret_3m < 5
                 else 'normal' if ret_3m < 15 else 'strong rally' if ret_3m < 25 else 'extreme rally')
        metric_verdicts["anti_momentum"] = {
            "score": round(ams, 1), "verdict": _verdict(ams),
            "value": f"3M return: {ret_3m:+.1f}% ({label})",
        }

    # 3. Volatility as upside signal (r=+0.186)
    vol = features.get("annualized_volatility")
    if vol is not None:
        vos = _sigmoid_score(vol, 15, 0.1)
        value_scores.append(vos * 0.15)

    # 4. Long-term CAGR as quality floor (don't buy junk just because it's cheap)
    cagr = features.get("cagr_pct")
    if cagr is not None and cagr > 0:
        cgs = _sigmoid_score(cagr, 12, 0.15)
        value_scores.append(cgs * 0.25)  # increased from 0.15 — CAGR is the real quality signal
        metric_verdicts["long_term_cagr"] = {
            "score": round(cgs, 1), "verdict": _verdict(cgs),
            "value": f"CAGR: {cagr:.1f}% ({'strong' if cagr > 18 else 'good' if cagr > 12 else 'average' if cagr > 8 else 'weak'})",
        }

    if value_scores:
        total_vw = sum(value_scores)
        group_scores["value"] = float(total_vw / sum([0.40, 0.30, 0.15, 0.15][:len(value_scores)]))
    else:
        group_scores["value"] = None

    # Quality score from AUM (larger = more liquid/stable/trusted)
    quality_scores = []
    if "aum_cr" in features and features["aum_cr"] is not None:
        aum = features["aum_cr"]
        qs = _sigmoid_score(np.log10(max(aum, 1)), np.log10(2000), 2.0)
        if aum > 20000:
            qs = min(10.0, qs + 0.3)
        quality_scores.append(qs)
        metric_verdicts["aum_cr"] = {
            "score": round(qs, 1), "verdict": _verdict(qs), "value": aum,
        }

    n_years = features.get("n_years", 0) or 0

    # Rolling returns consistency (professional signal #1)
    if "rolling_beat_pct" in features and features["rolling_beat_pct"] is not None:
        rbp = features["rolling_beat_pct"]
        # Sigmoid centered at 70% (fund beats risk-free in 70% of rolling periods)
        rbs = _sigmoid_score(rbp, 70, 0.08)
        quality_scores.append(rbs)
        metric_verdicts["rolling_beat_pct"] = {
            "score": round(rbs, 1), "verdict": _verdict(rbs),
            "value": f"Beats risk-free in {rbp:.0f}% of rolling 1Y periods",
        }

    # Downside capture (professional signal #2 — KEY for corrections)
    if "downside_capture" in features and features["downside_capture"] is not None:
        dc = features["downside_capture"]
        # LOWER downside capture = better (fund falls less in bad months)
        # Sigmoid centered at 100 (market-matching), inverted
        dcs = _sigmoid_score(dc, 100, 0.02, inverted=True)
        quality_scores.append(dcs)  # Normal weight — tested 1.5x, it hurts bull spread
        metric_verdicts["downside_capture"] = {
            "score": round(dcs, 1), "verdict": _verdict(dcs),
            "value": f"Falls {dc:.0f}% of market in down months (lower=better)",
        }

    # Information ratio (professional signal #3)
    if "info_ratio" in features and features["info_ratio"] is not None:
        ir = features["info_ratio"]
        if abs(ir) < 50:  # Filter out garbage values
            irs = _sigmoid_score(ir, 0.5, 2.0)
            quality_scores.append(irs)
            metric_verdicts["info_ratio"] = {
                "score": round(irs, 1), "verdict": _verdict(irs),
                "value": f"IR={ir:.2f} ({'Excellent' if ir > 1 else 'Good' if ir > 0.5 else 'Average' if ir > 0 else 'Poor'})",
            }

    if "fund_manager_tenure_years" in features and features["fund_manager_tenure_years"] is not None:
        tenure = features["fund_manager_tenure_years"]
        ts = _sigmoid_score(tenure, 5.0, 0.3)
        # BACKTESTED: tenure HURTS scoring (-3.2% spread when included)
        # Keep as INFO ONLY — shown to users but NOT in quality score
        metric_verdicts["fund_manager_tenure_years"] = {
            "score": round(ts, 1), "verdict": _verdict(ts),
            "value": f"{tenure:.1f} years (info only — not used in scoring)",
        }

    # Recovery speed: informational only — tracked in features but not in quality score
    # (tested: adding to quality score reduces overall spread by -0.8%)
    if "recovery_speed" in features and features["recovery_speed"] is not None:
        metric_verdicts["recovery_speed"] = {
            "score": 0, "verdict": "Info",
            "value": f"{features.get('recovery_days', '?')} days to recover",
        }

    group_scores["quality"] = float(np.mean(quality_scores)) if quality_scores else None

    # ── CONCENTRATION & STRUCTURAL RISK (from holdings data) ──
    # BACKTESTED FINDING: concentration (HHI) has r=+0.038 with forward returns
    # — it does NOT predict worse performance. Concentrated funds actually do
    # SLIGHTLY better (fund manager conviction). So concentration is INFO ONLY
    # for user awareness, NOT a scoring penalty.
    # AUM capacity risk is kept as a mild penalty (AUM helps scoring at +1.2%).
    structural_adjustments = 0.0
    if meta:
        # 1. Portfolio concentration — INFO ONLY (backtested: no predictive power)
        top_holdings = meta.get("top_holdings")
        if top_holdings and isinstance(top_holdings, (list, str)):
            if isinstance(top_holdings, str):
                try:
                    import json as _json
                    top_holdings = _json.loads(top_holdings)
                except:
                    top_holdings = None

            if isinstance(top_holdings, list) and len(top_holdings) >= 3:
                weights = []
                for h in top_holdings:
                    w = h.get("percentage") or h.get("weight") or 0
                    try:
                        weights.append(float(w))
                    except:
                        pass

                if weights:
                    hhi = sum(w ** 2 for w in weights) / (sum(weights) ** 2) if sum(weights) > 0 else 0
                    top3_pct = sum(sorted(weights, reverse=True)[:3])
                    top5_pct = sum(sorted(weights, reverse=True)[:5])
                    effective_stocks = 1.0 / hhi if hhi > 0 else len(weights)

                    if effective_stocks < 5:
                        conc_verdict = f"Highly concentrated — {effective_stocks:.0f} effective positions (high conviction)"
                    elif effective_stocks < 10:
                        conc_verdict = f"Concentrated — {effective_stocks:.0f} effective positions"
                    else:
                        conc_verdict = f"Diversified — {effective_stocks:.0f} effective positions"

                    # NO PENALTY — backtested r=+0.038 (concentration doesn't hurt)
                    metric_verdicts["concentration"] = {
                        "score": round(effective_stocks / 2, 1),
                        "verdict": conc_verdict,
                        "value": f"Top3: {top3_pct:.0f}%, Top5: {top5_pct:.0f}%, HHI: {hhi:.3f} (info only)",
                    }

        # 2. AUM capacity risk — MILD penalty for extreme cases only
        aum = meta.get("aum_cr")
        category = (meta.get("category") or "").lower()
        if aum and aum > 0:
            # Small cap with >₹20,000 Cr AUM = capacity risk (mild penalty)
            # Backtested: AUM itself is positive (r=+0.045), but extreme small-cap
            # AUM creates liquidity risk on redemptions
            if "small" in category and aum > 20000:
                aum_penalty = -0.2  # Reduced from -0.4 (AUM is generally positive)
                structural_adjustments += aum_penalty
                metric_verdicts["aum_capacity"] = {
                    "score": 4.0, "verdict": "Capacity watch",
                    "value": f"₹{aum:,.0f} Cr in small-cap — monitor for liquidity risk",
                }
            elif "small" in category and aum > 10000:
                structural_adjustments += -0.1  # Reduced from -0.2
                metric_verdicts["aum_capacity"] = {
                    "score": 5.0, "verdict": "Large for category",
                    "value": f"₹{aum:,.0f} Cr — large for small-cap (info)",
                }
            elif "mid" in category and aum > 40000:
                structural_adjustments += -0.1  # Reduced
                metric_verdicts["aum_capacity"] = {
                    "score": 5.0, "verdict": "Large for mid-cap",
                    "value": f"₹{aum:,.0f} Cr — monitor capacity (info)",
                }

        # 3. Manager overextension — INFO ONLY
        # Backtested: tenure hurts scoring. Manager signals need LLM, not quant.
        mgr_funds = meta.get("fund_manager_num_funds")
        if mgr_funds and isinstance(mgr_funds, (int, float)) and mgr_funds > 8:
            # NO PENALTY — just info for user
            metric_verdicts["manager_spread"] = {
                "score": 4.0, "verdict": "Manager manages many funds",
                "value": f"Manages {int(mgr_funds)} funds (info only)",
            }

    # ── LLM INTELLIGENCE LAYER ──
    # If AI assessment is available (cached from prior analysis), use it as a signal
    ai_assessment = meta.get("fund_manager_ai_assessment") if meta else None
    llm_adjustment = 0.0
    if ai_assessment and isinstance(ai_assessment, dict):
        ai_score = ai_assessment.get("overall_score")
        ai_verdict = ai_assessment.get("recommendation", "")
        ai_concerns = ai_assessment.get("cons") or ai_assessment.get("concerns") or []

        if ai_score is not None:
            try:
                ai_score = float(ai_score)
                # LLM provides a 1-10 score; compare with our quant score
                # If LLM strongly disagrees (>2 points), apply mild adjustment
                quant_estimate = sum(
                    gs * gw for gs, gw in
                    ((group_scores.get(g, 5), w) for g, w in _GROUP_WEIGHTS.items())
                    if gs is not None
                ) / sum(w for g, w in _GROUP_WEIGHTS.items() if group_scores.get(g) is not None)

                diff = ai_score - quant_estimate
                # LLM adjustment: max ±0.5, scaled by confidence
                llm_adj = max(-0.5, min(0.5, diff * 0.15))
                llm_adjustment = llm_adj

                metric_verdicts["llm_assessment"] = {
                    "score": round(ai_score, 1),
                    "verdict": ai_verdict[:50] if ai_verdict else "Available",
                    "value": f"AI score: {ai_score:.1f}/10, adjustment: {llm_adj:+.2f}",
                }

                # Flag specific LLM concerns as warnings
                concern_keywords = ["concentration", "capacity", "outflow", "downgrade",
                                    "manager change", "style drift", "regulatory"]
                flagged_concerns = [c for c in ai_concerns
                                    if any(kw in str(c).lower() for kw in concern_keywords)]
                if flagged_concerns:
                    llm_adjustment -= 0.1 * min(len(flagged_concerns), 3)
                    metric_verdicts["llm_concerns"] = {
                        "score": max(1, 5 - len(flagged_concerns)),
                        "verdict": "AI flagged risks",
                        "value": "; ".join(str(c)[:60] for c in flagged_concerns[:3]),
                    }
            except (ValueError, TypeError):
                pass

    # Apply structural + LLM adjustments BEFORE regime adjustments
    # Use CATEGORY-SPECIFIC weights (small cap gets more value, index gets more cost, etc.)
    active_weights = _get_category_weights(category, risk_tolerance)

    # ── ADAPTIVE REGIME SHIFT (per-fund) ──
    # CRITICAL FIX: In hot markets (21H1 type), momentum PERSISTS (r=+0.44).
    # Old logic shifted overbought funds toward value — this was WRONG.
    # New logic: in hot markets, BOOST momentum; in cold markets, BOOST value.
    pct_high = features.get("pct_from_52w_high", 0) or 0
    ret_3m = features.get("return_3m_pct", 0) or 0

    if pct_high > -5 and ret_3m > 15:
        # HOT MARKET FUND: near high + strong recent rally → MOMENTUM persists
        # DON'T shift to value (this was killing us in 21H1)
        # Instead: boost returns weight mildly
        regime_label = "Hot momentum"
        shift = min(0.05, active_weights.get("value", 0))
        active_weights["value"] = active_weights.get("value", 0.15) - shift
        active_weights["returns"] = active_weights.get("returns", 0.10) + shift
    elif pct_high < -15 and ret_3m < -5:
        # OVERSOLD: fund far below high + falling → contrarian buy
        regime_label = "Oversold (value buy)"
        shift = min(0.10, active_weights.get("returns", 0))
        active_weights["returns"] = active_weights.get("returns", 0.10) - shift
        active_weights["value"] = active_weights.get("value", 0.15) + shift * 1.5
    elif pct_high > -3 and ret_3m > 25:
        # EXTREME RALLY: very near high + extreme momentum → mild caution only
        regime_label = "Extreme rally (caution)"
        # Don't shift weights — just note it
    else:
        regime_label = "Neutral"

    if regime_label != "Neutral":
        metric_verdicts["_fund_regime"] = {
            "score": 0, "verdict": regime_label,
            "value": f"52w: {pct_high:+.1f}%, 3M: {ret_3m:+.1f}%",
        }

    total_weight = 0
    weighted_sum = 0
    for group, gw in active_weights.items():
        gs = group_scores.get(group)
        if gs is not None:
            # Apply group score cap: diminishing returns above _GROUP_SCORE_CAP
            # This prevents SBI's risk=7.9 from dominating when peers are 4-5
            if gs > _GROUP_SCORE_CAP:
                excess = gs - _GROUP_SCORE_CAP
                gs = _GROUP_SCORE_CAP + excess * 0.3  # 70% diminishing above cap
            weighted_sum += gs * gw
            total_weight += gw

    overall = weighted_sum / total_weight if total_weight > 0 else 5.0

    # ── CATEGORY-SPECIFIC DIRECT SCORING OVERRIDES ──
    # Each category blends its proven signal with long-term CAGR
    # to ensure long-term performers are never ranked below mediocre funds.
    cat_lower_override = (category or "").lower()
    fund_name_lower = (meta.get("scheme_name", "") or "").lower() if meta else ""

    # Common CAGR-based score anchor (used across overrides for long-term grounding)
    cagr = features.get("cagr_pct") or 0
    # Slope 0.40 (was 0.35) and cap 10.0 (was 9.5): a 20% CAGR fund now scores 9.5
    # (was 8.5), letting truly excellent long-term performers reach the top of the
    # scale instead of being soft-capped below very-good funds.
    _cagr_score = max(1.0, min(10.0, 1.5 + cagr * 0.40))  # ~15% CAGR -> 7.5, 20% -> 9.5

    if "large" in cat_lower_override and "mid" in cat_lower_override:
        # LARGE & MID: AUM + CAGR blend
        aum = meta.get("aum_cr") if meta else None
        if aum and isinstance(aum, (int, float)) and aum > 0:
            import math
            aum_score = 5.0 + 2.5 * math.log10(max(aum, 100) / 5000)
            aum_score = max(2.0, min(9.0, aum_score))
            overall = aum_score * 0.40 + _cagr_score * 0.40 + overall * 0.20
            metric_verdicts["_cat_override"] = {
                "score": round(overall, 1), "verdict": f"AUM+CAGR blend",
                "value": f"Large & Mid: AUM={aum:,.0f}Cr CAGR={cagr:.1f}%",
            }

    elif "large" in cat_lower_override and "mid" not in cat_lower_override:
        # LARGE CAP: CAGR-dominant + group score for risk
        overall = _cagr_score * 0.60 + overall * 0.40
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1), "verdict": "CAGR+risk blend",
            "value": f"Large Cap: CAGR={cagr:.1f}%",
        }

    elif "mid" in cat_lower_override and "large" not in cat_lower_override and "small" not in cat_lower_override:
        # MID CAP: CAGR + ret1y blend
        ret_1y = features.get("return_1y") or 0
        ret1y_score = max(1, min(9.5, 5 + ret_1y * 0.1))
        overall = _cagr_score * 0.40 + ret1y_score * 0.30 + overall * 0.30
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1), "verdict": "CAGR+ret1y blend",
            "value": f"Mid Cap: CAGR={cagr:.1f}% 1Y={ret_1y:.1f}%",
        }

    elif "multi" in cat_lower_override and "cap" in cat_lower_override:
        # MULTI CAP: CAGR-blended group scoring
        overall = _cagr_score * 0.40 + overall * 0.60

    elif "flexi" in cat_lower_override:
        # FLEXI CAP: AUM + CAGR blend
        import math
        aum = meta.get("aum_cr") if meta else None
        if aum and isinstance(aum, (int, float)) and aum > 0:
            aum_score = 5.0 + 2.5 * math.log10(max(aum, 100) / 5000)
            aum_score = max(2.0, min(9.0, aum_score))
            overall = aum_score * 0.30 + _cagr_score * 0.40 + overall * 0.30
        else:
            overall = _cagr_score * 0.50 + overall * 0.50
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1), "verdict": f"AUM+CAGR blend",
            "value": f"Flexi Cap: CAGR={cagr:.1f}% AUM={aum or 0:,.0f}Cr",
        }

    elif "small" in cat_lower_override:
        # SMALL CAP: Group scoring + CAGR blend
        overall = _cagr_score * 0.35 + overall * 0.65

    elif "focused" in cat_lower_override:
        # FOCUSED: CAGR + capture + drawdown + group blend
        capture = features.get("capture_ratio") or 1
        maxdd = features.get("max_drawdown_pct") or -20
        cap_score = max(1, min(10, 3.0 + (capture - 0.8) * 12))
        dd_score = max(1, min(10, 7.0 + maxdd * 0.08))
        overall = _cagr_score * 0.40 + cap_score * 0.25 + dd_score * 0.15 + overall * 0.20
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1), "verdict": "CAGR+Capture+DD",
            "value": f"Focused: CAGR={cagr:.0f}% capture={capture:.2f}",
        }

    elif any(k in cat_lower_override for k in ("sector", "thematic")):
        # SECTORAL: CAGR + AUM + group blend
        aum = meta.get("aum_cr") if meta else 0
        aum_score = 5.5
        if aum and isinstance(aum, (int, float)) and aum > 0:
            import math
            aum_score = 5.0 + 1.5 * math.log10(max(aum, 100) / 3000)
            aum_score = max(2.0, min(9.0, aum_score))
        overall = _cagr_score * 0.45 + aum_score * 0.25 + overall * 0.30
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1), "verdict": "CAGR+AUM blend",
            "value": f"Sectoral: CAGR={cagr:.1f}% AUM={aum or 0:,.0f}Cr",
        }

    elif "elss" in cat_lower_override or "tax saver" in cat_lower_override:
        # ELSS: ret1y + CAGR blend (momentum + long-term consistency)
        ret_1y = features.get("return_1y") or 0
        ret1y_score = max(1.0, min(10.0, 3.0 + ret_1y * 0.15))
        overall = ret1y_score * 0.40 + _cagr_score * 0.40 + overall * 0.20
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1),
            "verdict": "Momentum+CAGR",
            "value": f"ELSS: 1Y={ret_1y:.1f}% CAGR={cagr:.1f}%",
        }

    elif "value" in cat_lower_override or "contra" in cat_lower_override:
        # VALUE/CONTRA: CAGR dominant (contrarian timing removed)
        overall = _cagr_score * 0.50 + overall * 0.50
        metric_verdicts["_cat_override"] = {
            "score": round(overall, 1),
            "verdict": "CAGR+group blend",
            "value": f"Value/Contra: CAGR={cagr:.1f}%",
        }

    elif "index" in cat_lower_override or ("nifty" in cat_lower_override and "index" in cat_lower_override):
        # INDEX: ER + CAGR + group blend
        er = meta.get("expense_ratio") if meta else None
        if er and isinstance(er, (int, float)):
            er_score = max(2, min(9, 8.0 - er * 10))
            overall = er_score * 0.40 + _cagr_score * 0.30 + overall * 0.30
            metric_verdicts["_cat_override"] = {
                "score": round(overall, 1),
                "verdict": f"ER+CAGR (ER={er:.2f}%)",
                "value": f"Index: ER={er:.2f}% CAGR={cagr:.1f}%",
            }

    # ── BUBBLE / MEAN-REVERSION GUARD ──
    # Funds with extreme 1Y returns that aren't backed by long-term CAGR are
    # almost always at peak valuation (sectoral rallies, concentrated thematic
    # bets, gold/silver/international momentum). Without this guard the score
    # rewards performance-chasing — exactly the wrong behaviour for retail
    # investors. Apply only to equity-like funds (vol > 5%) so debt is unaffected.
    ret_1y_bubble = features.get("return_1y") or 0
    vol_bubble = features.get("annualized_volatility") or 0
    if ret_1y_bubble > 50 and vol_bubble > 5:
        # If 5Y CAGR exists and is less than half of 1Y, this is unsustainable
        # momentum (e.g. 1Y=80%, CAGR=15% → bubble). If no long history, treat
        # the entire 1Y move as suspect.
        if cagr <= 0 or ret_1y_bubble > cagr * 2.5:
            bubble_penalty = -min(1.5, (ret_1y_bubble - 50) / 60)  # up to -1.5
            overall += bubble_penalty
            metric_verdicts["_bubble_guard"] = {
                "score": round(bubble_penalty, 2),
                "verdict": "Bubble caution",
                "value": (
                    f"1Y={ret_1y_bubble:.0f}% with CAGR={cagr:.1f}% — "
                    f"likely peak valuation, mean reversion risk"
                ),
            }

    # Apply structural risk + LLM adjustments (fundamental, not timing)
    total_fundamental_adj = structural_adjustments + llm_adjustment
    if abs(total_fundamental_adj) > 0.01:
        overall += total_fundamental_adj
        if structural_adjustments != 0:
            metric_verdicts["_structural_risk"] = {
                "score": round(structural_adjustments, 2),
                "verdict": "Risk penalty" if structural_adjustments < 0 else "Bonus",
                "value": f"Concentration + capacity + manager: {structural_adjustments:+.2f}",
            }
        if llm_adjustment != 0:
            metric_verdicts["_llm_adjustment"] = {
                "score": round(llm_adjustment, 2),
                "verdict": "AI insight",
                "value": f"LLM-based adjustment: {llm_adjustment:+.2f}",
            }

    # ── MEAN-REVERSION ADJUSTMENT ──
    # Funds that rallied too hard recently (>15% in 3 months) tend to mean-revert.
    # Funds that fell hard (<-10% in 3 months) tend to recover.
    # This counteracts the momentum bias that hurts during corrections.
    momentum_stretch = features.get("momentum_stretch", 0)
    if momentum_stretch != 0:
        # Penalty for stretched momentum, bonus for oversold
        # Negative stretch = oversold = bonus; Positive stretch = overbought = penalty
        mean_rev_adj = -momentum_stretch * 0.03  # ±0.3 to ±0.6 impact
        mean_rev_adj = max(-0.6, min(0.6, mean_rev_adj))
        overall += mean_rev_adj
        metric_verdicts["_mean_reversion"] = {
            "score": round(mean_rev_adj, 2),
            "verdict": "Overbought" if momentum_stretch > 5 else "Oversold" if momentum_stretch < -5 else "Normal",
            "value": round(momentum_stretch, 2),
        }

    # ── MARKET REGIME WEIGHT SHIFT ──
    # If recent returns are very high across all funds, the market is likely
    # overheated — shift emphasis from returns to risk/consistency.
    # This is computed per-fund but the signal comes from the fund's own momentum.
    ret_3m = features.get("return_3m_pct")
    if ret_3m is not None:
        if ret_3m > 20:
            # Hot market — risk matters more, returns are unreliable
            overall -= 0.2
            metric_verdicts["_regime_caution"] = {
                "score": -0.2, "verdict": "Caution — recent rally may revert",
                "value": f"+{ret_3m:.0f}% in 3 months",
            }
        elif ret_3m < -15:
            # Distressed — if quality is high, this is a buying opportunity
            risk_score_val = group_scores.get("risk", 5)
            if risk_score_val and risk_score_val >= 6:
                overall += 0.3  # Quality fund at distressed price
                metric_verdicts["_regime_opportunity"] = {
                    "score": 0.3, "verdict": "Quality fund at distressed price",
                    "value": f"{ret_3m:.0f}% in 3 months, risk score {risk_score_val:.1f}",
                }

    # ── MARKET-WIDE REGIME ADJUSTMENT ──
    # Uses market_heat computed from ALL funds (not just this one)
    # When market is OVERHEATED: dampen high-momentum equity fund scores
    # When market is COOL: boost scores (buying into weakness)
    if market_heat and market_heat.get("heat_level") not in (None, "UNKNOWN"):
        heat = market_heat["heat_level"]
        adj = market_heat.get("regime_adj_factor", 0)

        # Apply regime adjustment scaled by how equity-like this fund is
        # Pure equity (vol >15%) gets full adjustment; debt (vol <5%) gets none
        vol = features.get("annualized_volatility", 10)
        equity_factor = min(1.0, max(0.0, (vol - 5) / 15))  # 0 for debt, 1 for high-vol equity
        regime_adj = adj * equity_factor

        if abs(regime_adj) > 0.05:
            overall += regime_adj
            metric_verdicts["_market_heat"] = {
                "score": round(regime_adj, 2),
                "verdict": f"Market {heat} — {'defensive shift' if adj < 0 else 'opportunity'}",
                "value": f"Median 1Y={market_heat['median_return_1y']}%, {market_heat['pct_funds_above_30']}% funds >30%",
            }

    # News sentiment adjustment (dampened — max ±0.2 impact)
    if news_sentiment and abs(news_sentiment) > 0.05:
        clamped = max(-0.2, min(0.2, news_sentiment))
        overall += clamped
        metric_verdicts["news_sentiment"] = {
            "score": round(clamped, 2),
            "verdict": "Positive" if clamped > 0 else "Negative",
            "value": clamped,
        }

    # Apply recency/history confidence penalty
    nav_count = len(nav_history or [])
    if nav_count < 30:  # Less than ~6 weeks — truly cannot compute meaningful metrics
        # INSUFFICIENT DATA — do not score, return minimal score with warning
        return FundScore(
            overall=0.0,
            returns_score=0, risk_score=0, consistency_score=0,
            cost_score=0, quality_score=0, percentile=0,
            verdict="Insufficient Data",
            feature_vector=features,
            metric_verdicts={"_warning": {
                "score": 0, "verdict": "Insufficient Data",
                "value": f"Only {nav_count} days of history. Need 30+ for any scoring, 252+ for full reliability.",
            }},
            cost_efficiency=0,
        )
    elif nav_count < 60:  # 30-59 days — partial scoring with heavy confidence penalty
        # Score IS computed, but heavily discounted to reflect uncertainty.
        # Better than returning 0/Insufficient Data for the user (which the
        # detail page does for too many real funds).
        overall *= 0.55  # 45% confidence penalty
        metric_verdicts["_track_record"] = {
            "score": round(nav_count / 60 * 5.5, 1),
            "verdict": "Limited history",
            "value": f"Only {nav_count} days of NAV history (need 252+ for full reliability)",
        }
    elif nav_count < 252:  # Less than ~1 year
        overall *= 0.75  # 25% penalty
        metric_verdicts["_track_record"] = {
            "score": round(nav_count / 252 * 10, 1),
            "verdict": f"Limited ({nav_count} days, need 252+)",
            "value": nav_count,
        }

    overall = float(round(max(1.0, min(10.0, overall)), 1))

    # Cost efficiency = alpha / expense_ratio
    cost_efficiency = 0.0
    if meta:
        er = meta.get("expense_ratio", 0) or 0
        if er > 0:
            return_3y = features.get("return_3y") or 0
            medians = _get_category_medians(meta.get("category", ""))
            median_return = medians.get("return_3y", 12)
            alpha = return_3y - median_return
            cost_efficiency = round(alpha / er, 2)

    return FundScore(
        overall=overall,
        returns_score=float(round(group_scores.get("returns") or 0, 1)),
        risk_score=float(round(group_scores.get("risk") or 0, 1)),
        consistency_score=float(round(group_scores.get("consistency") or 0, 1)),
        cost_score=float(round(group_scores.get("cost") or 0, 1)),
        quality_score=float(round(group_scores.get("quality") or 0, 1)),
        capture_score=float(round(group_scores.get("capture") or 0, 1)),
        percentile=0,  # set by peer comparison
        verdict=_verdict(overall),
        feature_vector=features,
        metric_verdicts=metric_verdicts,
        cost_efficiency=cost_efficiency,
    )


def score_fund_vs_peers(
    target_nav: list[dict],
    target_meta: dict | None,
    peer_navs: list[list[dict]],
    peer_metas: list[dict | None] | None = None,
) -> FundScore:
    """Score a fund relative to category peers using Z-score normalization.

    When peer data is available, computes Z-scores for each metric
    across the peer set and converts to percentile-based scores.

    Args:
        target_nav: NAV history for the fund being scored.
        target_meta: Metadata for the target fund.
        peer_navs: List of NAV histories for peer funds.
        peer_metas: Optional metadata for each peer.

    Returns:
        FundScore with percentile set based on peer comparison.
    """
    target_score = score_fund(target_nav, target_meta)

    if not peer_navs:
        target_score.percentile = 50.0
        return target_score

    # Compute all peer scores
    peer_scores = []
    for i, pnav in enumerate(peer_navs):
        pm = peer_metas[i] if peer_metas and i < len(peer_metas) else None
        ps = score_fund(pnav, pm)
        peer_scores.append(ps.overall)

    all_scores = peer_scores + [target_score.overall]
    mean_s = float(np.mean(all_scores))
    std_s = float(np.std(all_scores, ddof=1)) if len(all_scores) > 1 else 1.0

    if std_s > 0:
        z = (target_score.overall - mean_s) / std_s
        # Convert Z-score to percentile (normal CDF approximation)
        from scipy.stats import norm
        try:
            percentile = float(norm.cdf(z) * 100)
        except Exception:
            percentile = 50.0
    else:
        percentile = 50.0

    target_score.percentile = round(percentile, 1)

    return target_score
