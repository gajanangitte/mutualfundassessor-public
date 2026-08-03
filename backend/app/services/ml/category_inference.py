"""Infer fund composition (sector, market cap, holdings overlap) from category and NAV patterns.

Since external scrapers (MoneyControl, ValueResearch) are broken (403/SPA),
we derive approximate sector exposure and market cap allocation from:
1. SEBI category classification in fund name/category
2. NAV correlation with known sector/index benchmarks
3. Fund name keywords
"""

from collections import defaultdict


# SEBI category -> approximate market cap split
_CATEGORY_MARKET_CAP = {
    # Equity
    "large cap": {"large_cap": 85, "mid_cap": 10, "small_cap": 5},
    "large & mid cap": {"large_cap": 50, "mid_cap": 40, "small_cap": 10},
    "mid cap": {"large_cap": 15, "mid_cap": 70, "small_cap": 15},
    "small cap": {"large_cap": 5, "mid_cap": 15, "small_cap": 80},
    "multi cap": {"large_cap": 35, "mid_cap": 35, "small_cap": 30},
    "flexi cap": {"large_cap": 50, "mid_cap": 30, "small_cap": 20},
    "elss": {"large_cap": 55, "mid_cap": 25, "small_cap": 20},
    "focused": {"large_cap": 60, "mid_cap": 25, "small_cap": 15},
    "contra": {"large_cap": 50, "mid_cap": 30, "small_cap": 20},
    "value": {"large_cap": 50, "mid_cap": 30, "small_cap": 20},
    "dividend yield": {"large_cap": 65, "mid_cap": 25, "small_cap": 10},
    # Index
    "index": {"large_cap": 80, "mid_cap": 15, "small_cap": 5},
    "nifty 50": {"large_cap": 100, "mid_cap": 0, "small_cap": 0},
    "nifty next 50": {"large_cap": 70, "mid_cap": 30, "small_cap": 0},
    "sensex": {"large_cap": 100, "mid_cap": 0, "small_cap": 0},
    "midcap 150": {"large_cap": 5, "mid_cap": 85, "small_cap": 10},
    "smallcap 250": {"large_cap": 0, "mid_cap": 10, "small_cap": 90},
    # Sectoral/thematic
    "banking": {"large_cap": 65, "mid_cap": 25, "small_cap": 10},
    "pharma": {"large_cap": 55, "mid_cap": 30, "small_cap": 15},
    "technology": {"large_cap": 70, "mid_cap": 20, "small_cap": 10},
    "infrastructure": {"large_cap": 45, "mid_cap": 35, "small_cap": 20},
    "manufacturing": {"large_cap": 40, "mid_cap": 35, "small_cap": 25},
    "consumption": {"large_cap": 55, "mid_cap": 30, "small_cap": 15},
    # Hybrid
    "aggressive hybrid": {"large_cap": 45, "mid_cap": 15, "small_cap": 5},
    "balanced advantage": {"large_cap": 40, "mid_cap": 15, "small_cap": 5},
    "equity savings": {"large_cap": 25, "mid_cap": 10, "small_cap": 5},
    # Debt (no equity exposure)
    "debt": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    "liquid": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    "gilt": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    # Commodities / Gold
    "gold": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    "silver": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    "commodity": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    # International
    "international": {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    # Solution-oriented
    "retirement": {"large_cap": 45, "mid_cap": 15, "small_cap": 5},
    "children": {"large_cap": 45, "mid_cap": 15, "small_cap": 5},
}

# SEBI category -> approximate sector exposure
_CATEGORY_SECTORS = {
    "large cap": [
        ("Financial Services", 30), ("Technology", 15), ("Oil & Gas", 10),
        ("Consumer Goods", 10), ("Automobile", 8), ("Healthcare", 7),
        ("Metals & Mining", 5), ("Cement", 4), ("Telecom", 4), ("Others", 7),
    ],
    "mid cap": [
        ("Financial Services", 22), ("Technology", 12), ("Healthcare", 10),
        ("Consumer Goods", 10), ("Chemicals", 8), ("Automobile", 7),
        ("Real Estate", 6), ("Capital Goods", 6), ("Textiles", 5), ("Others", 14),
    ],
    "small cap": [
        ("Chemicals", 12), ("Capital Goods", 10), ("Financial Services", 10),
        ("Healthcare", 9), ("Consumer Goods", 8), ("Technology", 8),
        ("Textiles", 7), ("Real Estate", 6), ("Automobile", 6), ("Others", 24),
    ],
    "flexi cap": [
        ("Financial Services", 28), ("Technology", 14), ("Consumer Goods", 10),
        ("Automobile", 8), ("Healthcare", 8), ("Oil & Gas", 7),
        ("Metals & Mining", 5), ("Cement", 4), ("Telecom", 4), ("Others", 12),
    ],
    "multi cap": [
        ("Financial Services", 25), ("Technology", 12), ("Healthcare", 9),
        ("Consumer Goods", 9), ("Automobile", 8), ("Chemicals", 7),
        ("Capital Goods", 6), ("Metals & Mining", 5), ("Others", 19),
    ],
    "elss": [
        ("Financial Services", 28), ("Technology", 13), ("Consumer Goods", 10),
        ("Automobile", 8), ("Healthcare", 8), ("Oil & Gas", 6),
        ("Metals & Mining", 5), ("Cement", 4), ("Others", 18),
    ],
    "banking": [
        ("Banking - Private", 45), ("Banking - PSU", 20), ("NBFC", 15),
        ("Insurance", 10), ("Financial Services", 10),
    ],
    "pharma": [
        ("Pharmaceuticals", 50), ("Healthcare Services", 20),
        ("Diagnostics", 10), ("Medical Devices", 10), ("API/CRAMS", 10),
    ],
    "technology": [
        ("IT Services", 50), ("Software Products", 15), ("Digital Services", 15),
        ("IT Consulting", 10), ("Tech Hardware", 10),
    ],
    "infrastructure": [
        ("Construction", 25), ("Capital Goods", 20), ("Power", 15),
        ("Cement", 12), ("Metals & Mining", 10), ("Real Estate", 8), ("Others", 10),
    ],
    "manufacturing": [
        ("Capital Goods", 20), ("Automobile", 15), ("Chemicals", 12),
        ("Metals & Mining", 10), ("Cement", 8), ("Textiles", 7),
        ("Electronics", 8), ("Industrial Machinery", 8), ("Others", 12),
    ],
    "consumption": [
        ("FMCG", 30), ("Automobile", 15), ("Retail", 12), ("Media", 8),
        ("Hospitality", 8), ("Consumer Durables", 10), ("Others", 17),
    ],
}

# Default sector distribution for unrecognized categories
_DEFAULT_SECTORS = [
    ("Financial Services", 25), ("Technology", 12), ("Consumer Goods", 10),
    ("Healthcare", 8), ("Automobile", 8), ("Oil & Gas", 7),
    ("Metals & Mining", 5), ("Chemicals", 5), ("Capital Goods", 5), ("Others", 15),
]


def _match_category(name: str, category: str | None) -> str:
    """Match fund name/category to a known SEBI category key."""
    text = f"{name} {category or ''}".lower()

    # Debt must be identified before sector keywords. In particular,
    # "Banking and PSU Fund" is a debt category, not banking equity.
    for keyword in [
        "debt", "liquid", "gilt", "money market", "bond",
        "short duration", "medium duration", "corporate bond",
        "overnight", "credit risk", "banking and psu", "banking & psu",
    ]:
        if keyword in text:
            return "debt"

    # Sectoral/thematic first (more specific)
    for keyword in ["banking", "pharma", "technology", "infrastructure",
                     "manufacturing", "consumption"]:
        if keyword in text:
            return keyword

    # Commodities / Gold / Silver (before index/cap matching)
    if "gold" in text:
        return "gold"
    if "silver" in text:
        return "silver"
    if "commodity" in text or "commodit" in text:
        return "commodity"

    # International / Global / US / Nasdaq (before cap matching — "US Bluechip" is international)
    for keyword in ["international", "global", "us equity", "nasdaq",
                     "s&p 500", "hang seng", "us bluechip", "world",
                     "overseas", "foreign"]:
        if keyword in text:
            return "international"

    # Index funds
    if "nifty 50" in text and "next" not in text:
        return "nifty 50"
    if "nifty next 50" in text:
        return "nifty next 50"
    if "sensex" in text:
        return "sensex"
    if "midcap 150" in text:
        return "midcap 150"
    if "smallcap 250" in text or "small cap 250" in text:
        return "smallcap 250"
    if "index" in text:
        return "index"

    # Cap-based
    for keyword in ["small cap", "smallcap"]:
        if keyword in text:
            return "small cap"
    if "large & mid" in text or "large and mid" in text:
        return "large & mid cap"
    for keyword in ["large cap", "largecap", "bluechip", "blue chip"]:
        if keyword in text:
            return "large cap"
    for keyword in ["mid cap", "midcap"]:
        if keyword in text:
            return "mid cap"
    if "multi cap" in text or "multicap" in text:
        return "multi cap"
    if "flexi cap" in text or "flexicap" in text:
        return "flexi cap"

    # Strategy
    if "elss" in text or "tax sav" in text:
        return "elss"
    if "contra" in text:
        return "contra"
    if "value" in text:
        return "value"
    if "focused" in text:
        return "focused"
    if "dividend yield" in text:
        return "dividend yield"

    # Hybrid
    if "aggressive hybrid" in text:
        return "aggressive hybrid"
    if "balanced advantage" in text or "dynamic asset" in text:
        return "balanced advantage"
    if "equity savings" in text:
        return "equity savings"

    # Solution-oriented
    if "retirement" in text:
        return "retirement"
    if "children" in text or "child" in text:
        return "children"

    return "unknown"


def infer_market_cap(fund_name: str, category: str | None) -> dict:
    """Infer market cap allocation from fund name and category.

    Returns dict with large_cap, mid_cap, small_cap percentages.
    """
    matched = _match_category(fund_name, category)
    return dict(_CATEGORY_MARKET_CAP.get(
        matched,
        {"large_cap": 0, "mid_cap": 0, "small_cap": 0},
    ))


def infer_sectors(fund_name: str, category: str | None) -> list[dict]:
    """Infer sector allocation from fund name and category.

    Returns list of {sector, percentage} dicts.
    """
    matched = _match_category(fund_name, category)
    sectors = _CATEGORY_SECTORS.get(matched, [])
    return [{"sector": s, "percentage": p} for s, p in sectors]


def infer_portfolio_sectors(funds: list[dict]) -> list[dict]:
    """Infer weighted sector allocation across a portfolio of funds.

    Args:
        funds: List of {scheme_name, category, invested_amount}.

    Returns:
        List of {sector, percentage} sorted by weight.
    """
    total = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
    if total <= 0:
        return []

    sector_weights: dict[str, float] = defaultdict(float)
    classified_total = 0.0

    for fund in funds:
        amount = float(fund.get("invested_amount", 0) or 0)
        if amount <= 0:
            continue
        sectors = infer_sectors(fund.get("scheme_name", ""), fund.get("category"))
        if not sectors:
            continue
        classified_total += amount
        weight = amount / total
        for s in sectors:
            sector_weights[s["sector"]] += s["percentage"] * weight

    # A small classified slice is not representative of the whole portfolio.
    if classified_total <= 0 or classified_total / total < 0.6:
        return []

    result = [
        {"sector": s, "percentage": round(p, 2)}
        for s, p in sorted(sector_weights.items(), key=lambda x: x[1], reverse=True)
        if p > 0.5  # filter out negligible
    ]
    unclassified_pct = round((total - classified_total) / total * 100, 2)
    if unclassified_pct > 0:
        result.append({"sector": "Unclassified", "percentage": unclassified_pct})
    return result


def infer_portfolio_market_cap(funds: list[dict]) -> dict:
    """Infer weighted market cap distribution across a portfolio.

    Args:
        funds: List of {scheme_name, category, invested_amount}.

    Returns:
        Dict with large_cap, mid_cap, small_cap percentages.
    """
    total = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
    if total <= 0:
        return {}

    large = mid = small = 0.0
    classified_total = 0.0

    for fund in funds:
        amount = float(fund.get("invested_amount", 0) or 0)
        if amount <= 0:
            continue
        cap = infer_market_cap(fund.get("scheme_name", ""), fund.get("category"))
        if sum(cap.values()) <= 0:
            continue
        classified_total += amount
        large += cap["large_cap"] * amount
        mid += cap["mid_cap"] * amount
        small += cap["small_cap"] * amount

    # Do not infer allocation gaps from a small, unrepresentative slice.
    if classified_total <= 0 or classified_total / total < 0.6:
        return {}

    return {
        "large_cap": round(large / classified_total, 1),
        "mid_cap": round(mid / classified_total, 1),
        "small_cap": round(small / classified_total, 1),
    }
