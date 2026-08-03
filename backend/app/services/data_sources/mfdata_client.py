"""Client for mfdata.in — free Indian mutual fund API with risk metrics.

Provides clean JSON data by AMFI code (exact match, no fuzzy search).
Covers 14,000+ schemes with Sharpe, StdDev, Beta, Alpha, ER, AUM.
Docs: https://mfdata.in/docs
"""

import logging
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BASE_URL = "https://mfdata.in/api/v1"


class MFDataClient:
    """Async client for mfdata.in REST API."""

    def __init__(self) -> None:
        settings = get_settings()
        self._timeout = httpx.Timeout(15.0)
        self._headers = {"User-Agent": settings.USER_AGENT, "Accept": "application/json"}
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=BASE_URL,
                headers=self._headers,
                timeout=self._timeout,
                limits=httpx.Limits(max_connections=5, max_keepalive_connections=3),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def get_scheme(self, amfi_code: str) -> dict[str, Any] | None:
        """Fetch full scheme data by AMFI code.

        Returns dict with keys: name, nav, expense_ratio, aum, category,
        ratios (sharpe, std_dev, beta, sortino, alpha), etc.
        Returns None if scheme not found.
        """
        try:
            client = self._get_client()
            resp = await client.get(f"/schemes/{amfi_code}")
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") != "success" or not data.get("data"):
                return None
            return data["data"]
        except httpx.TimeoutException:
            logger.warning("mfdata.in timeout for %s", amfi_code)
            return None
        except Exception as e:
            logger.warning("mfdata.in error for %s: %s", amfi_code, e)
            return None

    async def get_risk_metrics(self, amfi_code: str) -> dict[str, float | None]:
        """Extract risk metrics from mfdata.in scheme data.

        Returns dict with: sharpe_ratio, std_deviation, beta, sortino_ratio,
        alpha, expense_ratio, aum_cr.
        """
        scheme = await self.get_scheme(amfi_code)
        if not scheme:
            return {}

        result: dict[str, float | str | None] = {}

        # Risk label (SEBI Risk-o-meter)
        if scheme.get("risk_label"):
            result["risk_label"] = scheme["risk_label"]

        # Expense ratio
        if scheme.get("expense_ratio") is not None:
            result["expense_ratio"] = scheme["expense_ratio"]

        # AUM — use only the exact AMFI-code response. Related variants can
        # represent a different Direct/Regular plan or option.
        aum_raw = scheme.get("aum")
        if aum_raw and aum_raw > 0:
            result["aum_cr"] = round(aum_raw / 1e7, 2)  # Convert to crores

        # Risk ratios
        ratios = scheme.get("ratios") or {}
        returns_ratios = ratios.get("returns") or {}
        risk_ratios = ratios.get("risk") or {}

        if returns_ratios.get("sharpe_ratio") is not None:
            result["sharpe_ratio"] = returns_ratios["sharpe_ratio"]
        if returns_ratios.get("jensens_alpha") is not None:
            result["alpha"] = returns_ratios["jensens_alpha"]
        if risk_ratios.get("std_deviation") is not None:
            result["std_deviation"] = risk_ratios["std_deviation"]
        if risk_ratios.get("beta") is not None:
            result["beta"] = risk_ratios["beta"]
        if risk_ratios.get("sortino_ratio") is not None:
            result["sortino_ratio"] = risk_ratios["sortino_ratio"]

        return result
