"""Scraper for extracting mutual fund holdings, sectors, and market cap from ETMoney.

ETMoney (etmoney.com) provides server-side-rendered fund detail pages with
top holdings, sector allocation, market cap distribution, expense ratio,
and risk metrics — all embedded in the initial HTML response.

Strategy:
1. Download the sitemap (mf-schemes-sitemap.xml) to build a slug→URL index.
2. Fuzzy-match fund names to find the correct ETMoney URL.
3. Parse the SSR HTML for structured portfolio data.
"""

import asyncio
import logging
import re
from difflib import SequenceMatcher
from typing import Any

import httpx
from defusedxml.ElementTree import fromstring as safe_xml_parse
from bs4 import BeautifulSoup

from app.core.config import get_settings
from app.services.data_sources.scheme_identity import (
    strict_scheme_identity_match,
)

logger = logging.getLogger(__name__)

_SITEMAP_URL = "https://www.etmoney.com/mf-schemes-sitemap.xml"
_BASE_URL = "https://www.etmoney.com"


def _slugify(name: str) -> str:
    """Convert a fund name to a slug for matching against ETMoney URLs."""
    s = name.lower()
    # Remove common suffixes/noise
    s = re.sub(r"\s*-\s*(regular|direct)\s*(plan)?\s*(growth|dividend|idcw).*$", "", s, flags=re.I)
    s = re.sub(r"\s+fund\s*$", "", s, flags=re.I)
    # Replace non-alnum with hyphens
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


