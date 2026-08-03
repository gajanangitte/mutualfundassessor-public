"""Risk-aware fund scoring and recommendation engine.

Scores funds using real data across 6 dimensions:
1. Returns (1Y, 3Y CAGR)
2. Risk-adjusted returns (Sharpe, Sortino, Alpha)
3. Downside protection (Max drawdown, Beta, Downside capture)
4. Cost efficiency (Expense ratio vs category median)
5. Concentration risk (Top holding weight, # stocks)
6. Consistency (Rolling returns beat rate, return consistency)

Each dimension scored 0-10, weighted to produce composite score.
"""
import logging
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


def enrich_fund_from_nav(fund: dict) -> dict:
    """Fill missing return/risk fields by computing from historical_nav.
    
    If return_3y, return_5y, max_drawdown etc. are NULL but historical_nav
    exists, compute them. This fixes data pipeline gaps where MoneyControl
    scraping failed but MFApi NAV history succeeded.
    """
    # Skip if fund already has all key fields — avoid expensive NAV parsing
    has_3y = fund.get("return_3y") is not None
    has_5y = fund.get("return_5y") is not None
    has_dd = fund.get("max_drawdown") is not None
    has_dd3 = fund.get("max_drawdown_3y") is not None
    if has_3y and has_5y and has_dd and has_dd3:
        return fund  # nothing to enrich

    nav_entries = fund.get("historical_nav") or []
    if not nav_entries or not isinstance(nav_entries, list) or len(nav_entries) < 30:
        return fund

    def _parse_nav_date(value: str) -> datetime | None:
        for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value, date_format)
            except ValueError:
                continue
        return None

    # Parse and order NAV entries newest first. Providers currently emit both
    # DD-MM-YYYY and ISO dates.
    navs = []
    for entry in nav_entries:
        try:
            nav = float(entry.get("nav", 0))
            date_str = entry.get("date", "")
            parsed_date = _parse_nav_date(date_str)
            if nav > 0 and parsed_date:
                navs.append((parsed_date, nav))
        except (ValueError, TypeError):
            continue

    if len(navs) < 30:
        return fund

    navs.sort(key=lambda item: item[0], reverse=True)
    latest_nav = navs[0][1]
    latest_date = navs[0][0]

    # Build date-indexed lookup for accurate CAGR (not index-based)
    nav_by_date = dict(navs)
    
    def _find_nav_at(days_ago):
        """Find NAV closest to `days_ago` calendar days from latest, ±15 days tolerance."""
        if not latest_date:
            return None
        target_date = latest_date - timedelta(days=days_ago)
        # Search within ±15 days of target date
        for offset in range(0, 16):
            for delta in [offset, -offset]:
                check_date = target_date + timedelta(days=delta)
                if check_date in nav_by_date:
                    return nav_by_date[check_date]
        return None

    if fund.get("return_3y") is None:
        nav_3y = _find_nav_at(365 * 3)
        if nav_3y and nav_3y > 0:
            cagr_3y = ((latest_nav / nav_3y) ** (1.0 / 3) - 1) * 100
            fund["return_3y"] = round(cagr_3y, 2)

    if fund.get("return_5y") is None:
        nav_5y = _find_nav_at(365 * 5)
        if nav_5y and nav_5y > 0:
            cagr_5y = ((latest_nav / nav_5y) ** (1.0 / 5) - 1) * 100
            fund["return_5y"] = round(cagr_5y, 2)

    # Compute max drawdown if missing
    if fund.get("max_drawdown") is None:
        chronological = [nav for _, nav in reversed(navs)]
        if len(chronological) >= 30:
            peak = chronological[0]
            max_dd = 0
            for nav in chronological[1:]:
                if nav > peak:
                    peak = nav
                if peak > 0:
                    dd = (nav - peak) / peak * 100
                    if dd < max_dd:
                        max_dd = dd
            if max_dd < 0:
                fund["max_drawdown"] = round(max_dd, 2)

    # Always compute 3Y max drawdown (recent drawdown, not all-time)
    # All-time drawdown unfairly penalizes established funds that survived
    # 2008 GFC, 2020 COVID, etc. A 3Y window captures relevant recent risk.
    if latest_date and nav_by_date:
        cutoff_date = latest_date - timedelta(days=3 * 365)
        recent_navs = sorted(
            [(d, v) for d, v in nav_by_date.items() if d >= cutoff_date],
            key=lambda x: x[0]
        )
        if len(recent_navs) >= 30:
            peak = recent_navs[0][1]
            max_dd_3y = 0
            for _, nav in recent_navs[1:]:
                if nav > peak:
                    peak = nav
                if peak > 0:
                    dd = (nav - peak) / peak * 100
                    if dd < max_dd_3y:
                        max_dd_3y = dd
            fund["max_drawdown_3y"] = round(max_dd_3y, 2)

    return fund


@dataclass
class FundScore:
    scheme_code: str
    scheme_name: str
    category: str
    composite: float  # 0-100
    returns_score: float
    risk_adjusted_score: float
    downside_score: float
    cost_score: float
    concentration_score: float
    consistency_score: float
    flags: list[str]  # warning flags
    recommendation: str  # "Strong Buy" / "Buy" / "Hold" / "Avoid"
    sip_eligible: bool = True  # False for ETFs, FoFs without SIP support
    return_1y_pct: float = None  # Actual 1Y return from data (not score)
    return_3y_pct: float = None  # Actual 3Y return from data
    return_5y_pct: float = None  # Actual 5Y return from data
    peer_rank: int | None = None
    peer_count: int | None = None
    peer_percentile: float | None = None
    peer_tier: str = "Unranked"
    data_coverage: float = 0.0
    data_confidence: str = "Low"
    missing_factors: tuple[str, ...] = ()


# ETFs and certain FoFs don't support SIP on most platforms
_NON_SIP_KEYWORDS = ["etf", "fund of fund", "fof"]
_SIP_OVERRIDE_ALLOW = ["sbi", "hdfc", "icici", "axis", "kotak", "nippon", "bandhan",
                        "dsp", "mirae", "motilal", "parag parikh", "canara", "tata",
                        "aditya birla", "invesco"]  # Major AMCs usually support SIP on FoFs

def _check_sip_eligible(scheme_name: str) -> bool:
    """Check if a fund likely supports SIP based on name patterns.
    
    Pure ETFs require a demat account and are traded on exchanges,
    but many brokers (Zerodha, Groww) now offer ETF SIPs.
    FoF wrappers of ETFs are regular mutual funds — always SIP eligible.
    """
    name = scheme_name.lower()
    
    # Pure ETFs (not FoF) — need demat, exchange-traded
    # Still SIP-eligible on modern brokers but flag for user awareness
    if " etf" in name and "fund of fund" not in name and "fof" not in name:
        return True  # SIP is possible but needs demat account
    
    return True


def _is_distribution_option(scheme_name: str) -> bool:
    """Identify payout/reinvestment options without excluding Dividend Yield funds."""
    name = (scheme_name or "").lower().replace("dividend yield", "")
    return any(keyword in name for keyword in ("idcw", "dividend", "bonus", "payout"))


def _plan_and_option(item: dict) -> tuple[str, str]:
    name = (item.get("scheme_name") or "").lower()
    plan = "direct" if "direct" in name else "regular" if "regular" in name else "unspecified"
    option = "distribution" if _is_distribution_option(name) else "growth"
    return plan, option


def _finite_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


# Broad category normalization for peer comparison
_CATEGORY_MAP = {
    # IMPORTANT: More specific patterns MUST come before generic ones
    # "large & mid" must match before "mid cap" or "large cap"
    "large & mid": "large_mid_cap", "large and mid": "large_mid_cap",
    "large cap": "large_cap", "bluechip": "large_cap", "nifty 50": "large_cap",
    "mid cap": "mid_cap", "midcap": "mid_cap",
    "small cap": "small_cap", "smallcap": "small_cap",
    "flexi cap": "flexi_cap", "flexicap": "flexi_cap",
    "multi cap": "multi_cap", "multicap": "multi_cap",
    "elss": "elss", "tax sav": "elss",
    "index": "index", "nifty": "index", "sensex": "index",
    "sectoral": "sectoral", "thematic": "sectoral",
    "focused": "focused",
    "contra": "value", "value": "value",
    "dividend yield": "dividend_yield",
    # Hybrid — split into sub-types
    "multi asset": "multi_asset",
    "aggressive hybrid": "aggressive_hybrid",
    "dynamic asset": "balanced_advantage",
    "balanced hybrid": "balanced_advantage", "balanced advantage": "balanced_advantage",
    "arbitrage": "arbitrage",
    "equity savings": "equity_savings",
    "conservative hybrid": "conservative_hybrid",
    "hybrid": "aggressive_hybrid",  # fallback for generic "hybrid"
    # Debt — split into sub-types
    "liquid": "debt_liquid", "overnight": "debt_liquid", "money market": "debt_liquid",
    "ultra short": "debt_short", "short duration": "debt_short", "low duration": "debt_short",
    "corporate bond": "debt_corporate", "banking and psu": "debt_corporate",
    "gilt": "debt_gilt", "government securities": "debt_gilt",
    "medium to long": "debt_medium", "medium duration": "debt_medium",
    "long duration": "debt_long", "dynamic bond": "debt_dynamic",
    "credit risk": "debt_credit",
    "floating rate": "debt_floater", "floater": "debt_floater",
    "debt": "debt_dynamic",  # generic fallback
    # Commodities — split gold and silver
    "gold etf": "gold", "gold": "gold",
    "silver etf": "silver", "silver": "silver",
    "commodity": "commodity",
    # International
    "international": "international", "global": "international",
    "fof overseas": "international", "overseas": "international",
    # Index / passive
    "fof domestic": "index", "other etf": "index",
    # Solution oriented
    "retirement": "retirement", "children": "retirement",
    "solution oriented": "retirement",
    # Legacy AMFI categories
    "income": "debt_dynamic", "idf": "debt_dynamic",
    "fmp": "debt_short", "fixed term": "debt_short", "fixed maturity": "debt_short",
    "capital protection": "debt_short",
}

_INTERNATIONAL_NAME_PHRASES = (
    "china", "global", "europe", "nasdaq", "s&p 500", "s and p 500", "nyse",
    "fang", "overseas", "developed world", "japan", "taiwan",
    "emerging market", "international",
)
_US_EXPOSURE_RE = re.compile(r"(?<![a-z])u\.?s\.?(?![a-z])")


