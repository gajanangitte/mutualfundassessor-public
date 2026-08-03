"""ML-driven top fund picks by category using publicly available data.

Fetches popular funds per category from MFAPI, scores them with the ML
fund scorer, and returns ranked picks organized by category.

Strategy:
1. Start with a curated list of well-known direct-plan growth funds per category
2. Dynamically search MFAPI for additional funds per category to expand the universe
3. Score all with ML scorer on 3Y NAV data
4. Return top N per category
"""

import asyncio
import logging
import random
import re
import time
from dataclasses import dataclass

from app.services.analysis.fund_scorer import has_international_exposure
from app.services.data_sources.mfapi_client import MFApiClient
from app.services.ml.fund_scorer import score_fund

logger = logging.getLogger(__name__)

# In-memory cache for top picks (avoids re-scoring 350+ funds on every request)
_top_picks_cache: dict[str, dict] = {}  # key: cache_key, value: {"data": ..., "ts": ...}
_CACHE_TTL = 12 * 3600  # 12 hours — scores don't change intra-day, save DB transfer

# Cache for hidden gems discovery (expensive — runs once per 24h)
_hidden_gems_cache: dict | None = None
_HIDDEN_GEMS_TTL = 24 * 3600  # 24 hours

# Concurrency limiter — most scoring now uses DB cache, but limit MFAPI fallback calls
_SCORING_SEMAPHORE = asyncio.Semaphore(10)

