"""
amfi_universe.py — Fetch the COMPLETE Indian mutual fund universe from AMFI.

AMFI (Association of Mutual Funds in India) maintains the authoritative
list of all 14,000+ mutual fund schemes in India. This module:

1. Fetches the full NAV feed from AMFI
2. Filters to Direct Growth plans only (the investable universe)
3. Categorizes each fund by SEBI-mandated category
4. Returns scheme codes grouped by category for seeding

Total universe: ~2,500 Direct Growth schemes across 50 categories
"""
import re
import logging
from collections import defaultdict
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"

# Map AMFI category strings → simplified display categories
CATEGORY_MAP = {
    # Equity
    "Equity Scheme - Large Cap Fund": "Large Cap",
    "Equity Scheme - Mid Cap Fund": "Mid Cap",
    "Equity Scheme - Small Cap Fund": "Small Cap",
    "Equity Scheme - Flexi Cap Fund": "Flexi Cap",
    "Equity Scheme - Multi Cap Fund": "Multi Cap",
    "Equity Scheme - Large & Mid Cap Fund": "Large & Mid Cap",
    "Equity Scheme - ELSS": "ELSS (Tax Saver)",
    "Equity Scheme - Focused Fund": "Focused",
    "Equity Scheme - Sectoral/ Thematic": "Sectoral / Thematic",
    "Equity Scheme - Value Fund": "Value",
    "Equity Scheme - Contra Fund": "Contra",
    "Equity Scheme - Dividend Yield Fund": "Dividend Yield",
    # Hybrid
    "Hybrid Scheme - Aggressive Hybrid Fund": "Aggressive Hybrid",
    "Hybrid Scheme - Balanced Hybrid Fund": "Balanced Hybrid",
    "Hybrid Scheme - Conservative Hybrid Fund": "Conservative Hybrid",
    "Hybrid Scheme - Dynamic Asset Allocation or Balance": "Balanced Advantage",
    "Hybrid Scheme - Equity Savings": "Equity Savings",
    "Hybrid Scheme - Multi Asset Allocation": "Multi Asset",
    "Hybrid Scheme - Arbitrage Fund": "Arbitrage",
    # Debt
    "Debt Scheme - Liquid Fund": "Liquid",
    "Debt Scheme - Overnight Fund": "Overnight",
    "Debt Scheme - Ultra Short Duration Fund": "Ultra Short Duration",
    "Debt Scheme - Short Duration Fund": "Short Duration",
    "Debt Scheme - Low Duration Fund": "Low Duration",
    "Debt Scheme - Medium Duration Fund": "Medium Duration",
    "Debt Scheme - Medium to Long Duration Fund": "Medium to Long Duration",
    "Debt Scheme - Long Duration Fund": "Long Duration",
    "Debt Scheme - Dynamic Bond": "Dynamic Bond",
    "Debt Scheme - Corporate Bond Fund": "Corporate Bond",
    "Debt Scheme - Credit Risk Fund": "Credit Risk",
    "Debt Scheme - Banking and PSU Fund": "Banking & PSU Debt",
    "Debt Scheme - Gilt Fund": "Gilt",
    "Debt Scheme - Gilt Fund with 10 year constant durat": "Gilt 10Y",
    "Debt Scheme - Floater Fund": "Floater",
    "Debt Scheme - Money Market Fund": "Money Market",
    # Other
    "Other Scheme - Index Funds": "Index / Passive",
    "Other Scheme - FoF Domestic": "Fund of Funds",
    "Other Scheme - FoF Overseas": "International / Global",
    "Other Scheme - Other  ETFs": "ETF",
    "Solution Oriented Scheme - Retirement Fund": "Retirement",
    "Solution Oriented Scheme - Children's Fund": "Children's Fund",
}