class ETMoneyScraper:
    """Async scraper for ETMoney mutual fund pages."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = settings.REQUEST_TIMEOUT
        self._headers = {
            "User-Agent": settings.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        # Cache: list of (slug, full_url)
        self._sitemap: list[tuple[str, str]] | None = None
        self._sitemap_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def scrape_fund_details(self, scheme_name: str) -> dict[str, Any] | None:
        """Scrape holdings, sectors, market cap, expense ratio, etc. for a fund.

        Returns a dict with keys: top_holdings, sector_allocation,
        market_cap_allocation, expense_ratio, aum_cr, risk_metrics, fund_manager.
        Returns None if the fund is not found or data can't be parsed.
        """
        url = await self._find_fund_url(scheme_name)
        if not url:
            logger.info("ETMoney: no URL found for %r", scheme_name)
            return None

        html = await self._fetch(url)
        if not html:
            return None

        return self._parse_fund_page(html)

    # ------------------------------------------------------------------
    # Sitemap & URL matching
    # ------------------------------------------------------------------

    async def _load_sitemap(self) -> list[tuple[str, str]]:
        """Download and parse the ETMoney mutual fund sitemap."""
        async with self._sitemap_lock:
            if self._sitemap is not None:
                return self._sitemap

            logger.info("ETMoney: downloading sitemap from %s", _SITEMAP_URL)
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout, headers=self._headers, follow_redirects=True
                ) as client:
                    resp = await client.get(_SITEMAP_URL)
                    resp.raise_for_status()
            except Exception:
                logger.warning("ETMoney: failed to download sitemap", exc_info=True)
                self._sitemap = []
                return self._sitemap

            entries: list[tuple[str, str]] = []
            try:
                root = safe_xml_parse(resp.text)
                ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
                for url_el in root.findall("sm:url", ns):
                    loc = url_el.findtext("sm:loc", namespaces=ns)
                    if loc and "/mutual-funds/" in loc:
                        # Extract slug from URL: /mutual-funds/{slug}/{id}
                        parts = loc.rstrip("/").split("/")
                        if len(parts) >= 2:
                            slug = parts[-2]  # e.g. "sbi-small-cap-fund-direct-growth"
                            entries.append((slug, loc))
            except Exception:
                logger.warning("ETMoney: failed to parse sitemap XML", exc_info=True)

            self._sitemap = entries
            logger.info("ETMoney: loaded %d fund URLs from sitemap", len(entries))
            return self._sitemap

    async def _find_fund_url(self, scheme_name: str) -> str | None:
        """Find the best matching ETMoney URL for a given scheme name."""
        sitemap = await self._load_sitemap()
        if not sitemap:
            return None

        # Build a search slug from the scheme name
        search_slug = _slugify(scheme_name)

        # Also build keyword tokens for matching
        search_tokens = set(search_slug.split("-"))
        # Remove very common noise words
        search_tokens -= {"fund", "plan", "growth", "direct", "regular", "option", "the", "of"}

        best_score = 0.0
        best_url = None

        for slug, url in sitemap:
            if not strict_scheme_identity_match(
                scheme_name,
                slug.replace("-", " "),
            ):
                continue
            # Quick token overlap check first (fast filter)
            slug_tokens = set(slug.split("-"))
            slug_tokens -= {"fund", "plan", "growth", "direct", "regular", "option"}
            overlap = len(search_tokens & slug_tokens)
            if overlap < min(2, len(search_tokens)):
                continue

            # Detailed similarity
            score = _similarity(search_slug, slug)
            # Boost if direct-plan funds match direct-plan URLs
            if "direct" in scheme_name.lower() and "direct" in slug:
                score += 0.05
            elif "regular" in scheme_name.lower() and "direct" not in slug:
                score += 0.02

            if score > best_score:
                best_score = score
                best_url = url

        if best_score >= 0.45:
            logger.info("ETMoney: matched %r → %s (score=%.2f)", scheme_name, best_url, best_score)
            return best_url

        logger.info("ETMoney: no good match for %r (best=%.2f)", scheme_name, best_score)
        return None

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    async def _fetch(self, url: str) -> str | None:
        """Fetch a URL and return the HTML text."""
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, headers=self._headers, follow_redirects=True
            ) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                return resp.text
        except Exception:
            logger.warning("ETMoney: failed to fetch %s", url, exc_info=True)
            return None

    # ------------------------------------------------------------------
    # HTML Parsing
    # ------------------------------------------------------------------

    def _parse_fund_page(self, html: str) -> dict[str, Any]:
        """Extract structured data from an ETMoney fund detail page."""
        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text("\n", strip=True)

        result: dict[str, Any] = {
            "top_holdings": self._parse_holdings(text),
            "sector_allocation": self._parse_sectors(text),
            "market_cap_allocation": self._parse_market_cap(text),
            "expense_ratio": self._parse_expense_ratio(text),
            "aum_cr": self._parse_aum(text),
            "risk_metrics": self._parse_risk_metrics(text),
            "fund_manager": self._parse_fund_manager(text),
            "exit_load": self._parse_exit_load(text),
        }
        return result

    def _parse_holdings(self, text: str) -> list[dict] | None:
        """Parse top stock holdings from page text.

        ETMoney shows holdings in two places:
        1. Brief section: "Top holdings\nName\nX.XX%\n..."
        2. Extended section: "top stock holdings of...\nCompany\nPercentage of Portfolio\nName\nX.XX%\n..."

        We prefer the extended section (more entries).
        """
        # Try extended section first
        extended = self._parse_holdings_section(text, r"top\s+stock\s+holdings")
        if extended and len(extended) > 0:
            return extended

        # Fall back to brief section
        brief = self._parse_holdings_section(text, r"^top\s+holdings$")
        return brief if brief else None

    def _parse_holdings_section(self, text: str, start_pattern: str) -> list[dict]:
        """Parse a holdings section starting from the given pattern."""
        holdings = []
        lines = text.split("\n")
        in_holdings = False
        current_name = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            if re.search(start_pattern, line, re.I):
                in_holdings = True
                continue

            if in_holdings:
                # End markers
                if re.search(
                    r"(top\s+sectors|credit\s+quality|allocation\s+by|top\s+debt|other\s+holdings|"
                    r"bifurcation|fund\s+name|detailed\s+portfolio|what\s+are\s+the\s+top\s+sectors|"
                    r"what\s+is\s+risk|how\s+do\s+i\s+invest)", line, re.I
                ):
                    break

                # Skip headers
                if re.match(r"^(company|percentage|stock|holding|of portfolio)", line, re.I):
                    continue
                # Skip intro text
                if re.search(r"invested.*majority|following companies", line, re.I):
                    continue

                # Check if this is a percentage line
                pct_match = re.match(r"^([\d.]+)\s*%$", line)
                if pct_match and current_name:
                    holdings.append({
                        "name": current_name,
                        "percentage": float(pct_match.group(1)),
                    })
                    current_name = None
                    continue

                # Check if line has "Name X.XX%" on same line
                inline_match = re.match(r"^(.+?)\s+([\d.]+)\s*%$", line)
                if inline_match:
                    holdings.append({
                        "name": inline_match.group(1).strip(),
                        "percentage": float(inline_match.group(2)),
                    })
                    continue

                # Otherwise it's a company name
                if not re.match(r"^[\d.]+$", line):
                    current_name = line

        return holdings

    def _parse_sectors(self, text: str) -> list[dict] | None:
        """Parse sector allocation from page text.

        ETMoney shows sectors in two places:
        1. Brief: "Top sectors\nFinancial\n18.49%\n..."
        2. Extended: "top sectors ... invested in?\n...\nSector\nPercentage of Portfolio\nFinancial\n18.49%\n..."
        """
        # Try extended section first
        extended = self._parse_sectors_section(text, r"top\s+sectors.*invested\s+in")
        if extended and len(extended) > 0:
            return extended

        # Fall back to brief section
        brief = self._parse_sectors_section(text, r"^top\s+sectors$")
        return brief if brief else None

    def _parse_sectors_section(self, text: str, start_pattern: str) -> list[dict]:
        """Parse a sectors section starting from the given pattern."""
        sectors = []
        lines = text.split("\n")
        in_sectors = False
        current_name = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            if re.search(start_pattern, line, re.I):
                in_sectors = True
                continue

            if in_sectors:
                # End markers
                if re.search(
                    r"^(credit\s+quality|top\s+debt|allocation\s+by|other\s+holdings|"
                    r"bifurcation|fund\s+name|detailed\s+portfolio|what\s+is\s+risk|"
                    r"how\s+do\s+i\s+invest|what\s+are\s+the\s+top\s+stock)", line, re.I
                ):
                    break

                # Check if this is a percentage line
                pct_match = re.match(r"^([\d.]+)\s*%$", line)
                if pct_match and current_name:
                    sectors.append({
                        "sector": current_name,
                        "percentage": float(pct_match.group(1)),
                    })
                    current_name = None
                    continue

                # Check if line has "Name X.XX%" on same line
                inline_match = re.match(r"^(.+?)\s+([\d.]+)\s*%$", line)
                if inline_match:
                    sectors.append({
                        "sector": inline_match.group(1).strip(),
                        "percentage": float(inline_match.group(2)),
                    })
                    continue

                # Skip header-like lines and intro text
                if re.match(r"^(sector|percentage|weight|of portfolio)$", line, re.I):
                    continue
                if re.search(r"primarily invested|following sectors", line, re.I):
                    continue

                # Otherwise it's a sector name
                current_name = line

        return sectors

    def _parse_market_cap(self, text: str) -> dict | None:
        """Parse market cap allocation: 'Large Cap X%', 'Mid Cap Y%', 'Small Cap Z%'."""
        caps = {}

        # ETMoney shows: "Large Cap 21.89%\nMid Cap 5.8%\nSmall Cap 88.32%"
        for m in re.finditer(r"(large\s*cap|mid\s*cap|small\s*cap|other\s*cap)\s+([\d.]+)\s*%", text, re.I):
            label = m.group(1).lower().replace(" ", "_").replace("cap", "cap")
            # Normalize: "large cap" → "large_cap"
            label = re.sub(r"\s+", "_", label.strip())
            value = float(m.group(2))
            if value > 0:
                caps[label] = value

        return caps if caps else None

    def _parse_expense_ratio(self, text: str) -> float | None:
        """Extract expense ratio percentage."""
        m = re.search(r"expense\s+ratio\s*\n?\s*([\d.]+)\s*%", text, re.I)
        return float(m.group(1)) if m else None

    def _parse_aum(self, text: str) -> float | None:
        """Extract AUM in crores."""
        m = re.search(r"(?:AUM|fund\s+size)\s*(?:\(.*?\))?\s*\n?\s*₹?\s*([\d,]+)\s*Cr", text, re.I)
        if m:
            return float(m.group(1).replace(",", ""))
        return None

    def _parse_risk_metrics(self, text: str) -> dict | None:
        """Extract risk metrics: Sharpe, Sortino, Std Deviation, Beta, Alpha."""
        metrics: dict[str, float] = {}

        for label, key in [
            (r"sharpe", "sharpe_ratio"),
            (r"sortino", "sortino_ratio"),
            (r"standard?\s*deviation|std\.?\s*deviation", "std_deviation"),
            (r"beta", "beta"),
            (r"alpha", "alpha"),
        ]:
            # Pattern: "Label\nX.XX vs. Y.YY" or "Label X.XX"
            m = re.search(
                rf"{label}\s*\n\s*(-?[\d.]+)",
                text, re.I,
            )
            if m and m.group(1):
                try:
                    metrics[key] = float(m.group(1))
                except (ValueError, TypeError):
                    pass

        return metrics if metrics else None

    def _parse_fund_manager(self, text: str) -> str | None:
        """Extract fund manager name from the 'Fund managers' section."""
        m = re.search(r"fund\s+managers?\s*\n\s*(?:Mr\.|Ms\.|Mrs\.)?\s*(\w[\w\s]*?)(?:\s+is\b|\n)", text, re.I)
        if m:
            name = m.group(1).strip()
            if len(name) > 2:
                return name
        return None

    def _parse_exit_load(self, text: str) -> str | None:
        """Extract exit load info."""
        m = re.search(r"exit\s+load\s*\n?\s*([\d.]+\s*%)", text, re.I)
        return m.group(1).strip() if m else None