def has_international_exposure(scheme_name: str) -> bool:
    """Detect genuine overseas exposure without matching words such as 'plus'."""
    name = (scheme_name or "").lower()
    return any(phrase in name for phrase in _INTERNATIONAL_NAME_PHRASES) or bool(
        _US_EXPOSURE_RE.search(name)
    )


def _is_debt_index_fund(name: str) -> str | None:
    """Detect debt/bond index funds by name keywords and return appropriate debt category.
    
    Returns the debt category key, or None if this is an equity index fund.
    Bond/gilt/SDL/maturity index funds should compete with their debt peers,
    not with equity index trackers like Nifty 50.
    """
    # Normalize hyphens for consistent matching
    n = name.lower().replace("-", " ").replace("–", " ")
    
    debt_gilt_kw = ["g sec", "gsec", "gilt"]
    debt_corporate_kw = ["sdl", "psu bond", "aaa bond", "corporate bond", "banking and psu",
                         "crisil ibx", "ibx aaa", "ibx sdl", "aaa nbfc", "aaa financial",
                         "aaa hfc"]
    debt_short_kw = ["constant duration", "fmp "]
    debt_dynamic_kw = ["bond index", "composite bond", "aggregate bond"]

    if (
        "target maturity" in n
        or "maturity index" in n
        or "ibx " in n
        or re.search(r"\b20\d{2}\b", n)
    ):
        return "debt_target_maturity"
    
    for kw in debt_gilt_kw:
        if kw in n:
            return "debt_gilt"
    for kw in debt_corporate_kw:
        if kw in n:
            return "debt_corporate"
    for kw in debt_short_kw:
        if kw in n:
            return "debt_short"
    for kw in debt_dynamic_kw:
        if kw in n:
            return "debt_dynamic"
    return None


def _normalize_category(category: str, scheme_name: str = "") -> str:
    """Map raw category string to broad category key.
    
    Uses scheme_name as secondary signal for ambiguous categories like FoF Domestic
    which could be US equity, gold, or multi-asset depending on the underlying fund.
    
    Index funds are split: debt index → appropriate debt category,
    equity index → "index" (Nifty 50, Sensex, midcap, sectoral trackers).
    """
    if not category:
        return "unknown"
    cat = category.lower()
    name = scheme_name.lower()

    # Name-based overrides for legacy/ambiguous categories
    if name:
        if has_international_exposure(name) and "debt" not in name and "bond" not in name:
            return "international"

    # ── Index fund split: debt index → debt category, equity index → broad vs sectoral ──
    if "index" in cat and name:
        debt_cat = _is_debt_index_fund(name)
        if debt_cat:
            return debt_cat
        # Split equity index: broad market (Nifty 50, Sensex, Nifty 100, Nifty 500)
        # vs sectoral/thematic/midcap/smallcap indexes
        broad_kw = ["nifty 50 ", "nifty50", "sensex", "bse 30", "nifty 100 ", "nifty100",
                     "nifty 500 ", "nifty500", "nifty next 50", "nifty200"]
        if any(kw in name for kw in broad_kw):
            return "index_broad"

    # Name-based overrides for FoF Domestic (category alone is ambiguous)
    if "fof domestic" in cat:
        if has_international_exposure(name):
            return "international"
        if "arbitrage" in name and any(kw in name for kw in ["income", "debt", "bond"]):
            return "arbitrage"
        if "silver" in name:
            return "silver"
        if "gold" in name:
            return "gold"
        if any(kw in name for kw in ["commodity"]):
            return "commodity"
        if any(kw in name for kw in ["multi asset", "multi-asset", "balanced"]):
            return "multi_asset"
        if any(kw in name for kw in ["nifty", "sensex", "index"]):
            return "index"
        return "multi_asset"  # default for ambiguous FoFs — safer than index

    # Name-based overrides for ETFs
    if "other etf" in cat or "other  etf" in cat:
        if has_international_exposure(name):
            return "international"
        if "silver" in name:
            return "silver"
        if "gold" in name:
            return "gold"
        if any(kw in name for kw in ["commodity"]):
            return "commodity"
        # Check if it's a debt ETF
        if name:
            debt_cat = _is_debt_index_fund(name)
            if debt_cat:
                return debt_cat
        return "index"

    for keyword, mapped in _CATEGORY_MAP.items():
        if keyword in cat:
            return mapped

    # Last resort: try matching keywords in scheme_name for garbage categories
    if name:
        debt_cat = _is_debt_index_fund(name)
        if debt_cat:
            return debt_cat
        name_keywords = {
            "capital protection": "debt_short", "fixed maturity": "debt_short", "fmp": "debt_short",
            "interval": "debt_short", "floating rate": "debt_floater", "floater": "debt_floater",
            "money market": "debt_liquid", "overnight": "debt_liquid", "liquid fund": "debt_liquid",
            "short duration": "debt_short", "medium duration": "debt_medium",
            "long duration": "debt_long", "dynamic bond": "debt_dynamic",
            "corporate bond": "debt_corporate", "banking and psu": "debt_corporate",
            "credit risk": "debt_credit", "gilt": "debt_gilt",
            "large & mid cap": "large_mid_cap", "large and mid cap": "large_mid_cap",
            "large cap": "large_cap", "mid cap": "mid_cap", "small cap": "small_cap",
            "flexi cap": "flexi_cap", "multi cap": "multi_cap", "focused": "focused",
            "contra": "value", "value fund": "value", "dividend yield": "dividend_yield",
            "elss": "elss", "tax saver": "elss", "sectoral": "sectoral",
            "thematic": "sectoral", "nifty": "index", "sensex": "index",
            "index fund": "index", "aggressive hybrid": "aggressive_hybrid",
            "balanced advantage": "balanced_advantage", "dynamic asset": "balanced_advantage",
            "arbitrage": "arbitrage", "equity savings": "equity_savings",
            "conservative hybrid": "conservative_hybrid", "multi asset": "multi_asset",
            "gold": "gold", "silver": "silver", "retirement": "retirement",
            "children": "retirement",
        }
        for kw, mapped in name_keywords.items():
            if kw in name:
                return mapped

    return "unknown"


# ---------------------------------------------------------------------------
# SCORING ENGINE — transparent, category-aware weight profiles.
# Each fund earns six objective 0-10 sub-scores; the composite is a weighted
# average of those sub-scores (× 10 → a 0-100 scale). These weights are the
# ONLY subjective knob, and are exposed openly (GET /api/funds/scoring-
# methodology) and made user-tunable (POST /api/funds/rank-custom) so anyone
# can inspect or override how funds are ranked.
# ---------------------------------------------------------------------------
SCORING_DIMENSIONS = {
    "returns": "Blended 1Y/3Y/5Y CAGR (5Y weighted most — best backtested predictor of future outperformance).",
    "risk_adjusted": "Return earned per unit of risk (Sharpe / alpha vs benchmark).",
    "downside": "Downside protection — max drawdown and Sortino (loss-only volatility).",
    "cost": "Expense-ratio drag on long-term compounding (lower is better).",
    "concentration": "Portfolio diversification vs concentration risk.",
    "consistency": "Track-record strength: multi-period return consistency (1Y/3Y/5Y holding up, not one lucky year), fund scale and AUM as a liquidity proxy, and length of history.",
}

# Category → weight profile. Every profile's weights sum to 1.0.
WEIGHT_PROFILES = {
    "equity":          {"returns": 0.30, "risk_adjusted": 0.10, "downside": 0.05, "cost": 0.15, "concentration": 0.05, "consistency": 0.35},
    "value_focused":   {"returns": 0.30, "risk_adjusted": 0.15, "downside": 0.10, "cost": 0.15, "concentration": 0.05, "consistency": 0.25},
    "sectoral":        {"returns": 0.30, "risk_adjusted": 0.20, "downside": 0.10, "cost": 0.15, "concentration": 0.05, "consistency": 0.20},
    "index":           {"returns": 0.20, "risk_adjusted": 0.10, "downside": 0.10, "cost": 0.40, "concentration": 0.05, "consistency": 0.15},
    "debt":            {"returns": 0.15, "risk_adjusted": 0.15, "downside": 0.25, "cost": 0.20, "concentration": 0.10, "consistency": 0.15},
    "low_risk_hybrid": {"returns": 0.15, "risk_adjusted": 0.20, "downside": 0.25, "cost": 0.20, "concentration": 0.05, "consistency": 0.15},
    "commodity":       {"returns": 0.15, "risk_adjusted": 0.15, "downside": 0.15, "cost": 0.30, "concentration": 0.05, "consistency": 0.20},
    "multi_asset":     {"returns": 0.15, "risk_adjusted": 0.25, "downside": 0.25, "cost": 0.15, "concentration": 0.05, "consistency": 0.15},
}

# composite (0-100) → verdict label
VERDICT_THRESHOLDS = [(70, "Strong Buy"), (55, "Buy"), (40, "Hold"), (25, "Underweight"), (0, "Avoid")]

# Verdicts a user can actually act on. Underweight/Avoid must never be surfaced
# as a pick, SIP plan entry, or starter-portfolio choice.
RECOMMENDABLE_VERDICTS = ("Strong Buy", "Buy", "Hold")

# Standard caveat attached to every ranking/recommendation payload. The UI also
# renders SEBI/market-risk disclaimers, but keeping it on the payload itself
# means any API consumer, cached response, or export inherits the same caveat.
RECOMMENDATION_DISCLAIMER = (
    "For educational and informational purposes only; not investment advice and "
    "not a buy/sell/hold recommendation. Algorithmic scores are derived from "
    "historical data and do not predict future returns. Mutual fund investments "
    "are subject to market risks; read all scheme-related documents carefully. "
    "Consult a SEBI-registered Investment Adviser before investing."
)


def filter_recommendable(scores):
    """Keep only funds rated Hold or better.

    Centralises the eligibility rule used by top-funds so every recommendation
    surface (suggestions, ideal SIP plan, starter portfolio) behaves the same.
    Callers should treat an empty result as "no eligible fund" rather than fall
    back to the least-bad option.
    """
    return [s for s in scores if getattr(s, "recommendation", None) in RECOMMENDABLE_VERDICTS]

