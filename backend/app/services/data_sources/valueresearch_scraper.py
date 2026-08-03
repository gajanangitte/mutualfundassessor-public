"""
Scraper for Value Research Online (valueresearchonline.com).

Extracts mutual fund ratings, holdings, sector allocation,
and peer comparison data.
"""

import asyncio
import logging
import re
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from app.core.config import get_settings
from app.services.data_sources.scheme_identity import (
    strict_scheme_identity_match,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://www.valueresearchonline.com"
SEARCH_URL = f"{BASE_URL}/funds/newsearch/results/mainpage"
FUND_PAGE_URL = f"{BASE_URL}/funds/fundpage/fund-overview"

# Delay between consecutive HTTP requests (seconds)
REQUEST_DELAY = 1.5


class ValueResearchScraper:
    """Async scraper for Value Research Online mutual fund data."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = settings.REQUEST_TIMEOUT
        self._headers = {
            "User-Agent": settings.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": BASE_URL,
        }

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    async def _get(self, url: str, *, params: dict | None = None) -> httpx.Response:
        """Perform a GET request with configured headers and timeout."""
        async with httpx.AsyncClient(
            headers=self._headers,
            timeout=self._timeout,
            follow_redirects=True,
        ) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response

    @staticmethod
    async def _delay() -> None:
        await asyncio.sleep(REQUEST_DELAY)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def search_fund(self, query: str) -> str | None:
        """Return the Value Research fund page URL for *query*, or ``None``.

        The method hits the VR search page and picks the first result whose
        name closely matches the query string.
        """
        try:
            url = f"{SEARCH_URL}"
            params = {"search_input": query}
            response = await self._get(url, params=params)
            soup = BeautifulSoup(response.text, "lxml")

            # VR search results are typically rendered as links inside the
            # results container.  We try several selectors for resilience.
            links: list[Tag] = []
            for selector in (
                "a.search-result-link",
                "a.fund-name-link",
                ".search-results-list a",
                "table.fund-list a",
                "#defined-list a",
                "a[href*='/funds/fundpage/']",
            ):
                links.extend(soup.select(selector))

            verified_links = []
            seen_hrefs = set()
            for link in links:
                href = link.get("href", "")
                candidate_name = link.get_text(" ", strip=True)
                if (
                    href
                    and href not in seen_hrefs
                    and strict_scheme_identity_match(query, candidate_name)
                ):
                    verified_links.append(link)
                    seen_hrefs.add(href)

            if len(verified_links) != 1:
                logger.warning("search_fund: no result found for query=%r", query)
                return None

            link = verified_links[0]
            href = link.get("href", "")
            if not href:
                return None

            fund_url = href if href.startswith("http") else urljoin(BASE_URL, href)
            return fund_url

        except httpx.HTTPStatusError as exc:
            logger.warning("search_fund HTTP error for %r: %s", query, exc)
            return None
        except Exception:
            logger.warning("search_fund failed for %r", query, exc_info=True)
            return None

    async def scrape_fund_details(self, fund_url_or_name: str) -> dict[str, Any]:
        """Scrape detailed mutual-fund data from Value Research Online.

        *fund_url_or_name* may be a full URL (``https://…``) or a fund name
        that will first be resolved via :meth:`search_fund`.

        Returns a dict with the keys documented in the module docstring.
        Missing data points are returned as ``None``.
        """
        result: dict[str, Any] = {
            "rating": None,
            "risk_grade": None,
            "return_grade": None,
            "category": None,
            "sub_category": None,
            "top_holdings": None,
            "sector_allocation": None,
            "market_cap_allocation": None,
            "peer_comparison": None,
        }

        # Resolve URL if a name was given
        if fund_url_or_name.startswith("http"):
            fund_url = fund_url_or_name
        else:
            fund_url = await self.search_fund(fund_url_or_name)
            if fund_url is None:
                logger.warning("Could not resolve fund URL for %r", fund_url_or_name)
                return result
            await self._delay()

        # Fetch overview page
        try:
            overview_resp = await self._get(fund_url)
        except Exception:
            logger.warning("Failed to fetch fund page: %s", fund_url, exc_info=True)
            return result

        overview_soup = BeautifulSoup(overview_resp.text, "lxml")

        # Parse individual sections — each wrapped in its own try/except so
        # a single parse failure doesn't lose all other data.
        result["rating"] = self._parse_rating(overview_soup)
        result["risk_grade"] = self._parse_grade(overview_soup, "risk")
        result["return_grade"] = self._parse_grade(overview_soup, "return")
        result["category"] = self._parse_category(overview_soup)
        result["sub_category"] = self._parse_sub_category(overview_soup)
        result["top_holdings"] = self._parse_top_holdings(overview_soup)
        result["sector_allocation"] = self._parse_sector_allocation(overview_soup)
        result["market_cap_allocation"] = self._parse_market_cap_allocation(overview_soup)

        # Peer comparison may live on a separate tab/page.
        await self._delay()
        result["peer_comparison"] = await self._fetch_peer_comparison(fund_url, overview_soup)

        return result

    # ------------------------------------------------------------------
    # Private parsers
    # ------------------------------------------------------------------

    def _parse_rating(self, soup: BeautifulSoup) -> int | None:
        """Extract VR star rating (1-5)."""
        try:
            # Multiple possible selectors for rating stars
            for selector in (
                ".fund-rating .star-rating",
                ".vr-rating",
                "[class*='star-icon']",
                ".rating-stars",
                ".fund-header .rating",
            ):
                el = soup.select_one(selector)
                if el is not None:
                    # Rating might be in text, title attr, or count of filled stars
                    title = el.get("title", "") or el.get_text(strip=True)
                    match = re.search(r"(\d)", str(title))
                    if match:
                        rating = int(match.group(1))
                        if 1 <= rating <= 5:
                            return rating

            # Fallback: count filled-star elements
            filled = soup.select(".star-icon.filled, .star.active, .star-filled")
            if filled:
                count = len(filled)
                if 1 <= count <= 5:
                    return count

        except Exception:
            logger.warning("_parse_rating failed", exc_info=True)
        return None

    def _parse_grade(self, soup: BeautifulSoup, grade_type: str) -> str | None:
        """Extract risk or return grade text."""
        valid_grades = {"low", "below average", "average", "above average", "high"}
        try:
            # Look for labelled rows: "Risk Grade" / "Return Grade"
            label_pattern = re.compile(rf"{grade_type}\s*grade", re.I)
            for tag in soup.find_all(string=label_pattern):
                parent = tag.find_parent(["tr", "div", "li", "dl"])
                if parent is None:
                    continue
                # The value is usually in a sibling <td>, <span>, or <dd>
                for val_tag in parent.find_all(["td", "span", "dd", "div"]):
                    text = val_tag.get_text(strip=True).lower()
                    if text in valid_grades:
                        return text.title()

            # Generic selector fallback
            for selector in (
                f".{grade_type}-grade",
                f"[data-{grade_type}-grade]",
            ):
                el = soup.select_one(selector)
                if el:
                    text = el.get_text(strip=True).lower()
                    if text in valid_grades:
                        return text.title()

        except Exception:
            logger.warning("_parse_grade(%s) failed", grade_type, exc_info=True)
        return None

    def _parse_category(self, soup: BeautifulSoup) -> str | None:
        try:
            for selector in (
                ".fund-category",
                ".category-name",
                "[class*='category']",
            ):
                el = soup.select_one(selector)
                if el:
                    text = el.get_text(strip=True)
                    if text:
                        return text

            # Fallback: look for label "Category"
            label = soup.find(string=re.compile(r"^\s*Category\s*$", re.I))
            if label:
                parent = label.find_parent(["tr", "div", "li", "dl"])
                if parent:
                    for val in parent.find_all(["td", "span", "dd", "a"]):
                        text = val.get_text(strip=True)
                        if text and text.lower() != "category":
                            return text
        except Exception:
            logger.warning("_parse_category failed", exc_info=True)
        return None

    def _parse_sub_category(self, soup: BeautifulSoup) -> str | None:
        try:
            label = soup.find(string=re.compile(r"sub[\s-]*category", re.I))
            if label:
                parent = label.find_parent(["tr", "div", "li", "dl"])
                if parent:
                    for val in parent.find_all(["td", "span", "dd", "a"]):
                        text = val.get_text(strip=True)
                        if text and not re.search(r"sub[\s-]*category", text, re.I):
                            return text
        except Exception:
            logger.warning("_parse_sub_category failed", exc_info=True)
        return None

    def _parse_top_holdings(self, soup: BeautifulSoup) -> list[dict[str, Any]] | None:
        """Return list of ``{name, percentage}`` dicts for top holdings."""
        try:
            holdings: list[dict[str, Any]] = []

            # Try table-based layout first
            for selector in (
                "table.top-holdings",
                "table.holdings-table",
                "#holdings-table",
                "[class*='holding'] table",
            ):
                table = soup.select_one(selector)
                if table:
                    for row in table.select("tr")[1:]:  # skip header
                        cols = row.find_all("td")
                        if len(cols) >= 2:
                            name = cols[0].get_text(strip=True)
                            pct = self._parse_pct(cols[-1].get_text(strip=True))
                            if name:
                                holdings.append({"name": name, "percentage": pct})
                    if holdings:
                        return holdings

            # Fallback: div/list-based layout
            holding_section = soup.find(string=re.compile(r"top\s*(stock\s*)?holdings", re.I))
            if holding_section:
                container = holding_section.find_parent(["section", "div"])
                if container:
                    for item in container.select("li, .holding-row, tr"):
                        texts = item.get_text(" ", strip=True)
                        match = re.search(r"(.+?)\s+([\d.]+)\s*%", texts)
                        if match:
                            holdings.append({
                                "name": match.group(1).strip(),
                                "percentage": float(match.group(2)),
                            })
                    if holdings:
                        return holdings

        except Exception:
            logger.warning("_parse_top_holdings failed", exc_info=True)
        return None

    def _parse_sector_allocation(self, soup: BeautifulSoup) -> list[dict[str, Any]] | None:
        """Return list of ``{sector, percentage}`` dicts."""
        try:
            allocations: list[dict[str, Any]] = []

            for selector in (
                "table.sector-allocation",
                "[class*='sector'] table",
                "#sector-table",
            ):
                table = soup.select_one(selector)
                if table:
                    for row in table.select("tr")[1:]:
                        cols = row.find_all("td")
                        if len(cols) >= 2:
                            sector = cols[0].get_text(strip=True)
                            pct = self._parse_pct(cols[-1].get_text(strip=True))
                            if sector:
                                allocations.append({"sector": sector, "percentage": pct})
                    if allocations:
                        return allocations

            # Fallback
            section = soup.find(string=re.compile(r"sector\s*allocation", re.I))
            if section:
                container = section.find_parent(["section", "div"])
                if container:
                    for item in container.select("li, .sector-row, tr"):
                        texts = item.get_text(" ", strip=True)
                        match = re.search(r"(.+?)\s+([\d.]+)\s*%", texts)
                        if match:
                            allocations.append({
                                "sector": match.group(1).strip(),
                                "percentage": float(match.group(2)),
                            })
                    if allocations:
                        return allocations

        except Exception:
            logger.warning("_parse_sector_allocation failed", exc_info=True)
        return None

    def _parse_market_cap_allocation(
        self, soup: BeautifulSoup
    ) -> dict[str, float | None] | None:
        """Return ``{large_cap, mid_cap, small_cap}`` percentages."""
        cap_map: dict[str, float | None] = {
            "large_cap": None,
            "mid_cap": None,
            "small_cap": None,
        }
        try:
            patterns = {
                "large_cap": re.compile(r"large[\s-]*cap", re.I),
                "mid_cap": re.compile(r"mid[\s-]*cap", re.I),
                "small_cap": re.compile(r"small[\s-]*cap", re.I),
            }

            found_any = False
            for key, pattern in patterns.items():
                tag = soup.find(string=pattern)
                if tag is None:
                    continue
                parent = tag.find_parent(["tr", "div", "li", "dl"])
                if parent is None:
                    continue
                text = parent.get_text(" ", strip=True)
                match = re.search(r"([\d.]+)\s*%", text)
                if match:
                    cap_map[key] = float(match.group(1))
                    found_any = True

            return cap_map if found_any else None

        except Exception:
            logger.warning("_parse_market_cap_allocation failed", exc_info=True)
        return None

    async def _fetch_peer_comparison(
        self, fund_url: str, overview_soup: BeautifulSoup
    ) -> list[dict[str, Any]] | None:
        """Attempt to parse peer-comparison data.

        The data may be on the overview page itself or on a separate
        ``/peer-comparison`` sub-page.
        """
        try:
            peers = self._parse_peer_table(overview_soup)
            if peers:
                return peers

            # Try a dedicated peer-comparison page
            peer_url = re.sub(r"/fund-overview/?", "/peer-comparison/", fund_url)
            if peer_url == fund_url:
                peer_url = fund_url.rstrip("/") + "/peer-comparison"

            try:
                resp = await self._get(peer_url)
                peer_soup = BeautifulSoup(resp.text, "lxml")
                return self._parse_peer_table(peer_soup)
            except httpx.HTTPStatusError:
                logger.debug("No peer-comparison page at %s", peer_url)
            except Exception:
                logger.warning("Failed fetching peer page %s", peer_url, exc_info=True)

        except Exception:
            logger.warning("_fetch_peer_comparison failed", exc_info=True)
        return None

    def _parse_peer_table(self, soup: BeautifulSoup) -> list[dict[str, Any]] | None:
        """Parse a peer-comparison table from a soup."""
        try:
            peers: list[dict[str, Any]] = []

            for selector in (
                "table.peer-comparison",
                "table.peer-table",
                "[class*='peer'] table",
                "#peer-comparison-table",
            ):
                table = soup.select_one(selector)
                if table is None:
                    continue

                headers = [th.get_text(strip=True).lower() for th in table.select("th")]
                name_idx = self._col_index(headers, ("fund", "scheme", "name"))
                r1y_idx = self._col_index(headers, ("1y", "1 year", "1yr", "return 1y"))
                r3y_idx = self._col_index(headers, ("3y", "3 year", "3yr", "return 3y"))
                rat_idx = self._col_index(headers, ("rating", "star"))

                for row in table.select("tr")[1:]:
                    cols = row.find_all("td")
                    peer: dict[str, Any] = {
                        "fund_name": self._safe_col(cols, name_idx),
                        "return_1y": self._safe_col_float(cols, r1y_idx),
                        "return_3y": self._safe_col_float(cols, r3y_idx),
                        "rating": self._safe_col_int(cols, rat_idx),
                    }
                    if peer["fund_name"]:
                        peers.append(peer)

                if peers:
                    return peers

        except Exception:
            logger.warning("_parse_peer_table failed", exc_info=True)
        return None

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_pct(text: str) -> float | None:
        """Extract a percentage float from text like ``'12.34%'``."""
        match = re.search(r"([\d.]+)", text)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass
        return None

    @staticmethod
    def _col_index(headers: list[str], candidates: tuple[str, ...]) -> int | None:
        """Return the index of the first header matching any candidate."""
        for idx, h in enumerate(headers):
            for c in candidates:
                if c in h:
                    return idx
        return None

    @staticmethod
    def _safe_col(cols: list[Tag], idx: int | None) -> str | None:
        if idx is not None and idx < len(cols):
            text = cols[idx].get_text(strip=True)
            return text if text else None
        return None

    @staticmethod
    def _safe_col_float(cols: list[Tag], idx: int | None) -> float | None:
        if idx is not None and idx < len(cols):
            text = cols[idx].get_text(strip=True)
            match = re.search(r"-?[\d.]+", text)
            if match:
                try:
                    return float(match.group())
                except ValueError:
                    pass
        return None

    @staticmethod
    def _safe_col_int(cols: list[Tag], idx: int | None) -> int | None:
        if idx is not None and idx < len(cols):
            text = cols[idx].get_text(strip=True)
            match = re.search(r"\d+", text)
            if match:
                try:
                    return int(match.group())
                except ValueError:
                    pass
        return None
