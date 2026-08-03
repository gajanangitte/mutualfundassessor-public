"""Unified data aggregator that merges data from all 4 sources into FundCache."""

import asyncio
import logging
import random
import re
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import FundCache, PortfolioHolding
from app.services.data_sources.amfi_client import AMFIClient
from app.services.data_sources.etmoney_scraper import ETMoneyScraper
from app.services.data_sources.mfapi_client import MFApiClient
from app.services.data_sources.mfdata_client import MFDataClient
from app.services.data_sources.moneycontrol_scraper import MoneyControlScraper
from app.services.data_sources.valueresearch_scraper import ValueResearchScraper

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Per-source circuit breaker: closed → open (after 3 fails) → half-open."""

    FAILURE_THRESHOLD = 3
    RECOVERY_TIMEOUT = 60  # seconds

    def __init__(self, name: str) -> None:
        self.name = name
        self.failure_count = 0
        self.last_failure_time: float = 0.0
        self.state: str = "closed"  # closed | open | half_open

    def can_request(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if time.monotonic() - self.last_failure_time >= self.RECOVERY_TIMEOUT:
                self.state = "half_open"
                logger.info("CircuitBreaker[%s]: half-open, allowing test request", self.name)
                return True
            return False
        # half_open — allow one test request
        return True

    def record_success(self) -> None:
        if self.state == "half_open":
            logger.info("CircuitBreaker[%s]: test succeeded, closing circuit", self.name)
        self.failure_count = 0
        self.state = "closed"

    def record_failure(self) -> None:
        self.failure_count += 1
        self.last_failure_time = time.monotonic()
        if self.state == "half_open":
            self.state = "open"
            logger.warning("CircuitBreaker[%s]: half-open test failed, reopening", self.name)
        elif self.failure_count >= self.FAILURE_THRESHOLD:
            self.state = "open"
            logger.warning("CircuitBreaker[%s]: %d consecutive failures, opening circuit", self.name, self.failure_count)


async def _retry_fetch(coro_fn, max_retries=2, base_delay=1.0):
    """Retry an async function with exponential backoff."""
    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            return await coro_fn()
        except Exception as e:
            last_exc = e
            if attempt < max_retries:
                delay = base_delay * (2 ** attempt) + random.uniform(0, 0.5)
                logger.warning(f"Fetch attempt {attempt+1} failed: {e}, retrying in {delay:.1f}s")
                await asyncio.sleep(delay)
    logger.error(f"All {max_retries+1} fetch attempts failed: {last_exc}")
    return None


class DataAggregator:
    """Fetches mutual-fund data from AMFI, MFApi, MoneyControl and
    Value Research, merges it, and persists the result in :class:`FundCache`."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._amfi = AMFIClient()
        self._mfapi = MFApiClient()
        self._mfdata = MFDataClient()
        self._mc = MoneyControlScraper()
        self._vr = ValueResearchScraper()
        self._etm = ETMoneyScraper()
        self._breakers = {
            "amfi": CircuitBreaker("AMFI"),
            "mfapi": CircuitBreaker("MFApi"),
            "mfdata": CircuitBreaker("MFData"),
            "moneycontrol": CircuitBreaker("MoneyControl"),
            "valueresearch": CircuitBreaker("ValueResearch"),
            "etmoney": CircuitBreaker("ETMoney"),
        }

    async def _guarded_fetch(self, source: str, coro_fn):
        """Run a fetch through its circuit breaker, with retries."""
        cb = self._breakers[source]
        if not cb.can_request():
            logger.debug("CircuitBreaker[%s]: open — skipping request", cb.name)
            return None
        result = await _retry_fetch(coro_fn)
        if result is not None:
            cb.record_success()
        else:
            cb.record_failure()
        return result

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def refresh_fund(
        self, scheme_code: str, scheme_name: str | None = None,
        force: bool = False, max_age_hours: int = 24,
        lightweight: bool = False,
        include_verified_scrapers: bool = True,
    ) -> FundCache:
        """Fetch data from all sources for a single fund and upsert into FundCache.

        Args:
            force: If True, always re-fetch. If False, skip if data is fresh.
            max_age_hours: Consider data fresh if refreshed within this many hours.
            lightweight: If True, only use AMFI + MFApi (skip scrapers). Faster, fewer errors.
        """
        # ── STALENESS CHECK: skip if data is fresh enough ──
        existing = await self.db.execute(
            select(FundCache).where(FundCache.scheme_code == scheme_code)
        )
        cached = existing.scalar_one_or_none()
        if cached and cached.last_refreshed:
            age_hours = (datetime.utcnow() - cached.last_refreshed).total_seconds() / 3600
            # Even with force=True, never re-fetch within 5 minutes (prevents stampede)
            if force and age_hours < (5 / 60) and cached.latest_nav is not None:
                return cached
            missing_exact_metadata = (
                cached.return_1y is None
                or cached.historical_nav is None
                or cached.sharpe_ratio is None
            )
            metadata_attempt_age_hours = (
                (datetime.utcnow() - cached.metadata_attempted_at).total_seconds()
                / 3600
                if cached.metadata_attempted_at
                else float("inf")
            )
            missing_metadata_retry_due = (
                missing_exact_metadata
                and metadata_attempt_age_hours >= min(max_age_hours, 6)
            )
            if (
                not force
                and age_hours < max_age_hours
                and cached.latest_nav is not None
                and not missing_metadata_retry_due
            ):
                return cached  # Fresh enough, no API calls needed

        sources_ok: list[str] = []

        # 1. AMFI — basic NAV + AMC + category
        amfi_data = await self._guarded_fetch("amfi", lambda: self._fetch_amfi(scheme_code))
        if amfi_data:
            sources_ok.append("amfi")
            scheme_name = scheme_name or amfi_data.get("scheme_name")

        # 2. MFApi — metadata + historical NAV
        mfapi_data = await self._guarded_fetch("mfapi", lambda: self._fetch_mfapi(scheme_code))
        if mfapi_data:
            sources_ok.append("mfapi")
            scheme_name = scheme_name or mfapi_data.get("scheme_name")

        if not scheme_name:
            scheme_name = scheme_code  # last-resort fallback

        # 3-5: Scrapers (skip in lightweight mode — used for bulk seeding)
        mc_data = {}
        vr_data = {}
        etm_data = {}
        mfdata_data = {}
        if not lightweight:
            # 3. mfdata.in — PRIMARY for risk metrics (clean API, exact AMFI code match)
            mfdata_data = await self._guarded_fetch("mfdata", lambda: self._fetch_mfdata(scheme_code))
            if mfdata_data:
                sources_ok.append("mfdata")

            if include_verified_scrapers:
                # These sources resolve by name and reject any fund, plan, or
                # option identity mismatch before returning data.
                mc_data = await self._guarded_fetch("moneycontrol", lambda sc=scheme_name: self._fetch_moneycontrol(sc))
                if mc_data:
                    sources_ok.append("moneycontrol_verified")

                vr_data = await self._guarded_fetch("valueresearch", lambda sc=scheme_name: self._fetch_valueresearch(sc))
                if vr_data:
                    sources_ok.append("valueresearch_verified")

                etm_data = await self._guarded_fetch("etmoney", lambda sc=scheme_name: self._fetch_etmoney(sc))
                if etm_data:
                    sources_ok.append("etmoney_verified")

        # Merge all data into a single dict of FundCache column values
        merged = self._merge(
            scheme_code, scheme_name, amfi_data, mfapi_data, mc_data, vr_data, sources_ok,
            etm=etm_data, mfdata=mfdata_data,
        )

        # Upsert
        fund = await self._upsert(scheme_code, merged)
        return fund

    async def refresh_all_portfolio_funds(self) -> dict:
        """Refresh cached data for ALL users' portfolio funds.

        Only re-fetches funds where data is older than 12 hours.
        Returns summary of refresh results.
        """
        # Get all unique scheme codes across all users' portfolios
        result = await self.db.execute(
            select(PortfolioHolding.scheme_code, PortfolioHolding.scheme_name)
            .distinct()
        )
        holdings = result.all()

        refreshed = 0
        skipped = 0
        errors = 0
        unique_codes = set()
        for code, name in holdings:
            if code in unique_codes:
                continue
            unique_codes.add(code)
            try:
                fund = await self.refresh_fund(
                    code, name,
                    max_age_hours=6,  # Refresh if >6 hours old (catches overnight + intraday)
                )
                if fund:
                    refreshed += 1
                else:
                    skipped += 1
            except Exception:
                errors += 1
                logger.error("Failed to refresh fund %s (%s)", code, name, exc_info=True)

        summary = {"refreshed": refreshed, "skipped": skipped, "errors": errors, "total": len(unique_codes)}
        logger.info("Portfolio refresh: %d refreshed, %d skipped, %d errors out of %d unique funds",
                     refreshed, skipped, errors, len(unique_codes))
        return summary

    async def search_funds(self, query: str) -> list[dict]:
        """Search across MFApi and the local FundCache."""
        api_results: list[dict] = []
        try:
            api_results = await self._mfapi.search_funds(query)
        except Exception:
            logger.warning("MFApi search failed for %r", query, exc_info=True)

        # Also search cached funds
        safe_query = query.replace('%', r'\%').replace('_', r'\_')
        result = await self.db.execute(
            select(FundCache).where(
                FundCache.scheme_name.ilike(f"%{safe_query}%", escape='\\')
                | FundCache.scheme_code.ilike(f"%{safe_query}%", escape='\\')
            ).limit(20)
        )
        cached = result.scalars().all()
        cached_codes = {f.scheme_code for f in cached}

        combined: list[dict] = []
        for f in cached:
            combined.append({
                "scheme_code": f.scheme_code,
                "scheme_name": f.scheme_name,
                "source": "cache",
                "latest_nav": f.latest_nav,
                "category": f.category,
            })

        # Auto-cache uncached MFApi results (lightweight — AMFI+MFApi only)
        for item in api_results:
            if item["scheme_code"] not in cached_codes:
                combined.append({
                    "scheme_code": item["scheme_code"],
                    "scheme_name": item["scheme_name"],
                    "source": "mfapi",
                    "latest_nav": None,
                    "category": None,
                })
                # Background cache: save basic fund data so it's available next time
                try:
                    await self.refresh_fund(
                        item["scheme_code"], item.get("scheme_name"),
                        lightweight=True, max_age_hours=168,  # 7-day TTL
                    )
                except Exception:
                    pass  # Best-effort, don't fail the search

        try:
            await self.db.commit()
        except Exception:
            pass

        return combined

    # ------------------------------------------------------------------
    # Data-source fetchers (each returns None on failure)
    # ------------------------------------------------------------------

    async def _fetch_amfi(self, scheme_code: str) -> dict | None:
        try:
            return await self._amfi.fetch_nav(scheme_code)
        except Exception:
            logger.warning("AMFI fetch failed for %s", scheme_code, exc_info=True)
            return None

    async def _fetch_mfapi(self, scheme_code: str) -> dict | None:
        try:
            details = await self._mfapi.get_fund_details(scheme_code)
            meta = details.get("meta", {})
            nav_data = details.get("data", [])
            return {
                "scheme_name": meta.get("scheme_name"),
                "scheme_type": meta.get("scheme_type"),
                "scheme_category": meta.get("scheme_category"),
                "fund_house": meta.get("fund_house"),
                "nav_data": nav_data,
            }
        except Exception:
            logger.warning("MFApi fetch failed for %s", scheme_code, exc_info=True)
            return None

    async def _fetch_moneycontrol(self, scheme_name: str) -> dict | None:
        try:
            data = await self._mc.scrape_fund_details(scheme_name)
            # Treat an entirely empty result as a failure
            if not any(v for k, v in data.items() if k != "returns" and k != "risk_metrics"):
                non_null_returns = any(v for v in data.get("returns", {}).values())
                non_null_risk = any(v for v in data.get("risk_metrics", {}).values())
                if not non_null_returns and not non_null_risk:
                    return None
            return data
        except Exception:
            logger.warning("MoneyControl scrape failed for %s", scheme_name, exc_info=True)
            return None

    async def _fetch_valueresearch(self, scheme_name: str) -> dict | None:
        try:
            data = await self._vr.scrape_fund_details(scheme_name)
            if not any(v is not None for v in data.values()):
                return None
            return data
        except Exception:
            logger.warning("ValueResearch scrape failed for %s", scheme_name, exc_info=True)
            return None

    async def _fetch_etmoney(self, scheme_name: str) -> dict | None:
        try:
            data = await self._etm.scrape_fund_details(scheme_name)
            if not data:
                return None
            # Only consider it useful if it has at least holdings or sectors
            if data.get("top_holdings") or data.get("sector_allocation"):
                return data
            return None
        except Exception:
            logger.warning("ETMoney scrape failed for %s", scheme_name, exc_info=True)
            return None

    async def _fetch_mfdata(self, scheme_code: str) -> dict | None:
        """Fetch risk metrics from mfdata.in (primary source for Sharpe/StdDev/Beta)."""
        try:
            data = await self._mfdata.get_risk_metrics(scheme_code)
            if data:
                return data
            return None
        except Exception:
            logger.warning("mfdata.in fetch failed for %s", scheme_code, exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Merge logic
    # ------------------------------------------------------------------

    def _merge(
        self,
        scheme_code: str,
        scheme_name: str,
        amfi: dict | None,
        mfapi: dict | None,
        mc: dict | None,
        vr: dict | None,
        sources: list[str],
        etm: dict | None = None,
        mfdata: dict | None = None,
    ) -> dict[str, Any]:
        """Merge data from all sources, preferring richer / more detailed values."""
        amfi = amfi or {}
        mfapi = mfapi or {}
        mc = mc or {}
        vr = vr or {}
        etm = etm or {}
        mfdata = mfdata or {}
        # Parse NAV date from AMFI
        nav_date = None
        raw_date = amfi.get("nav_date")
        if raw_date:
            try:
                nav_date = datetime.strptime(raw_date, "%Y-%m-%d")
            except (ValueError, TypeError):
                pass

        # Build historical_nav from MFApi (last 3 years)
        nav_entries = mfapi.get("nav_data", [])
        historical_nav = [
            {"date": e.get("date"), "nav": self._safe_float(e.get("nav"))}
            for e in nav_entries[:1095]
        ] or None

        # Compute returns from NAV history when scrapers don't provide them
        computed_returns = self._compute_returns_from_nav(nav_entries)

        # Compute max drawdown from NAV history
        max_drawdown = self._compute_max_drawdown(nav_entries)

        # Parse fund_manager_tenure from MoneyControl string to float years
        tenure_years = self._parse_tenure(mc.get("fund_manager_tenure"))

        # Parse portfolio_turnover percentage to float
        turnover = self._safe_float(
            str(mc.get("portfolio_turnover", "")).replace("%", "")
        ) if mc.get("portfolio_turnover") else None

        # Latest NAV: prefer AMFI (authoritative), fall back to MFApi
        latest_nav = amfi.get("nav")
        if latest_nav is None and nav_entries:
            latest_nav = self._safe_float(nav_entries[0].get("nav"))

        # NAV date: prefer AMFI, fall back to MFApi
        if nav_date is None and nav_entries:
            try:
                nav_date = datetime.strptime(nav_entries[0]["date"], "%d-%m-%Y")
            except (ValueError, KeyError, TypeError):
                pass

        # Detect closed/merged funds: if latest NAV date is >60 days old, fund may be inactive
        fund_status = "active"
        fund_status_note = None
        if nav_date:
            days_since_nav = (datetime.utcnow() - nav_date).days
            if days_since_nav > 90:
                fund_status = "likely_closed"
                fund_status_note = f"NAV not updated for {days_since_nav} days. Fund may have been merged or closed."
            elif days_since_nav > 30:
                fund_status = "stale"
                fund_status_note = f"NAV is {days_since_nav} days old. Check if fund is still active."

        merged: dict[str, Any] = {
            "scheme_code": scheme_code,
            "scheme_name": scheme_name,
            # Prefer MFApi fund_house, fall back to AMFI amc
            "amc": mfapi.get("fund_house") or amfi.get("amc"),
            # Category identity must come from an exact-code source.
            "category": (
                mfapi.get("scheme_category")
                or amfi.get("category")
                or self._infer_category_from_name(scheme_name)
            ),
            "sub_category": None,
            "scheme_type": mfapi.get("scheme_type"),
            # NAV
            "latest_nav": latest_nav,
            "nav_date": nav_date,
            # Financial metrics only use exact-code or locally computed data.
            "return_1y": computed_returns.get("return_1y"),
            "return_3y": computed_returns.get("return_3y"),
            "return_5y": computed_returns.get("return_5y"),
            "return_10y": computed_returns.get("return_10y"),
            "expense_ratio": self._validate_expense_ratio(mfdata.get("expense_ratio")),
            "aum_cr": mfdata.get("aum_cr"),
            # Risk metrics — IMPORTANT: do NOT trust 3rd-party sharpe_ratio.
            # Investigation showed 3rd-party providers compute Sharpe over the
            # trailing 1Y window using arithmetic mean of daily returns, which
            # gives misleading negative Sharpe for any quality long-term fund
            # in a flat year (e.g. Parag Parikh Flexi: 5Y CAGR 16.45%, stored
            # Sharpe -0.25). We compute Sharpe ourselves from full NAV history
            # below (after merged is built). Other ratios (Sortino, std, beta,
            # alpha) we still take from providers since they're harder to
            # compute uniformly.
            "sharpe_ratio": None,  # computed below from NAV history
            "sortino_ratio": self._validate_risk(mfdata.get("sortino_ratio"), -5, 10),
            "std_deviation": self._validate_risk(mfdata.get("std_deviation"), 0, 100),
            "beta": self._validate_risk(mfdata.get("beta"), -3, 5),
            "alpha": self._validate_risk(mfdata.get("alpha"), -50, 50),
            "max_drawdown": max_drawdown,  # computed from NAV history
            # Fund quality
            "fund_manager": self._clean_manager(mc.get("fund_manager")) or self._clean_manager(etm.get("fund_manager")),
            "fund_manager_tenure_years": tenure_years,
            "portfolio_turnover": turnover,
            "exit_load": mc.get("exit_load") or etm.get("exit_load"),
            "lock_in_period": None,  # not available from current sources
            # Ratings
            "rating_value_research": vr.get("rating"),
            "rating_moneycontrol": mc.get("rating"),
            "risk_grade": vr.get("risk_grade"),
            "risk_label": mfdata.get("risk_label"),  # SEBI Risk-o-meter from mfdata.in
            "return_grade": vr.get("return_grade"),
            # Portfolio composition — prefer VR, then ETMoney, then MC
            "top_holdings": vr.get("top_holdings") or etm.get("top_holdings") or mc.get("top_holdings") or None,
            "sector_allocation": vr.get("sector_allocation") or etm.get("sector_allocation") or mc.get("sector_allocation") or None,
            "market_cap_allocation": vr.get("market_cap_allocation") or etm.get("market_cap_allocation"),
            # Historical NAV from MFApi
            "historical_nav": historical_nav,
            # Fund status detection
            "fund_status": fund_status,
            "fund_status_note": fund_status_note,
            # Metadata
            "last_refreshed": datetime.utcnow(),
            "data_sources": sources,
        }

        # Compute risk metrics from NAV history as final fallback
        # if no external source provided them.
        # Sharpe is ALWAYS recomputed locally (3rd-party Sharpe is unreliable —
        # see comment above where merged["sharpe_ratio"] is set to None).
        if nav_entries and len(nav_entries) >= 60:
            from app.services.analysis.risk import RiskCalculator
            # Always recompute Sharpe (don't honour any 3rd-party value)
            computed_sharpe = RiskCalculator.calculate_sharpe_ratio(nav_entries)
            if computed_sharpe != 0.0:
                merged["sharpe_ratio"] = round(computed_sharpe, 2)
            if not merged.get("sortino_ratio"):
                computed_sortino = RiskCalculator.calculate_sortino_ratio(nav_entries)
                if computed_sortino != 0.0:
                    merged["sortino_ratio"] = round(computed_sortino, 2)
            if not merged.get("std_deviation"):
                computed_std = RiskCalculator.calculate_std_deviation(nav_entries, annualize=True)
                if computed_std > 0:
                    merged["std_deviation"] = round(computed_std * 100, 2)  # Convert to percentage

        # SEBI Risk-o-meter: derive from category (+ realized volatility) when
        # the upstream source didn't supply one (mfdata rarely does).
        if not merged.get("risk_label"):
            from app.services.analysis.risk import derive_risk_label
            merged["risk_label"] = derive_risk_label(
                merged.get("category"), merged.get("std_deviation")
            )

        observed_at = datetime.utcnow()
        provenance: dict[str, dict[str, Any]] = {}

        def record_verified(field: str, source: str) -> None:
            if merged.get(field) is None:
                return
            entry: dict[str, Any] = {
                "source": source,
                "status": "verified",
                "observed_at": observed_at.isoformat(),
            }
            if nav_date:
                entry["as_of"] = nav_date.date().isoformat()
            provenance[field] = entry

        if nav_entries:
            record_verified("historical_nav", "mfapi_exact")
            for field in ("return_1y", "return_3y", "return_5y", "return_10y"):
                record_verified(field, "mfapi_exact_nav")
            for field in ("sharpe_ratio", "sortino_ratio", "std_deviation", "max_drawdown"):
                record_verified(field, "computed_exact_nav")
        if mfdata:
            record_verified("expense_ratio", "mfdata_exact")
            record_verified("aum_cr", "mfdata_exact")
        if mfapi.get("scheme_category"):
            record_verified("category", "mfapi_exact")

        merged["metadata_attempted_at"] = observed_at
        merged["metadata_refreshed_at"] = observed_at if provenance else None
        merged["metadata_provenance"] = provenance or None

        return merged

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    _TRUNCATE_LIMITS: dict[str, int] = {
        "fund_manager": 500,
        "exit_load": 500,
        "amc": 500,
        "lock_in_period": 100,
        "risk_grade": 50,
        "return_grade": 50,
    }

    async def _upsert(self, scheme_code: str, data: dict[str, Any]) -> FundCache:
        """Insert or update a FundCache row."""
        # Truncate long fields
        for field, limit in self._TRUNCATE_LIMITS.items():
            if data.get(field) and len(str(data[field])) > limit:
                data[field] = str(data[field])[:limit]

        # Quality check: reject garbage data
        name = data.get("scheme_name", "")
        if name == scheme_code or not name or len(name) < 5:
            logger.warning("Skipping upsert for %s — scheme_name is missing or just the code", scheme_code)
            return None

        # Sanitize fund_manager — if it contains HTML, it's scraped junk
        fm = data.get("fund_manager", "")
        if fm and ("<" in fm or len(fm) > 200 or "Jump to" in fm):
            data["fund_manager"] = None

        result = await self.db.execute(
            select(FundCache).where(FundCache.scheme_code == scheme_code)
        )
        fund = result.scalar_one_or_none()

        if fund is None:
            fund = FundCache(**data)
            self.db.add(fund)
        else:
            for key, value in data.items():
                if value is not None:
                    if key == "metadata_provenance":
                        existing_provenance = (
                            fund.metadata_provenance
                            if isinstance(fund.metadata_provenance, dict)
                            else {}
                        )
                        setattr(
                            fund,
                            key,
                            {**existing_provenance, **value},
                        )
                    elif key == "data_sources":
                        existing_sources = fund.data_sources
                        if isinstance(existing_sources, str):
                            existing_sources = [existing_sources]
                        elif not isinstance(existing_sources, list):
                            existing_sources = []
                        incoming_sources = value if isinstance(value, list) else [value]
                        fund.data_sources = sorted(
                            set(existing_sources) | set(incoming_sources)
                        )
                    else:
                        setattr(fund, key, value)
            fund.last_refreshed = datetime.utcnow()

        await self.db.commit()
        await self.db.refresh(fund)
        return fund

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _compute_returns_from_nav(nav_entries: list[dict]) -> dict:
        """Calculate annualised returns from MFApi NAV history.

        nav_entries are newest-first: [{date: "dd-mm-yyyy", nav: "xx.xx"}, ...]
        """
        if not nav_entries:
            return {}

        def parse_entry(entry):
            try:
                dt = datetime.strptime(entry["date"], "%d-%m-%Y")
                nav = float(entry["nav"])
                return dt, nav
            except (ValueError, KeyError, TypeError):
                return None, None

        latest_dt, latest_nav = parse_entry(nav_entries[0])
        if latest_dt is None or latest_nav is None or latest_nav <= 0:
            return {}

        returns = {}
        targets = {"return_1y": 365, "return_3y": 1095, "return_5y": 1825, "return_10y": 3650}

        for key, days in targets.items():
            target_dt = latest_dt - timedelta(days=days)
            best_entry = None
            best_diff = float("inf")
            for entry in nav_entries:
                dt, nav = parse_entry(entry)
                if dt is None:
                    continue
                diff = abs((dt - target_dt).days)
                if diff < best_diff:
                    best_diff = diff
                    best_entry = (dt, nav)
                if dt < target_dt - timedelta(days=15):
                    break
            if best_entry and best_diff <= 10 and best_entry[1] > 0:
                old_nav = best_entry[1]
                years = days / 365.0
                # Sanity: reject if NAV ratio is impossibly high (data corruption)
                # A 50x NAV jump in 1 year (4900%) is not possible for any MF
                ratio = latest_nav / old_nav
                if ratio > 50 or (years >= 3 and ratio > 200):
                    continue
                cagr = (ratio ** (1 / years) - 1) * 100
                returns[key] = round(cagr, 2)

        return returns

    @staticmethod
    def _compute_max_drawdown(nav_entries: list[dict]) -> float | None:
        """Compute max drawdown (peak-to-trough %) from NAV history.

        Returns negative percentage (e.g., -25.5 means 25.5% drop from peak).
        Returns None if insufficient data.
        """
        if not nav_entries or len(nav_entries) < 30:
            return None

        navs = []
        for entry in nav_entries:
            try:
                nav = float(entry.get("nav", 0))
                if nav > 0:
                    navs.append(nav)
            except (ValueError, TypeError):
                continue

        if len(navs) < 30:
            return None

        # NAV entries are newest-first, reverse for chronological order
        navs = list(reversed(navs))
        import numpy as np
        navs_arr = np.array(navs)
        peak = np.maximum.accumulate(navs_arr)
        drawdowns = (navs_arr - peak) / peak * 100
        max_dd = float(np.min(drawdowns))
        return round(max_dd, 2) if max_dd < 0 else 0.0

    _INVALID_MANAGER_NAMES= {"check history", "n/a", "na", "-", "—", "", "not available", "view all", "unknown"}

    @staticmethod
    def _validate_risk(val: float | None, min_val: float, max_val: float) -> float | None:
        """Reject scraped risk metrics outside sane bounds."""
        if val is None:
            return None
        try:
            v = float(val)
            if v < min_val or v > max_val:
                return None
            return v
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _validate_expense_ratio(val: float | None) -> float | None:
        """Reject absurd scraped expense ratios before they reach the DB.

        A real Indian mutual-fund total expense ratio is a small positive
        percentage (SEBI caps total TER near 2.25% for equity; less elsewhere).
        Some scrapers return junk like 10.0 for index/ETF rows, which then
        distorts cost scoring. Treat anything <=0 or >3 as missing (None) so it
        neither persists nor overwrites a good existing value.
        """
        if val is None:
            return None
        try:
            v = float(val)
        except (ValueError, TypeError):
            return None
        if 0 < v <= 3:
            return v
        return None

    @staticmethod
    def _infer_category_from_name(name: str | None) -> str | None:
        """Infer a coarse category from the scheme name when no source provides one.

        Many AMFI rows have null category, which would otherwise cascade through
        the entire scoring pipeline as 'unknown' and disable category-aware logic
        (cost weighting for index funds, yield scoring for debt, bubble guards
        for sectoral). This is a best-effort fallback only.
        """
        if not name:
            return None
        n = name.lower()
        # Order matters — most specific first
        if "liquid" in n:
            return "Debt - Liquid"
        if "overnight" in n:
            return "Debt - Overnight"
        if "gilt" in n:
            return "Debt - Gilt"
        if "corporate bond" in n or "corp bond" in n:
            return "Debt - Corporate Bond"
        if "credit risk" in n:
            return "Debt - Credit Risk"
        if "short duration" in n or "short term" in n:
            return "Debt - Short Duration"
        if "ultra short" in n:
            return "Debt - Ultra Short Duration"
        if "low duration" in n:
            return "Debt - Low Duration"
        if "money market" in n:
            return "Debt - Money Market"
        if "arbitrage" in n:
            return "Hybrid - Arbitrage"
        if "balanced advantage" in n or "dynamic asset" in n or "baf" in n:
            return "Hybrid - Balanced Advantage"
        if "aggressive hybrid" in n or "equity hybrid" in n:
            return "Hybrid - Aggressive"
        if "conservative hybrid" in n:
            return "Hybrid - Conservative"
        if "multi asset" in n:
            return "Hybrid - Multi Asset"
        if "elss" in n or "tax saver" in n or "tax saving" in n:
            return "Equity - ELSS"
        if "index" in n or "nifty" in n and "fund" in n or "sensex" in n:
            return "Equity - Index"
        if "etf" in n:
            return "Equity - ETF"
        if "sectoral" in n or "sector" in n or "banking" in n or "pharma" in n or "infra" in n or "tech" in n or "energy" in n or "fmcg" in n:
            return "Equity - Sectoral/Thematic"
        if "thematic" in n or "consumption" in n or "manufacturing" in n or "esg" in n:
            return "Equity - Sectoral/Thematic"
        if "international" in n or "global" in n or "us " in n or "world " in n or "nasdaq" in n or "s&p 500" in n or "emerging market" in n:
            return "Equity - International"
        if "gold" in n or "silver" in n:
            return "Commodity - Gold"
        if "small cap" in n or "smallcap" in n:
            return "Equity - Small Cap"
        if "mid cap" in n or "midcap" in n:
            return "Equity - Mid Cap"
        if "large & mid" in n or "large and mid" in n:
            return "Equity - Large & Mid Cap"
        if "large cap" in n or "largecap" in n or "bluechip" in n:
            return "Equity - Large Cap"
        if "flexi cap" in n or "flexicap" in n or "multi cap" in n or "multicap" in n:
            return "Equity - Flexi Cap"
        if "focused" in n:
            return "Equity - Focused"
        if "value" in n or "contra" in n:
            return "Equity - Value"
        if "dividend yield" in n:
            return "Equity - Dividend Yield"
        if "fund of fund" in n or "fof" in n:
            return "Other - FoF"
        if "equity" in n:
            return "Equity - Other"
        if "debt" in n or "bond" in n or "income" in n:
            return "Debt - Other"
        return None

    @staticmethod
    def _clean_manager(name: str | None) -> str | None:
        """Return None if manager name is a placeholder from scrapers."""
        if not name:
            return None
        if name.strip().lower() in DataAggregator._INVALID_MANAGER_NAMES:
            return None
        return name.strip()

    @staticmethod
    def _parse_tenure(raw: str | None) -> float | None:
        """Convert a tenure string like '3 Years 2 Months' or '2020-01-15' to years."""
        if not raw:
            return None
        if not isinstance(raw, str):
            return None
        # "X years Y months" pattern
        m = re.search(r"(\d+)\s*(?:year|yr)", raw, re.I)
        years = int(m.group(1)) if m else 0
        m2 = re.search(r"(\d+)\s*(?:month|mon)", raw, re.I)
        months = int(m2.group(1)) if m2 else 0
        if years or months:
            return round(years + months / 12, 1)
        # Try interpreting as a date (tenure since)
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%b %d, %Y"):
            try:
                dt = datetime.strptime(raw.strip(), fmt)
                delta = datetime.utcnow() - dt
                return round(delta.days / 365.25, 1)
            except ValueError:
                continue
        logger.warning("Could not parse tenure string: %s", raw)
        return None

    async def fill_missing_fund_managers(self) -> dict:
        """Use Gemini AI to fill fund manager names for funds missing this data.

        Fund manager names are public information published by AMCs.
        This is a fallback when scrapers fail to extract them.
        """
        result = await self.db.execute(
            select(FundCache).where(
                (FundCache.fund_manager.is_(None)) | (FundCache.fund_manager == "")
            )
        )
        funds = result.scalars().all()
        if not funds:
            return {"filled": 0, "total": 0}

        # Batch fund names for a single AI call
        fund_names = [f.scheme_name for f in funds]
        prompt = (
            "For each of the following Indian mutual funds, provide the current fund manager name(s). "
            "These are publicly available on AMC websites and SEBI disclosures. "
            "Return ONLY a JSON object mapping the exact fund name to the manager name(s). "
            "If a fund has multiple managers, separate with comma. "
            "If you're not certain about a specific fund, use null.\n\n"
            "Funds:\n" + "\n".join(f"- {name}" for name in fund_names)
        )

        try:
            from google import genai
            from app.core.config import get_settings
            settings = get_settings()
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            response = client.models.generate_content(
                model="gemini-2.0-flash",
                contents=prompt,
            )
            text = response.text.strip()
            import json as _json
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                text = text.rsplit("```", 1)[0]
            managers = _json.loads(text)
        except Exception:
            logger.warning("Gemini fund manager lookup failed", exc_info=True)
            return {"filled": 0, "total": len(funds), "error": "AI lookup failed"}

        filled = 0
        for fund in funds:
            manager = managers.get(fund.scheme_name)
            if manager and isinstance(manager, str) and len(manager) > 2:
                clean = self._clean_manager(manager)
                if clean:
                    fund.fund_manager = clean
                    filled += 1

        if filled > 0:
            await self.db.commit()
        logger.info("Filled %d/%d fund manager names via AI", filled, len(funds))
        return {"filled": filled, "total": len(funds)}