_WEIGHT_KEYS = ("returns", "risk_adjusted", "downside", "cost", "concentration", "consistency")


def _profile_name_for_category(cat: str) -> str:
    """Map a normalised category to its weight-profile name."""
    if cat in ("value", "focused"):
        return "value_focused"
    if cat in ("sectoral",):
        return "sectoral"
    if cat in ("index", "index_broad"):
        return "index"
    if cat in (
        "debt_liquid", "debt_short", "debt_medium", "debt_long", "debt_floater",
        "debt_corporate", "debt_gilt", "debt_dynamic", "debt_credit",
        "debt_target_maturity",
    ):
        return "debt"
    if cat in ("arbitrage", "equity_savings", "conservative_hybrid"):
        return "low_risk_hybrid"
    if cat in ("gold", "silver", "commodity"):
        return "commodity"
    if cat in ("multi_asset", "balanced_advantage"):
        return "multi_asset"
    return "equity"


def normalize_weights(w: dict) -> dict:
    """Clamp to non-negative and normalise weights to sum to 1.0.

    Falls back to the default equity profile if the input is empty/invalid.
    """
    vals = {k: max(0.0, float(w.get(k, 0) or 0)) for k in _WEIGHT_KEYS}
    total = sum(vals.values())
    if total <= 0:
        return dict(WEIGHT_PROFILES["equity"])
    return {k: v / total for k, v in vals.items()}


# Default returns blend (weights on 1Y / 3Y / 5Y CAGR when all are present).
# Backtest-validated: 5Y is the best single predictor, 1Y the worst.
_DEFAULT_RETURNS_BLEND = {"short": 0.10, "mid": 0.40, "long": 0.50}


def blend_from_horizon(horizon_pct) -> dict:
    """Map a 0-100 'returns horizon' knob to a 1Y/3Y/5Y blend.

    0   = long-term (the backtested default: 10/40/50).
    100 = recent momentum (favours 1Y: 60/30/10).
    """
    try:
        h = max(0.0, min(100.0, float(horizon_pct))) / 100.0
    except (TypeError, ValueError):
        h = 0.0
    return {
        "short": round(0.10 + 0.50 * h, 4),
        "mid": round(0.40 - 0.10 * h, 4),
        "long": round(0.50 - 0.40 * h, 4),
    }


def normalize_settings(raw: dict | None) -> dict:
    """Validate + clamp the optional Scoring-Engine knobs (filters + behaviour).

    Returns a canonical dict; unknown/invalid values fall back to neutral
    (no-op) defaults so a bad payload can never break ranking.
    """
    raw = raw or {}

    def _num(key, lo, hi, default=None):
        v = raw.get(key)
        if v is None or v == "":
            return default
        try:
            v = float(v)
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, v))

    min_aum = _num("min_aum", 0.0, 1_000_000.0, None)
    max_er = _num("max_expense_ratio", 0.0, 5.0, None)
    track = raw.get("min_track_record_years")
    try:
        track = int(track) if track not in (None, "") else None
    except (TypeError, ValueError):
        track = None
    if track is not None:
        track = max(0, min(10, track))
    strictness = _num("verdict_strictness", -15.0, 15.0, 0.0) or 0.0
    horizon = _num("returns_horizon", 0.0, 100.0, 0.0) or 0.0
    return {
        "min_aum": min_aum,
        "max_expense_ratio": max_er,
        "min_track_record_years": track,
        "verdict_strictness": strictness,
        "returns_horizon": horizon,
    }


def _verdict_for_composite(composite: float) -> str:
    for threshold, label in VERDICT_THRESHOLDS:
        if composite >= threshold:
            return label
    return "Avoid"


def display_consistent_verdict(composite: float, recommendation: str) -> str:
    """Reconcile the shown verdict with the rounded score the user sees.

    Surfaces display ``round(composite / 10, 1)`` as a score out of 10 while the
    verdict is decided on the raw composite. Rounding can push the displayed
    number across a band boundary (e.g. 69.6 -> 6.96 -> "7.0/10"), so a fund can
    read "7.0" yet show "Buy". Caps and overrides in ``score_fund`` only ever
    downgrade a verdict below its plain band, so when the recommendation still
    equals its plain band we can safely align the label with the rounded number.
    Deliberate downgrades (run-up caps, negative-alpha override) are preserved so
    their explanatory flags still make sense.
    """
    if recommendation != _verdict_for_composite(composite):
        return recommendation  # a cap/override is active; keep the safety verdict
    display_composite = round(composite / 10, 1) * 10
    return _verdict_for_composite(display_composite)


def _data_quality_context(fund: dict) -> tuple[float, str, tuple[str, ...]]:
    """Report which scoring dimensions are backed by fund-specific data."""
    holdings = fund.get("top_holdings")
    consistency = fund.get("consistency_metrics")
    available = {
        "returns": any(fund.get(key) is not None for key in ("return_1y", "return_3y", "return_5y")),
        "risk_adjusted": any(fund.get(key) is not None for key in ("sharpe_ratio", "alpha")),
        "downside": any(
            fund.get(key) is not None
            for key in ("max_drawdown", "max_drawdown_3y", "beta", "sortino_ratio", "std_deviation")
        ),
        "cost": fund.get("expense_ratio") is not None,
        "concentration": isinstance(holdings, list) and bool(holdings),
        # Consistency is only well-supported when we have real rolling metrics or
        # a genuine multi-year track record (both 3Y and 5Y). AUM alone is a size
        # proxy, not a consistency signal, so it no longer inflates confidence.
        "consistency": (
            (isinstance(consistency, dict) and bool(consistency))
            or (fund.get("return_3y") is not None and fund.get("return_5y") is not None)
        ),
    }
    count = sum(available.values())
    coverage = round(count / len(available) * 100, 0)
    confidence = "High" if count >= 5 else "Medium" if count >= 3 else "Low"
    missing = tuple(key for key, is_available in available.items() if not is_available)
    return coverage, confidence, missing


