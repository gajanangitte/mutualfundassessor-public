"""Exact-code metadata enrichment for the tracked AMFI universe."""

from __future__ import annotations

import asyncio
import logging
import math
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import DataRefreshRun, FundCache
from app.services.analysis.risk import RiskCalculator, derive_risk_label
from app.services.data_sources.aggregator import DataAggregator
from app.services.data_sources.amfi_bulk_nav import load_amfi_nav_all
from app.services.data_sources.mfapi_client import MFApiClient
from app.services.data_sources.mfdata_client import MFDataClient

logger = logging.getLogger(__name__)

_RETURN_FIELDS = ("return_1y", "return_3y", "return_5y", "return_10y")
_CORE_FIELDS = ("category", "return_1y", "aum_cr", "expense_ratio", "sharpe_ratio")


def _finite_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_nav_date(value: Any) -> datetime | None:
    if not value:
        return None
    for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value), fmt)
        except ValueError:
            continue
    return None


def _provider_text(value: Any, *, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if (
        not cleaned
        or len(cleaned) > max_length
        or ";" in cleaned
        or any(ord(char) < 32 for char in cleaned)
    ):
        return None
    return cleaned


class MetadataEnrichmentService:
    """Enrich funds without fuzzy identity matching or cross-variant copying."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._mfapi = MFApiClient()
        self._mfdata = MFDataClient()

    async def close(self) -> None:
        await self._mfapi.close()
        await self._mfdata.close()

    @staticmethod
    def _missing_condition(field: str):
        if field == "category":
            return FundCache.category.is_(None)
        if field == "return_1y":
            return FundCache.return_1y.is_(None)
        if field == "aum":
            return or_(FundCache.aum_cr.is_(None), FundCache.aum_cr <= 0)
        if field == "expense_ratio":
            return or_(FundCache.expense_ratio.is_(None), FundCache.expense_ratio <= 0)
        if field == "sharpe":
            return FundCache.sharpe_ratio.is_(None)
        if field == "risk_metrics":
            return or_(
                FundCache.aum_cr.is_(None),
                FundCache.aum_cr <= 0,
                FundCache.expense_ratio.is_(None),
                FundCache.expense_ratio <= 0,
                FundCache.sharpe_ratio.is_(None),
            )
        return or_(
            FundCache.category.is_(None),
            FundCache.return_1y.is_(None),
            FundCache.aum_cr.is_(None),
            FundCache.aum_cr <= 0,
            FundCache.expense_ratio.is_(None),
            FundCache.expense_ratio <= 0,
            FundCache.sharpe_ratio.is_(None),
            FundCache.historical_nav.is_(None),
        )

    async def _mfdata_is_available(self) -> bool:
        try:
            probe = await asyncio.wait_for(
                self._mfdata.get_scheme("122639"),
                timeout=20,
            )
            return bool(probe)
        except TimeoutError:
            return False

    async def _fetch_exact_sources(
        self,
        fund: FundCache,
        *,
        fetch_mfdata: bool,
        semaphore: asyncio.Semaphore,
    ) -> tuple[FundCache, dict | Exception, dict | Exception | None]:
        async with semaphore:
            mfapi_result: dict | Exception
            mfdata_result: dict | Exception | None = None
            try:
                mfapi_result = await self._mfapi.get_fund_details(fund.scheme_code)
            except Exception as exc:
                mfapi_result = exc

            if fetch_mfdata:
                try:
                    mfdata_result = await self._mfdata.get_scheme(fund.scheme_code)
                except Exception as exc:
                    mfdata_result = exc

            return fund, mfapi_result, mfdata_result

    @staticmethod
    def _record(
        provenance: dict,
        field: str,
        *,
        source: str,
        status: str,
        observed_at: datetime,
        as_of: datetime | None = None,
        reason: str | None = None,
    ) -> None:
        entry = {
            "source": source,
            "status": status,
            "observed_at": observed_at.isoformat(),
        }
        if as_of:
            entry["as_of"] = as_of.date().isoformat()
        if reason:
            entry["reason"] = reason[:300]
        provenance[field] = entry

    def _apply_mfapi(
        self,
        fund: FundCache,
        payload: dict | Exception,
        provenance: dict,
        observed_at: datetime,
    ) -> set[str]:
        updated: set[str] = set()
        if isinstance(payload, Exception):
            self._record(
                provenance,
                "_mfapi",
                source="mfapi_exact",
                status="error",
                observed_at=observed_at,
                reason=type(payload).__name__,
            )
            return updated

        meta = payload.get("meta") or {}
        provider_code = meta.get("scheme_code")
        if provider_code is not None and str(provider_code) != fund.scheme_code:
            self._record(
                provenance,
                "_mfapi",
                source="mfapi_exact",
                status="identity_mismatch",
                observed_at=observed_at,
                reason=f"requested {fund.scheme_code}, received {provider_code}",
            )
            return updated

        nav_entries = payload.get("data") or []
        if not nav_entries:
            self._record(
                provenance,
                "_mfapi",
                source="mfapi_exact",
                status="unavailable",
                observed_at=observed_at,
                reason="No NAV history returned",
            )
            return updated

        latest_date = _parse_nav_date(nav_entries[0].get("date"))
        earliest_date = _parse_nav_date(nav_entries[-1].get("date"))
        if latest_date is None:
            self._record(
                provenance,
                "_mfapi",
                source="mfapi_exact",
                status="invalid_history",
                observed_at=observed_at,
                reason="Latest NAV observation has an invalid date",
            )
            return updated
        if fund.nav_date:
            lag_days = (fund.nav_date.date() - latest_date.date()).days
            if lag_days > 14:
                self._record(
                    provenance,
                    "_mfapi",
                    source="mfapi_exact",
                    status="stale_history",
                    observed_at=observed_at,
                    as_of=latest_date,
                    reason=(
                        f"Exact-code NAV history trails the official NAV by "
                        f"{lag_days} days"
                    ),
                )
                return updated

        fund_house_raw = meta.get("fund_house")
        fund_house = _provider_text(fund_house_raw, max_length=200)
        if not fund.amc and fund_house:
            fund.amc = fund_house
            updated.add("amc")
        elif not fund.amc and fund_house_raw:
            self._record(
                provenance,
                "amc",
                source="mfapi_exact",
                status="invalid_provider_value",
                observed_at=observed_at,
                reason="Rejected malformed or overlong fund house",
            )

        scheme_type_raw = meta.get("scheme_type")
        scheme_type = _provider_text(scheme_type_raw, max_length=50)
        if not fund.scheme_type and scheme_type:
            fund.scheme_type = scheme_type
            updated.add("scheme_type")
        elif not fund.scheme_type and scheme_type_raw:
            self._record(
                provenance,
                "scheme_type",
                source="mfapi_exact",
                status="invalid_provider_value",
                observed_at=observed_at,
                reason="Rejected malformed or overlong scheme type",
            )

        if not fund.category:
            category_raw = meta.get("scheme_category")
            category = _provider_text(category_raw, max_length=100)
            category_source = "mfapi_exact"
            category_status = "verified"
            category_reason = None
            if category is None:
                category = DataAggregator._infer_category_from_name(fund.scheme_name)
                category_source = "derived_scheme_name"
                category_status = "derived"
                if category_raw:
                    category_reason = (
                        "MFApi category was malformed or overlong; inferred from scheme name"
                    )
                else:
                    category_reason = "MFApi category unavailable; inferred from scheme name"
            category = _provider_text(category, max_length=100)
            if category:
                fund.category = category
                updated.add("category")
                self._record(
                    provenance,
                    "category",
                    source=category_source,
                    status=category_status,
                    observed_at=observed_at,
                    as_of=latest_date,
                    reason=category_reason,
                )
            elif category_raw:
                self._record(
                    provenance,
                    "category",
                    source="mfapi_exact",
                    status="invalid_provider_value",
                    observed_at=observed_at,
                    as_of=latest_date,
                    reason="Rejected malformed or overlong category",
                )

        history = [
            {"date": entry.get("date"), "nav": _finite_float(entry.get("nav"))}
            for entry in nav_entries[:1095]
            if _finite_float(entry.get("nav")) is not None
        ]
        if history:
            fund.historical_nav = history
            updated.add("historical_nav")
            self._record(
                provenance,
                "historical_nav",
                source="mfapi_exact",
                status="verified",
                observed_at=observed_at,
                as_of=latest_date,
            )

        computed_returns = DataAggregator._compute_returns_from_nav(nav_entries)
        target_days = {
            "return_1y": 365,
            "return_3y": 1095,
            "return_5y": 1825,
            "return_10y": 3650,
        }
        history_days = (
            (latest_date - earliest_date).days
            if latest_date and earliest_date
            else 0
        )
        for field in _RETURN_FIELDS:
            value = _finite_float(computed_returns.get(field))
            if value is not None:
                setattr(fund, field, value)
                updated.add(field)
                self._record(
                    provenance,
                    field,
                    source="mfapi_exact_nav",
                    status="verified",
                    observed_at=observed_at,
                    as_of=latest_date,
                )
            elif history_days < target_days[field] - 10:
                self._record(
                    provenance,
                    field,
                    source="mfapi_exact_nav",
                    status="not_applicable_yet",
                    observed_at=observed_at,
                    as_of=latest_date,
                    reason=f"Only {history_days} days of NAV history",
                )
            else:
                self._record(
                    provenance,
                    field,
                    source="mfapi_exact_nav",
                    status="unavailable",
                    observed_at=observed_at,
                    as_of=latest_date,
                    reason="No NAV observation close enough to the return horizon",
                )

        if len(nav_entries) >= 60:
            sharpe = _finite_float(RiskCalculator.calculate_sharpe_ratio(nav_entries))
            sortino = _finite_float(RiskCalculator.calculate_sortino_ratio(nav_entries))
            std = _finite_float(
                RiskCalculator.calculate_std_deviation(nav_entries, annualize=True)
            )
            max_drawdown = _finite_float(
                DataAggregator._compute_max_drawdown(nav_entries)
            )
            risk_values = {
                "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
                "sortino_ratio": round(sortino, 2) if sortino is not None else None,
                "std_deviation": round(std * 100, 2) if std is not None else None,
                "max_drawdown": max_drawdown,
            }
            for field, value in risk_values.items():
                if value is None:
                    continue
                setattr(fund, field, value)
                updated.add(field)
                self._record(
                    provenance,
                    field,
                    source="computed_exact_nav",
                    status="verified",
                    observed_at=observed_at,
                    as_of=latest_date,
                )

        if not fund.risk_label:
            risk_label = derive_risk_label(fund.category, fund.std_deviation)
            if risk_label:
                fund.risk_label = risk_label
                updated.add("risk_label")
                self._record(
                    provenance,
                    "risk_label",
                    source="derived_category_volatility",
                    status="derived",
                    observed_at=observed_at,
                    as_of=latest_date,
                )

        self._record(
            provenance,
            "_mfapi",
            source="mfapi_exact",
            status="success",
            observed_at=observed_at,
            as_of=latest_date,
        )
        return updated

    def _apply_mfdata(
        self,
        fund: FundCache,
        payload: dict | Exception | None,
        provenance: dict,
        observed_at: datetime,
    ) -> set[str]:
        updated: set[str] = set()
        if isinstance(payload, Exception):
            self._record(
                provenance,
                "_mfdata",
                source="mfdata_exact",
                status="error",
                observed_at=observed_at,
                reason=type(payload).__name__,
            )
            return updated
        if not payload:
            self._record(
                provenance,
                "_mfdata",
                source="mfdata_exact",
                status="unavailable",
                observed_at=observed_at,
                reason="No exact-code metadata returned",
            )
            return updated

        provider_code = payload.get("amfi_code") or payload.get("scheme_code")
        if provider_code is not None and str(provider_code) != fund.scheme_code:
            self._record(
                provenance,
                "_mfdata",
                source="mfdata_exact",
                status="identity_mismatch",
                observed_at=observed_at,
                reason=f"requested {fund.scheme_code}, received {provider_code}",
            )
            return updated

        expense_ratio = _finite_float(payload.get("expense_ratio"))
        if expense_ratio is not None and 0 < expense_ratio <= 3:
            fund.expense_ratio = expense_ratio
            updated.add("expense_ratio")
            self._record(
                provenance,
                "expense_ratio",
                source="mfdata_exact",
                status="verified",
                observed_at=observed_at,
            )

        aum_raw = _finite_float(payload.get("aum"))
        if aum_raw is not None and aum_raw > 0:
            fund.aum_cr = round(aum_raw / 1e7, 2)
            updated.add("aum_cr")
            self._record(
                provenance,
                "aum_cr",
                source="mfdata_exact",
                status="verified",
                observed_at=observed_at,
            )

        risk_label = payload.get("risk_label")
        if risk_label and not fund.risk_label:
            fund.risk_label = str(risk_label)[:50]
            updated.add("risk_label")
            self._record(
                provenance,
                "risk_label",
                source="mfdata_exact",
                status="verified",
                observed_at=observed_at,
            )

        self._record(
            provenance,
            "_mfdata",
            source="mfdata_exact",
            status="success",
            observed_at=observed_at,
        )
        return updated

    async def enrich_batch(
        self,
        *,
        limit: int = 100,
        field: str = "all",
        include_mfdata: bool = True,
        current_feed: dict[str, dict] | None = None,
    ) -> dict:
        """Enrich one durable batch of current AMFI schemes."""
        started_at = datetime.utcnow()
        nav_map = current_feed or await load_amfi_nav_all(cache_ttl_seconds=900)
        if not nav_map:
            return {
                "status": "failed",
                "processed": 0,
                "updated": 0,
                "error": "AMFI feed unavailable",
            }

        latest_membership = (
            await self.db.execute(select(func.max(FundCache.amfi_last_seen_at)))
        ).scalar_one()
        if latest_membership is None:
            return {
                "status": "failed",
                "processed": 0,
                "updated": 0,
                "error": "AMFI membership has not been synchronized",
            }

        current_membership = FundCache.amfi_last_seen_at == latest_membership
        condition = self._missing_condition(field)
        priority = case(
            (FundCache.return_1y.is_(None), 0),
            (FundCache.sharpe_ratio.is_(None), 1),
            else_=2,
        )
        stmt = (
            select(FundCache)
            .where(current_membership, condition)
            .order_by(
                priority,
                FundCache.metadata_attempted_at.asc().nullsfirst(),
                FundCache.scheme_code,
            )
            .limit(max(1, min(limit, 250)))
        )
        funds = list((await self.db.execute(stmt)).scalars())

        run = DataRefreshRun(
            source="metadata_enrichment",
            status="running",
            started_at=started_at,
            official_nav_date=max(item["date"] for item in nav_map.values()),
            funds_in_db=(
                await self.db.execute(
                    select(func.count(FundCache.id)).where(
                        current_membership
                    )
                )
            ).scalar_one(),
        )
        self.db.add(run)
        await self.db.commit()
        await self.db.refresh(run)

        if not funds:
            run.status = "success"
            run.completed_at = datetime.utcnow()
            run.funds_matched = 0
            run.funds_updated = 0
            run.coverage_pct = 100.0
            run.details = {"field": field, "remaining": 0}
            await self.db.commit()
            return {"status": "success", "processed": 0, "updated": 0}

        mfdata_available = include_mfdata and await self._mfdata_is_available()
        semaphore = asyncio.Semaphore(5)
        fetched = await asyncio.gather(
            *[
                self._fetch_exact_sources(
                    fund,
                    fetch_mfdata=mfdata_available,
                    semaphore=semaphore,
                )
                for fund in funds
            ]
        )

        field_updates: Counter[str] = Counter()
        funds_updated = 0
        funds_failed = 0
        observed_at = datetime.utcnow()
        for fund, mfapi_payload, mfdata_payload in fetched:
            provenance = dict(fund.metadata_provenance or {})
            try:
                updated = self._apply_mfapi(
                    fund,
                    mfapi_payload,
                    provenance,
                    observed_at,
                )
                if mfdata_available:
                    updated |= self._apply_mfdata(
                        fund,
                        mfdata_payload,
                        provenance,
                        observed_at,
                    )
                else:
                    self._record(
                        provenance,
                        "_mfdata",
                        source="mfdata_exact",
                        status="source_unavailable",
                        observed_at=observed_at,
                    )
            except Exception as exc:
                self._record(
                    provenance,
                    "_enrichment",
                    source="exact_code_enrichment",
                    status="error",
                    observed_at=observed_at,
                    reason=type(exc).__name__,
                )
                fund.metadata_attempted_at = observed_at
                fund.metadata_provenance = provenance
                funds_failed += 1
                logger.exception(
                    "Metadata enrichment failed for %s",
                    fund.scheme_code,
                )
                continue

            fund.metadata_attempted_at = observed_at
            fund.metadata_provenance = provenance
            if updated:
                fund.metadata_refreshed_at = observed_at
                fund.last_refreshed = observed_at
                sources = fund.data_sources
                if isinstance(sources, str):
                    sources = [sources]
                elif not isinstance(sources, list):
                    sources = []
                fund.data_sources = sorted(
                    set(sources)
                    | {"mfapi_exact"}
                    | ({"mfdata_exact"} if mfdata_available else set())
                )
                funds_updated += 1
                field_updates.update(updated)
            else:
                funds_failed += 1

        await self.db.commit()

        remaining = (
            await self.db.execute(
                select(func.count(FundCache.id)).where(
                    current_membership,
                    condition,
                )
            )
        ).scalar_one()
        status = "success" if funds_failed == 0 else "partial"
        run.status = status
        run.completed_at = datetime.utcnow()
        run.funds_matched = len(funds)
        run.funds_updated = funds_updated
        tracked_total = run.funds_in_db or 0
        run.coverage_pct = (
            round((tracked_total - remaining) / tracked_total * 100, 1)
            if tracked_total
            else 0.0
        )
        run.details = {
            "field": field,
            "processed": len(funds),
            "updated": funds_updated,
            "without_updates": funds_failed,
            "remaining": remaining,
            "mfdata_available": mfdata_available,
            "field_updates": dict(field_updates),
        }
        run.error = (
            f"{funds_failed} schemes produced no verified updates"
            if funds_failed
            else None
        )
        await self.db.commit()

        return {
            "status": status,
            "processed": len(funds),
            "updated": funds_updated,
            "without_updates": funds_failed,
            "remaining": remaining,
            "mfdata_available": mfdata_available,
            "field_updates": dict(field_updates),
        }


def metadata_is_verified(fund: FundCache, field: str) -> bool:
    """Return whether a stored field has exact or locally computed provenance."""
    provenance = fund.metadata_provenance or {}
    entry = provenance.get(field) if isinstance(provenance, dict) else None
    return isinstance(entry, dict) and entry.get("status") == "verified"


def core_metadata_counts(funds: list[FundCache]) -> dict:
    """Build populated and verified completeness counts for a fund scope."""
    total = len(funds)
    populated = {
        field: sum(
            1
            for fund in funds
            if getattr(fund, field) is not None
            and (field not in {"aum_cr", "expense_ratio"} or getattr(fund, field) > 0)
        )
        for field in _CORE_FIELDS
    }
    verified = {
        field: sum(1 for fund in funds if metadata_is_verified(fund, field))
        for field in _CORE_FIELDS
    }
    denominator = total * len(_CORE_FIELDS)
    return {
        "total": total,
        "populated": populated,
        "missing": {field: total - count for field, count in populated.items()},
        "verified": verified,
        "populated_completeness_pct": (
            round(sum(populated.values()) / denominator * 100, 1)
            if denominator
            else 0.0
        ),
        "verified_completeness_pct": (
            round(sum(verified.values()) / denominator * 100, 1)
            if denominator
            else 0.0
        ),
    }