# Curated scheme codes — verified against MFAPI. Direct-plan growth options.
# Comprehensive coverage: every major AMC × every category. ~350+ funds across 22 categories.
CATEGORY_FUNDS: dict[str, list[tuple[str, str]]] = {
    "Large Cap": [
        ("120503", "ICICI Pru Bluechip Fund - Direct Growth"),
        ("120505", "Mirae Asset Large Cap Fund - Direct Growth"),
        ("118989", "Axis Bluechip Fund - Direct Growth"),
        ("118632", "Nippon India Large Cap Fund - Direct Growth"),
        ("119597", "SBI Blue Chip Fund - Direct Growth"),
        ("148474", "Baroda BNP Paribas Large and Mid Cap Fund - Direct Growth"),
        ("119160", "Tata Large Cap Fund - Direct Growth"),
        ("118272", "Edelweiss Large Cap Fund - Direct Growth"),
        ("119250", "DSP Large Cap Fund - Direct Growth"),
        ("148507", "Sundaram Large Cap Fund - Direct Growth"),
        ("138312", "PGIM India Large Cap Fund - Direct Growth"),
        ("120826", "Quant Large and Mid Cap Fund - Direct Growth"),
        ("120030", "HSBC Large Cap Fund - Direct Growth"),
        ("150797", "WhiteOak Capital Large Cap Fund - Direct Growth"),
        ("152354", "Motilal Oswal Large Cap Fund - Direct Growth"),
        ("148353", "ITI Large Cap Fund - Direct Growth"),
        ("146549", "Mahindra Manulife Large Cap Fund - Direct Growth"),
        ("120490", "JM Large Cap Fund - Direct Growth"),
    ],
    "Mid Cap": [
        ("120586", "Kotak Emerging Equity Fund - Direct Growth"),
        ("118834", "Axis Midcap Fund - Direct Growth"),
        ("118665", "Nippon India Growth Mid Cap Fund - Direct Growth"),
        ("119071", "DSP Midcap Fund - Direct Growth"),
        ("119775", "PGIM India Midcap Opportunities Fund - Direct Growth"),
        ("125497", "Quant Mid Cap Fund - Direct Growth"),
        ("119178", "Tata Mid Cap Fund - Direct Growth"),
        ("119581", "Sundaram Mid Cap Fund - Direct Growth"),
        ("127042", "Motilal Oswal Midcap Fund - Direct Growth"),
        ("120381", "ICICI Prudential MidCap Fund - Direct Growth"),
        ("118278", "Edelweiss Mid Cap Fund - Direct Growth"),
        ("151036", "HSBC Midcap Fund - Direct Growth"),
        ("147445", "Mirae Asset Midcap Fund - Direct Growth"),
        ("150584", "WhiteOak Capital Mid Cap Fund - Direct Growth"),
        ("142110", "Mahindra Manulife Mid Cap Fund - Direct Growth"),
        ("148073", "Union Midcap Fund - Direct Growth"),
    ],
    "Small Cap": [
        ("147946", "BANDHAN SMALL CAP FUND - DIRECT PLAN GROWTH"),
        ("120828", "SBI Small Cap Fund - Direct Growth"),
        ("119773", "Axis Small Cap Fund - Direct Growth"),
        ("118778", "Nippon India Small Cap Fund - Direct Growth"),
        ("120591", "ICICI Prudential Smallcap Fund - Direct Growth"),
        ("120164", "Kotak Small Cap Fund - Direct Growth"),
        ("130503", "Quant Small Cap Fund - Direct Growth"),
        ("125307", "Canara Robeco Small Cap Fund - Direct Growth"),
        ("119212", "DSP Small Cap Fund - Direct Growth"),
        ("145206", "Tata Small Cap Fund - Direct Growth"),
        ("145137", "Invesco India Smallcap Fund - Direct Growth"),
        ("149019", "PGIM India Small Cap Fund - Direct Growth"),
        ("119589", "Sundaram Small Cap Fund - Direct Growth"),
        ("146196", "Edelweiss Small Cap Fund - Direct Growth"),
        ("119735", "UTI Small Cap Fund - Direct Growth"),
        ("151130", "HSBC Small Cap Fund - Direct Growth"),
        ("129649", "Union Small Cap Fund - Direct Growth"),
        ("145678", "Bank of India Small Cap Fund - Direct Growth"),
        ("153196", "Mirae Asset Small Cap Fund - Direct Growth"),
        ("150915", "Mahindra Manulife Small Cap Fund - Direct Growth"),
    ],
    "Flexi Cap": [
        ("122639", "Parag Parikh Flexi Cap Fund - Direct Growth"),
        ("120716", "UTI Flexi Cap Fund - Direct Growth"),
        ("120492", "JM Flexicap Fund - Direct Growth"),
        ("125354", "Quant Flexi Cap Fund - Direct Growth"),
        ("120587", "Kotak Flexicap Fund - Direct Growth"),
        ("106235", "PGIM India Flexi Cap Fund - Direct Growth"),
        ("144546", "Tata Flexi Cap Fund - Direct Growth"),
        ("119076", "DSP Flexi Cap Fund - Direct Growth"),
        ("141925", "Axis Flexi Cap Fund - Direct Growth"),
        ("119718", "SBI Flexi Cap Fund - Direct Growth"),
        ("120537", "Mirae Asset Flexi Cap Fund - Direct Growth"),
        ("150387", "Baroda BNP Paribas Flexi Cap Fund - Direct Growth"),
        ("149763", "Invesco India Flexi Cap Fund - Direct Growth"),
        ("120779", "Sundaram Flexi Cap Fund - Direct Growth"),
        ("118535", "Franklin India Flexi Cap Fund - Direct Growth"),
        ("150346", "WhiteOak Capital Flexi Cap Fund - Direct Growth"),
        ("120046", "HSBC Flexi Cap Fund - Direct Growth"),
        ("149094", "Nippon India Flexi Cap Fund - Direct Growth"),
        ("129046", "Motilal Oswal Flexi Cap Fund - Direct Growth"),
        ("149104", "Mahindra Manulife Flexi Cap Fund - Direct Growth"),
    ],
    "Multi Cap": [
        ("120535", "ICICI Pru Multicap Fund - Direct Growth"),
        ("119609", "HDFC Multi Cap Fund - Direct Growth"),
        ("149185", "Kotak Multicap Fund - Direct Growth"),
        ("119213", "SBI Multicap Fund - Direct Growth"),
        ("100476", "DSP Multi Cap Fund - Direct Growth"),
        ("149383", "Axis Multicap Fund - Direct Growth"),
        ("153515", "UTI Multi Cap Fund - Direct Growth"),
        ("119363", "Tata Multi Cap Fund - Direct Growth"),
        ("119354", "Baroda BNP Paribas Multi Cap Fund - Direct Growth"),
        ("120413", "Invesco India Multicap Fund - Direct Growth"),
        ("152815", "PGIM India Multi Cap Fund - Direct Growth"),
        ("151824", "Canara Robeco Multi Cap Fund - Direct Growth"),
        ("119695", "Sundaram Multi Cap Fund - Direct Growth"),
        ("100528", "Nippon India Multi Cap Fund - Direct Growth"),
        ("151290", "HSBC Multi Cap Fund - Direct Growth"),
        ("152651", "Motilal Oswal Multi Cap Fund - Direct Growth"),
        ("152071", "WhiteOak Capital Multi Cap Fund - Direct Growth"),
        ("141226", "Mahindra Manulife Multi Cap Fund - Direct Growth"),
    ],
    "ELSS (Tax Saver)": [
        ("135781", "Mirae Asset ELSS Tax Saver Fund - Direct Growth"),
        ("118803", "Nippon India ELSS Tax Saver Fund - Direct Growth"),
        ("120503", "Axis ELSS Tax Saver Fund - Direct Growth"),
        ("119723", "SBI ELSS Tax Saver Fund - Direct Growth"),
        ("119060", "HDFC ELSS Tax Saver Fund - Direct Growth"),
        ("120847", "Quant ELSS Tax Saver Fund - Direct Growth"),
        ("119773", "Kotak ELSS Tax Saver Fund - Direct Growth"),
        ("118285", "Canara Robeco ELSS Tax Saver Fund - Direct Growth"),
        ("120592", "ICICI Prudential ELSS Tax Saver Fund - Direct Growth"),
        ("132756", "Tata ELSS Tax Savings Fund - Direct Growth"),
        ("119242", "DSP ELSS Tax Saver Fund - Direct Growth"),
        ("119544", "Aditya Birla Sun Life ELSS Tax Saver Fund - Direct Growth"),
        ("120416", "Invesco India ELSS Tax Saver Fund - Direct Growth"),
        ("118620", "Edelweiss ELSS Tax Saver Fund - Direct Growth"),
        ("118473", "Bandhan ELSS Tax Saver Fund - Direct Growth"),
        ("135601", "PGIM India ELSS Tax Saver Fund - Direct Growth"),
        ("120270", "LIC MF ELSS Tax Saver Fund - Direct Growth"),
        ("118540", "Franklin India ELSS Tax Saver Fund - Direct Growth"),
        ("119307", "Union ELSS Tax Saver Fund - Direct Growth"),
        ("133386", "Motilal Oswal ELSS Tax Saver Fund - Direct Growth"),
        ("147481", "Parag Parikh ELSS Tax Saver Fund - Direct Growth"),
        ("111549", "Quantum ELSS Tax Saver Fund - Direct Growth"),
        ("119351", "Bank of India ELSS Tax Saver Fund - Direct Growth"),
    ],
    "Value / Contra": [
        ("120541", "ICICI Pru Value Discovery Fund - Direct Growth"),
        ("119835", "SBI Contra Fund - Direct Growth"),
        ("118935", "HDFC Value Fund - Direct Growth"),
        ("119369", "Tata Equity PE Fund - Direct Growth"),
        ("100530", "Nippon India Value Fund - Direct Growth"),
        ("120593", "Kotak India EQ Contra Fund - Direct Growth"),
        ("120348", "Invesco India Contra Fund - Direct Growth"),
        ("119721", "UTI Value Opportunities Fund - Direct Growth"),
        ("119549", "Sundaram Value Fund - Direct Growth"),
        ("149085", "Canara Robeco Value Fund - Direct Growth"),
        ("149335", "Quant Value Fund - Direct Growth"),
        ("151113", "HSBC Value Fund - Direct Growth"),
        ("118494", "Templeton India Value Fund - Direct Growth"),
        ("120486", "JM Value Fund - Direct Growth"),
        ("135341", "Groww Value Fund - Direct Growth"),
        ("153303", "Mahindra Manulife Value Fund - Direct Growth"),
    ],
    "Focused": [
        ("120543", "ICICI Pru Focused Equity Fund - Direct Growth"),
        ("100352", "HDFC Focused 30 Fund - Direct Growth"),
        ("120468", "Axis Focused Fund - Direct Growth"),
        ("147206", "Mirae Asset Focused Fund - Direct Growth"),
        ("100480", "DSP Focus Fund - Direct Growth"),
        ("120595", "Kotak Focused Fund - Direct Growth"),
        ("119723", "UTI Focused Fund - Direct Growth"),
        ("120834", "Quant Focused Fund - Direct Growth"),
        ("148411", "HSBC Focused Fund - Direct Growth"),
        ("118564", "Franklin India Focused Equity Fund - Direct Growth"),
        ("122389", "Motilal Oswal Focused Fund - Direct Growth"),
        ("118692", "Nippon India Focused Fund - Direct Growth"),
        ("131580", "360 ONE Focused Fund - Direct Growth"),
        ("148567", "Mahindra Manulife Focused Fund - Direct Growth"),
    ],
    "Index / Passive": [
        ("120684", "UTI Nifty 50 Index Fund - Direct Growth"),
        ("120620", "HDFC Index Fund Nifty 50 Plan - Direct Growth"),
        ("120837", "ICICI Pru Nifty 50 Index Fund - Direct Growth"),
        ("149895", "Motilal Oswal Nifty Midcap 150 Index Fund - Direct Growth"),
        ("149039", "Navi Nifty 50 Index Fund - Direct Growth"),
        ("148945", "SBI Nifty Next 50 Index Fund - Direct Growth"),
        ("120688", "UTI Nifty Next 50 Index Fund - Direct Growth"),
        ("146130", "Motilal Oswal Nifty 500 Index Fund - Direct Growth"),
        ("120690", "HDFC Index Fund Sensex Plan - Direct Growth"),
        ("120839", "ICICI Pru Nifty Next 50 Index Fund - Direct Growth"),
        ("147623", "Motilal Oswal Nifty Smallcap 250 Index Fund - Direct Growth"),
        ("147622", "Navi Nifty Next 50 Index Fund - Direct Growth"),
        ("120694", "UTI S&P BSE Sensex Index Fund - Direct Growth"),
        ("120599", "Nippon India Nifty 50 Index Fund - Direct Growth"),
        ("149373", "Axis Nifty 50 Index Fund - Direct Growth"),
        ("120843", "ICICI Pru S&P BSE Sensex Index Fund - Direct Growth"),
        ("147624", "Tata Nifty 50 Index Fund - Direct Growth"),
        ("148063", "Navi Nifty Midcap 150 Index Fund - Direct Growth"),
        ("147794", "Motilal Oswal Nifty 50 Index Fund - Direct Growth"),
        ("148726", "Nippon India Nifty Midcap 150 Index Fund - Direct Growth"),
        ("151724", "HDFC Nifty Midcap 150 Index Fund - Direct Growth"),
        ("148978", "Kotak Nifty 50 Index Fund - Direct Growth"),
        ("146376", "DSP Nifty 50 Index Fund - Direct Growth"),
        ("150673", "SBI Nifty Midcap 150 Index Fund - Direct Growth"),
        ("146381", "DSP Nifty Next 50 Index Fund - Direct Growth"),
        ("153704", "Groww Nifty 50 Index Fund - Direct Growth"),
        ("153786", "Groww Nifty Next 50 Index Fund - Direct Growth"),
        ("149389", "ICICI Pru Nifty Midcap 150 Index Fund - Direct Growth"),
        ("149936", "Axis Nifty Midcap 50 Index Fund - Direct Growth"),
        ("148519", "Nippon India Nifty Smallcap 250 Index Fund - Direct Growth"),
        ("151727", "HDFC Nifty Smallcap 250 Index Fund - Direct Growth"),
    ],
    "Sectoral / Thematic": [
        ("120545", "ICICI Pru Technology Fund - Direct Growth"),
        ("120244", "ICICI Prudential Banking and Financial Services Fund - Direct Growth"),
        ("119619", "SBI Healthcare Opportunities Fund - Direct Growth"),
        ("135800", "Tata Digital India Fund - Direct Growth"),
        ("118758", "Nippon India Pharma Fund - Direct Growth"),
        ("120621", "ICICI Prudential Infrastructure Fund - Direct Growth"),
        ("119621", "SBI PSU Fund - Direct Growth"),
        ("119379", "Tata Infrastructure Fund - Direct Growth"),
        ("118762", "Nippon India Power and Infra Fund - Direct Growth"),
        ("120587", "ICICI Prudential FMCG Fund - Direct Growth"),
        ("120791", "Sundaram Financial Services Opportunities - Direct Growth"),
        ("120833", "Quant Infrastructure Fund - Direct Growth"),
        ("143783", "Mirae Asset Healthcare Fund - Direct Growth"),
        ("152805", "Axis Consumption Fund - Direct Growth"),
        ("120601", "Kotak Infra & Economic Reform Fund - Direct Growth"),
        ("119381", "Tata Resources & Energy Fund - Direct Growth"),
        ("151853", "Quant Healthcare Fund - Direct Growth"),
        ("145454", "DSP Healthcare Fund - Direct Growth"),
        ("152600", "HDFC Manufacturing Fund - Direct Growth"),
        ("152760", "Motilal Oswal Manufacturing Fund - Direct Growth"),
        ("152415", "Quant PSU Fund - Direct Growth"),
        ("152214", "Kotak Healthcare Fund - Direct Growth"),
        ("151040", "HSBC Infrastructure Fund - Direct Growth"),
        ("118537", "Franklin India Technology Fund - Direct Growth"),
    ],
    "Hybrid / Balanced": [
        ("119609", "SBI Equity Hybrid Fund - Direct Growth"),
        ("100123", "HDFC Balanced Advantage Fund - Direct Growth"),
        ("106370", "ICICI Pru Balanced Advantage Fund - Direct Growth"),
        ("118272", "Canara Robeco Equity Hybrid Fund - Direct Growth"),
        ("100524", "Nippon India Balanced Advantage Fund - Direct Growth"),
        ("120578", "Kotak Balanced Advantage Fund - Direct Growth"),
        ("141642", "Axis Balanced Advantage Fund - Direct Growth"),
        ("120823", "Mirae Asset Hybrid Equity Fund - Direct Growth"),
        ("146010", "Tata Balanced Advantage Fund - Direct Growth"),
        ("126393", "DSP Dynamic Asset Allocation Fund - Direct Growth"),
        ("145396", "Baroda BNP Paribas Balanced Advantage Fund - Direct Growth"),
        ("119727", "UTI Hybrid Equity Fund - Direct Growth"),
        ("120793", "Sundaram Balanced Advantage Fund - Direct Growth"),
        ("118282", "Edelweiss Balanced Advantage Fund - Direct Growth"),
        ("152468", "Parag Parikh Dynamic Asset Allocation Fund - Direct Growth"),
        ("151129", "HSBC Balanced Advantage Fund - Direct Growth"),
        ("148658", "PGIM India Balanced Advantage Fund - Direct Growth"),
    ],
    "Aggressive Hybrid": [
        ("120251", "ICICI Prudential Equity and Debt Fund - Direct Growth"),
        ("119383", "Tata Hybrid Equity Fund - Direct Growth"),
        ("120603", "Kotak Equity Hybrid Fund - Direct Growth"),
        ("100484", "DSP Equity & Bond Fund - Direct Growth"),
        ("120335", "Baroda BNP Paribas Aggressive Hybrid Fund - Direct Growth"),
        ("120795", "Sundaram Aggressive Hybrid Fund - Direct Growth"),
        ("120674", "UTI Aggressive Hybrid Fund - Direct Growth"),
        ("118284", "Edelweiss Aggressive Hybrid Fund - Direct Growth"),
        ("100546", "Nippon India Equity Hybrid Fund - Direct Growth"),
        ("134813", "Mirae Asset Aggressive Hybrid Fund - Direct Growth"),
        ("151122", "HSBC Aggressive Hybrid Fund - Direct Growth"),
    ],
    "International / Global": [
        ("120186", "ICICI Prudential US Bluechip Equity Fund - Direct Growth"),
        ("118286", "Edelweiss US Technology Fund - Direct Growth"),
        ("148381", "Motilal Oswal S&P 500 Index Fund - Direct Growth"),
        ("145552", "Motilal Oswal Nasdaq 100 Fund of Fund - Direct Growth"),
        ("149059", "Kotak Global Innovation Overseas Equity Omni FOF - Direct Growth"),
        ("119731", "Franklin India Feeder US Opportunities - Direct Growth"),
        ("138528", "PGIM India Global Equity Opportunities FoF - Direct Growth"),
        ("148614", "Invesco India Global Consumer Trends FoF - Direct Growth"),
        ("120339", "Axis Global Equity Alpha FoF - Direct Growth"),
        ("130860", "Nippon India Japan Equity Fund - Direct Growth"),
        ("148737", "HSBC Global Equity Climate Change FoF - Direct Growth"),
    ],
    "Gold / Commodity": [
        ("119625", "SBI Gold Fund - Direct Growth"),
        ("120559", "ICICI Pru Regular Gold Savings Fund - Direct Growth"),
        ("119781", "Kotak Gold Fund - Direct Growth"),
        ("119132", "HDFC Gold ETF Fund of Fund - Direct Growth"),
        ("118663", "Nippon India Gold Savings Fund - Direct Growth"),
        ("120473", "Axis Gold Fund - Direct Growth"),
        ("119201", "Invesco India Gold Fund - Direct Growth"),
        ("119733", "UTI Gold ETF FoF - Direct Growth"),
        ("152183", "DSP Gold ETF Fund of Fund - Direct Growth"),
        ("115132", "Quantum Gold Savings Fund - Direct Growth"),
    ],
    "Debt / Short Duration": [
        ("119016", "HDFC Short Term Debt Fund - Direct Growth"),
        ("120754", "ICICI Pru Short Term Fund - Direct Growth"),
        ("120510", "Axis Short Duration Fund - Direct Growth"),
        ("119498", "Aditya Birla SL Short Term Fund - Direct Growth"),
        ("118796", "Nippon India Short Duration Fund - Direct Growth"),
        ("120718", "UTI Short Duration Fund - Direct Growth"),
        ("133810", "Kotak Low Duration Fund - Direct Growth"),
        ("119226", "DSP Short Term Fund - Direct Growth"),
        ("118407", "Bandhan Short Duration Fund - Direct Growth"),
        ("149587", "Sundaram Short Duration Fund - Direct Growth"),
        ("151067", "HSBC Short Duration Fund - Direct Growth"),
    ],
    "Debt / Corporate Bond": [
        ("118987", "HDFC Corporate Bond Fund - Direct Growth"),
        ("120692", "ICICI Pru Corporate Bond Fund - Direct Growth"),
        ("133791", "Kotak Corporate Bond Fund - Direct Growth"),
        ("119533", "Aditya Birla SL Corporate Bond Fund - Direct Growth"),
        ("141588", "Axis Corporate Bond Fund - Direct Growth"),
        ("146215", "SBI Corporate Bond Fund - Direct Growth"),
        ("138330", "PGIM India Corporate Bond Fund - Direct Growth"),
    ],
    "Debt / Banking & PSU": [
        ("128629", "HDFC Banking and PSU Debt Fund - Direct Growth"),
        ("120438", "Axis Banking & PSU Debt Fund - Direct Growth"),
        ("123693", "Kotak Banking and PSU Debt Fund - Direct Growth"),
        ("120256", "ICICI Pru Banking and PSU Debt Fund - Direct Growth"),
        ("134547", "Nippon India Banking & PSU Debt Fund - Direct Growth"),
        ("125503", "SBI Banking & PSU Fund - Direct Growth"),
        ("119550", "Aditya Birla SL Banking & PSU Debt Fund - Direct Growth"),
    ],
    "Liquid / Overnight": [
        ("119091", "HDFC Liquid Fund - Direct Growth"),
        ("120197", "ICICI Pru Liquid Fund - Direct Growth"),
        ("119800", "SBI Liquid Fund - Direct Growth"),
        ("119766", "Kotak Liquid Fund - Direct Growth"),
        ("118701", "Nippon India Liquid Fund - Direct Growth"),
        ("120389", "Axis Liquid Fund - Direct Growth"),
        ("143269", "Parag Parikh Liquid Fund - Direct Growth"),
        ("119568", "Aditya Birla SL Liquid Fund - Direct Growth"),
        ("120304", "UTI Liquid Cash Plan - Direct Growth"),
        ("119125", "DSP Liquidity Fund - Direct Growth"),
        ("119861", "Tata Liquid Fund - Direct Growth"),
    ],
    "Dynamic Bond": [
        ("119075", "HDFC Dynamic Debt Fund - Direct Growth"),
        ("119671", "SBI Dynamic Bond Fund - Direct Growth"),
        ("119755", "Kotak Dynamic Bond Fund - Direct Growth"),
        ("120451", "Axis Dynamic Bond Fund - Direct Growth"),
        ("118416", "Bandhan Dynamic Bond Fund - Direct Growth"),
    ],
    "Conservative Hybrid": [
        ("119118", "HDFC Hybrid Debt Fund - Direct Growth"),
        ("120616", "ICICI Pru Regular Savings Fund - Direct Growth"),
        ("119839", "SBI Conservative Hybrid Fund - Direct Growth"),
        ("120154", "Kotak Debt Hybrid Fund - Direct Growth"),
        ("118309", "Canara Robeco Conservative Hybrid Fund - Direct Growth"),
        ("148958", "Parag Parikh Conservative Hybrid Fund - Direct Growth"),
    ],
    "Multi Asset Allocation": [
        ("120334", "ICICI Pru Multi-Asset Fund - Direct Growth"),
        ("119131", "HDFC Multi-Asset Fund - Direct Growth"),
        ("119843", "SBI Multi Asset Allocation Fund - Direct Growth"),
        ("148457", "Nippon India Multi Asset Allocation Fund - Direct Growth"),
        ("120821", "Quant Multi Asset Allocation Fund - Direct Growth"),
        ("120524", "Axis Multi Asset Allocation Fund - Direct Growth"),
        ("148053", "Tata Multi Asset Allocation Fund - Direct Growth"),
    ],
    "Retirement / Solution": [
        ("136094", "HDFC Retirement Savings Fund - Equity Plan - Direct Growth"),
        ("136464", "HDFC Retirement Savings Fund - Hybrid-Equity - Direct Growth"),
        ("136465", "HDFC Retirement Savings Fund - Hybrid-Debt - Direct Growth"),
        ("146349", "ICICI Pru Retirement Fund - Pure Equity - Direct Growth"),
        ("146716", "ICICI Pru Retirement Fund - Hybrid Conservative - Direct Growth"),
        ("119251", "Tata Retirement Savings Fund - Progressive - Direct Growth"),
        ("119255", "Tata Retirement Savings Fund - Moderate - Direct Growth"),
        ("133568", "Nippon India Retirement Fund - Wealth Creation - Direct Growth"),
        ("133569", "Nippon India Retirement Fund - Income Generation - Direct Growth"),
    ],
}