# Categories we want to aggressively seed (equity-focused for users)
PRIORITY_CATEGORIES = [
    "Large Cap", "Mid Cap", "Small Cap", "Flexi Cap", "Multi Cap",
    "Large & Mid Cap", "ELSS (Tax Saver)", "Focused", "Sectoral / Thematic",
    "Value", "Contra", "Dividend Yield",
    "Balanced Advantage", "Aggressive Hybrid", "Multi Asset",
    "Index / Passive", "International / Global",
]

# Max funds to seed per category (prevents overloading with 254 sectoral funds)
MAX_PER_CATEGORY = {
    "Large Cap": 20, "Mid Cap": 20, "Small Cap": 20,
    "Flexi Cap": 25, "Multi Cap": 20, "Large & Mid Cap": 20,
    "ELSS (Tax Saver)": 25, "Focused": 15,
    "Sectoral / Thematic": 50,  # Huge category — take top 50
    "Value": 15, "Contra": 5, "Dividend Yield": 10,
    "Balanced Advantage": 20, "Aggressive Hybrid": 15,
    "Multi Asset": 15, "Equity Savings": 10,
    "Index / Passive": 30, "International / Global": 20,
    "Fund of Funds": 15,
    "Liquid": 10, "Overnight": 5, "Short Duration": 10,
    "Corporate Bond": 10, "Dynamic Bond": 10,
}

DEFAULT_MAX = 10


def _extract_category(amfi_category: str) -> Optional[str]:
    """Convert AMFI's verbose category string to simplified label."""
    # Strip the "Open Ended Schemes(...)" wrapper
    match = re.search(r'\((.+?)\)', amfi_category)
    if not match:
        return None
    inner = match.group(1).strip()

    # Try exact match first
    if inner in CATEGORY_MAP:
        return CATEGORY_MAP[inner]

    # Try partial match (AMFI sometimes truncates)
    for key, val in CATEGORY_MAP.items():
        if key in inner or inner in key:
            return val

    return inner  # Return raw if no mapping


async def fetch_amfi_universe() -> dict:
    """Fetch the complete AMFI mutual fund universe.

    Returns:
        {
            "total_schemes": 2542,
            "categories": {
                "Large Cap": [
                    {"code": "119551", "name": "SBI Blue Chip - Direct Growth",
                     "nav": 85.23, "amc": "SBI Mutual Fund"},
                    ...
                ],
                ...
            },
            "all_codes": ["119551", "120503", ...],
        }
    """
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        resp = await client.get(
            AMFI_NAV_URL,
            headers={"User-Agent": "Mozilla/5.0 MutualFundAssessor/1.0"},
        )
        resp.raise_for_status()

    lines = resp.text.strip().split("\n")
    logger.info("AMFI feed: %d lines", len(lines))

    current_amc = ""
    current_category = ""
    categories: dict[str, list] = defaultdict(list)
    all_codes = []

    for line in lines:
        line = line.strip()
        if not line:
            continue

        parts = line.split(";")
        if len(parts) >= 6:
            code = parts[0].strip()
            name = parts[3].strip()
            nav_str = parts[4].strip()

            if not code.isdigit():
                continue

            # Only Direct Growth plans (the investable universe)
            name_lower = name.lower()
            if "direct" not in name_lower:
                continue
            if "growth" not in name_lower:
                continue

            try:
                nav = float(nav_str) if nav_str else 0
            except (ValueError, TypeError):
                nav = 0

            cat = _extract_category(current_category)
            if cat:
                categories[cat].append({
                    "code": code,
                    "name": name,
                    "nav": nav,
                    "amc": current_amc,
                })
                all_codes.append(code)

        elif "Mutual Fund" in line and ";" not in line:
            current_amc = line.strip()
        elif line.startswith("Open Ended") or line.startswith("Close Ended") or line.startswith("Interval"):
            current_category = line.strip()

    # Sort within each category by NAV (higher NAV = older/established fund)
    for cat in categories:
        categories[cat].sort(key=lambda x: x["nav"], reverse=True)

    total = sum(len(v) for v in categories.values())
    logger.info("AMFI universe: %d Direct Growth schemes across %d categories", total, len(categories))

    return {
        "total_schemes": total,
        "categories": dict(categories),
        "all_codes": all_codes,
    }