def score_fund(fund: dict, category_peers: list[dict] | None = None,
               weight_override: dict | None = None,
               verdict_offset: float = 0.0,
               returns_blend: dict | None = None) -> FundScore:
    """Score a single fund across all dimensions.

    Args:
        fund: Dict with keys from FundCache (return_1y, sharpe_ratio, etc.)
        category_peers: Optional list of peer fund dicts for relative scoring.
        weight_override: Optional {dimension: weight} to replace the category
            weight profile (powers the user-controllable "Scoring Engine").
            Weights are normalised to sum to 1.
        verdict_offset: Optional composite-point offset added to every verdict
            threshold. Positive = stricter (needs a higher composite for the same
            verdict); negative = more lenient. Clamped upstream.
        returns_blend: Optional {short, mid, long} weights for the 1Y/3Y/5Y
            returns blend (the "returns horizon" knob). Defaults to the
            backtested 10/40/50 profile.

    Returns:
        FundScore with composite score and dimension breakdowns.
    """
    flags = []
    cat = _normalize_category(fund.get("category", ""), fund.get("scheme_name", ""))

    # --- 1. Returns Score (0-10) ---
    # OPTIMIZER-VALIDATED (19 variants tested, 5Y backtest):
    # - 5Y returns are the SINGLE BEST predictor of future outperformance
    # - 1Y momentum is the WORST predictor (actively hurts)
    # - Mean reversion (depressed quality funds) = 56.7% win rate
    # - Overheated penalty prevents peak-buying disasters
    # Sanity guard: implausibly large CAGRs indicate a broken NAV series (e.g.
    # a bond fund showing a 409% 3Y "return"). Real fund CAGRs never reach these
    # bounds, so discard clearly impossible values before they pollute the score.
    def _sane_return(key: str, cap: float):
        v = fund.get(key)
        if v is None:
            return None
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        if v > cap or v < -100.0:
            flags.append(f"{key} value {v:.0f}% looks invalid — ignored")
            return None
        return v

    raw_r1y = _sane_return("return_1y", 400.0)
    raw_r3y = _sane_return("return_3y", 150.0)
    raw_r5y = _sane_return("return_5y", 100.0)
    has_minimum_track_record = raw_r3y is not None or raw_r5y is not None
    r1y = raw_r1y if raw_r1y is not None else 0
    r3y = raw_r3y if raw_r3y is not None else 0
    r5y = raw_r5y if raw_r5y is not None else 0

    # Weight 5Y most heavily — best single predictor (backtest: heavy-5Y = 56.7% win).
    # A user-supplied returns_blend (the "returns horizon" knob) overrides this,
    # renormalised over whichever horizons the fund actually has. When no override
    # is given the original backtested blend is used verbatim.
    if returns_blend:
        rb = returns_blend
        if raw_r5y is not None and raw_r3y is not None:
            _short_weight = rb["short"] if raw_r1y is not None else 0.0
            _tw = (_short_weight + rb["mid"] + rb["long"]) or 1.0
            blended = (
                r1y * _short_weight + r3y * rb["mid"] + r5y * rb["long"]
            ) / _tw
        elif raw_r5y is not None:
            if raw_r1y is None:
                blended = r5y
            else:
                _ws, _wl = rb["short"], rb["mid"] + rb["long"]
                _tw = (_ws + _wl) or 1.0
                blended = (r1y * _ws + r5y * _wl) / _tw
        elif raw_r3y is not None:
            if raw_r1y is None:
                blended = r3y
            else:
                _ws, _wm = rb["short"], rb["mid"] + rb["long"]
                _tw = (_ws + _wm) or 1.0
                blended = (r1y * _ws + r3y * _wm) / _tw
        else:
            blended = r1y
    else:
        if raw_r5y is not None and raw_r3y is not None:
            if raw_r1y is None:
                blended = (r3y * 0.40 + r5y * 0.50) / 0.90
            else:
                blended = r1y * 0.10 + r3y * 0.40 + r5y * 0.50
        elif raw_r5y is not None:
            blended = r5y if raw_r1y is None else r1y * 0.10 + r5y * 0.90
        elif raw_r3y is not None:
            if raw_r1y is None:
                blended = r3y
            else:
                blended = r1y * 0.30 + r3y * 0.70
        else:
            blended = r1y

    if blended < 0:
        returns_score = max(0, 3 + blended / 8)
        if r1y < 0:
            flags.append(f"Negative 1Y return ({r1y:.1f}%)")
    elif blended > 25:
        returns_score = 9.5
    else:
        returns_score = min(10, 2.5 + blended / 3.5)

    # OVERHEATED WARNING (backtest-proven: extreme run-ups crash hard)
    # Strengthened bubble guard: any 1Y > 50% with weak long-term backing is
    # almost always at peak valuation (gold/silver rallies, sectoral bets,
    # international momentum). The previous threshold (>60% only) let funds
    # like Gold (53%) and International (115%) sail through with full scores
    # despite obvious mean-reversion risk. We now penalise progressively from
    # 50% upward, scaled by how much the 1Y diverges from 5Y CAGR.
    if r1y > 50:
        # Severity scales with both the 1Y level AND the 1Y/5Y divergence
        excess_1y = (r1y - 50) / 30  # 0 at 50%, 1.0 at 80%, 2.5 at 125%
        if r5y and r5y > 0:
            divergence = max(0.0, (r1y - r5y * 1.5) / max(r5y, 1.0))  # 0 if 1Y <= 1.5*5Y
            divergence = min(2.0, divergence)
        else:
            divergence = 1.0  # No 5Y track record AND huge 1Y = max suspicion
        bubble_pen = min(2.5, 0.6 * excess_1y + 0.6 * divergence)
        returns_score = max(2.5, returns_score - bubble_pen)
        flags.append(
            f"Extreme 1Y run-up ({r1y:.0f}%)"
            + (f" vs 5Y CAGR {r5y:.0f}%" if r5y else " (no 5Y record)")
            + " — high mean-reversion risk"
        )
    elif r1y > 30 and r5y and r5y > 0 and r1y > r5y * 2.5:
        # Moderate divergence: 1Y dramatically above 5Y average
        returns_score = max(3.0, returns_score - 1.0)
        flags.append(f"1Y={r1y:.0f}% well above 5Y CAGR {r5y:.0f}% — may not sustain")

    # MEAN REVERSION BONUS (backtest: contrarian = 56.7% win rate, best)
    # Temporarily depressed quality funds are often the best future picks
    if r1y < 0 and r3y > 12:
        mean_rev_bonus = min(1.5, (r3y - 12) / 10)
        returns_score = min(10, returns_score + mean_rev_bonus)

    # Penalize cyclical spikes
    if r1y > 30 and r3y < 15 and r3y > 0:
        returns_score = max(3, returns_score - 2.5)
        flags.append(f"Cyclical spike: 1Y={r1y:.0f}% but 3Y={r3y:.0f}% — may not sustain")

    # Penalize unproven funds
    if not has_minimum_track_record and r1y > 0:
        returns_score = min(returns_score, 7.5)
        if r1y > 20:
            returns_score = min(returns_score, 6.5)

    # Contra/Value: negative 1Y is by design
    if cat in ("value",) and r1y < 0 and r3y > 12:
        returns_score = max(returns_score, min(10, 2.5 + r3y / 3.5))
        if r5y > 15:
            returns_score = min(10, returns_score + 0.5)

    # --- Peer-relative returns normalization ---
    # Absolute returns scoring unfairly penalizes large caps (12-15% 3Y is excellent)
    # and inflates small/mid caps (20%+ is normal). Score relative to peer distribution.
    if category_peers:
        peer_blends = []
        for p in category_peers:
            pr1_raw = p.get("return_1y")
            pr3_raw = p.get("return_3y")
            pr5_raw = p.get("return_5y")
            pr1 = pr1_raw if pr1_raw is not None else 0
            pr3 = pr3_raw if pr3_raw is not None else 0
            pr5 = pr5_raw if pr5_raw is not None else 0
            if returns_blend:
                # Peers must use the SAME horizon blend as the fund, otherwise
                # the percentile compares apples (custom blend) to oranges.
                rb = returns_blend
                if pr5_raw is not None and pr3_raw is not None:
                    _sw = rb["short"] if pr1_raw is not None else 0.0
                    _tw = (_sw + rb["mid"] + rb["long"]) or 1.0
                    pb = (pr1 * _sw + pr3 * rb["mid"] + pr5 * rb["long"]) / _tw
                elif pr5_raw is not None:
                    if pr1_raw is None:
                        pb = pr5
                    else:
                        _ws, _wl = rb["short"], rb["mid"] + rb["long"]
                        _tw = (_ws + _wl) or 1.0
                        pb = (pr1 * _ws + pr5 * _wl) / _tw
                elif pr3_raw is not None:
                    if pr1_raw is None:
                        pb = pr3
                    else:
                        _ws, _wm = rb["short"], rb["mid"] + rb["long"]
                        _tw = (_ws + _wm) or 1.0
                        pb = (pr1 * _ws + pr3 * _wm) / _tw
                else:
                    pb = pr1
            elif pr5_raw is not None and pr3_raw is not None:
                pb = (
                    (pr3 * 0.40 + pr5 * 0.50) / 0.90
                    if pr1_raw is None
                    else pr1 * 0.10 + pr3 * 0.40 + pr5 * 0.50
                )
            elif pr5_raw is not None:
                pb = pr5 if pr1_raw is None else pr1 * 0.10 + pr5 * 0.90
            elif pr3_raw is not None:
                pb = pr3 if pr1_raw is None else pr1 * 0.30 + pr3 * 0.70
            else:
                pb = pr1
            peer_blends.append(pb)
        if len(peer_blends) >= 5:
            peer_blends_sorted = sorted(peer_blends)
            rank = sum(1 for x in peer_blends_sorted if x <= blended)
            percentile = rank / len(peer_blends_sorted) * 100
            # Map percentile to 3-10 score range
            relative_score = 3 + percentile * 7 / 100
            # Blend: 50% absolute + 50% peer-relative
            returns_score = returns_score * 0.5 + relative_score * 0.5

        peer_r1y = [p["return_1y"] for p in category_peers if p.get("return_1y") is not None]
        if raw_r1y is not None and peer_r1y:
            median_r1y = sorted(peer_r1y)[len(peer_r1y) // 2]
            if r1y < median_r1y - 8:
                returns_score = max(0, returns_score - 1.0)
                flags.append(f"1Y return {r1y - median_r1y:.0f}% below category median")

    # Equity and equity-heavy category list (used for risk floor + drawdown thresholds)
    # Gold/silver/commodity have equity-like volatility — don't use strict debt thresholds
    equity_cats = ("large_cap", "mid_cap", "small_cap", "flexi_cap", "multi_cap",
                   "large_mid_cap", "elss", "value", "dividend_yield", "focused",
                   "sectoral", "aggressive_hybrid", "multi_asset", "balanced_advantage",
                   "international", "index", "index_broad", "retirement",
                   "gold", "silver", "commodity")

    # --- 2. Risk-Adjusted Score (0-10) ---
    sharpe = fund.get("sharpe_ratio")
    alpha = fund.get("alpha") or 0
    debt_cats = (
        "debt_liquid", "debt_short", "debt_medium", "debt_long", "debt_floater",
        "debt_corporate", "debt_gilt", "debt_dynamic", "debt_credit",
        "debt_target_maturity", "arbitrage",
    )

    # DATA QUALITY GUARD: Detect stale/wrong Sharpe from data providers.
    # A fund with 15%+ 3Y CAGR CANNOT have a negative Sharpe ratio in normal
    # interest rate environments (risk-free rate ~6-7%). If Sharpe is negative
    # but returns are strong, the data is stale/wrong — discard it.
    if sharpe is not None and sharpe < 0 and r3y > 12:
        logger.debug("Discarding bad Sharpe %.2f for %s (3Y: %.1f%%)",
                     sharpe, fund.get("scheme_name", "?"), r3y)
        sharpe = None  # treat as missing — fall back to returns-based estimate

    # ADDITIONAL GUARD: If 1Y is hot but Sharpe is mildly negative, the Sharpe
    # was almost certainly computed on a sub-1Y window — discard.
    if sharpe is not None and sharpe < 0 and r1y > 8:
        logger.debug("Discarding likely-1Y Sharpe %.2f for %s (1Y: %.1f%%)",
                     sharpe, fund.get("scheme_name", "?"), r1y)
        sharpe = None

    # Same guard for alpha: alpha of -16 for a 23% CAGR fund is data corruption
    if alpha < -5 and r3y > 15:
        logger.debug("Discarding bad alpha %.2f for %s (3Y: %.1f%%)",
                     alpha, fund.get("scheme_name", "?"), r3y)
        alpha = 0  # neutralize — don't reward or penalize

    # ── DEBT FUND YIELD-BASED SCORING ──
    # For debt funds (and arbitrage), Sharpe is the wrong metric: their excess
    # return over the risk-free rate is structurally near zero, so Sharpe will
    # always be ~0 and risk_adj_score will always be terrible. Replace it with
    # a yield-based score that rewards debt funds for delivering at-or-above
    # the risk-free rate with low volatility.
    if cat in debt_cats:
        risk_free_rate = 7.0  # India 10Y benchmark, percentage
        # Prefer a longer available horizon for a smoother yield comparison.
        debt_return = (
            r3y if raw_r3y is not None
            else r5y if raw_r5y is not None
            else r1y
        )
        std_dev = fund.get("std_deviation") or 0
        if debt_return > 0:
            # Yield score: 5 at risk-free, +0.7 per pct above, -1 per pct below
            yield_score = 5.0 + (debt_return - risk_free_rate) * 0.7
            # Volatility penalty: debt with std > 5% is risky for the category
            if std_dev and std_dev > 5:
                yield_score -= (std_dev - 5) * 0.3
            elif std_dev and std_dev < 2:
                yield_score += 0.5  # Reward genuine low-volatility debt
            risk_adj_score = max(2.0, min(9.5, yield_score))
        else:
            risk_adj_score = 3.0
    elif sharpe is not None:
        risk_adj_score = min(10, max(0, sharpe * 3.5 + 2))
    else:
        # No Sharpe data — conservative estimate from the already-sanitised returns.
        # Use raw_r3y/raw_r1y (both passed through _sane_return) so corrupt CAGRs
        # rejected earlier cannot leak back in here. Do NOT reassign r3y — the
        # alpha-tempering branch below relies on the sanitised r3y.
        est_return = (
            raw_r3y if raw_r3y is not None
            else raw_r1y if raw_r1y is not None else 0
        )
        if est_return > 20:
            risk_adj_score = 6.5
        elif est_return > 15:
            risk_adj_score = 6.0
        elif est_return > 10:
            risk_adj_score = 5.5
        elif est_return > 5:
            risk_adj_score = 5.0
        else:
            risk_adj_score = 4.0

    if alpha < -1:
        # Temper alpha penalty for high-AUM funds with strong long-term returns.
        # Alpha from data providers uses a single domestic benchmark (Nifty 500)
        # which unfairly penalizes internationally diversified funds (e.g., PPFAS)
        # or category-mismatched funds with genuinely strong track records.
        aum_for_alpha = fund.get("aum_cr") or 0
        if aum_for_alpha > 10000 and r3y > 15:
            # Established fund with strong returns — likely benchmark mismatch
            risk_adj_score = max(0, risk_adj_score - 0.5)
        elif aum_for_alpha > 5000 and r3y > 12:
            risk_adj_score = max(0, risk_adj_score - 1.0)
        else:
            risk_adj_score = max(0, risk_adj_score - 2)
        flags.append(f"Negative alpha ({alpha:.2f}) — underperforming benchmark")
    elif alpha > 2:
        risk_adj_score = min(10, risk_adj_score + 1.5)

    sortino = fund.get("sortino_ratio") or 0
    if sortino > 2:
        risk_adj_score = min(10, risk_adj_score + 0.5)

    # Category-aware risk floor: equity funds are inherently volatile
    # Don't punish them for having lower Sharpe in down markets
    if cat in equity_cats and risk_adj_score < 4:
        risk_adj_score = max(risk_adj_score, 4.0)

    # --- 3. Downside Protection Score (0-10) ---
    # IMPORTANT: max_drawdown_3y column doesn't exist in our DB, so we always
    # use all-time max_drawdown. For established funds (10+ years), this includes
    # 2008/2020 crashes (40-55% drops). We must NOT penalize them for surviving
    # historical crashes — that's actually a GOOD sign (they recovered).
    dd_raw = (
        fund.get("max_drawdown_3y")
        if fund.get("max_drawdown_3y") is not None
        else fund.get("max_drawdown")
    )
    beta = fund.get("beta")

    # Track record adjustment: funds with 5Y+ data have been through cycles
    # Their all-time drawdown includes events they recovered from
    has_long_track = fund.get("return_5y") is not None

    if dd_raw is None:
        downside_score = 5.0
    else:
        max_dd = abs(dd_raw)
        # Equity and equity-heavy categories use relaxed drawdown bands
        if cat in equity_cats:
            if has_long_track:
                # Established funds: 40-50% all-time drawdown is NORMAL over 10+ years
                if max_dd > 60:
                    downside_score = 3
                    flags.append(f"Very high max drawdown ({max_dd:.0f}%)")
                elif max_dd > 50:
                    downside_score = 5
                    flags.append(f"High max drawdown ({max_dd:.0f}%)")
                elif max_dd > 40:
                    downside_score = 6
                elif max_dd > 30:
                    downside_score = 7
                elif max_dd > 20:
                    downside_score = 8
                elif max_dd > 15:
                    downside_score = 8.5
                else:
                    downside_score = 9
            else:
                # Newer funds: stricter bands (haven't proven crash recovery)
                if max_dd > 50:
                    downside_score = 2
                    flags.append(f"Very high max drawdown ({max_dd:.0f}%)")
                elif max_dd > 40:
                    downside_score = 4
                    flags.append(f"High max drawdown ({max_dd:.0f}%)")
                elif max_dd > 30:
                    downside_score = 6
                elif max_dd > 20:
                    downside_score = 8
                elif max_dd > 15:
                    downside_score = 8.5
                else:
                    downside_score = 9
        else:
            # Debt, liquid, arbitrage, conservative — stricter thresholds
            if max_dd > 15:
                downside_score = 3
                flags.append(f"High max drawdown ({max_dd:.0f}%) for this category")
            elif max_dd > 10:
                downside_score = 5
            elif max_dd > 5:
                downside_score = 7
            elif max_dd < 2:
                downside_score = 10
            else:
                downside_score = 9

    if beta is not None and beta > 1.2:
        downside_score = max(0, downside_score - 1)
        flags.append(f"High beta ({beta:.2f}) — more volatile than benchmark")
    elif beta is not None and beta < 0.8:
        downside_score = min(10, downside_score + 1)

    # Downside capture: a fund that falls less than its benchmark in down markets
    # is more protective; >100% means it drops MORE than the market. Blend it in
    # so the downside score reflects behaviour in falling markets, not just the
    # worst single drawdown.
    downside_capture = _finite_float(fund.get("downside_capture"))
    if downside_capture is not None and downside_capture > 0:
        if downside_capture > 110:
            downside_score = max(0, downside_score - 1.0)
            flags.append(f"Falls more than benchmark in downturns (downside capture {downside_capture:.0f}%)")
        elif downside_capture < 85:
            downside_score = min(10, downside_score + 1.0)
    if sortino and sortino > 2.5:
        downside_score = min(10, downside_score + 0.5)

    # --- 4. Cost Efficiency Score (0-10) ---
    er = fund.get("expense_ratio")
    # Sanity guard: an expense ratio above ~3% (beyond SEBI's TER caps) or below
    # zero is almost certainly bad data (e.g. index funds stored at 10%). Treat
    # it as unavailable rather than crush the cost score on a data error.
    if er is not None and (er < 0 or er > 3.0):
        flags.append(f"Expense ratio {er:.2f}% looks invalid — treated as unavailable")
        er = None
    if er is None or er < 0:
        # NULL ER = assume average (penalize unknown)
        cost_score = 5.0
        flags.append("Expense ratio not available — assumed average")
    elif er < 0.2:
        cost_score = 10
    elif er < 0.5:
        cost_score = 9
    elif er < 0.7:
        cost_score = 8
    elif er < 1.0:
        cost_score = 6.5
    elif er < 1.2:
        cost_score = 5.5
    elif er < 1.8:
        cost_score = 4
    else:
        cost_score = 2
        flags.append(f"High expense ratio ({er:.2f}%)")

    # Peer-relative cost
    if category_peers:
        peer_ers = [
            p["expense_ratio"] for p in category_peers
            if p.get("expense_ratio") is not None and p["expense_ratio"] >= 0
        ]
        if peer_ers:
            median_er = sorted(peer_ers)[len(peer_ers) // 2]
            if er is not None and median_er > 0 and er > median_er * 1.5:
                cost_score = max(0, cost_score - 1.5)
                flags.append(f"ER {er:.2f}% is >{int((er/median_er - 1)*100)}% above category median")

    # Portfolio turnover penalty (Reddit insight: high turnover = hidden costs)
    # Turnover >100% means fund replaced its entire portfolio in a year
    turnover = _finite_float(fund.get("portfolio_turnover"))
    if turnover is not None and turnover > 0:
        if turnover > 200:
            cost_score = max(0, cost_score - 1.5)
            flags.append(f"Very high portfolio turnover ({turnover:.0f}%) — excessive trading costs")
        elif turnover > 100:
            cost_score = max(0, cost_score - 0.5)

    # --- Credit Risk Fund Penalty ---
    fund_name = (fund.get("scheme_name") or "").lower()
    if "credit risk" in fund_name:
        # Credit risk funds can blow up (Franklin Templeton 2020)
        cost_score = max(0, cost_score - 2)
        downside_score = max(0, downside_score - 3)
        flags.append("Credit risk fund — higher default risk, use with caution")

    # --- 5. Concentration Risk Score (0-10) ---
    top_holdings = fund.get("top_holdings") or []
    concentration_score = 5.0  # midpoint only; UI marks the factor unavailable

    if top_holdings and isinstance(top_holdings, list) and len(top_holdings) > 0:
        def _parse_weight(h):
            raw = h.get("percentage")
            if raw is None:
                raw = h.get("weight")
            if raw is None:
                return 0.0
            try:
                if isinstance(raw, str):
                    raw = raw.strip().rstrip("%").strip()
                return float(raw)
            except (ValueError, TypeError):
                return 0.0
        weights = [_parse_weight(h) for h in top_holdings if isinstance(h, dict)]
        if weights:
            max_weight = max(weights)
            top5_weight = sum(sorted(weights, reverse=True)[:5])
            num_stocks = len(weights)

            # Only use concentration scoring if data looks fund-specific
            # (i.e., not the same default data for all funds)
            if max_weight > 8:
                concentration_score = 3
                flags.append(f"Highest holding is {max_weight:.1f}% — very concentrated")
            elif max_weight > 6:
                concentration_score = 5
                flags.append(f"Top holding at {max_weight:.1f}%")
            elif max_weight < 4:
                concentration_score = 9

            if top5_weight > 35:
                concentration_score = min(concentration_score, 4)
                flags.append(f"Top 5 stocks = {top5_weight:.0f}% of portfolio")

            # Focused/contra funds are designed to be concentrated
            if cat in ("focused", "value") and concentration_score < 5:
                concentration_score = max(concentration_score, 5)

            # `top_holdings` is only the top-N holdings, NOT the full portfolio,
            # so its length must not be used to infer diversification. Only apply
            # a small-portfolio penalty when an explicit holdings count is known.
            explicit_holdings = _finite_float(
                fund.get("holdings_count")
                if fund.get("holdings_count") is not None
                else fund.get("num_holdings")
                if fund.get("num_holdings") is not None
                else fund.get("total_stocks")
            )
            if (explicit_holdings is not None and explicit_holdings < 20
                    and cat not in ("focused",)):
                concentration_score = min(concentration_score, 5)

    # --- 6. Consistency & Investability Score (0-10) ---
    # What this factor actually scores, in order of contribution:
    #   1. Multi-period return consistency: 1Y, 3Y and 5Y all holding up
    #      (below) rather than one lucky year.
    #   2. Fund scale / AUM as a liquidity and stability proxy (below).
    #   3. Length of track record (a sub-3-year fund is penalised, below).
    # A rolling benchmark-beat rate is used ONLY when a data source has
    # populated it on the fund (usually absent); it never fabricates a value.
    consistency = fund.get("consistency_metrics") or {}
    consistency_score = 5.0  # lower default — must earn consistency points

    if isinstance(consistency, dict):
        # Accept whichever rolling-win field a provider supplied (all 0-100);
        # pick the first that is actually present rather than treating 0 as absent.
        beat_pct = next(
            (consistency[k] for k in ("beat_benchmark_pct", "win_rate_pct", "win_rate")
             if consistency.get(k) is not None),
            50,
        )
        if beat_pct > 80:
            consistency_score = 9  # exceptional benchmark beater
        elif beat_pct > 70:
            consistency_score = 8
        elif beat_pct > 60:
            consistency_score = 7
        elif beat_pct > 50:
            consistency_score = 6.5
        elif beat_pct < 30:
            consistency_score = 3
            flags.append("Beats benchmark less than 30% of rolling periods")

    # Return consistency bonus: funds with 1Y, 3Y AND 5Y all positive
    # = proven across multiple market phases (Reddit: "consistency beats everything")
    if all(fund.get(key) is not None for key in ("return_5y", "return_3y", "return_1y")):
        r1_pos = (fund.get("return_1y") or 0) > 0
        r3_pos = (fund.get("return_3y") or 0) > 10
        r5_pos = (fund.get("return_5y") or 0) > 10
        if r1_pos and r3_pos and r5_pos:
            consistency_score = min(10, consistency_score + 1.5)  # all-timeframe winner
        elif r3_pos and r5_pos:
            consistency_score = min(10, consistency_score + 1.0)  # strong long-term
    elif fund.get("return_5y") is not None:
        consistency_score = min(10, consistency_score + 0.5)
    elif fund.get("return_3y") is not None:
        consistency_score = min(10, consistency_score + 0.0)  # 3Y only = neutral

    # AUM as investability proxy — retail investors need liquid, stable funds
    # Much stronger differentiation: a ₹60K Cr fund is fundamentally more
    # reliable and liquid than a ₹500 Cr fund, and the scoring should reflect that
    aum = fund.get("aum_cr")
    if aum is not None:
        if aum > 50000:
            consistency_score = min(10, consistency_score + 3.0)
        elif aum > 30000:
            consistency_score = min(10, consistency_score + 2.5)
        elif aum > 15000:
            consistency_score = min(10, consistency_score + 2.0)
        elif aum > 5000:
            consistency_score = min(10, consistency_score + 1.5)
        elif aum > 2000:
            consistency_score = min(10, consistency_score + 0.5)
        elif aum < 500:
            consistency_score = max(0, consistency_score - 3.0)
            flags.append(f"Very small AUM (₹{aum:.0f} Cr) — limited fund scale")
        elif aum < 1000:
            consistency_score = max(0, consistency_score - 2.0)
            flags.append(f"Small AUM (₹{aum:.0f} Cr) — limited fund scale")
        elif aum < 2000:
            consistency_score = max(0, consistency_score - 1.0)
    else:
        flags.append("AUM not available")

    # Penalize funds without either 3Y or 5Y history — unproven consistency.
    # Funds launched < 3 years ago haven't proven they can survive a correction
    if not has_minimum_track_record:
        consistency_score = max(0, consistency_score - 2.5)
        if not any("track record" in fl for fl in flags):
            flags.append("Less than 3 years track record")

    # --- COMPOSITE SCORE ---
    # Category-aware weight profiles (see WEIGHT_PROFILES). A user-supplied
    # weight_override replaces the profile entirely (the "Scoring Lab").
    if weight_override:
        weights = normalize_weights(weight_override)
    else:
        weights = dict(WEIGHT_PROFILES[_profile_name_for_category(cat)])

    # Index/passive funds: reward truly low-cost trackers (<0.20% ER). Applied
    # by category regardless of weights, since it adjusts a sub-score not a weight.
    if cat in ("index", "index_broad") and er is not None and 0 <= er < 0.20:
        cost_score = min(10, cost_score + 1.0)

    composite = (
        returns_score * weights["returns"] +
        risk_adj_score * weights["risk_adjusted"] +
        downside_score * weights["downside"] +
        cost_score * weights["cost"] +
        concentration_score * weights["concentration"] +
        consistency_score * weights["consistency"]
    ) * 10  # Scale to 0-100

    # Cap ONLY for unproven funds (neither 3Y nor 5Y history).
    # This prevents one-year-wonders from outranking within their own category.
    # All other caps removed — cross-category comparison is a UI concern,
    # not a scoring concern. Each category has its own scale.
    if not has_minimum_track_record:
        composite = min(composite, 72)  # max 7.2

    # Ranking safeguard as well as a label safeguard. Otherwise a capped "Hold"
    # could still rank first and flow into new-fund suggestions because sorting
    # uses the numeric composite, not the verdict.
    runup_score_capped = False
    if r1y >= 100 and composite > 54:
        composite = min(composite, 54)  # Hold and below the 5.5 new-fund floor
        runup_score_capped = True
    elif r1y > 50 and composite > 69:
        composite = min(composite, 69)  # At most Buy
        runup_score_capped = True

    # --- RECOMMENDATION ---
    # verdict_offset shifts every bar: >0 stricter, <0 more lenient.
    _vo = verdict_offset or 0.0
    if composite >= 70 + _vo:
        recommendation = "Strong Buy"
    elif composite >= 55 + _vo:
        recommendation = "Buy"
    elif composite >= 40 + _vo:
        recommendation = "Hold"
    elif composite >= 25 + _vo:
        recommendation = "Underweight"
    else:
        recommendation = "Avoid"

    # Override: downgrade funds with negative alpha + negative 1Y
    # But temper for large established funds having a temporary bad year
    if alpha < -0.5 and r1y < 0:
        aum_for_override = fund.get("aum_cr") or 0
        r5y_for_override = fund.get("return_5y") or 0
        if aum_for_override > 10000 and r5y_for_override > 10:
            # Large established fund with strong long-term record — just downgrade to Hold
            if recommendation in ("Strong Buy", "Buy"):
                recommendation = "Hold"
                flags.append("Negative alpha + negative 1Y — consider reviewing (strong long-term record)")
        else:
            # Small/newer fund with negative alpha + negative 1Y: downgrade any
            # still-recommendable verdict (not just Buy/Strong Buy — a Hold left
            # unchanged would keep surfacing a fund we are warning against).
            if recommendation in ("Strong Buy", "Buy", "Hold"):
                recommendation = "Avoid"
            # Always surface the reason — this flag explains WHY the fund is
            # downgraded, and is most useful precisely when we set it to Avoid.
            flags.append("Negative alpha + negative returns — avoid for new investment")

    # Verdict safeguard: a large one-year spike is not evidence for a fresh
    # aggressive recommendation, even when the other dimensions score well.
    if r1y >= 100:
        if recommendation in ("Strong Buy", "Buy"):
            recommendation = "Hold"
        if runup_score_capped:
            flags.append("Verdict capped at Hold after a 100%+ 1Y run-up")
    elif r1y > 50:
        if recommendation == "Strong Buy":
            recommendation = "Buy"
        if runup_score_capped:
            flags.append("Verdict capped at Buy after a 50%+ 1Y run-up")

    sip_ok = _check_sip_eligible(fund.get("scheme_name", ""))
    fund_name_lower = (fund.get("scheme_name") or "").lower()
    is_pure_etf = " etf" in fund_name_lower and "fund of fund" not in fund_name_lower and "fof" not in fund_name_lower
    if is_pure_etf:
        flags.append("ETF — requires demat account, traded on exchange (SIP available on some brokers)")

    data_coverage, data_confidence, missing_factors = _data_quality_context(fund)

    return FundScore(
        scheme_code=fund.get("scheme_code", ""),
        scheme_name=fund.get("scheme_name", ""),
        category=fund.get("category", ""),
        composite=round(composite, 2),
        returns_score=round(returns_score, 1),
        risk_adjusted_score=round(risk_adj_score, 1),
        downside_score=round(downside_score, 1),
        cost_score=round(cost_score, 1),
        concentration_score=round(concentration_score, 1),
        consistency_score=round(consistency_score, 1),
        flags=flags,
        recommendation=recommendation,
        sip_eligible=sip_ok,
        return_1y_pct=fund.get("return_1y"),
        return_3y_pct=fund.get("return_3y"),
        return_5y_pct=fund.get("return_5y"),
        data_coverage=data_coverage,
        data_confidence=data_confidence,
        missing_factors=missing_factors,
    )


def rank_funds_by_category(funds: list[dict], sip_only: bool = False,
                           weight_override: dict | None = None,
                           min_aum: float | None = None,
                           max_expense_ratio: float | None = None,
                           min_track_record_years: int | None = None,
                           verdict_offset: float = 0.0,
                           returns_blend: dict | None = None,
                           direct_growth_only: bool = True) -> dict[str, list[FundScore]]:
    """Score and rank all funds, grouped by normalized category.

    Returns dict of category -> list of FundScore sorted by composite desc.
    By default, filters out Regular plans, IDCW, Dividend, and Bonus options.
    If direct_growth_only=False, every plan/option is retained but ranked only
    against peers with the same plan and option.
    Also excludes closed-end schemes (FMPs, Fixed Horizon Funds, Interval Funds,
    Capital Protection plans, Series-numbered schemes) and segregated portfolios
    (side-pocketed defaulted assets) — these are not investable as recommendations.
    If sip_only=True, also filters out ETFs and non-SIP-eligible funds.
    If weight_override is given, it replaces the category weight profile for every
    fund (powers the user-controllable Scoring Engine).

    Optional user "Scoring Engine" eligibility knobs:
        min_aum: drop funds with AUM (₹ Cr) below this floor.
        max_expense_ratio: drop funds whose expense ratio (%) exceeds this.
        min_track_record_years: drop funds without ≥N years of history
            (3 → needs 3Y return, 5 → needs 5Y return).
    verdict_offset and returns_blend are passed straight to score_fund.
    """
    import re as _re

    # Compile dead-fund / closed-end / segregated patterns once
    _DEAD_PATTERNS = _re.compile(
        r"\b(fmp|fixed maturity plan|fixed horizon fund|fhf|capital protection|"
        r"interval fund|dual advantage fund|fixed tenure|segregated|"
        r"blended plan|equity opportunit(?:y|ies) fund\s*-)\b",
        _re.IGNORECASE,
    )
    # Series-numbered closed-end (e.g. "Series 15", "Series XXIV", "Series 2A", "Series XXVI-VI")
    _SERIES_PATTERN = _re.compile(r"\bseries\s+\S+", _re.IGNORECASE)
    # FMP day-tenor identifier (e.g. "1126D", "1099 Days", "91D"); catches FMP tenors
    # in names like "HDFC Equity Opp Fund - II 1126D May 2017 SR.32"
    _DAY_TENOR_PATTERN = _re.compile(r"\b\d{2,5}\s*d(?:ays?)?\b", _re.IGNORECASE)

    # Pre-filter: only Direct Plan Growth funds, exclude closed-end/segregated
    filtered = []
    for f in funds:
        name = (f.get("scheme_name") or "").lower()
        if direct_growth_only:
            # Public recommendation lists use investable Direct Growth options.
            if "direct" not in name:
                continue
            if _is_distribution_option(name):
                continue
        # Exclude closed-end schemes, segregated portfolios, structured products
        if _DEAD_PATTERNS.search(name):
            continue
        # Exclude series-numbered closed-end schemes (e.g. "Series 15", "Series XXIV")
        if _SERIES_PATTERN.search(name):
            continue
        # Exclude FMP day-tenor schemes (e.g. "1126D", "1099 Days")
        if _DAY_TENOR_PATTERN.search(name):
            continue
        # For SIP suggestions, exclude pure ETFs
        if sip_only and " etf" in name and "fund of fund" not in name and "fof" not in name:
            continue
        # ── User Scoring-Engine eligibility knobs ──
        if min_aum is not None and (f.get("aum_cr") or 0) < min_aum:
            continue
        if max_expense_ratio is not None:
            _er = f.get("expense_ratio")
            if _er is not None and _er > max_expense_ratio:
                continue
        if min_track_record_years:
            has_1y = f.get("return_1y") is not None
            has_3y = f.get("return_3y") is not None
            has_5y = f.get("return_5y") is not None
            if min_track_record_years >= 5 and not has_5y:
                continue
            if 3 <= min_track_record_years < 5 and not (has_3y or has_5y):
                continue
            if 1 <= min_track_record_years < 3 and not (has_1y or has_3y or has_5y):
                continue
        filtered.append(f)

    # Group by category and plan/option cohort so Regular and distribution
    # holdings are never compared with Direct Growth funds.
    by_cohort: dict[tuple[str, str, str], list[dict]] = {}
    for f in filtered:
        cat = _normalize_category(f.get("category", ""), f.get("scheme_name", ""))
        if cat == "unknown":
            continue
        plan, option = _plan_and_option(f)
        by_cohort.setdefault((cat, plan, option), []).append(f)

    # Score within each category (peer-relative)
    ranked: dict[str, list[FundScore]] = {}
    for (cat, _plan, _option), peers in by_cohort.items():
        scores = [score_fund(f, category_peers=peers, weight_override=weight_override,
                              verdict_offset=verdict_offset, returns_blend=returns_blend)
                  for f in peers]
        peer_meta = {f.get("scheme_code"): f for f in peers}
        # Establish a deterministic final tiebreaker before the stable metric sort.
        scores.sort(key=lambda score: str(score.scheme_code or ""))
        # Sort by composite, then by expense_ratio (lower=better) as tiebreaker,
        # then by AUM (higher=better) as second tiebreaker
        scores.sort(key=lambda s: (
            s.composite,
            -(
                peer_meta.get(s.scheme_code, {}).get("expense_ratio")
                if peer_meta.get(s.scheme_code, {}).get("expense_ratio") is not None
                else 99
            ),
            peer_meta.get(s.scheme_code, {}).get("aum_cr") or 0,
        ), reverse=True)

        peer_count = len(scores)
        index = 0
        while index < peer_count:
            tie_end = index + 1
            while tie_end < peer_count and scores[tie_end].composite == scores[index].composite:
                tie_end += 1

            average_index = (index + tie_end - 1) / 2
            percentile = round(
                100 if peer_count == 1 else
                (peer_count - average_index - 1) / (peer_count - 1) * 100,
                0,
            )

            for score in scores[index:tie_end]:
                score.peer_rank = index + 1
                score.peer_count = peer_count
                score.peer_percentile = percentile
                if peer_count < 5:
                    score.peer_tier = "Limited Peer Set"
                elif score.peer_percentile >= 80:
                    score.peer_tier = "Top Tier"
                elif score.peer_percentile >= 60:
                    score.peer_tier = "Above Peers"
                elif score.peer_percentile >= 40:
                    score.peer_tier = "Around Average"
                else:
                    score.peer_tier = "Lower Tier"

                critical_warning = any(
                    flag.startswith((
                        "Very small AUM", "Less than 3 years", "Expense ratio not available",
                        "AUM not available", "High max drawdown", "Very high max drawdown",
                        "Credit risk fund", "Negative alpha + negative returns",
                        "Negative alpha (", "Highest holding is", "Top 5 stocks",
                        "High expense ratio", "Very high portfolio turnover",
                    ))
                    for flag in score.flags
                )
                if score.recommendation == "Strong Buy" and (
                    score.peer_percentile < 80
                    or score.data_confidence != "High"
                    or critical_warning
                    or peer_count < 5
                    or cat == "debt_credit"
                ):
                    score.recommendation = "Buy"
                if score.recommendation == "Buy" and score.peer_percentile < 40:
                    score.recommendation = "Hold"

            index = tie_end
        ranked.setdefault(cat, []).extend(scores)

    return ranked


def get_top_recommendations(funds: list[dict], top_n: int = 3) -> list[dict]:
    """Get top N fund recommendations across all equity categories.

    Returns list of dicts suitable for API response.
    """
    ranked = rank_funds_by_category(funds)

    recommendations = []
    equity_categories = ["large_cap", "flexi_cap", "mid_cap", "small_cap", "large_mid_cap", "elss", "index", "value", "sectoral", "focused"]

    for cat in equity_categories:
        if cat not in ranked:
            continue
        for score in ranked[cat][:top_n]:
            recommendations.append({
                "scheme_code": score.scheme_code,
                "scheme_name": score.scheme_name,
                "category": score.category,
                "normalized_category": cat,
                "composite_score": score.composite,
                "recommendation": score.recommendation,
                "returns_score": score.returns_score,
                "risk_adjusted_score": score.risk_adjusted_score,
                "downside_score": score.downside_score,
                "cost_score": score.cost_score,
                "concentration_score": score.concentration_score,
                "consistency_score": score.consistency_score,
                "flags": score.flags,
            })

    # Sort all by composite score
    recommendations.sort(key=lambda r: r["composite_score"], reverse=True)
    return recommendations


# ──────────────────────────────────────────────────────────────
# Advanced Signals (#3-#8)
# ──────────────────────────────────────────────────────────────


def compute_momentum_signal(nav_history: list[dict]) -> dict:
    """#3 — Compute 6-month momentum and generate SIP alert.

    Returns dict with momentum_pct, signal ('positive'/'negative'/'neutral'),
    and alert text if negative.
    """
    if not nav_history or len(nav_history) < 130:
        return {"momentum_pct": None, "signal": "insufficient_data", "alert": None}

    # NAV history is newest-first
    try:
        latest = float(nav_history[0].get("nav") or nav_history[0].get("value") or 0)
        # ~126 trading days ≈ 6 months
        old = float(nav_history[min(126, len(nav_history) - 1)].get("nav") or nav_history[min(126, len(nav_history) - 1)].get("value") or 0)
        if old <= 0:
            return {"momentum_pct": None, "signal": "insufficient_data", "alert": None}

        mom = round((latest / old - 1) * 100, 1)
        if mom < -10:
            signal = "strong_negative"
            alert = f"6-month return is {mom}%. Consider pausing SIP and reviewing this fund."
        elif mom < -3:
            signal = "negative"
            alert = f"6-month return is {mom}%. Watch closely — underperforming peers."
        elif mom > 15:
            signal = "strong_positive"
            alert = None
        else:
            signal = "neutral"
            alert = None

        return {"momentum_pct": mom, "signal": signal, "alert": alert}
    except (IndexError, ValueError, TypeError):
        return {"momentum_pct": None, "signal": "error", "alert": None}


def suggest_tax_loss_harvest(holdings: list[dict]) -> list[dict]:
    """#4 — Identify funds with unrealized losses that could offset gains.

    Args:
        holdings: list of dicts with scheme_name, invested_amount, current_value, gain_loss, is_sip

    Returns list of harvest suggestions sorted by tax savings potential.
    """
    gainers = [h for h in holdings if (h.get("gain_loss") or 0) > 0]
    losers = [h for h in holdings if (h.get("gain_loss") or 0) < 0]

    if not losers or not gainers:
        return []

    total_gains = sum(h.get("gain_loss", 0) for h in gainers)
    suggestions = []

    for loser in sorted(losers, key=lambda h: h.get("gain_loss", 0)):
        loss = abs(loser.get("gain_loss", 0))
        # Equity STCG tax = 20%, LTCG = 12.5% (after ₹1.25L exemption)
        tax_saved = round(min(loss, total_gains) * 0.15, 0)  # ~15% blended rate

        if tax_saved > 100:  # Only suggest if meaningful
            suggestions.append({
                "scheme_name": loser.get("scheme_name", ""),
                "scheme_code": loser.get("scheme_code", ""),
                "unrealized_loss": round(loss, 0),
                "potential_tax_saved": tax_saved,
                "action": f"Sell {loser.get('scheme_name', '')} at ₹{loss:,.0f} loss to save ~₹{tax_saved:,.0f} in taxes",
                "note": "You can reinvest in a similar fund after 30 days to avoid wash sale concerns.",
            })
            total_gains -= loss

    return suggestions


def detect_rebalance_drift(holdings: list[dict], target_equity_pct: float = 70) -> dict:
    """#5 — Detect if portfolio has drifted from target allocation.

    Returns drift info and rebalancing suggestions.
    """
    if not holdings:
        return {"drift_detected": False, "message": "No holdings"}

    total = sum(float(h.get("current_value") or h.get("invested_amount") or 0) for h in holdings)
    if total <= 0:
        return {"drift_detected": False, "message": "No portfolio value"}

    equity_keywords = ("cap", "equity", "flexi", "elss", "value", "contra", "index", "etf", "sector", "thematic", "focused", "nifty", "growth")
    debt_keywords = ("debt", "gilt", "bond", "liquid", "overnight", "money market", "short", "duration", "income", "corporate")

    equity_val = 0
    debt_val = 0
    for h in holdings:
        cat = (h.get("category") or h.get("scheme_name") or "").lower()
        val = float(h.get("current_value") or h.get("invested_amount") or 0)
        if any(k in cat for k in equity_keywords):
            equity_val += val
        elif any(k in cat for k in debt_keywords):
            debt_val += val
        else:
            equity_val += val  # Default to equity

    actual_equity_pct = round(equity_val / total * 100, 1)
    drift = round(actual_equity_pct - target_equity_pct, 1)

    target_debt_pct = 100 - target_equity_pct

    rebalance_needed = abs(drift) > 10
    if rebalance_needed and drift > 0:
        action = f"Move ₹{abs(drift) / 100 * total:,.0f} from equity to debt to restore {target_equity_pct}/{target_debt_pct} split."
    elif rebalance_needed:
        action = f"Move ₹{abs(drift) / 100 * total:,.0f} from debt to equity to restore {target_equity_pct}/{target_debt_pct} split."
    else:
        action = "Portfolio is within acceptable drift range."

    return {
        "drift_detected": rebalance_needed,
        "target_equity_pct": target_equity_pct,
        "actual_equity_pct": actual_equity_pct,
        "drift_pct": drift,
        "action": action,
        "severity": "high" if abs(drift) > 20 else "medium" if abs(drift) > 10 else "low",
    }


def check_manager_change(fund: dict) -> dict | None:
    """#6 — Flag if fund manager tenure is very short (likely recent change).

    Returns alert dict if manager changed recently, else None.
    """
    tenure = fund.get("fund_manager_tenure_years")
    manager = fund.get("fund_manager") or ""

    if tenure is not None and tenure < 0.5 and manager:
        return {
            "scheme_code": fund.get("scheme_code", ""),
            "scheme_name": fund.get("scheme_name", ""),
            "fund_manager": manager,
            "tenure_years": tenure,
            "alert": f"New fund manager ({manager}) — only {tenure:.1f} years tenure. Monitor performance closely.",
            "severity": "medium",
        }
    return None


def compute_peer_percentile(fund: dict, peers: list[dict], metric: str = "return_1y") -> dict:
    """#7 — Rank a fund within its category by any metric.

    Returns percentile (0-100), rank, and total peers.
    """
    values = [p.get(metric) for p in peers if p.get(metric) is not None]
    fund_val = fund.get(metric)

    if not values or fund_val is None:
        return {"percentile": None, "rank": None, "total": len(values), "metric": metric}

    values_sorted = sorted(values)
    rank = sum(1 for v in values_sorted if v <= fund_val)
    percentile = round(rank / len(values_sorted) * 100, 0)

    return {
        "percentile": percentile,
        "rank": len(values_sorted) - rank + 1,  # 1 = best
        "total": len(values_sorted),
        "metric": metric,
        "label": f"Top {100 - percentile:.0f}%" if percentile >= 50 else f"Bottom {percentile:.0f}%",
    }


def detect_er_trend(fund: dict) -> dict | None:
    """#8 — Detect if expense ratio has been increasing.

    Uses expense_ratio_history if available, else checks current vs category avg.
    """
    current_er = fund.get("expense_ratio")
    if current_er is None:
        return None

    # Check against typical category averages
    cat = (fund.get("category") or "").lower()
    if "index" in cat or "etf" in cat:
        avg_er = 0.15
    elif "liquid" in cat or "overnight" in cat:
        avg_er = 0.20
    elif "debt" in cat or "bond" in cat:
        avg_er = 0.50
    elif "large cap" in cat:
        avg_er = 0.80
    elif "mid cap" in cat:
        avg_er = 0.70
    elif "small cap" in cat:
        avg_er = 0.80
    elif "flexi" in cat or "multi" in cat:
        avg_er = 0.75
    else:
        avg_er = 0.90

    if current_er > avg_er * 1.5:
        return {
            "scheme_code": fund.get("scheme_code", ""),
            "scheme_name": fund.get("scheme_name", ""),
            "current_er": current_er,
            "category_avg_er": avg_er,
            "premium_pct": round((current_er / avg_er - 1) * 100, 0),
            "alert": f"Expense ratio ({current_er:.2f}%) is {round((current_er / avg_er - 1) * 100)}% above category average ({avg_er:.2f}%).",
            "severity": "medium" if current_er > avg_er * 2 else "low",
        }
    return None


# ──────────────────────────────────────────────────────────────
# #16 Category-Relative Scoring
# ──────────────────────────────────────────────────────────────

def compute_category_percentiles(fund: dict, all_funds: list[dict]) -> dict:
    """Score a fund across multiple metrics relative to its category peers."""
    cat = _normalize_category(fund.get("category", ""), fund.get("scheme_name", ""))
    if cat == "unknown":
        return {"category": cat, "peer_count": 0, "rankings": {}}
    if fund.get("fund_status") in ("discontinued", "likely_closed"):
        return {
            "category": cat,
            "peer_count": 0,
            "rankings": {},
            "unavailable_reason": "Percentiles are unavailable for inactive funds.",
        }

    target_plan_option = _plan_and_option(fund)
    peers = [
        peer for peer in all_funds
        if _normalize_category(peer.get("category", ""), peer.get("scheme_name", "")) == cat
        and _plan_and_option(peer) == target_plan_option
    ]
    target_code = str(fund.get("scheme_code") or "")
    target_name = (fund.get("scheme_name") or "").strip().lower()
    target_is_present = any(
        (
            target_code
            and str(peer.get("scheme_code") or "") == target_code
        )
        or (
            not target_code
            and target_name
            and (peer.get("scheme_name") or "").strip().lower() == target_name
        )
        for peer in peers
    )
    if not target_is_present:
        peers.append(fund)

    if len(peers) < 3:
        return {"category": cat, "peer_count": len(peers), "rankings": {}}

    metrics = {
        "return_1y": {"higher_better": True, "label": "1Y Return"},
        "return_3y": {"higher_better": True, "label": "3Y Return"},
        "return_5y": {"higher_better": True, "label": "5Y Return"},
        "sharpe_ratio": {"higher_better": True, "label": "Sharpe Ratio"},
        "expense_ratio": {"higher_better": False, "label": "Expense Ratio"},
        "alpha": {"higher_better": True, "label": "Alpha"},
    }

    rankings = {}
    for metric, config in metrics.items():
        values = sorted([p.get(metric) for p in peers if p.get(metric) is not None])
        fund_val = fund.get(metric)
        if not values or fund_val is None:
            continue
        if config["higher_better"]:
            rank = 1 + sum(1 for value in values if value > fund_val)
            better_or_equal = sum(1 for value in values if value <= fund_val)
        else:
            rank = 1 + sum(1 for value in values if value < fund_val)
            better_or_equal = sum(1 for value in values if value >= fund_val)
        pct = round(better_or_equal / len(values) * 100, 0)
        rankings[metric] = {
            "percentile": pct,
            "rank": rank,
            "total": len(values),
            "label": config["label"],
            "badge": "🥇" if pct >= 90 else "🥈" if pct >= 75 else "🥉" if pct >= 50 else "📉",
        }

    return {"category": cat, "peer_count": len(peers), "rankings": rankings}


# ──────────────────────────────────────────────────────────────
# #17 Sector Overlap Analysis
# ──────────────────────────────────────────────────────────────

def compute_sector_overlap(funds: list[dict]) -> dict:
    """Analyze stock/sector concentration across portfolio funds."""
    stock_exposure: dict[str, list[dict]] = {}
    total_weight = 0

    for fund in funds:
        holdings = fund.get("top_holdings") or []
        fund_name = fund.get("scheme_name", "Unknown")
        for h in holdings:
            name = (h.get("name") or "").strip()
            weight = float(h.get("percentage") or h.get("weight") or 0)
            if not name or weight <= 0:
                continue
            stock_exposure.setdefault(name, []).append({"fund": fund_name, "weight": weight})
            total_weight += weight

    overlaps = []
    for stock, exposures in stock_exposure.items():
        if len(exposures) >= 2:
            total_exp = sum(e["weight"] for e in exposures)
            overlaps.append({
                "stock": stock, "funds": [e["fund"] for e in exposures],
                "fund_count": len(exposures), "total_weight": round(total_exp, 1),
            })
    overlaps.sort(key=lambda x: x["total_weight"], reverse=True)

    sector_map = {
        "banking": ["bank", "icici", "hdfc", "sbi", "kotak", "axis bank", "indusind", "bandhan"],
        "technology": ["tcs", "infosys", "wipro", "hcl tech", "tech mahindra", "persistent", "coforge", "mphasis"],
        "energy": ["reliance", "adani power", "ntpc", "power grid", "tata power"],
        "pharma": ["sun pharma", "cipla", "dr reddy", "divi", "aurobindo", "lupin", "ipca"],
        "auto": ["maruti", "tata motors", "bajaj auto", "hero moto", "mahindra", "eicher"],
        "fmcg": ["hindustan unilever", "itc", "nestle", "britannia", "dabur", "godrej"],
        "metals": ["tata steel", "hindalco", "vedanta", "coal india", "nmdc"],
        "financial": ["bajaj finance", "bajaj finserv", "sbi life", "hdfc life", "jio financial"],
    }

    sectors: dict[str, float] = {}
    for stock, exposures in stock_exposure.items():
        total_w = sum(e["weight"] for e in exposures)
        matched = False
        for sector, keywords in sector_map.items():
            if any(k in stock.lower() for k in keywords):
                sectors[sector] = sectors.get(sector, 0) + total_w
                matched = True
                break
        if not matched:
            sectors["other"] = sectors.get("other", 0) + total_w

    warnings = []
    for si in overlaps[:5]:
        if si["total_weight"] > 10:
            warnings.append(f"{si['stock']} has {si['total_weight']}% exposure across {si['fund_count']} funds")

    return {
        "overlapping_stocks": overlaps[:10],
        "sector_breakdown": dict(sorted(sectors.items(), key=lambda x: -x[1])),
        "total_unique_stocks": len(stock_exposure),
        "total_overlapping": len(overlaps),
        "warnings": warnings,
        "concentration_risk": "high" if any(o["total_weight"] > 15 for o in overlaps) else "medium" if overlaps else "low",
    }