# Search queries to dynamically discover additional funds per category
CATEGORY_SEARCH_QUERIES: dict[str, list[str]] = {
    "Large Cap": ["large cap direct growth", "bluechip direct growth", "large cap equity direct plan"],
    "Mid Cap": ["mid cap direct growth", "midcap opportunities direct growth", "midcap fund direct plan"],
    "Small Cap": ["small cap direct growth", "smallcap direct growth", "small cap equity direct plan"],
    "Flexi Cap": ["flexi cap direct growth", "flexicap direct growth", "flexi cap fund direct plan"],
    "Multi Cap": ["multi cap direct growth", "multicap direct growth", "multi cap fund direct plan"],
    "ELSS (Tax Saver)": ["elss direct growth", "tax saver direct growth", "long term equity direct growth", "elss tax saver fund direct"],
    "Value / Contra": ["value fund direct growth", "contra fund direct growth", "value equity direct plan"],
    "Focused": ["focused equity direct growth", "focused fund direct growth", "focused 25 direct growth", "focused 30 direct growth"],
    "Index / Passive": [
        "nifty 50 index direct growth", "nifty next 50 index direct", "index fund direct growth",
        "nifty midcap 150 index direct", "nifty smallcap 250 index direct", "sensex index direct growth",
        "nifty 500 index direct growth",
    ],
    "Sectoral / Thematic": [
        "banking fund direct growth", "pharma fund direct growth", "technology fund direct growth",
        "infrastructure fund direct growth", "healthcare fund direct growth", "psu fund direct growth",
        "manufacturing fund direct growth", "consumption fund direct growth",
    ],
    "Hybrid / Balanced": ["balanced advantage direct growth", "hybrid equity direct growth", "dynamic asset allocation direct growth"],
    "Aggressive Hybrid": ["aggressive hybrid direct growth", "equity hybrid direct growth"],
    "International / Global": ["us equity direct growth", "global fund direct growth", "nasdaq direct growth", "international equity direct growth"],
    "Gold / Commodity": ["gold fund direct growth", "gold savings direct growth", "gold etf fof direct growth"],
    "Debt / Short Duration": ["short term debt direct growth", "short duration fund direct growth", "low duration direct growth"],
    "Debt / Corporate Bond": ["corporate bond direct growth", "corporate bond fund direct plan"],
    "Debt / Banking & PSU": ["banking psu debt direct growth", "banking and psu fund direct growth"],
    "Liquid / Overnight": ["liquid fund direct growth", "overnight fund direct growth", "liquid direct plan growth"],
    "Dynamic Bond": ["dynamic bond direct growth", "dynamic debt direct growth", "all seasons bond direct growth"],
    "Conservative Hybrid": ["conservative hybrid direct growth", "hybrid debt direct growth", "regular savings direct growth"],
    "Multi Asset Allocation": ["multi asset allocation direct growth", "multi asset fund direct growth"],
    "Retirement / Solution": ["retirement savings direct growth", "retirement fund direct growth", "retirement equity direct growth"],
}


