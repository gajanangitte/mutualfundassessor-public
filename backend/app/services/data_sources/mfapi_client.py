import logging
from datetime import datetime, timedelta

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BASE_URL = "https://api.mfapi.in"


class MFApiClient:
    """Async client for the MFApi.in REST API (Indian mutual fund data)."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = httpx.Timeout(settings.REQUEST_TIMEOUT)
        self._headers = {"User-Agent": settings.USER_AGENT}
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        """Return a shared persistent client for connection pooling."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=BASE_URL,
                headers=self._headers,
                timeout=self._timeout,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _get(self, path: str, params: dict | None = None) -> dict | list:
        """GET with retry + exponential backoff for transient errors (502, 503, 429)."""
        client = self._get_client()
        retryable_codes = {502, 503, 429, 500}
        max_retries = 3
        for attempt in range(max_retries):
            try:
                response = await client.get(path, params=params)
                if response.status_code in retryable_codes and attempt < max_retries - 1:
                    wait = (2 ** attempt) + 0.5  # 0.5s, 2.5s, 4.5s
                    logger.debug("MFAPI %s returned %d, retrying in %.1fs (attempt %d/%d)",
                                 path, response.status_code, wait, attempt + 1, max_retries)
                    import asyncio
                    await asyncio.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.RequestError:
                if attempt < max_retries - 1:
                    import asyncio
                    await asyncio.sleep(2 ** attempt)
                    continue
                raise
        # Should not reach here, but just in case
        response.raise_for_status()
        return response.json()

    async def get_all_funds(self) -> list[dict]:
        """Return every scheme as ``[{schemeCode, schemeName}, ...]``."""
        try:
            data = await self._get("/mf")
            return [
                {"scheme_code": str(f["schemeCode"]), "scheme_name": f["schemeName"]}
                for f in data
            ]
        except httpx.HTTPStatusError as exc:
            logger.error("Failed to fetch all funds: HTTP %s", exc.response.status_code)
            raise
        except httpx.RequestError as exc:
            logger.error("Network error fetching all funds: %s", exc)
            raise

    async def get_fund_details(self, scheme_code: str) -> dict:
        """Return fund meta + full historical NAV data for *scheme_code*."""
        try:
            data = await self._get(f"/mf/{scheme_code}")
            if data.get("status") != "SUCCESS":
                logger.warning("Unexpected status for scheme %s: %s", scheme_code, data.get("status"))
            return data
        except httpx.HTTPStatusError as exc:
            logger.error("Failed to fetch fund %s: HTTP %s", scheme_code, exc.response.status_code)
            raise
        except httpx.RequestError as exc:
            logger.error("Network error fetching fund %s: %s", scheme_code, exc)
            raise

    async def get_historical_nav(
        self, scheme_code: str, days: int = 365
    ) -> list[dict]:
        """Return NAV entries for the last *days* days, newest first."""
        details = await self.get_fund_details(scheme_code)
        cutoff = datetime.now() - timedelta(days=days)

        nav_list: list[dict] = []
        for entry in details.get("data", []):
            try:
                entry_date = datetime.strptime(entry["date"], "%d-%m-%Y")
            except (ValueError, KeyError):
                continue
            if entry_date < cutoff:
                break
            nav_list.append({"date": entry["date"], "nav": float(entry["nav"])})

        return nav_list

    async def search_funds(self, query: str) -> list[dict]:
        """Search funds by name via ``/mf/search?q=<query>``."""
        try:
            data = await self._get("/mf/search", params={"q": query})
            return [
                {"scheme_code": str(f["schemeCode"]), "scheme_name": f["schemeName"]}
                for f in data
            ]
        except httpx.HTTPStatusError as exc:
            logger.error("Search failed for '%s': HTTP %s", query, exc.response.status_code)
            raise
        except httpx.RequestError as exc:
            logger.error("Network error searching for '%s': %s", query, exc)
            raise
