"""Scraper for extracting mutual fund data from MoneyControl."""

import asyncio
import logging
import re
from typing import Any
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup, Tag

from app.core.config import get_settings
from app.services.data_sources.scheme_identity import (
    strict_scheme_identity_match,
)

logger = logging.getLogger(__name__)

_SEARCH_URL = "https://www.moneycontrol.com/mccode/common/autosuggestion_solr.php"
_BASE_URL = "https://www.moneycontrol.com"


class MoneyControlScraper:
    """Async scraper for MoneyControl mutual fund pages."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = settings.REQUEST_TIMEOUT
        self._headers = {
            "User-Agent": settings.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.moneycontrol.com/mutual-funds/",
        }
        self._client: httpx.AsyncClient | None = None

    # -- lifecycle --------------------------------------------------------

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=self._timeout,
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def __aenter__(self) -> "MoneyControlScraper":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    # -- public API -------------------------------------------------------

    async def search_fund(self, query: str) -> list[dict[str, str]]:
        """Search MoneyControl for a mutual fund by name.

        Returns a list of dicts with keys ``name``, ``url``, and ``category``.
        """
        client = await self._get_client()
        results: list[dict[str, str]] = []

        try:
            params = {
                "classic": "true",
                "query": query,
                "type": "2",  # 2 = mutual funds
                "format": "json",
            }
            resp = await client.get(_SEARCH_URL, params=params)
            resp.raise_for_status()

            # Response is JSON array with link_src and pdt_dis_nm fields
            try:
                data = resp.json()
                if isinstance(data, list):
                    for item in data:
                        link = item.get("link_src", "")
                        name = re.sub(r"<[^>]+>", "", item.get("pdt_dis_nm", "")).strip()
                        if link and link.startswith("http") and name and "No Result" not in name:
                            results.append({"name": name, "url": link, "category": ""})
            except Exception:
                # Fallback: parse as semicolon-separated format
                raw = resp.text.strip()
                if raw:
                    for entry in raw.split(";"):
                        parts = entry.split("|")
                        if len(parts) >= 2:
                            fund_name = parts[0].strip()
                            fund_url = parts[1].strip() if parts[1].startswith("http") else ""
                            category = parts[2].strip() if len(parts) > 2 else ""
                            if fund_name:
                                results.append(
                                    {"name": fund_name, "url": fund_url, "category": category}
                                )
        except Exception:
            logger.warning("MoneyControl search failed for query=%s", query, exc_info=True)

        # Fallback: build a search-page URL and scrape results
        if not results:
            results = await self._search_via_page(query)

        return results

    async def scrape_fund_details(self, fund_url_or_name: str) -> dict[str, Any]:
        """Scrape detailed fund information.

        ``fund_url_or_name`` may be a full MoneyControl URL *or* a fund name
        (in which case :meth:`search_fund` is called first).
        """
        url = fund_url_or_name
        if not url.startswith("http"):
            search_results = await self.search_fund(fund_url_or_name)
            verified = [
                result
                for result in search_results
                if result.get("url")
                and strict_scheme_identity_match(
                    fund_url_or_name,
                    result.get("name", ""),
                )
            ]
            verified_urls = {result["url"] for result in verified}
            if len(verified_urls) != 1:
                logger.warning("No URL found for fund: %s", fund_url_or_name)
                return self._empty_result()
            url = verified[0]["url"]

        await asyncio.sleep(0.5)  # polite delay

        client = await self._get_client()
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except Exception:
            logger.warning("Failed to fetch fund page: %s", url, exc_info=True)
            return self._empty_result()

        soup = BeautifulSoup(resp.text, "lxml")

        # MoneyControl is now a Next.js SPA — try extracting __NEXT_DATA__ JSON first
        next_data = self._parse_next_data(soup)
        if next_data:
            return next_data

        result: dict[str, Any] = {
            "expense_ratio": self._parse_expense_ratio(soup),
            "aum_cr": self._parse_aum(soup),
            "returns": self._parse_returns(soup),
            "risk_metrics": self._parse_risk_metrics(soup),
            "fund_manager": self._parse_fund_manager(soup),
            "fund_manager_tenure": self._parse_fund_manager_tenure(soup),
            "portfolio_turnover": self._parse_portfolio_turnover(soup),
            "exit_load": self._parse_exit_load(soup),
            "rating": self._parse_rating(soup),
            "top_holdings": await self._parse_top_holdings(soup, url),
            "sector_allocation": await self._parse_sector_allocation(soup, url),
        }
        return result

    # -- __NEXT_DATA__ parsing (new MC SPA) ---------------------------------

    def _parse_next_data(self, soup: BeautifulSoup) -> dict[str, Any] | None:
        """Extract fund data from Next.js __NEXT_DATA__ script tag."""
        import json as _json
        script = soup.find("script", id="__NEXT_DATA__")
        if not script or not script.string:
            return None

        try:
            data = _json.loads(script.string)
        except Exception:
            return None

        page_data = data.get("props", {}).get("pageProps", {}).get("data", {})
        if not page_data:
            return None

        overview = page_data.get("overview", {})
        performance = page_data.get("performance", {})
        fundamentals = page_data.get("fundamentals", {})
        risk_metrics = page_data.get("riskMatrics", {})
        holdings_data = page_data.get("holdings", [])
        portfolio_data = page_data.get("portfolio", [])

        # Extract expense ratio, AUM from overview or fundamentals
        expense_ratio = None
        aum_cr = None
        fund_manager = None
        tenure = None

        # Try overview planOptionMap for basic data
        plan_map = overview.get("planOptionMap", {})
        for plan_list in plan_map.values():
            for p in (plan_list if isinstance(plan_list, list) else []):
                if p.get("optionName") == "Growth" and p.get("planName") == "Regular":
                    break

        # Parse fundamentals if available (often empty due to lazy load)
        if isinstance(fundamentals, dict):
            expense_ratio = self._to_float(str(fundamentals.get("expenseRatio", "")))
            aum_val = fundamentals.get("aum") or fundamentals.get("fundSize")
            if aum_val:
                aum_cr = self._to_float(str(aum_val).replace(",", ""))
            fund_manager = fundamentals.get("fundManager")
            tenure = fundamentals.get("fundManagerTenure")

        # Parse risk metrics if available
        parsed_risk = {
            "sharpe_ratio": None, "sortino_ratio": None,
            "std_deviation": None, "beta": None, "alpha": None,
        }
        if isinstance(risk_metrics, dict):
            parsed_risk["sharpe_ratio"] = self._to_float(str(risk_metrics.get("sharpeRatio", "")))
            parsed_risk["sortino_ratio"] = self._to_float(str(risk_metrics.get("sortinoRatio", "")))
            parsed_risk["std_deviation"] = self._to_float(str(risk_metrics.get("standardDeviation", "")))
            parsed_risk["beta"] = self._to_float(str(risk_metrics.get("beta", "")))
            parsed_risk["alpha"] = self._to_float(str(risk_metrics.get("alpha", "")))

        # Parse returns from performance
        parsed_returns = {
            "return_1y": None, "return_3y": None,
            "return_5y": None, "return_10y": None,
        }
        if isinstance(performance, dict):
            parsed_returns["return_1y"] = self._to_float(str(performance.get("1Y", "")))
            parsed_returns["return_3y"] = self._to_float(str(performance.get("3Y", "")))
            parsed_returns["return_5y"] = self._to_float(str(performance.get("5Y", "")))
            parsed_returns["return_10y"] = self._to_float(str(performance.get("10Y", "")))
        elif isinstance(performance, list):
            _period_to_key = {
                "1": "return_1y",
                "3": "return_3y",
                "5": "return_5y",
                "10": "return_10y",
            }
            for p in performance:
                period = str(p.get("period", "")).strip()
                val = self._to_float(str(p.get("value", p.get("return", ""))))
                # Extract the leading year count exactly. Substring checks like
                # ("1" in period) wrongly match "10Y" as 1Y and clobber return_1y.
                match = re.match(r"^\s*(\d+)\s*(?:y|yr|year)", period, re.IGNORECASE)
                if match:
                    key = _period_to_key.get(match.group(1))
                    if key:
                        parsed_returns[key] = val

        # Parse holdings
        top_holdings = []
        for h in (holdings_data if isinstance(holdings_data, list) else []):
            name = h.get("name") or h.get("stockName") or h.get("companyName")
            pct = self._to_float(str(h.get("percentage") or h.get("weight") or h.get("allocation") or ""))
            if name and pct and 0 < pct <= 100:
                top_holdings.append({"name": name, "percentage": pct})
            if len(top_holdings) >= 15:
                break

        # Parse sector from portfolio
        sector_allocation = []
        for p in (portfolio_data if isinstance(portfolio_data, list) else []):
            sector = p.get("sector") or p.get("sectorName") or p.get("name")
            pct = self._to_float(str(p.get("percentage") or p.get("weight") or p.get("allocation") or ""))
            if sector and pct and 0 < pct <= 100:
                sector_allocation.append({"sector": sector, "percentage": pct})

        # Only return if we got something useful
        has_data = (expense_ratio is not None or aum_cr is not None or
                    fund_manager is not None or
                    any(v is not None for v in parsed_returns.values()) or
                    any(v is not None for v in parsed_risk.values()) or
                    top_holdings or sector_allocation)

        if not has_data:
            return None

        return {
            "expense_ratio": expense_ratio,
            "aum_cr": aum_cr,
            "returns": parsed_returns,
            "risk_metrics": parsed_risk,
            "fund_manager": fund_manager,
            "fund_manager_tenure": tenure,
            "portfolio_turnover": None,
            "exit_load": None,
            "rating": None,
            "top_holdings": top_holdings,
            "sector_allocation": sector_allocation,
        }

    # -- search fallback --------------------------------------------------

    async def _search_via_page(self, query: str) -> list[dict[str, str]]:
        """Fallback: scrape the HTML search/find-fund page."""
        client = await self._get_client()
        results: list[dict[str, str]] = []

        search_url = (
            f"https://www.moneycontrol.com/mutual-funds/find-fund/?search={quote_plus(query)}"
        )
        try:
            await asyncio.sleep(0.3)
            resp = await client.get(search_url)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "lxml")

            for link in soup.select("a[href*='/mutual-funds/']"):
                href = link.get("href", "")
                name = link.get_text(strip=True)
                if name and "/nav/" not in href and len(name) > 5:
                    full_url = href if href.startswith("http") else _BASE_URL + href
                    results.append({"name": name, "url": full_url, "category": ""})
                if len(results) >= 10:
                    break
        except Exception:
            logger.warning("Fallback search page scrape failed for: %s", query, exc_info=True)

        return results

    # -- individual field parsers -----------------------------------------

    def _parse_expense_ratio(self, soup: BeautifulSoup) -> float | None:
        try:
            for label_el in soup.find_all(string=re.compile(r"Expense\s*Ratio", re.I)):
                parent = self._walk_up(label_el, levels=3)
                value = self._sibling_or_next_value(label_el, parent)
                if value:
                    return self._to_float(value.replace("%", ""))
        except Exception:
            logger.warning("Failed to parse expense_ratio", exc_info=True)
        return None

    def _parse_aum(self, soup: BeautifulSoup) -> float | None:
        try:
            for label_el in soup.find_all(string=re.compile(r"AUM|Fund\s*Size", re.I)):
                parent = self._walk_up(label_el, levels=3)
                value = self._sibling_or_next_value(label_el, parent)
                if value:
                    num = re.search(r"[\d,]+\.?\d*", value.replace(",", ""))
                    if num:
                        return self._to_float(num.group())
        except Exception:
            logger.warning("Failed to parse AUM", exc_info=True)
        return None

    def _parse_returns(self, soup: BeautifulSoup) -> dict[str, float | None]:
        returns: dict[str, float | None] = {
            "return_1y": None,
            "return_3y": None,
            "return_5y": None,
            "return_10y": None,
        }
        try:
            # Strategy 1: look for a returns table/section
            period_map = {
                r"1\s*Y": "return_1y",
                r"3\s*Y": "return_3y",
                r"5\s*Y": "return_5y",
                r"10\s*Y": "return_10y",
            }
            tables = soup.find_all("table")
            for table in tables:
                headers = [th.get_text(strip=True) for th in table.find_all("th")]
                if not any(re.search(r"\d\s*Y", h, re.I) for h in headers):
                    continue
                col_map: dict[int, str] = {}
                for idx, h in enumerate(headers):
                    for pat, key in period_map.items():
                        if re.search(pat, h, re.I):
                            col_map[idx] = key
                rows = table.find_all("tr")
                for row in rows[1:]:
                    cells = row.find_all("td")
                    for idx, key in col_map.items():
                        if idx < len(cells):
                            returns[key] = self._to_float(
                                cells[idx].get_text(strip=True).replace("%", "")
                            )
                    if any(v is not None for v in returns.values()):
                        break
                if any(v is not None for v in returns.values()):
                    break

            # Strategy 2: look for labelled spans/divs
            if all(v is None for v in returns.values()):
                for pat, key in period_map.items():
                    el = soup.find(string=re.compile(pat, re.I))
                    if el:
                        parent = self._walk_up(el, levels=3)
                        val = self._sibling_or_next_value(el, parent)
                        if val:
                            returns[key] = self._to_float(val.replace("%", ""))
        except Exception:
            logger.warning("Failed to parse returns", exc_info=True)
        return returns

    def _parse_risk_metrics(self, soup: BeautifulSoup) -> dict[str, float | None]:
        metrics: dict[str, float | None] = {
            "sharpe_ratio": None,
            "sortino_ratio": None,
            "std_deviation": None,
            "beta": None,
            "alpha": None,
        }
        patterns = {
            r"Sharpe\s*Ratio": "sharpe_ratio",
            r"Sortino\s*Ratio": "sortino_ratio",
            r"Standard\s*Deviation|Std\.?\s*Dev": "std_deviation",
            r"\bBeta\b": "beta",
            r"\bAlpha\b": "alpha",
        }
        try:
            for pat, key in patterns.items():
                for el in soup.find_all(string=re.compile(pat, re.I)):
                    parent = self._walk_up(el, levels=3)
                    val = self._sibling_or_next_value(el, parent)
                    if val and val != "--":
                        metrics[key] = self._to_float(val)
                        break
        except Exception:
            logger.warning("Failed to parse risk_metrics", exc_info=True)
        return metrics

    def _parse_fund_manager(self, soup: BeautifulSoup) -> str | None:
        try:
            for el in soup.find_all(string=re.compile(r"Fund\s*Manager", re.I)):
                parent = self._walk_up(el, levels=3)
                val = self._sibling_or_next_value(el, parent)
                if val and len(val) > 1:
                    return val
            # Fallback: look for a link in a fund-manager section
            fm_section = soup.find("div", class_=re.compile(r"fund.?manager", re.I))
            if fm_section:
                link = fm_section.find("a")
                if link:
                    return link.get_text(strip=True)
        except Exception:
            logger.warning("Failed to parse fund_manager", exc_info=True)
        return None

    def _parse_fund_manager_tenure(self, soup: BeautifulSoup) -> str | None:
        try:
            for el in soup.find_all(string=re.compile(r"Tenure|Since", re.I)):
                parent = self._walk_up(el, levels=3)
                val = self._sibling_or_next_value(el, parent)
                if val and re.search(r"\d", val):
                    return val
        except Exception:
            logger.warning("Failed to parse fund_manager_tenure", exc_info=True)
        return None

    def _parse_portfolio_turnover(self, soup: BeautifulSoup) -> str | None:
        try:
            for el in soup.find_all(string=re.compile(r"Portfolio\s*Turnover|Turnover\s*Ratio", re.I)):
                parent = self._walk_up(el, levels=3)
                val = self._sibling_or_next_value(el, parent)
                if val:
                    return val
        except Exception:
            logger.warning("Failed to parse portfolio_turnover", exc_info=True)
        return None

    def _parse_exit_load(self, soup: BeautifulSoup) -> str | None:
        try:
            for el in soup.find_all(string=re.compile(r"Exit\s*Load", re.I)):
                parent = self._walk_up(el, levels=3)
                val = self._sibling_or_next_value(el, parent)
                if val:
                    return val
        except Exception:
            logger.warning("Failed to parse exit_load", exc_info=True)
        return None

    def _parse_rating(self, soup: BeautifulSoup) -> int | None:
        try:
            # MoneyControl often shows star ratings via filled-star icons
            rating_el = soup.find("div", class_=re.compile(r"rating|stars", re.I))
            if rating_el:
                stars = rating_el.find_all(
                    "i", class_=re.compile(r"star.*filled|active|rated", re.I)
                )
                if stars:
                    return len(stars)
                # Sometimes encoded as text like "4/5" or "4"
                txt = rating_el.get_text(strip=True)
                m = re.search(r"(\d)\s*/?\s*5?", txt)
                if m:
                    return int(m.group(1))

            # Fallback: look for a "Rating" label
            for el in soup.find_all(string=re.compile(r"\bRating\b", re.I)):
                parent = self._walk_up(el, levels=3)
                val = self._sibling_or_next_value(el, parent)
                if val:
                    m = re.search(r"(\d)", val)
                    if m:
                        return int(m.group(1))
        except Exception:
            logger.warning("Failed to parse rating", exc_info=True)
        return None

    # -- holdings / sector (may need sub-page) ----------------------------

    async def _parse_top_holdings(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[dict[str, Any]]:
        holdings: list[dict[str, Any]] = []
        try:
            holdings = self._extract_holdings_from_soup(soup)
            if not holdings:
                # Try the dedicated holdings sub-page
                holdings_url = self._derive_sub_url(base_url, "portfolio-holdings")
                if holdings_url:
                    await asyncio.sleep(0.4)
                    client = await self._get_client()
                    resp = await client.get(holdings_url)
                    if resp.status_code == 200:
                        sub_soup = BeautifulSoup(resp.text, "lxml")
                        holdings = self._extract_holdings_from_soup(sub_soup)
        except Exception:
            logger.warning("Failed to parse top_holdings", exc_info=True)
        return holdings

    def _extract_holdings_from_soup(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        holdings: list[dict[str, Any]] = []
        # Look for a table containing stock names and percentages
        for table in soup.find_all("table"):
            rows = table.find_all("tr")
            for row in rows:
                cells = row.find_all("td")
                if len(cells) >= 2:
                    name = cells[0].get_text(strip=True)
                    pct_text = cells[-1].get_text(strip=True)
                    pct = self._to_float(pct_text.replace("%", ""))
                    if name and pct is not None and 0 < pct <= 100:
                        holdings.append({"name": name, "percentage": pct})
                if len(holdings) >= 15:
                    break
            if holdings:
                break
        return holdings

    async def _parse_sector_allocation(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[dict[str, Any]]:
        sectors: list[dict[str, Any]] = []
        try:
            sectors = self._extract_sectors_from_soup(soup)
            if not sectors:
                sector_url = self._derive_sub_url(base_url, "sector-allocation")
                if sector_url:
                    await asyncio.sleep(0.4)
                    client = await self._get_client()
                    resp = await client.get(sector_url)
                    if resp.status_code == 200:
                        sub_soup = BeautifulSoup(resp.text, "lxml")
                        sectors = self._extract_sectors_from_soup(sub_soup)
        except Exception:
            logger.warning("Failed to parse sector_allocation", exc_info=True)
        return sectors

    def _extract_sectors_from_soup(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        sectors: list[dict[str, Any]] = []
        # Look for a section/table labelled "Sector Allocation" or similar
        section = soup.find(string=re.compile(r"Sector\s*(Allocation|Weightage)", re.I))
        search_root = self._walk_up(section, levels=5) if section else soup

        for table in (search_root or soup).find_all("table"):
            rows = table.find_all("tr")
            for row in rows:
                cells = row.find_all("td")
                if len(cells) >= 2:
                    sector = cells[0].get_text(strip=True)
                    pct = self._to_float(cells[-1].get_text(strip=True).replace("%", ""))
                    if sector and pct is not None and 0 < pct <= 100:
                        sectors.append({"sector": sector, "percentage": pct})
            if sectors:
                break
        return sectors

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def _walk_up(element: Any, levels: int = 3) -> Tag | None:
        """Walk up the DOM tree from *element* by *levels* parents."""
        current = element
        for _ in range(levels):
            if current is None:
                return None
            current = getattr(current, "parent", None)
        return current if isinstance(current, Tag) else None

    @staticmethod
    def _sibling_or_next_value(label_el: Any, container: Tag | None) -> str | None:
        """Try to find the *value* next to a *label* element.

        Looks at the next sibling, the parent's next sibling, and falls back to
        scanning the container for numeric-looking text.
        """
        if label_el is None:
            return None

        # Direct next sibling text
        for sibling in getattr(label_el, "next_siblings", []):
            text = sibling.get_text(strip=True) if isinstance(sibling, Tag) else str(sibling).strip()
            if text and text not in (":", "-", "|", ""):
                return text

        # Parent's next sibling
        parent = getattr(label_el, "parent", None)
        if parent:
            next_el = parent.find_next_sibling()
            if next_el:
                text = next_el.get_text(strip=True)
                if text:
                    return text

        # Scan container children
        if container:
            found_label = False
            for child in container.descendants:
                txt = child.get_text(strip=True) if isinstance(child, Tag) else str(child).strip()
                if not txt:
                    continue
                if found_label and re.search(r"\d", txt):
                    return txt
                if child is label_el or txt == (
                    label_el.get_text(strip=True) if isinstance(label_el, Tag) else str(label_el).strip()
                ):
                    found_label = True

        return None

    @staticmethod
    def _to_float(text: str | None) -> float | None:
        if not text:
            return None
        cleaned = re.sub(r"[^\d.\-]", "", text.strip())
        try:
            return float(cleaned)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _derive_sub_url(base_url: str, section: str) -> str | None:
        """Derive a MoneyControl sub-page URL (e.g. portfolio-holdings)."""
        base_url = base_url.rstrip("/")
        # Typical pattern: .../fund-name/FI1234  ->  .../fund-name/FI1234/portfolio-holdings
        if re.search(r"/[A-Z]{2,}\d+$", base_url):
            return f"{base_url}/{section}"
        return f"{base_url}/{section}"

    @staticmethod
    def _empty_result() -> dict[str, Any]:
        return {
            "expense_ratio": None,
            "aum_cr": None,
            "returns": {
                "return_1y": None,
                "return_3y": None,
                "return_5y": None,
                "return_10y": None,
            },
            "risk_metrics": {
                "sharpe_ratio": None,
                "sortino_ratio": None,
                "std_deviation": None,
                "beta": None,
                "alpha": None,
            },
            "fund_manager": None,
            "fund_manager_tenure": None,
            "portfolio_turnover": None,
            "exit_load": None,
            "rating": None,
            "top_holdings": [],
            "sector_allocation": [],
        }