@dataclass
class FundPick:
    """A single fund pick with ML score."""
    scheme_code: str
    scheme_name: str
    category: str
    ml_score: float
    returns_score: float
    risk_score: float
    consistency_score: float
    verdict: str
    return_1y_pct: float | None
    return_3y_pct: float | None
    aum_cr: float | None = None
    nav_days: int = 0


async def _discover_funds(client: MFApiClient, category: str, existing_codes: set[str]) -> list[tuple[str, str]]:
    """Search MFAPI to find additional funds for a category beyond the curated list."""
    queries = CATEGORY_SEARCH_QUERIES.get(category, [])
    discovered = []
    for query in queries:
        try:
            results = await client.search_funds(query)
            for r in results:
                code = str(r["scheme_code"])
                name = r["scheme_name"]
                # Only add direct-plan growth funds not already in the list
                name_lower = name.lower()
                if (code not in existing_codes
                    and "direct" in name_lower
                    and ("growth" in name_lower or "gr" in name_lower)
                    and "dividend" not in name_lower
                    and "idcw" not in name_lower):
                    discovered.append((code, name))
                    existing_codes.add(code)
                    if len(discovered) >= 15:
                        break
        except Exception:
            logger.debug("Search failed for query '%s'", query)
    return discovered


# ── Auto-categorizer: infers category from fund scheme name ──