def get_seed_codes(universe: dict, existing_codes: set = None) -> list[str]:
    """Select the best fund codes to seed, respecting per-category limits.

    Prioritizes:
    1. Equity categories first (most useful for retail investors)
    2. Higher NAV funds (older, more established track records)
    3. Avoids duplicating already-seeded funds

    Returns list of scheme codes to seed.
    """
    existing = existing_codes or set()
    seed_codes = []

    # Priority categories first
    ordered_cats = []
    for cat in PRIORITY_CATEGORIES:
        if cat in universe["categories"]:
            ordered_cats.append(cat)
    # Then remaining categories
    for cat in universe["categories"]:
        if cat not in ordered_cats:
            ordered_cats.append(cat)

    for cat in ordered_cats:
        funds = universe["categories"][cat]
        max_for_cat = MAX_PER_CATEGORY.get(cat, DEFAULT_MAX)
        added = 0

        for fund in funds:
            if fund["code"] in existing:
                continue
            if added >= max_for_cat:
                break
            seed_codes.append(fund["code"])
            existing.add(fund["code"])
            added += 1

    logger.info("Selected %d new funds to seed across %d categories", len(seed_codes), len(ordered_cats))
    return seed_codes


# Synchronous version for CLI usage
def fetch_amfi_universe_sync() -> dict:
    """Synchronous version of fetch_amfi_universe()."""
    import httpx as _httpx

    resp = _httpx.get(
        AMFI_NAV_URL,
        headers={"User-Agent": "Mozilla/5.0 MutualFundAssessor/1.0"},
        timeout=30,
        follow_redirects=True,
    )
    resp.raise_for_status()

    lines = resp.text.strip().split("\n")
    current_amc = ""
    current_category = ""
    categories: dict[str, list] = defaultdict(list)
    all_codes = []

    for line in lines:
        line = line.strip()
        if not line:
            continue

        parts = line.split(";")
        if len(parts) >= 6:
            code = parts[0].strip()
            name = parts[3].strip()
            nav_str = parts[4].strip()

            if not code.isdigit():
                continue
            name_lower = name.lower()
            if "direct" not in name_lower or "growth" not in name_lower:
                continue

            try:
                nav = float(nav_str) if nav_str else 0
            except (ValueError, TypeError):
                nav = 0

            cat = _extract_category(current_category)
            if cat:
                categories[cat].append({
                    "code": code, "name": name, "nav": nav, "amc": current_amc,
                })
                all_codes.append(code)

        elif "Mutual Fund" in line and ";" not in line:
            current_amc = line.strip()
        elif line.startswith("Open Ended") or line.startswith("Close Ended") or line.startswith("Interval"):
            current_category = line.strip()

    for cat in categories:
        categories[cat].sort(key=lambda x: x["nav"], reverse=True)

    return {
        "total_schemes": sum(len(v) for v in categories.values()),
        "categories": dict(categories),
        "all_codes": all_codes,
    }


if __name__ == "__main__":
    universe = fetch_amfi_universe_sync()
    print(f"Total Direct Growth schemes: {universe['total_schemes']}")
    print(f"Categories: {len(universe['categories'])}")
    print()

    for cat in sorted(universe["categories"].keys()):
        funds = universe["categories"][cat]
        max_limit = MAX_PER_CATEGORY.get(cat, DEFAULT_MAX)
        print(f"  {cat:40s}  {len(funds):>4} funds  (seed up to {max_limit})")

    # Show what we'd seed
    existing = set()  # Would be populated from DB
    codes = get_seed_codes(universe, existing)
    print(f"\nTotal to seed: {len(codes)} funds")
