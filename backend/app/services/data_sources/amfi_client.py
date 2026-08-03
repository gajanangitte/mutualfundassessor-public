import logging
from datetime import datetime

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"


def _parse_nav_text(text: str) -> list[dict]:
    """Parse the AMFI NAV text format into a list of fund dicts.

    Format:
    - Lines with no semicolons are either AMC names (first such line after a
      blank line or start) or category/sub-category headers.
    - Blank lines separate sections.
    - Data rows are semicolon-delimited:
      Scheme Code;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;
      Scheme Name;Net Asset Value;Date
    """
    funds: list[dict] = []
    current_amc = ""
    current_category = ""

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        if ";" not in line:
            # Header row label – skip it
            if line.startswith("Scheme Code"):
                continue
            # Lines ending with common AMC suffixes are AMC names;
            # otherwise treat as category header.
            if (
                "Mutual Fund" in line
                or "mutual fund" in line.lower()
            ):
                current_amc = line
            else:
                current_category = line
            continue

        parts = line.split(";")
        if len(parts) < 6:
            continue

        scheme_code = parts[0].strip()
        if not scheme_code.isdigit():
            # column header row that slipped through
            continue

        scheme_name = parts[3].strip()
        nav_raw = parts[4].strip()
        nav_date_raw = parts[5].strip()

        try:
            nav = float(nav_raw)
        except (ValueError, TypeError):
            nav = None

        nav_date: str | None = None
        if nav_date_raw:
            for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    nav_date = datetime.strptime(nav_date_raw, fmt).strftime(
                        "%Y-%m-%d"
                    )
                    break
                except ValueError:
                    continue
            if nav_date is None:
                nav_date = nav_date_raw

        funds.append(
            {
                "scheme_code": scheme_code,
                "isin_payout": parts[1].strip() or None,
                "isin_reinvestment": parts[2].strip() or None,
                "scheme_name": scheme_name,
                "nav": nav,
                "nav_date": nav_date,
                "amc": current_amc,
                "category": current_category,
            }
        )

    return funds


class AMFIClient:
    """Async client for the AMFI India NAV data feed."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = settings.REQUEST_TIMEOUT
        self._headers = {"User-Agent": settings.USER_AGENT}

    async def _fetch_raw(self) -> str:
        """Download the raw NAV text file from AMFI."""
        async with httpx.AsyncClient(
            timeout=self._timeout, headers=self._headers, follow_redirects=True
        ) as client:
            response = await client.get(AMFI_NAV_URL)
            response.raise_for_status()
            return response.text

    async def fetch_all_funds(self) -> list[dict]:
        """Fetch and parse the full mutual fund list from AMFI.

        Returns a list of dicts with keys: scheme_code, scheme_name, nav,
        nav_date, amc, category (plus isin_payout, isin_reinvestment).
        """
        try:
            raw = await self._fetch_raw()
            funds = _parse_nav_text(raw)
            if not funds:
                logger.warning("AMFI returned 0 funds — possible API issue, returning empty list")
            logger.info("Fetched %d funds from AMFI", len(funds))
            return funds
        except httpx.HTTPStatusError as exc:
            logger.error("AMFI API HTTP error: %s", exc.response.status_code)
            raise
        except httpx.RequestError as exc:
            logger.error("AMFI API request failed: %s", exc)
            raise

    async def fetch_nav(self, scheme_code: str) -> dict | None:
        """Return the latest NAV entry for a given scheme code, or None."""
        funds = await self.fetch_all_funds()
        for fund in funds:
            if fund["scheme_code"] == str(scheme_code):
                return fund
        logger.warning("Scheme code %s not found", scheme_code)
        return None

    async def search_funds(self, query: str) -> list[dict]:
        """Search funds whose scheme name contains *query* (case-insensitive)."""
        funds = await self.fetch_all_funds()
        query_lower = query.lower()
        return [f for f in funds if query_lower in f["scheme_name"].lower()]