_CATEGORY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Index / Passive", re.compile(r"(nifty|sensex|index|etf|passive|s&p bse|nasdaq)", re.I)),
    ("ELSS (Tax Saver)", re.compile(r"(elss|tax saver|tax saving|long term equity)", re.I)),
    ("Gold / Commodity", re.compile(r"(gold|silver|commodity|precious metal)", re.I)),
    ("Liquid / Overnight", re.compile(r"(liquid|overnight|money market|ultra short)", re.I)),
    ("Debt / Short Duration", re.compile(r"(short duration|short term|low duration|floater)", re.I)),
    ("Debt / Corporate Bond", re.compile(r"(corporate bond|credit risk)", re.I)),
    ("Debt / Banking & PSU", re.compile(r"(banking.*(psu|debt)|psu.*debt)", re.I)),
    ("Dynamic Bond", re.compile(r"(dynamic bond|dynamic debt|all seasons bond|gilt)", re.I)),
    ("Retirement / Solution", re.compile(r"(retirement|pension|children|kids)", re.I)),
    ("International / Global", re.compile(r"(international|global|us equity|nasdaq|s&p 500|overseas|emerging market)", re.I)),
    ("Multi Asset Allocation", re.compile(r"multi.?asset", re.I)),
    ("Conservative Hybrid", re.compile(r"(conservative hybrid|hybrid.*debt|regular savings|equity savings)", re.I)),
    ("Aggressive Hybrid", re.compile(r"(aggressive hybrid|equity hybrid)", re.I)),
    ("Hybrid / Balanced", re.compile(r"(balanced advantage|balanced|dynamic asset|hybrid equity|advantage)", re.I)),
    # Cap-based patterns BEFORE sectoral so "Quant Small Cap" → Small Cap, not Sectoral
    ("Small Cap", re.compile(r"small.?cap", re.I)),
    ("Mid Cap", re.compile(r"(mid.?cap|midcap)", re.I)),
    ("Large Cap", re.compile(r"(large.?cap|bluechip|blue chip|top 100|top100|large & mid)", re.I)),
    ("Multi Cap", re.compile(r"multi.?cap", re.I)),
    ("Flexi Cap", re.compile(r"(flexi.?cap|diversified equity|equity opportunities)", re.I)),
    ("Value / Contra", re.compile(r"(value|contra)", re.I)),
    ("Focused", re.compile(r"(focused|focus)", re.I)),
    # Sectoral last — "quant" removed (it's an AMC name, not a theme)
    ("Sectoral / Thematic", re.compile(
        r"(banking|pharma|healthcare|technology|infra|manufacturing|consumption|"
        r"psu|mnc|commodit|energy|realty|digital|innovation|business cycle|"
        r"defence|transportation|special situation|dividend yield)", re.I)),
]


