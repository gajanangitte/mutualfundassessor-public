"""
News scraper for mutual fund market intelligence.
Sources: Google News RSS, MoneyControl, Economic Times.
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus

import httpx
from defusedxml.ElementTree import fromstring as safe_xml_parse

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}
_TIMEOUT = 15


@dataclass
class NewsItem:
    title: str
    source: str
    url: str
    published: Optional[datetime]
    snippet: str
    category: str  # "fund", "sector", "macro", "equity", "debt"
    search_query: str
    relevance_keywords: list[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "title": self.title,
            "source": self.source,
            "url": self.url,
            "published": self.published.isoformat() if self.published else None,
            "snippet": self.snippet,
            "category": self.category,
            "search_query": self.search_query,
            "relevance_keywords": self.relevance_keywords,
        }


# ---------------------------------------------------------------------------
# Google News RSS
# ---------------------------------------------------------------------------
async def _fetch_google_news(query: str, category: str, max_results: int = 8) -> list[NewsItem]:
    """Fetch news from Google News RSS feed for a search query."""
    encoded = quote_plus(query)
    url = f"https://news.google.com/rss/search?q={encoded}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
    items: list[NewsItem] = []
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            root = safe_xml_parse(resp.text)
            for item_el in root.findall(".//item")[:max_results]:
                title = item_el.findtext("title", "")
                link = item_el.findtext("link", "")
                pub_date_str = item_el.findtext("pubDate", "")
                source_el = item_el.findtext("source", "Google News")
                description = item_el.findtext("description", "")
                snippet = re.sub(r"<[^>]+>", "", description)[:300]
                pub_date = _parse_rss_date(pub_date_str)
                items.append(NewsItem(
                    title=title,
                    source=source_el,
                    url=link,
                    published=pub_date,
                    snippet=snippet,
                    category=category,
                    search_query=query,
                ))
    except Exception as e:
        logger.warning("Google News fetch failed for '%s': %s", query, e)
    return items


def _parse_rss_date(date_str: str) -> Optional[datetime]:
    """Parse RSS pubDate format."""
    if not date_str:
        return None
    for fmt in (
        "%a, %d %b %Y %H:%M:%S %Z",
        "%a, %d %b %Y %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%SZ",
    ):
        try:
            return datetime.strptime(date_str.strip(), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# MoneyControl news
# ---------------------------------------------------------------------------
async def _fetch_moneycontrol_news(query: str, category: str, max_results: int = 6) -> list[NewsItem]:
    """Scrape MoneyControl search results for news."""
    encoded = quote_plus(query)
    url = f"https://www.moneycontrol.com/news/tags/{encoded}.html"
    items: list[NewsItem] = []
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            html = resp.text
            # Extract news items from list
            pattern = r'<h2>\s*<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>'
            matches = re.findall(pattern, html)
            for link, title in matches[:max_results]:
                if not title.strip():
                    continue
                items.append(NewsItem(
                    title=title.strip(),
                    source="MoneyControl",
                    url=link if link.startswith("http") else f"https://www.moneycontrol.com{link}",
                    published=None,
                    snippet=title.strip(),
                    category=category,
                    search_query=query,
                ))
    except Exception as e:
        logger.warning("MoneyControl fetch failed for '%s': %s", query, e)
    return items


# ---------------------------------------------------------------------------
# Economic Times news
# ---------------------------------------------------------------------------
async def _fetch_et_news(query: str, category: str, max_results: int = 6) -> list[NewsItem]:
    """Fetch from Economic Times RSS/search."""
    encoded = quote_plus(query)
    items: list[NewsItem] = []
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS, follow_redirects=True) as client:
            # Try ET topic RSS first
            resp = await client.get(f"https://economictimes.indiatimes.com/topic/{encoded}/feed", follow_redirects=True)
            if resp.status_code == 200 and "xml" in resp.headers.get("content-type", ""):
                root = safe_xml_parse(resp.text)
                for item_el in root.findall(".//item")[:max_results]:
                    title = item_el.findtext("title", "")
                    link = item_el.findtext("link", "")
                    pub_date_str = item_el.findtext("pubDate", "")
                    description = item_el.findtext("description", "")
                    snippet = re.sub(r"<[^>]+>", "", description)[:300]
                    items.append(NewsItem(
                        title=title,
                        source="Economic Times",
                        url=link,
                        published=_parse_rss_date(pub_date_str),
                        snippet=snippet,
                        category=category,
                        search_query=query,
                    ))
            # Fallback to Google News with site filter
            if not items:
                encoded_site = quote_plus(f"{query} site:economictimes.indiatimes.com")
                g_url = f"https://news.google.com/rss/search?q={encoded_site}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
                resp = await client.get(g_url)
                if resp.status_code == 200:
                    root = safe_xml_parse(resp.text)
                    for item_el in root.findall(".//item")[:max_results]:
                        title = item_el.findtext("title", "")
                        link = item_el.findtext("link", "")
                        snippet = re.sub(r"<[^>]+>", "", item_el.findtext("description", ""))[:300]
                        items.append(NewsItem(
                            title=title,
                            source="Economic Times",
                            url=link,
                            published=_parse_rss_date(item_el.findtext("pubDate", "")),
                            snippet=snippet,
                            category=category,
                            search_query=query,
                        ))
    except Exception as e:
        logger.warning("ET fetch failed for '%s': %s", query, e)
    return items


# ---------------------------------------------------------------------------
# Query builders
# ---------------------------------------------------------------------------
_SECTOR_KEYWORDS = {
    "Banking & Financial": ["banking sector india", "NIFTY bank", "RBI policy banks"],
    "IT": ["IT sector india", "tech stocks india", "NIFTY IT"],
    "Pharma & Healthcare": ["pharma sector india", "healthcare stocks india"],
    "Auto": ["auto sector india", "automobile stocks india"],
    "FMCG": ["FMCG sector india", "consumer goods india"],
    "Energy": ["energy sector india", "oil gas india", "power sector india"],
    "Metals & Mining": ["metals sector india", "steel india", "mining stocks"],
    "Infrastructure": ["infrastructure sector india", "construction india"],
    "Realty": ["real estate sector india", "realty stocks india"],
    "Chemicals": ["chemical sector india stocks"],
    "Telecom": ["telecom sector india"],
    "Manufacturing": ["manufacturing sector india", "make in india"],
}

_MACRO_QUERIES = [
    "RBI monetary policy interest rate",
    "FII FPI flows india market",
    "indian stock market outlook",
    "NIFTY 50 market today",
    "india GDP growth economy",
    "mutual fund industry india flows",
    "inflation india consumer prices",
    "rupee dollar exchange rate",
]

_FORWARD_RISK_QUERIES = [
    ("India tariffs trade relations exports imports", "trade"),
    ("India supply chain shipping freight disruption", "supply_chain"),
    ("India geopolitical risk war sanctions markets", "geopolitical"),
    ("India crude oil price inflation economy", "commodity"),
]

_EQUITY_QUERIES = [
    "indian equity market midcap smallcap",
    "stock market crash correction india",
    "bull rally india stocks",
    "IPO market india",
]

_DEBT_QUERIES = [
    "bond yield india government securities",
    "RBI repo rate cut hike",
    "debt mutual fund india",
    "credit risk india bonds",
]


def _build_fund_queries(fund_names: list[str]) -> list[tuple[str, str]]:
    """Build search queries for specific funds/AMCs and fund types."""
    queries = []
    seen_amcs = set()
    seen_types = set()

    # Fund-type keywords to extract from names
    _FUND_TYPES = [
        "small cap", "smallcap", "mid cap", "midcap", "large cap", "largecap",
        "flexi cap", "flexicap", "multi cap", "multicap", "large & mid cap",
        "elss", "tax saver", "contra", "value", "focused", "dividend yield",
        "aggressive hybrid", "equity savings", "balanced advantage",
        "manufacturing", "infrastructure", "pharma", "healthcare", "banking",
        "technology", "consumption", "ESG", "momentum", "index fund",
        "gold fund", "gilt", "liquid",
    ]

    for name in fund_names:
        words = name.split()
        # Extract AMC name (first word, or first two if short)
        amc = words[0] if words else ""
        if len(amc) < 3 and len(words) > 1:
            amc = " ".join(words[:2])
        if amc.upper() not in seen_amcs:
            seen_amcs.add(amc.upper())
            queries.append((f"{amc} AMC mutual fund news india", "fund"))

        # Extract fund type for more targeted search
        name_lower = name.lower()
        for ft in _FUND_TYPES:
            if ft in name_lower and ft not in seen_types:
                seen_types.add(ft)
                queries.append((f"{ft} mutual fund india outlook", "fund"))
                break

    return queries


def _build_sector_queries(sectors: list[str]) -> list[tuple[str, str]]:
    """Build search queries for portfolio sectors."""
    queries = []
    for sector in sectors:
        for key, kw_list in _SECTOR_KEYWORDS.items():
            if sector.lower() in key.lower() or key.lower() in sector.lower():
                queries.append((kw_list[0], "sector"))
                break
        else:
            queries.append((f"{sector} sector india stocks", "sector"))
    return queries


# ---------------------------------------------------------------------------
# Main fetch orchestrator
# ---------------------------------------------------------------------------
async def fetch_all_news(
    fund_names: list[str] | None = None,
    sectors: list[str] | None = None,
    max_per_source: int = 5,
) -> list[NewsItem]:
    """
    Fetch news from all sources for funds, sectors, and macro topics.
    Returns deduplicated list of NewsItem.
    """
    tasks = []

    # Fund-level queries (highest priority — these are specific to user's portfolio)
    if fund_names:
        for query, cat in _build_fund_queries(fund_names):
            tasks.append(_fetch_google_news(query, cat, max_per_source))

    # Sector queries from user's actual portfolio sectors
    if sectors:
        for query, cat in _build_sector_queries(sectors):
            tasks.append(_fetch_google_news(query, cat, max_per_source))

    # Macro queries — only the most important ones
    for q in _MACRO_QUERIES[:3]:
        tasks.append(_fetch_google_news(q, "macro", 4))

    # Forward-risk topics are shown as event context, not return predictions.
    for query, category in _FORWARD_RISK_QUERIES:
        tasks.append(_fetch_google_news(query, category, 4))

    # Equity & debt — only if user has equity/debt funds
    for q in _EQUITY_QUERIES[:1]:
        tasks.append(_fetch_google_news(q, "equity", 4))
    for q in _DEBT_QUERIES[:1]:
        tasks.append(_fetch_google_news(q, "debt", 4))

    # MoneyControl mutual fund specific
    tasks.append(_fetch_moneycontrol_news("mutual-funds", "fund", max_per_source))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_items: list[NewsItem] = []
    for result in results:
        if isinstance(result, list):
            all_items.extend(result)
        elif isinstance(result, Exception):
            logger.warning("News fetch task failed: %s", result)

    # Deduplicate by title similarity
    seen_titles: set[str] = set()
    unique: list[NewsItem] = []
    for item in all_items:
        norm = re.sub(r"\s+", " ", item.title.lower().strip())[:60]
        if norm not in seen_titles and item.title.strip():
            seen_titles.add(norm)
            unique.append(item)

    # Sort by date (newest first)
    unique.sort(key=lambda x: x.published or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    logger.info("Fetched %d unique news items from %d raw results", len(unique), len(all_items))
    return unique