def _infer_category(name: str) -> str | None:
    """Infer fund category from scheme name using pattern matching."""
    for category, pattern in _CATEGORY_PATTERNS:
        if pattern.search(name):
            return category
    # Fallback: if it has "equity" or "growth" but didn't match anything, try flexi cap
    if re.search(r"equity", name, re.I):
        return "Flexi Cap"
    return None


async def _discover_hidden_gems(
    client: MFApiClient,
    existing_codes: set[str],
    max_candidates: int = 200,
    max_score_batch: int = 80,
) -> list[FundPick]:
    """Discover high-performing funds outside the curated universe.

    Fetches the full MFAPI fund list (~10K+ schemes), filters to Direct-Growth
    equity/hybrid funds not in our universe, randomly samples candidates,
    scores them with ML, and returns strong performers (score >= 6.5).
    """
    global _hidden_gems_cache

    # Check cache
    if _hidden_gems_cache and (time.time() - _hidden_gems_cache["ts"]) < _HIDDEN_GEMS_TTL:
        logger.info("Returning cached hidden gems (%d funds)", len(_hidden_gems_cache["data"]))
        return _hidden_gems_cache["data"]

    logger.info("Starting hidden gems discovery — fetching full fund list...")
    try:
        all_funds = await client.get_all_funds()
    except Exception:
        logger.warning("Failed to fetch full fund list for hidden gems discovery")
        return []

    # Filter: Direct-Growth only, not in curated universe
    candidates = []
    for f in all_funds:
        code = str(f["scheme_code"])
        name = f["scheme_name"]
        name_lower = name.lower()

        if code in existing_codes:
            continue
        if "direct" not in name_lower:
            continue
        if not ("growth" in name_lower or name_lower.endswith(" gr")):
            continue
        if any(x in name_lower for x in ("dividend", "idcw", "bonus", "institutional")):
            continue
        # Skip pure debt/liquid for gem discovery — focus on equity/hybrid
        if any(x in name_lower for x in ("liquid", "overnight", "money market",
                                          "gilt", "floating", "ultra short")):
            continue

        category = _infer_category(name)
        if category and category not in ("Liquid / Overnight", "Debt / Short Duration",
                                          "Debt / Corporate Bond", "Debt / Banking & PSU"):
            candidates.append((code, name, category))

    logger.info("Hidden gems: %d candidates from %d total funds (after filtering)", len(candidates), len(all_funds))

    # Random sample to keep scoring tractable
    if len(candidates) > max_candidates:
        candidates = random.sample(candidates, max_candidates)

    # Score a batch
    score_batch = candidates[:max_score_batch]
    tasks = [_fetch_and_score(client, code, name, cat) for code, name, cat in score_batch]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Keep only high scorers (ML score >= 6.5 = genuinely good funds)
    gems: list[FundPick] = []
    for r in results:
        if isinstance(r, FundPick) and r.ml_score >= 6.5:
            gems.append(r)

    gems.sort(key=lambda p: p.ml_score, reverse=True)
    logger.info("Hidden gems discovery complete: %d gems found from %d scored", len(gems), len(score_batch))

    # Cache results
    _hidden_gems_cache = {"data": gems, "ts": time.time()}
    return gems


async def _fetch_and_score(
    client: MFApiClient, scheme_code: str, scheme_name: str, category: str,
    db_nav: list | None = None, meta: dict | None = None,
) -> FundPick | None:
    """Score a single fund. Uses pre-loaded DB NAV if available, else fetches from MFAPI."""
    async with _SCORING_SEMAPHORE:
        nav_data = db_nav
        if not nav_data or len(nav_data) < 60:
            # Fallback to MFAPI only if DB has no data
            for attempt in range(2):
                try:
                    nav_data = await client.get_historical_nav(scheme_code, days=3 * 365)
                    break
                except Exception:
                    if attempt == 0:
                        await asyncio.sleep(1)
                        continue
                    logger.warning("Failed to score fund %s (%s) after retry", scheme_code, scheme_name)
                    return None

        if not nav_data or len(nav_data) < 60:
            return None

        try:
            fund_meta = meta or {}
            score = score_fund(nav_data, fund_meta)
        except Exception:
            return None

        # Calculate approximate returns from NAV data
        return_1y = None
        return_3y = None
        if len(nav_data) >= 2:
            latest = nav_data[0]["nav"]
            if len(nav_data) >= 240:
                nav_1y = nav_data[min(249, len(nav_data) - 1)]["nav"]
                return_1y = round((latest / nav_1y - 1) * 100, 1) if nav_1y > 0 else None
            if len(nav_data) >= 730:
                nav_3y = nav_data[min(749, len(nav_data) - 1)]["nav"]
                return_3y = round(((latest / nav_3y) ** (1 / 3) - 1) * 100, 1) if nav_3y > 0 else None

        return FundPick(
            scheme_code=scheme_code,
            scheme_name=scheme_name,
            category=category,
            ml_score=round(score.overall, 1),
            returns_score=round(score.returns_score, 1),
            risk_score=round(score.risk_score, 1),
            consistency_score=round(score.consistency_score, 1),
            verdict=score.verdict,
            return_1y_pct=return_1y,
            return_3y_pct=return_3y,
            aum_cr=fund_meta.get("aum_cr"),
            nav_days=len(nav_data),
        )


async def get_top_picks(
    categories: list[str] | None = None,
    top_n: int = 3,
) -> dict[str, list[dict]]:
    """Fetch and ML-score popular funds, returning top N per category.

    Uses DB-cached NAV data first (fast, no external API calls), falling back
    to MFAPI only for funds not in the database. This prevents 502 errors from
    hammering MFAPI with 1700+ requests on cold start.

    Results are cached in-memory for 6 hours.
    """
    global _top_picks_cache

    # Check cache first
    cache_key = f"{','.join(sorted(categories)) if categories else 'all'}|{top_n}"
    cached = _top_picks_cache.get(cache_key)
    if cached and (time.time() - cached["ts"]) < _CACHE_TTL:
        logger.info("Returning cached top picks (%d categories)", len(cached["data"]))
        return cached["data"]

    # Pre-load NAV data from database (avoids 1700+ MFAPI calls)
    db_nav_cache: dict[str, list] = {}
    db_name_to_code: dict[str, str] = {}  # lowercase name → scheme_code
    db_code_to_meta: dict[str, dict] = {}  # scheme_code → {name, category, aum, er}
    try:
        from app.core.database import async_session
        from app.models.models import FundCache
        from sqlalchemy import select
        import json

        async with async_session() as db:
            result = await db.execute(
                select(FundCache.scheme_code, FundCache.scheme_name, FundCache.historical_nav,
                       FundCache.category, FundCache.aum_cr, FundCache.expense_ratio)
                .where(FundCache.historical_nav.isnot(None))
            )
            for code, name, nav_json, cat, aum, er in result:
                if nav_json:
                    nav = nav_json if isinstance(nav_json, list) else json.loads(nav_json) if isinstance(nav_json, str) else None
                    if nav and len(nav) >= 60:
                        db_nav_cache[str(code)] = nav
                        if name:
                            db_name_to_code[name.lower().strip()] = str(code)
                            db_code_to_meta[str(code)] = {"name": name, "category": cat, "aum_cr": aum, "expense_ratio": er}
        logger.info("Pre-loaded NAV from DB for %d funds", len(db_nav_cache))
    except Exception as e:
        logger.warning("DB NAV pre-load failed, will use MFAPI: %s", e)

    client = MFApiClient()
    try:
        # Category mapping from DB category strings to scoring categories
        CATEGORY_MAP = {
            "equity scheme - large cap fund": "Large Cap",
            "equity scheme - mid cap fund": "Mid Cap",
            "equity scheme - small cap fund": "Small Cap",
            "equity scheme - flexi cap fund": "Flexi Cap",
            "equity scheme - multi cap fund": "Multi Cap",
            "equity scheme - elss": "ELSS (Tax Saver)",
            "elss": "ELSS (Tax Saver)",
            "equity scheme - value fund": "Value / Contra",
            "equity scheme - contra fund": "Value / Contra",
            "equity scheme - dividend yield fund": "Value / Contra",
            "equity scheme - focused fund": "Focused",
            "equity scheme - sectoral/ thematic": "Sectoral / Thematic",
            "equity scheme - large & mid cap fund": "Large & Mid Cap",
            "hybrid scheme - aggressive hybrid fund": "Aggressive Hybrid",
            "hybrid scheme - balanced advantage fund": "Hybrid / Balanced",
            "hybrid scheme - dynamic asset allocation": "Hybrid / Balanced",
            "hybrid scheme - conservative hybrid fund": "Conservative Hybrid",
            "hybrid scheme - multi asset allocation": "Multi Asset Allocation",
            "hybrid scheme - equity savings": "Hybrid / Balanced",
            "hybrid scheme - arbitrage fund": "Hybrid / Balanced",
            "other scheme - fof overseas": "International / Global",
            "other scheme - index funds": "Index / Passive",
            "other scheme - gold etf": "Gold / Commodity",
            "solution oriented scheme - retirement fund": "Retirement / Solution",
            "solution oriented scheme - children's fund": "Retirement / Solution",
            # Debt schemes
            "debt scheme - short duration fund": "Debt / Short Duration",
            "debt scheme - corporate bond fund": "Debt / Corporate Bond",
            "debt scheme - banking and psu fund": "Debt / Banking & PSU",
            "debt scheme - dynamic bond": "Dynamic Bond",
            "debt scheme - liquid fund": "Liquid / Overnight",
            "debt scheme - overnight fund": "Liquid / Overnight",
            "debt scheme - credit risk fund": "Debt / Credit Risk",
            "debt scheme - gilt fund": "Debt / Gilt",
            "debt scheme - gilt fund with 10 year constant duration": "Debt / Gilt",
            "debt scheme - ultra short duration fund": "Debt / Short Duration",
            "debt scheme - low duration fund": "Debt / Short Duration",
            "debt scheme - medium duration fund": "Debt / Medium Duration",
            "debt scheme - medium to long duration fund": "Debt / Medium Duration",
            "debt scheme - long duration fund": "Debt / Long Duration",
            "debt scheme - money market fund": "Liquid / Overnight",
            "debt scheme - floater fund": "Debt / Floater",
            # Legacy AMFI categories
            "income": "Debt / Corporate Bond",
            "idf": "Debt / Short Duration",
        }

        def _resolve_category(db_cat, fund_name):
            """Resolve category with name-based overrides for ambiguous types."""
            name_lower = fund_name.lower()

            # FoF Domestic — depends on underlying asset
            if "fof domestic" in db_cat:
                if has_international_exposure(name_lower):
                    return "International / Global"
                if "arbitrage" in name_lower and any(
                    kw in name_lower for kw in ["income", "debt", "bond"]
                ):
                    return "Hybrid / Balanced"
                if any(kw in name_lower for kw in ["gold", "silver", "commodity"]):
                    return "Gold / Commodity"
                if any(kw in name_lower for kw in ["multi asset", "asset allocation"]):
                    return "Multi Asset Allocation"
                return "Index / Passive"

            # Other ETFs — depends on underlying
            if "other etf" in db_cat or "other  etf" in db_cat:
                if has_international_exposure(name_lower):
                    return "International / Global"
                if any(kw in name_lower for kw in ["gold", "silver", "commodity"]):
                    return "Gold / Commodity"
                return "Index / Passive"

            # Name-based override for international funds in wrong categories
            if any(kw in name_lower for kw in ["china", "japan", "taiwan", "global equity", "global commodity",
                                                  "emerging market", "international"]):
                if "debt" not in name_lower and "bond" not in name_lower:
                    return "International / Global"

            # Exact match
            mapped = CATEGORY_MAP.get(db_cat)
            if mapped:
                return mapped

            # Fuzzy match
            for key, val in CATEGORY_MAP.items():
                if key in db_cat or db_cat in key:
                    return val

            return None

        all_mapped_cats = list(set(CATEGORY_MAP.values()))
        # Include categories from _resolve_category that aren't in CATEGORY_MAP values
        all_mapped_cats = list(set(all_mapped_cats + ["International / Global", "Gold / Commodity", "Index / Passive", "Multi Asset Allocation"]))
        target_cats = categories or all_mapped_cats

        # Build scoring tasks from ALL DB funds
        tasks = []
        all_existing_codes: set[str] = set()
        db_hits = 0
        skipped = 0
        for code, meta in db_code_to_meta.items():
            db_cat = (meta.get("category") or "").lower().strip()
            fund_name_raw = meta.get("name") or ""
            mapped_cat = _resolve_category(db_cat, fund_name_raw)

            if not mapped_cat:
                skipped += 1
                continue

            if target_cats and mapped_cat not in target_cats:
                continue

            # Only score Direct Plan Growth funds (skip Regular, IDCW etc.)
            fund_name = fund_name_raw.lower()
            if "direct" not in fund_name:
                continue
            if any(kw in fund_name for kw in ["idcw", "dividend", "bonus", "payout"]):
                continue

            cached_nav = db_nav_cache.get(code)
            if not cached_nav:
                continue
            # Minimum 3 years of NAV history for recommendation quality
            if len(cached_nav) < 756:
                skipped += 1
                continue
            # Minimum AUM ₹500 Cr — very small funds may have genuine liquidity issues
            aum = meta.get("aum_cr")
            if aum is not None and aum < 500:
                skipped += 1
                continue

            db_hits += 1
            fund_meta = {"aum_cr": meta.get("aum_cr"), "expense_ratio": meta.get("expense_ratio")}
            tasks.append(_fetch_and_score(client, code, meta.get("name", ""), mapped_cat, db_nav=cached_nav, meta=fund_meta))
            all_existing_codes.add(code)

        total = len(tasks)
        logger.info("Scoring %d Direct Plan funds from DB (%d skipped — unmapped category or no NAV)",
                     total, skipped)
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Step 2: Group by category, sort by ML score, return top N
        by_category: dict[str, list[FundPick]] = {}
        for r in results:
            if isinstance(r, FundPick):
                by_category.setdefault(r.category, []).append(r)

        output: dict[str, list[dict]] = {}
        for cat in by_category.keys():
            picks = by_category.get(cat, [])
            # Deduplicate by scheme_code
            seen_codes: set[str] = set()
            unique_picks: list[FundPick] = []
            for p in picks:
                if p.scheme_code not in seen_codes:
                    unique_picks.append(p)
                    seen_codes.add(p.scheme_code)
            unique_picks.sort(key=lambda p: (
                p.ml_score,                          # Primary: ML score
                min((p.aum_cr or 0) / 10000, 2.0),   # Tiebreaker 1: AUM (capped at 2 bonus points)
                min(p.nav_days / 1000, 1.5),          # Tiebreaker 2: track record length
            ), reverse=True)
            output[cat] = [
                {
                    "scheme_code": p.scheme_code,
                    "scheme_name": p.scheme_name,
                    "ml_score": p.ml_score,
                    "returns_score": p.returns_score,
                    "risk_score": p.risk_score,
                    "consistency_score": p.consistency_score,
                    "verdict": p.verdict,
                    "return_1y_pct": p.return_1y_pct,
                    "return_3y_pct": p.return_3y_pct,
                }
                for p in unique_picks[:top_n]
            ]

        scored = sum(len(v) for v in output.values())
        logger.info("Top picks complete: %d funds scored, %d selected", len([r for r in results if isinstance(r, FundPick)]), scored)

        # Store in cache
        _top_picks_cache[cache_key] = {"data": output, "ts": time.time()}

        return output
    finally:
        await client.close()
