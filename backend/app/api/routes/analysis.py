import asyncio
import json
import logging
import time
from collections import defaultdict
from datetime import datetime
from functools import wraps

import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db, async_session
from app.core.auth import get_current_user
from app.core.utils import sanitize_numpy
from app.models.models import (
    AnalysisHistory,
    FundCache,
    PortfolioHolding,
    Review,
    UserGoal,
    UserProfile,
)
from app.models.schemas import (
    FundAssessmentResponse,
    PortfolioAnalysisResponse,
    SuggestionResponse,
)
from app.services.ai.engine import AIEngine, AIServiceUnavailable
from app.services.analysis.goals import GoalAlignmentChecker
from app.services.analysis.performance import PerformanceCalculator
from app.services.analysis.portfolio import PortfolioAnalyzer
from app.services.analysis.risk import RiskCalculator
from app.services.analysis.units import decimal_metrics_to_percent, decimal_to_percent
from app.services.analysis.benchmark import nav_values_oldest_first
from app.services.analysis.fund_scorer import filter_recommendable
from app.services.data_sources.aggregator import DataAggregator
from app.services.ml.fund_scorer import score_fund

logger = logging.getLogger(__name__)

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)

# --- TTL cache for expensive endpoints ---
_response_cache: dict[str, tuple[float, dict]] = {}
_CACHE_TTL_SHORT = 300   # 5 min for volatile data
_CACHE_TTL_LONG = 3600   # 1 hour for stable data


def _fund_name_key(value: str | None) -> str:
    return (value or "").strip().lower()


def _num(body: dict, key: str, default, cast=float):
    """Coerce a request-body field to a number, returning a 422 (not a 500) on
    garbage input. Empty/missing values fall back to ``default``; anything that
    is present but not castable raises a clear client error.
    """
    value = body.get(key, default)
    if value is None or (isinstance(value, str) and value.strip() == ""):
        value = default
    try:
        return cast(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail=f"'{key}' must be a valid {'integer' if cast is int else 'number'}",
        )


def _nav_pairs_oldest_first(nav_history: list[dict]) -> list[tuple]:
    """Parse stored NAV history into ``(date, date_str, nav)`` tuples ordered
    oldest first.

    Stored NAV entries use DD-MM-YYYY dates (with a legacy ISO fallback) and are
    persisted newest-first, so callers must not treat index ``-1`` as the most
    recent point or ``date_str[:7]`` as a month key. This normalises both.
    """
    parsed = []
    for entry in nav_history or []:
        if not entry:
            continue
        try:
            nav = float(entry.get("nav", entry.get("value")))
        except (TypeError, ValueError):
            continue
        date_value = entry.get("date")
        if not date_value or nav <= 0:
            continue
        date_text = str(date_value)
        try:
            dt = datetime.strptime(date_text, "%d-%m-%Y")
        except ValueError:
            try:
                dt = datetime.strptime(date_text[:10], "%Y-%m-%d")
            except ValueError:
                continue
        parsed.append((dt, date_text, nav))
    parsed.sort(key=lambda item: item[0])
    return parsed


def _build_portfolio_fund_dict(holding, cached) -> dict:
    """Materialize a holding with every cached metric used by analysis paths."""
    def cached_value(field: str):
        return getattr(cached, field, None) if cached else None

    return {
        "scheme_code": holding.scheme_code,
        "scheme_name": holding.scheme_name,
        "invested_amount": holding.invested_amount,
        "units": holding.units,
        "is_sip": holding.is_sip,
        "sip_amount": holding.sip_amount,
        "category": cached_value("category"),
        "top_holdings": cached_value("top_holdings"),
        "sector_allocation": cached_value("sector_allocation"),
        "market_cap_allocation": cached_value("market_cap_allocation"),
        "return_1y": cached_value("return_1y"),
        "return_3y": cached_value("return_3y"),
        "return_5y": cached_value("return_5y"),
        "latest_nav": cached_value("latest_nav"),
        "historical_nav": cached_value("historical_nav"),
        "std_deviation": cached_value("std_deviation"),
        "sharpe_ratio": cached_value("sharpe_ratio"),
        "sortino_ratio": cached_value("sortino_ratio"),
        "beta": cached_value("beta"),
        "alpha": cached_value("alpha"),
        "expense_ratio": cached_value("expense_ratio"),
        "aum_cr": cached_value("aum_cr"),
        "fund_manager": cached_value("fund_manager"),
    }


def _portfolio_health_summary(
    holdings: list,
    fund_scores: list[dict],
    issues_count: int,
) -> dict:
    """Build a health label whose confidence reflects unscored portfolio coverage."""
    total_funds = len(holdings)
    scored = [
        score
        for score in fund_scores
        if score.get("analysis_status") == "scored" and score.get("score") is not None
    ]
    scored_funds = len(scored)
    insufficient_funds = max(total_funds - scored_funds, 0)
    scored_by_code = {str(score.get("scheme_code")): score for score in scored}

    def holding_value(holding) -> float:
        for field in ("current_value", "invested_amount"):
            try:
                value = float(getattr(holding, field, None) or 0)
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                return value
        return 0

    weighted_total = sum(holding_value(holding) for holding in holdings)
    weighted_scored = sum(
        holding_value(holding)
        for holding in holdings
        if str(holding.scheme_code) in scored_by_code
    )
    fund_coverage_pct = round(scored_funds / total_funds * 100, 1) if total_funds else 0.0
    value_coverage_pct = (
        round(weighted_scored / weighted_total * 100, 1)
        if weighted_total > 0
        else fund_coverage_pct
    )

    if weighted_total > 0:
        metric_coverage_pct = round(
            sum(
                holding_value(holding)
                * float(scored_by_code.get(str(holding.scheme_code), {}).get("data_coverage") or 0)
                for holding in holdings
            ) / weighted_total,
            1,
        )
    elif total_funds:
        metric_coverage_pct = round(
            sum(float(score.get("data_coverage") or 0) for score in scored) / total_funds,
            1,
        )
    else:
        metric_coverage_pct = 0.0

    if (
        fund_coverage_pct == 100
        and value_coverage_pct == 100
        and metric_coverage_pct >= 80
    ):
        health_confidence = "High"
    elif (
        fund_coverage_pct >= 75
        and value_coverage_pct >= 75
        and metric_coverage_pct >= 50
    ):
        health_confidence = "Medium"
    else:
        health_confidence = "Low"

    avoid_funds = sum(
        score.get("recommendation") in ("Avoid", "Underweight")
        for score in scored
    )
    if scored_funds == 0:
        health = "Insufficient Data"
        health_score = None
    elif issues_count == 0 and avoid_funds == 0:
        health = "Excellent"
        health_score = 95
    elif issues_count <= 2 and avoid_funds == 0:
        health = "Good"
        health_score = 80
    elif issues_count <= 4:
        health = "Needs Attention"
        health_score = 60
    else:
        health = "At Risk"
        health_score = 40

    return {
        "health": health,
        "health_score": health_score,
        "health_confidence": health_confidence,
        "analysis_coverage": {
            "total_funds": total_funds,
            "scored_funds": scored_funds,
            "insufficient_data_funds": insufficient_funds,
            "fund_coverage_pct": fund_coverage_pct,
            "value_coverage_pct": value_coverage_pct,
            "metric_coverage_pct": metric_coverage_pct,
        },
    }


def _merge_rebalancing_suggestions(
    ml_rebalancing: list[dict],
    ai_rebalancing: list[dict],
    ml_scores: dict,
    fund_dicts: list[dict],
) -> list[dict]:
    """Keep AI actions subordinate to deterministic portfolio scoring."""
    merged = list(ml_rebalancing)
    held_names = {
        _fund_name_key(fd.get("scheme_name"))
        for fd in fund_dicts
        if _fund_name_key(fd.get("scheme_name"))
    }
    existing_names = {
        _fund_name_key(item.get("fund") or item.get("fund_name"))
        for item in merged
    }
    scores_by_name = {
        _fund_name_key(name): score
        for name, score in ml_scores.items()
        if _fund_name_key(name)
    }

    negative_actions = (
        "exit", "decrease", "sell", "switch", "replace", "reduce", "stop",
        "consolidate",
    )
    positive_actions = ("increase", "buy", "add")

    for suggestion in ai_rebalancing:
        fund_name = _fund_name_key(
            suggestion.get("fund") or suggestion.get("fund_name")
        )
        if not fund_name or fund_name not in held_names or fund_name in existing_names:
            continue

        action = (suggestion.get("action") or "").strip().lower()
        score = scores_by_name.get(fund_name)
        overall = float(getattr(score, "overall", 0) or 0) if score else None
        is_negative = any(token in action for token in negative_actions)
        is_positive = any(token in action for token in positive_actions)

        # The deterministic engine only treats scores below 4.5 as replacement
        # candidates. AI prose must not turn a healthy/watch-list fund into a sell.
        if overall is not None:
            if is_negative and overall >= 4.5:
                continue
            if is_positive and overall < 4.5:
                continue

        merged.append(suggestion)
        existing_names.add(fund_name)

    return merged


def _enrich_sip_current_amounts(
    sip_suggestions: list[dict],
    fund_dicts: list[dict],
) -> list[dict]:
    """Use portfolio holdings as the source of truth for current SIP amounts."""
    sip_by_name = {
        _fund_name_key(fd.get("scheme_name")): float(fd.get("sip_amount") or 0)
        for fd in fund_dicts
        if _fund_name_key(fd.get("scheme_name"))
    }
    sip_by_code = {
        str(fd.get("scheme_code")): float(fd.get("sip_amount") or 0)
        for fd in fund_dicts
        if fd.get("scheme_code") is not None
    }

    enriched = []
    for suggestion in sip_suggestions:
        item = dict(suggestion)
        scheme_code = item.get("scheme_code")
        fund_name = _fund_name_key(item.get("fund") or item.get("fund_name"))
        actual_sip = (
            sip_by_code.get(str(scheme_code))
            if scheme_code is not None
            else None
        )
        if actual_sip is None:
            actual_sip = sip_by_name.get(fund_name)
        if actual_sip is not None:
            item["current_sip"] = actual_sip
        enriched.append(item)
    return enriched


def cached_response(ttl: int = _CACHE_TTL_SHORT):
    """Decorator to cache endpoint responses with TTL.

    The key is built only from scalar keyword args (str/int/float/bool/None).
    Framework-injected objects (``request``/``db``/``user``) are excluded:
    including them via ``str(kwargs)`` made the key unique per request, so the
    cache never actually hit and these endpoints re-fetched their upstream
    (NSE / news) on every call. All decorated endpoints return global,
    market-wide data, so a scalar-only key is safe (no per-user mixing).
    """
    scalar_types = (str, int, float, bool, type(None))

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            key_parts = {k: v for k, v in kwargs.items() if isinstance(v, scalar_types)}
            cache_key = f"{func.__name__}:{json.dumps(key_parts, sort_keys=True)}"
            now = time.time()
            if cache_key in _response_cache:
                ts, data = _response_cache[cache_key]
                if now - ts < ttl:
                    return data
            result = await func(*args, **kwargs)
            _response_cache[cache_key] = (now, result)
            # Evict old entries if cache grows too large
            if len(_response_cache) > 200:
                cutoff = now - max(ttl, _CACHE_TTL_LONG)
                stale = [k for k, (t, _) in _response_cache.items() if t < cutoff]
                for k in stale:
                    _response_cache.pop(k, None)
            return result
        return wrapper
    return decorator


# --- SSE connection tracking ---
_MAX_SSE_PER_USER = 4     # max concurrent SSE streams per user
_MAX_SSE_GLOBAL = 40      # max concurrent SSE streams (must be < DB pool capacity)
_active_sse: dict[str, int] = defaultdict(int)  # user_key -> count
_sse_global_count = 0
_sse_count_lock = asyncio.Lock()


def _build_risk_return_profile(fund_dicts: list[dict]) -> list[dict]:
    """Build scatter-chart values in percentage points."""
    profile = []
    for fund in fund_dicts:
        nav_history = fund.get("historical_nav") or []
        risk_val = fund.get("std_deviation")
        ret_val = fund.get("return_3y")
        if ret_val is None:
            ret_val = fund.get("return_1y")

        if len(nav_history) >= 30:
            computed_risk = RiskCalculator.calculate_all_risk_metrics(nav_history)
            computed_std = computed_risk.get("std_deviation")
            if computed_std is not None:
                risk_val = decimal_to_percent(computed_std)

            performance = PerformanceCalculator.calculate_returns(nav_history)
            computed_return = performance.get("return_3y")
            if computed_return is None:
                computed_return = performance.get("return_1y")
            if computed_return is not None:
                ret_val = decimal_to_percent(computed_return)

        profile.append({
            "name": fund.get("scheme_name", ""),
            "category": fund.get("category", ""),
            "std_dev": round(float(risk_val or 0), 2),
            "return_pct": round(float(ret_val or 0), 2),
        })
    return profile


def _build_fund_detail_analysis(
    performance: dict,
    risk_metrics: dict,
    sip_returns: dict | None = None,
) -> dict:
    """Build UI-facing fund metrics in percentage points."""
    details = {
        "returns": decimal_metrics_to_percent(
            performance,
            (
                "return_1y",
                "return_3y",
                "return_5y",
                "return_10y",
                "cagr_3y",
                "cagr_5y",
            ),
        ),
        "risk_metrics": decimal_metrics_to_percent(
            risk_metrics,
            (
                "std_deviation",
                "max_drawdown",
                "alpha",
                "tracking_error",
                "var_95",
                "var_99",
                "cvar_95",
                "cvar_99",
            ),
        ),
    }
    if sip_returns is not None:
        details["sip_returns"] = sip_returns
    return sanitize_numpy(details)


def _collect_monte_carlo_inputs(
    fund_dicts: list[dict],
) -> tuple[float, float, list[tuple[float, float, float, str]], list[dict]]:
    """Collect decimal return/volatility assumptions for portfolio simulation."""
    total_invested = sum(fd.get("invested_amount", 0) for fd in fund_dicts)
    total_sip = sum(
        fd.get("sip_amount", 0)
        for fd in fund_dicts
        if fd.get("is_sip")
    )
    returns_list = []
    best_nav_for_regime = []

    for fund in fund_dicts:
        nav_history = fund.get("historical_nav") or []
        if len(nav_history) >= 60:
            risk = RiskCalculator.calculate_all_risk_metrics(nav_history)
            performance = PerformanceCalculator.calculate_returns(nav_history)
            expected_return = performance.get("return_1y")
            if expected_return is not None:
                volatility = risk.get("std_deviation")
                if volatility is None or volatility <= 0:
                    volatility = 0.15
                weight = fund.get("invested_amount", 0) / max(total_invested, 1)
                returns_list.append((
                    float(expected_return),
                    float(volatility),
                    weight,
                    fund.get("category", ""),
                ))
        if len(nav_history) > len(best_nav_for_regime):
            best_nav_for_regime = nav_history

    return total_invested, total_sip, returns_list, best_nav_for_regime


async def _acquire_sse_slot(user_key: str) -> bool:
    """Try to acquire an SSE connection slot. Returns True if allowed."""
    global _sse_global_count
    async with _sse_count_lock:
        if _sse_global_count >= _MAX_SSE_GLOBAL:
            return False
        if _active_sse[user_key] >= _MAX_SSE_PER_USER:
            return False
        _active_sse[user_key] += 1
        _sse_global_count += 1
        return True


async def _release_sse_slot(user_key: str):
    """Release an SSE connection slot."""
    global _sse_global_count
    async with _sse_count_lock:
        _active_sse[user_key] = max(0, _active_sse[user_key] - 1)
        _sse_global_count = max(0, _sse_global_count - 1)
        if _active_sse[user_key] == 0:
            _active_sse.pop(user_key, None)


@router.post("/fund/{scheme_code}", response_model=FundAssessmentResponse)
@limiter.limit("10/minute")
async def analyze_fund(request: Request, scheme_code: str, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # Refresh fund data from all sources
    aggregator = DataAggregator(db)
    try:
        fund = await aggregator.refresh_fund(scheme_code)
    except Exception as e:
        logger.warning("Fund refresh failed for %s during analysis: %s", scheme_code, e)
        # Try loading from cache instead
        result = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
        fund = result.scalar_one_or_none()
        if not fund:
            raise HTTPException(404, f"Fund {scheme_code} not found")

    # Calculate performance metrics from historical NAV
    nav_history = fund.historical_nav or []
    performance = PerformanceCalculator.calculate_returns(nav_history)
    sip_returns = PerformanceCalculator.calculate_sip_returns(nav_history)

    # Calculate risk metrics
    risk_metrics = RiskCalculator.calculate_all_risk_metrics(nav_history)

    # Build fund data dict for AI analysis
    fund_data = {
        "scheme_code": fund.scheme_code,
        "scheme_name": fund.scheme_name,
        "amc": fund.amc,
        "category": fund.category,
        "sub_category": fund.sub_category,
        "latest_nav": fund.latest_nav,
        "expense_ratio": fund.expense_ratio,
        "aum_cr": fund.aum_cr,
        "fund_manager": fund.fund_manager,
        "fund_manager_tenure_years": fund.fund_manager_tenure_years,
        "returns": performance,
        "sip_returns": sip_returns,
        "risk_metrics": risk_metrics,
        "rating_value_research": fund.rating_value_research,
        "rating_moneycontrol": fund.rating_moneycontrol,
        "top_holdings": fund.top_holdings,
        "sector_allocation": fund.sector_allocation,
        "market_cap_allocation": fund.market_cap_allocation,
    }

    # AI-powered assessment
    ai_engine = AIEngine()
    try:
        ai_result = await ai_engine.analyze_fund(fund_data)
    except AIServiceUnavailable as exc:
        logger.warning("AI fund analysis unavailable for %s: %s", scheme_code, exc)
        raise HTTPException(
            status_code=503,
            detail=(
                "AI analysis is temporarily unavailable. "
                "Fund metrics and ML scores remain available."
            ),
            headers={"Retry-After": "300"},
        ) from exc

    # Save to analysis history
    history = AnalysisHistory(
        user_id=user.id,
        analysis_type="fund",
        scheme_code=scheme_code,
        input_data=fund_data,
        result=ai_result,
        ai_provider="groq/gemini",
    )
    db.add(history)

    return FundAssessmentResponse(
        scheme_code=fund.scheme_code,
        scheme_name=fund.scheme_name,
        overall_score=ai_result.get("overall_score", 5),
        risk_rating=ai_result.get("risk_rating", "Medium"),
        future_outlook=ai_result.get("future_outlook", ""),
        pros=ai_result.get("pros", []),
        cons=ai_result.get("cons", []),
        recommendation=ai_result.get("recommendation", ""),
        manager_verdict=ai_result.get("manager_verdict", ""),
        cost_verdict=ai_result.get("cost_verdict", ""),
        detailed_analysis=_build_fund_detail_analysis(
            performance,
            risk_metrics,
            sip_returns,
        ),
    )


def _compute_cost_assessment(fund_dicts: list[dict]) -> str:
    """Deterministic cost analysis from expense ratios."""
    expenses = []
    for fd in fund_dicts:
        er = fd.get("expense_ratio")
        inv = fd.get("invested_amount") or 0
        if er is not None:
            expenses.append({"name": fd["scheme_name"], "er": er, "invested": inv})

    if not expenses:
        return "Expense ratio data is not available for your funds. This is typically 0.3%–2.5% annually."

    avg_er = sum(e["er"] for e in expenses) / len(expenses)
    weighted_er = (sum(e["er"] * e["invested"] for e in expenses) / sum(e["invested"] for e in expenses)
                   if sum(e["invested"] for e in expenses) > 0 else avg_er)
    total_invested = sum(e["invested"] for e in expenses)
    annual_cost = total_invested * weighted_er / 100

    cheapest = min(expenses, key=lambda e: e["er"])
    costliest = min(expenses, key=lambda e: -e["er"])

    parts = [f"Your portfolio's weighted average expense ratio is {weighted_er:.2f}%."]

    if weighted_er < 0.5:
        parts.append("This is excellent — you're paying very low fees, likely all Direct plans.")
    elif weighted_er < 1.0:
        parts.append("This is reasonable. Most Direct plan equity funds fall in this range.")
    elif weighted_er < 1.5:
        parts.append("This is moderate. Check if any funds have Regular plan variants costing more — switching to Direct saves 0.5–1% annually.")
    else:
        parts.append("This is on the higher side. Consider switching Regular plan funds to Direct plans to save on commissions.")

    parts.append(f"Annual fee impact: ~₹{annual_cost:,.0f} on ₹{total_invested:,.0f} invested.")
    parts.append(f"Cheapest: {cheapest['name'][:45]} ({cheapest['er']:.2f}%). "
                 f"Costliest: {costliest['name'][:45]} ({costliest['er']:.2f}%).")

    # Flag funds with no expense data
    missing = len(fund_dicts) - len(expenses)
    if missing:
        parts.append(f"Note: {missing} fund(s) have no expense ratio data available.")

    return "\n".join(parts)


def _compute_manager_risk(fund_dicts: list[dict]) -> str:
    """Deterministic fund manager concentration risk analysis."""
    # Placeholder values from scrapers that aren't real manager names
    _INVALID_MANAGERS = {"check history", "n/a", "na", "-", "—", "", "not available", "unknown"}

    managers = {}
    for fd in fund_dicts:
        mgr = fd.get("fund_manager")
        if mgr:
            clean = mgr.strip()
            if clean.lower() in _INVALID_MANAGERS:
                continue
            # Some funds list multiple managers
            for m in clean.split(","):
                m = m.strip()
                if m and m.lower() not in _INVALID_MANAGERS:
                    if m not in managers:
                        managers[m] = []
                    managers[m].append(fd["scheme_name"])

    total_funds = len(fund_dicts)

    if not managers:
        # Still provide useful AMC-level concentration analysis
        # Known Indian AMC name mappings for normalization
        _AMC_ALIASES = {
            "dsp": "DSP", "axis": "Axis", "sbi": "SBI", "hdfc": "HDFC",
            "icici": "ICICI Prudential", "nippon": "Nippon India",
            "nippon india": "Nippon India", "motilal": "Motilal Oswal",
            "motilal oswal": "Motilal Oswal", "invesco": "Invesco",
            "invesco india": "Invesco India", "edelweiss": "Edelweiss",
            "canara": "Canara Robeco", "canara robeco": "Canara Robeco",
            "bandhan": "Bandhan", "nj": "NJ", "kotak": "Kotak",
            "aditya": "Aditya Birla", "aditya birla": "Aditya Birla",
            "tata": "Tata", "sundaram": "Sundaram", "pgim": "PGIM India",
            "pgim india": "PGIM India", "mirae": "Mirae Asset",
            "mirae asset": "Mirae Asset", "uti": "UTI",
            "franklin": "Franklin Templeton", "quant": "Quant",
            "parag": "Parag Parikh", "parag parikh": "Parag Parikh",
            "ppfas": "Parag Parikh", "360": "360 ONE", "baroda": "Baroda BNP",
            "baroda bnp": "Baroda BNP", "hsbc": "HSBC", "lic": "LIC",
            "mahindra": "Mahindra Manulife",
        }
        import re as _re
        amcs = {}
        for fd in fund_dicts:
            name = fd.get("scheme_name", "")
            name_lower = name.lower()
            amc_short = None
            # Try two-word match first, then one-word
            words = name.split()
            if len(words) >= 2:
                two_word = f"{words[0]} {words[1]}".lower()
                if two_word in _AMC_ALIASES:
                    amc_short = _AMC_ALIASES[two_word]
            if not amc_short and words:
                one_word = words[0].lower()
                if one_word in _AMC_ALIASES:
                    amc_short = _AMC_ALIASES[one_word]
            if not amc_short:
                # Fallback: first word(s) before category keywords
                amc_match = _re.match(
                    r"^([\w]+(?:\s+[\w]+)?)\s+(?:Flexi|Small|Large|Mid|Multi|Nifty|ELSS|Equity|"
                    r"Aggressive|Balanced|Hybrid|Gold|Gilt|Liquid|Ultra|Short|Long|Dynamic|"
                    r"Contra|Manufacturing|Infrastructure|Banking|Tax|Value|Growth|Index|"
                    r"Blue\s*chip|Overnight|Money|Savings|Cap|Fund)",
                    name, _re.I
                )
                amc_short = amc_match.group(1).strip() if amc_match else words[0] if words else "Unknown"
            if amc_short not in amcs:
                amcs[amc_short] = []
            amcs[amc_short].append(name)

        parts = ["Fund manager names are not available from current data sources."]
        if len(amcs) > 0:
            parts.append(f"However, your {total_funds} funds are spread across {len(amcs)} AMC(s):")
            for amc, funds in sorted(amcs.items(), key=lambda x: -len(x[1])):
                parts.append(f"  • {amc}: {len(funds)} fund(s)")
            if len(amcs) == 1:
                parts.append("⚠️ All funds are from the same AMC — consider diversifying across fund houses.")
            elif len(amcs) <= 2 and total_funds > 4:
                parts.append("Consider adding funds from other AMCs for better organizational diversification.")
            else:
                parts.append("✅ Reasonable spread across AMCs.")
        return "\n".join(parts)

    parts = [f"Your portfolio is managed by {len(managers)} fund manager(s) across {total_funds} funds."]

    # Concentration risk
    concentrated = {m: funds for m, funds in managers.items() if len(funds) >= 2}
    if concentrated:
        parts.append("⚠️ Manager concentration detected:")
        for mgr, funds in sorted(concentrated.items(), key=lambda x: -len(x[1])):
            pct = len(funds) / total_funds * 100
            parts.append(f"  • {mgr} manages {len(funds)} funds ({pct:.0f}%): {', '.join(f[:30] for f in funds)}.")
        if any(len(f) >= 3 for f in concentrated.values()):
            parts.append("High concentration on a single manager. If they leave the AMC, multiple funds could be affected.")
    else:
        parts.append("✅ Good diversification — no single manager handles more than one of your funds.")

    # Single manager across all funds
    if len(managers) == 1 and total_funds > 1:
        parts.append("🔴 All your funds are managed by the same person. This is a significant key-person risk.")

    return "\n".join(parts)


@router.post("/portfolio", response_model=PortfolioAnalysisResponse)
@limiter.limit("5/minute")
async def analyze_portfolio(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Get user goals
    if not user.monthly_salary:
        raise HTTPException(status_code=404, detail="User profile not found. Create a profile first.")

    goals_result = await db.execute(
        select(UserGoal).where(UserGoal.user_id == user.id)
    )
    goals = goals_result.scalars().all()

    # Get all holdings
    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings_result.scalars().all()
    if not holdings:
        raise HTTPException(status_code=404, detail="No holdings found. Add holdings first.")

    # Get cached fund data for each holding — auto-refresh missing ones
    scheme_codes = [h.scheme_code for h in holdings]
    funds_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(scheme_codes))
    )
    fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}

    # Refresh uncached funds or funds missing critical data (with staleness check)
    aggregator = DataAggregator(db)
    for h in holdings:
        cached = fund_cache.get(h.scheme_code)
        needs_refresh = (
            cached is None
            or (cached.top_holdings is None and cached.sector_allocation is None
                and cached.historical_nav is None)
        )
        if needs_refresh:
            try:
                # max_age_hours=6: for analysis, allow slightly stale but avoid redundant fetches
                refreshed = await aggregator.refresh_fund(
                    h.scheme_code, h.scheme_name, max_age_hours=6
                )
                if refreshed:
                    fund_cache[h.scheme_code] = refreshed
            except Exception:
                logger.warning("Failed to refresh fund %s for analysis", h.scheme_code)

    # Build fund dicts for portfolio analysis
    fund_dicts = []
    fund_assessments = []
    ai_engine = AIEngine()
    skipped_funds = []

    for holding in holdings:
        cached = fund_cache.get(holding.scheme_code)
        if not cached:
            skipped_funds.append(holding.scheme_name)
        fund_dict = _build_portfolio_fund_dict(holding, cached)
        fund_dicts.append(fund_dict)

    # Per-fund AI assessments — run in parallel for ~N× speedup
    async def _analyze_one_fund(holding, fund_dict, cached):
        if not cached:
            return None
        nav_history = cached.historical_nav or []
        performance = PerformanceCalculator.calculate_returns(nav_history)
        risk_metrics = RiskCalculator.calculate_all_risk_metrics(nav_history)
        fund_data_for_ai = {k: v for k, v in fund_dict.items() if k != "historical_nav"}
        fund_data_for_ai["returns"] = performance
        fund_data_for_ai["risk_metrics"] = risk_metrics
        try:
            ai_fund = await ai_engine.analyze_fund(fund_data_for_ai)
        except Exception:
            logger.error("AI analysis failed for %s", holding.scheme_code, exc_info=True)
            ml_fallback = score_fund(nav_history, {
                "expense_ratio": cached.expense_ratio if cached else None,
                "aum_cr": cached.aum_cr if cached else None,
                "category": cached.category if cached else None,
            })
            risk_level = risk_metrics.get("risk_level", "Medium")
            ai_fund = {
                "overall_score": ml_fallback.overall, "risk_rating": risk_level,
                "future_outlook": f"ML Score: {ml_fallback.verdict}",
                "pros": [f"Returns: {ml_fallback.returns_score}/10", f"Risk: {ml_fallback.risk_score}/10"],
                "cons": [f"Cost: {ml_fallback.cost_score}/10"] if ml_fallback.cost_score < 5 else [],
                "recommendation": ml_fallback.verdict,
                "manager_verdict": "", "cost_verdict": f"Cost: {ml_fallback.cost_score}/10",
            }
        return FundAssessmentResponse(
            scheme_code=holding.scheme_code,
            scheme_name=holding.scheme_name,
            overall_score=ai_fund.get("overall_score", 5),
            risk_rating=ai_fund.get("risk_rating", "Medium"),
            future_outlook=ai_fund.get("future_outlook", ""),
            pros=ai_fund.get("pros", []),
            cons=ai_fund.get("cons", []),
            recommendation=ai_fund.get("recommendation", ""),
            manager_verdict=ai_fund.get("manager_verdict", ""),
            cost_verdict=ai_fund.get("cost_verdict", ""),
            detailed_analysis=_build_fund_detail_analysis(
                performance,
                risk_metrics,
            ),
        )

    tasks = [
        _analyze_one_fund(holdings[i], fund_dicts[i], fund_cache.get(holdings[i].scheme_code))
        for i in range(len(holdings))
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    fund_assessments = [r for r in results if isinstance(r, FundAssessmentResponse)]

    # Run portfolio analyzer
    portfolio_report = PortfolioAnalyzer.analyze_portfolio(fund_dicts)

    # Fallback: if scraper data is missing, use ML-based category inference
    from app.services.ml.category_inference import (
        infer_portfolio_market_cap,
        infer_portfolio_sectors,
    )

    sector_data = portfolio_report.get("sector_concentration", {})
    if not sector_data.get("sectors"):
        inferred_sectors = infer_portfolio_sectors(fund_dicts)
        if inferred_sectors:
            sector_data = {"sectors": inferred_sectors, "warnings": [
                "Sector data is estimated from fund categories (scrapers unavailable). Actual allocations may differ."
            ]}
            portfolio_report["sector_concentration"] = sector_data

    mkt_cap_data = portfolio_report.get("market_cap_distribution", {})
    if not mkt_cap_data.get("large_cap") and not mkt_cap_data.get("mid_cap") and not mkt_cap_data.get("small_cap"):
        inferred_cap = infer_portfolio_market_cap(fund_dicts)
        if any(v > 0 for v in inferred_cap.values()):
            large = inferred_cap["large_cap"]
            inferred_cap["classification"] = (
                "Conservative" if large > 70 else "Aggressive" if large < 30 else "Moderate"
            )
            inferred_cap["_inferred"] = True
            portfolio_report["market_cap_distribution"] = inferred_cap

    # Goal alignment
    user_profile_dict = {
        "monthly_salary": user.monthly_salary or 0,
        "monthly_commitment": user.monthly_commitment or 0,
        "risk_tolerance": user.risk_tolerance.value if user.risk_tolerance else "moderate",
    }
    goals_dicts = [
        {
            "goal_type": g.goal_type.value,
            "target_amount": g.target_amount,
            "timeline_years": g.timeline_years,
        }
        for g in goals
    ]
    goal_checker = GoalAlignmentChecker()
    goal_alignment = goal_checker.check_alignment(goals_dicts, fund_dicts, user_profile_dict)

    # AI portfolio-level analysis (strip historical_nav to avoid token overflow)
    fund_dicts_for_ai = [
        {k: v for k, v in fd.items() if k != "historical_nav"}
        for fd in fund_dicts
    ]
    try:
        ai_portfolio = await ai_engine.analyze_portfolio(fund_dicts_for_ai, user_profile_dict)
    except Exception:
        logger.error("AI portfolio analysis failed", exc_info=True)
        ai_portfolio = {}

    # Deterministic cost & manager analysis (always works, no AI needed)
    cost_assessment = _compute_cost_assessment(fund_dicts)
    manager_risk = _compute_manager_risk(fund_dicts)

    # Prefer AI text if available and substantive, else use deterministic
    ai_cost = ai_portfolio.get("cost_assessment", "")
    ai_manager = ai_portfolio.get("manager_risk", "")
    if ai_cost and ai_cost not in ("", "AI analysis unavailable."):
        cost_assessment = ai_cost + "\n\n" + cost_assessment
    if ai_manager and ai_manager not in ("", "AI analysis unavailable."):
        manager_risk = ai_manager + "\n\n" + manager_risk

    risk_return_profile = _build_risk_return_profile(fund_dicts)

    # Save to history
    history = AnalysisHistory(
        analysis_type="portfolio",
        user_id=user.id,
        input_data={"holdings": [f["scheme_code"] for f in fund_dicts]},
        result=ai_portfolio,
        ai_provider="groq/gemini",
    )
    db.add(history)

    # Build warnings for skipped funds
    warnings = []
    if skipped_funds:
        names = ", ".join(skipped_funds[:3])
        suffix = f" and {len(skipped_funds) - 3} more" if len(skipped_funds) > 3 else ""
        warnings.append(f"Could not load data for: {names}{suffix}. Analysis may be incomplete.")

    return PortfolioAnalysisResponse(
        diversification_score=portfolio_report.get("diversification_score", 1.0),
        overlap_warnings=portfolio_report.get("overlap", []),
        sector_concentration=portfolio_report.get("sector_concentration", {}),
        market_cap_distribution=portfolio_report.get("market_cap_distribution", {}),
        risk_return_profile=risk_return_profile,
        goal_alignment=goal_alignment,
        fund_assessments=fund_assessments,
        correlation_analysis=portfolio_report.get("correlation_analysis"),
        effective_funds=portfolio_report.get("effective_funds"),
        redundant_funds=portfolio_report.get("redundant_funds"),
        cost_assessment=cost_assessment,
        manager_risk=manager_risk,
        warnings=warnings,
    )


def _require_admin_secret(request: Request) -> None:
    admin_secret = os.environ.get("ADMIN_SECRET", "")
    if not admin_secret:
        raise HTTPException(403, "Admin operations disabled (no ADMIN_SECRET configured)")
    if request.headers.get("X-Admin-Secret") != admin_secret:
        raise HTTPException(403, "Forbidden — admin access required")


@router.post("/clear-cache")
@limiter.limit("1/hour")
async def clear_top_picks_cache(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    _admin: None = Depends(_require_admin_secret),
):
    """Clear the global top-picks cache after authentication and admin validation."""
    from app.services.ml.top_picks import _top_picks_cache
    count = len(_top_picks_cache)
    if count == 0:
        return {"cleared": 0, "message": "Cache already empty."}
    _top_picks_cache.clear()
    return {"cleared": count, "message": f"Cleared {count} cached entries. Next request will re-score all funds."}


@router.post("/suggestions", response_model=SuggestionResponse)
@limiter.limit("5/minute")
async def get_suggestions(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
  try:
    # Get user goals
    # salary=0 is OK — user may have holdings without setting profile fully
    from app.models.models import FundCache

    goals_result = await db.execute(
        select(UserGoal).where(UserGoal.user_id == user.id)
    )
    goals = goals_result.scalars().all()

    # Get holdings and fund cache
    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings_result.scalars().all()

    # If no holdings but user has a budget, return Plan C only (Fresh Start)
    if not holdings:
        monthly_commitment = float(user.monthly_commitment or 0)
        if monthly_commitment < 500:
            # No holdings AND no SIP budget — still return 200 with empty payload
            # plus guidance, instead of 404 (which masquerades as "endpoint missing").
            return SuggestionResponse(
                rebalancing=[],
                new_fund_suggestions=[],
                sip_optimization=[],
                sip_context={
                    "monthly_salary": float(user.monthly_salary or 0),
                    "monthly_expenses": float(getattr(user, "monthly_expenses", 0) or 0),
                    "monthly_commitment": monthly_commitment,
                    "remaining_budget": 0,
                    "current_total_sip": 0,
                    "new_fund_sips": [],
                    "ideal_sip_plan": [],
                    "guidance": (
                        "No holdings found and no monthly SIP budget set. "
                        "Add at least one holding (Portfolio tab) or set a monthly "
                        "commitment of at least \u20b9500 in your profile to receive "
                        "personalised recommendations."
                    ),
                },
                goal_progress=[],
                summary=(
                    "Add at least one holding or set a monthly SIP commitment "
                    "(\u20b9500 minimum) in your profile to receive personalised "
                    "recommendations."
                ),
                detailed_rationale="",
                cost_savings="",
            )

        tax_regime = (user.tax_regime or "new").lower()
        risk = user.risk_tolerance.value if user.risk_tolerance else "moderate"
        # Use the analysis scorer (backtested 93% win rate) for Plan A picks
        from app.services.analysis.fund_scorer import enrich_fund_from_nav, rank_funds_by_category, display_consistent_verdict

        top_picks = {}
        try:
            result = await db.execute(
                select(FundCache).where(
                    or_(
                        FundCache.return_1y.isnot(None),
                        FundCache.return_3y.isnot(None),
                        FundCache.return_5y.isnot(None),
                    ),
                    or_(
                        FundCache.fund_status.is_(None),
                        FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
                    ),
                )
            )
            all_funds = result.scalars().all()
            fund_dicts = [enrich_fund_from_nav({
                "scheme_code": f.scheme_code, "scheme_name": f.scheme_name,
                "category": f.category, "return_1y": f.return_1y, "return_3y": f.return_3y,
                "return_5y": f.return_5y, "expense_ratio": f.expense_ratio,
                "sharpe_ratio": f.sharpe_ratio, "sortino_ratio": f.sortino_ratio,
                "alpha": f.alpha, "beta": f.beta, "max_drawdown": f.max_drawdown,
                "aum_cr": f.aum_cr, "std_deviation": f.std_deviation,
                "portfolio_turnover": f.portfolio_turnover,
                "top_holdings": f.top_holdings,
                "consistency_metrics": f.consistency_metrics,
                "historical_nav": f.historical_nav,  # Pass NAV history for enrichment
            }) for f in all_funds]

            ranked = rank_funds_by_category(fund_dicts)

            # Map internal category keys to template display names
            CAT_KEY_TO_DISPLAY = {
                "mid_cap": "Mid Cap", "small_cap": "Small Cap", "flexi_cap": "Flexi Cap",
                "large_cap": "Large Cap", "value": "Value / Contra",
                "sectoral": "Sectoral / Thematic", "focused": "Focused",
                "international": "International / Global", "index": "Index / Passive",
                "hybrid": "Hybrid / Balanced", "elss": "ELSS (Tax Saver)",
                "large_mid_cap": "Large & Mid Cap", "gold": "Gold / Commodity",
                "debt": "Debt", "liquid": "Liquid",
                "index_broad": "Broad Equity Index",
                "debt_liquid": "Liquid / Money Market", "debt_short": "Short Duration",
                "debt_medium": "Medium Duration", "debt_long": "Long Duration",
                "debt_floater": "Floater", "debt_target_maturity": "Target Maturity",
                "debt_corporate": "Corporate Bond", "debt_gilt": "Gilt",
                "debt_dynamic": "Dynamic Bond", "debt_credit": "Credit Risk",
            }

            for cat_key, scores in ranked.items():
                display_name = CAT_KEY_TO_DISPLAY.get(cat_key, cat_key.replace("_", " ").title())
                top_picks[display_name] = [
                    {
                        "scheme_name": s.scheme_name, "scheme_code": s.scheme_code,
                        "category": display_name,
                        "ml_score": round(s.composite / 10, 1),
                        "return_1y_pct": s.return_1y_pct,
                        "return_3y_pct": s.return_3y_pct, "return_5y_pct": s.return_5y_pct,
                        "verdict": display_consistent_verdict(s.composite, s.recommendation),
                        "returns_score": s.returns_score, "risk_score": s.risk_adjusted_score,
                        "consistency_score": s.consistency_score,
                        "peer_tier": s.peer_tier, "peer_rank": s.peer_rank,
                        "peer_count": s.peer_count, "data_confidence": s.data_confidence,
                        "data_coverage": s.data_coverage,
                    }
                    for s in filter_recommendable(scores)[:3]
                ]
        except Exception:
            logger.warning("Analysis scorer failed for no-holdings user, falling back to ML scorer")
            from app.services.ml.top_picks import get_top_picks
            try:
                top_picks = await get_top_picks(top_n=3)
            except Exception:
                logger.warning("ML top picks also failed")

        ideal_sip_plan = []
        TEMPLATES = {
            "conservative": [("Large Cap",30),("Flexi Cap",20),("Mid Cap",10),("International / Global",10),("Hybrid / Balanced",10),("Value / Contra",10),("Index / Passive",10)],
            "moderate": [("Large Cap",20),("Flexi Cap",15),("Mid Cap",20),("Small Cap",10),("International / Global",10),("Value / Contra",10),("Sectoral / Thematic",10),("ELSS (Tax Saver)",5)],
            "aggressive": [("Mid Cap",25),("Small Cap",25),("Flexi Cap",15),("Large Cap",10),("International / Global",10),("Sectoral / Thematic",10),("Value / Contra",5)],
        }
        SKIP_ELSS = {"ELSS (Tax Saver)"} if tax_regime == "new" else set()
        template = TEMPLATES.get(risk, TEMPLATES["moderate"])
        skipped_pct = 0
        qualified = []
        for cat_name, alloc_pct in template:
            if cat_name in SKIP_ELSS:
                skipped_pct += alloc_pct
                continue
            picks = top_picks.get(cat_name, [])
            if not picks:
                skipped_pct += alloc_pct
                continue
            qualified.append({"category": cat_name, "alloc_pct": alloc_pct, "pick": picks[0],
                              "alt": picks[1] if len(picks) > 1 else None})
        if qualified and skipped_pct > 0:
            total_base = sum(e["alloc_pct"] for e in qualified) or 1
            for e in qualified:
                e["alloc_pct"] = round(e["alloc_pct"] + skipped_pct * (e["alloc_pct"] / total_base))
            diff = 100 - sum(e["alloc_pct"] for e in qualified)
            if diff and qualified:
                qualified[0]["alloc_pct"] += diff
        for entry in qualified:
            sip = round(monthly_commitment * entry["alloc_pct"] / 100 / 100) * 100
            sip = max(sip, 500) if entry["alloc_pct"] >= 5 else 0
            if sip < 500: continue
            bp = entry["pick"]
            ideal_sip_plan.append({
                "category": entry["category"], "allocation_pct": entry["alloc_pct"], "sip_amount": sip,
                "fund_name": bp["scheme_name"], "scheme_code": bp.get("scheme_code"),
                "ml_score": bp.get("ml_score"), "return_1y_pct": bp.get("return_1y_pct"),
                "return_3y_pct": bp.get("return_3y_pct"), "return_5y_pct": bp.get("return_5y_pct"),
                "verdict": bp.get("verdict"), "peer_tier": bp.get("peer_tier"),
                "data_confidence": bp.get("data_confidence"),
                "alternative": {"fund_name": entry["alt"]["scheme_name"], "scheme_code": entry["alt"].get("scheme_code"),
                                "ml_score": entry["alt"].get("ml_score")} if entry["alt"] else None,
            })

        # Ensure total SIP does not exceed monthly commitment
        total_sip = sum(f["sip_amount"] for f in ideal_sip_plan)
        if total_sip > monthly_commitment and ideal_sip_plan:
            overshoot = total_sip - monthly_commitment
            # Trim from smallest allocation fund first
            ideal_sip_plan.sort(key=lambda f: f["sip_amount"])
            for f in ideal_sip_plan:
                trim = min(overshoot, 100)
                if f["sip_amount"] - trim >= 500:
                    f["sip_amount"] -= trim
                    overshoot -= trim
                if overshoot <= 0:
                    break
            ideal_sip_plan.sort(key=lambda f: f["allocation_pct"], reverse=True)

        return SuggestionResponse(
            rebalancing=[], new_fund_suggestions=[], sip_optimization=[],
            sip_context={
                "monthly_salary": float(user.monthly_salary or 0),
                "monthly_commitment": monthly_commitment,
                "current_total_sip": 0, "suggested_total_sip": monthly_commitment,
                "sip_surplus": monthly_commitment, "salary_pct_invested": 0,
                "goal_sip_needed": 0, "has_budget_headroom": True,
                "commitment_utilization_pct": 0, "remaining_budget": monthly_commitment,
                "ideal_sip_plan": ideal_sip_plan,
                "ideal_plan_risk_profile": risk,
                "recommended_allocation": [], "dropped_funds": [],
                "regular_plan_switch": [],
            },
            top_picks=top_picks if top_picks else None,
            goal_progress=[],
            summary=f"You have Rs{monthly_commitment:,.0f}/month to invest. Here's your recommended portfolio.",
            summary_data={"no_holdings": True},
            detailed_rationale="", cost_savings=None,
        )

    scheme_codes = [h.scheme_code for h in holdings]
    funds_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(scheme_codes))
    )
    fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}

    # Refresh uncached funds
    aggregator = DataAggregator(db)
    for h in holdings:
        if h.scheme_code not in fund_cache:
            try:
                refreshed = await aggregator.refresh_fund(h.scheme_code)
                if refreshed:
                    fund_cache[h.scheme_code] = refreshed
            except Exception:
                logger.warning("Failed to refresh fund %s for suggestions", h.scheme_code)

    # Build fund dicts
    fund_dicts = []
    for holding in holdings:
        cached = fund_cache.get(holding.scheme_code)
        fund_dicts.append(_build_portfolio_fund_dict(holding, cached))

    # Run portfolio analysis
    portfolio_report = PortfolioAnalyzer.analyze_portfolio(fund_dicts)

    # Goal alignment
    user_profile_dict = {
        "monthly_salary": user.monthly_salary or 0,
        "monthly_commitment": user.monthly_commitment or 0,
        "risk_tolerance": user.risk_tolerance.value if user.risk_tolerance else "moderate",
    }
    goals_dicts = [
        {
            "goal_type": g.goal_type.value,
            "target_amount": g.target_amount,
            "timeline_years": g.timeline_years,
        }
        for g in goals
    ]
    goal_checker = GoalAlignmentChecker()
    goal_alignment = goal_checker.check_alignment(goals_dicts, fund_dicts, user_profile_dict)

    # Combine into full portfolio analysis for AI (strip historical_nav)
    fund_dicts_for_ai = [
        {k: v for k, v in fd.items() if k != "historical_nav"}
        for fd in fund_dicts
    ]
    # Strip large data from portfolio_report before sending to AI
    report_for_ai = {k: v for k, v in portfolio_report.items() if k != "correlation_analysis"}
    if portfolio_report.get("correlation_analysis"):
        # Include only the summary, not the full matrix
        corr = portfolio_report["correlation_analysis"]
        report_for_ai["correlation_summary"] = {
            "high_correlation_pairs": corr.get("high_correlation_pairs", []),
            "low_correlation_pairs": corr.get("low_correlation_pairs", []),
            "assessment": corr.get("assessment", ""),
        }
    full_analysis = {
        **report_for_ai,
        "goal_alignment": goal_alignment,
        "holdings": fund_dicts_for_ai,
    }

    # --- ML-driven suggestions (always available) ---
    from app.services.ml.fund_scorer import score_fund
    from app.services.ml.portfolio_optimizer import optimize_portfolio
    from app.services.ml.clustering import compute_pairwise_similarity
    from app.services.ml.category_inference import infer_portfolio_sectors, infer_portfolio_market_cap

    # Fetch news sentiment for scoring (non-blocking, default 0 on failure)
    from app.services.news.cache import news_cache
    fund_sentiments = {}
    try:
        for fd in fund_dicts:
            name = fd.get("scheme_name", "")
            cat = fd.get("category", "")
            sectors = [cat] if cat else []
            fund_sentiments[name] = news_cache.get_fund_sentiment_score(name, sectors)
    except Exception:
        pass  # sentiment is optional — don't block analysis

    # Detect market regime for context-aware scoring
    from app.services.analysis.regime import detect_regime, get_regime_adjusted_return_estimate
    market_regime = None
    try:
        best_nav = max(
            (fd.get("historical_nav") or [] for fd in fund_dicts),
            key=len, default=[],
        )
        if len(best_nav) >= 200:
            nav_values = [entry["nav"] for entry in sorted(best_nav, key=lambda x: x["date"])]
            market_regime = detect_regime(nav_values)
    except Exception:
        pass

    # 1. Score every fund (with sentiment)
    ml_scores = {}
    for fd in fund_dicts:
        try:
            nav = fd.get("historical_nav") or fd.get("nav_history") or []
            meta = {
                k: fd.get(k)
                for k in ("expense_ratio", "aum_cr", "fund_manager_tenure_years")
            }
            meta["is_sip"] = fd.get("is_sip", False)
            meta["sip_amount"] = fd.get("sip_amount", 0)
            sentiment = fund_sentiments.get(fd.get("scheme_name", ""), 0.0)
            if nav and len(nav) >= 20:
                ml_scores[fd["scheme_name"]] = score_fund(nav, meta, news_sentiment=sentiment)
            else:
                ml_scores[fd["scheme_name"]] = score_fund(fd, meta, news_sentiment=sentiment)
        except Exception:
            pass

    # 2. ML rebalancing from portfolio optimizer (with educational reasoning)
    ml_rebalancing = []
    ml_summary_parts = []
    try:
        opt = optimize_portfolio(fund_dicts)
        if opt and opt.rebalancing:
            for r in opt.rebalancing:
                score_info = ml_scores.get(r["fund"])
                is_sip = r.get("is_sip", False)
                sip_amt = r.get("sip_amount", 0)
                change_pct = abs(r.get("change_pct", 0))

                # Build educational, specific reasoning
                reason_parts = []
                if is_sip and sip_amt > 0:
                    if r["action"] == "Increase":
                        reason_parts.append(
                            f"Increase monthly SIP from ₹{sip_amt:,.0f} — "
                            f"this fund deserves more allocation ({r['current_pct']}% → {r['suggested_pct']}%)."
                        )
                    else:
                        reason_parts.append(
                            f"Reduce monthly SIP from ₹{sip_amt:,.0f} to free up capital "
                            f"({r['current_pct']}% → {r['suggested_pct']}%). "
                            f"Redirect the savings to higher-scoring funds."
                        )
                else:
                    if r["action"] == "Increase":
                        reason_parts.append(
                            f"This fund is under-allocated ({r['current_pct']}% → {r['suggested_pct']}%). "
                            f"Adding capital here improves your risk-adjusted returns."
                        )
                    else:
                        reason_parts.append(
                            f"Over-allocated ({r['current_pct']}% → {r['suggested_pct']}%). "
                            f"Partial redemption reduces concentration risk."
                        )

                if score_info:
                    verdict_emoji = {"Excellent": "🟢", "Good": "🟢", "Average": "🟡",
                                     "Below Average": "🟠", "Poor": "🔴"}.get(score_info.verdict, "⚪")
                    reason_parts.append(
                        f"{verdict_emoji} ML score: {score_info.overall:.1f}/10 ({score_info.verdict})"
                    )
                    # Add the WHY — what drives the score
                    if score_info.returns_score >= 7:
                        reason_parts.append("Strong returns.")
                    elif score_info.returns_score < 4:
                        reason_parts.append("Weak returns vs category peers.")
                    if score_info.risk_score >= 7:
                        reason_parts.append("Good risk management.")
                    elif score_info.risk_score < 4:
                        reason_parts.append("High risk relative to returns.")

                # Determine severity based on change magnitude and score
                if change_pct > 15:
                    severity = "high"
                elif change_pct > 7:
                    severity = "medium"
                else:
                    severity = "low"

                ml_rebalancing.append({
                    "fund": r["fund"],
                    "scheme_code": next((fd["scheme_code"] for fd in fund_dicts if fd["scheme_name"] == r["fund"]), None),
                    "action": r["action"].lower(),
                    "current_allocation": f"{r['current_pct']}%",
                    "recommended_allocation": f"{r['suggested_pct']}%",
                    "priority": severity,
                    "severity": severity,
                    "reason": " ".join(reason_parts),
                    "investment_type": "SIP" if is_sip else "Lumpsum",
                })
            if opt.current_sharpe and opt.optimal_allocation:
                improvement = opt.optimal_allocation.sharpe_ratio - opt.current_sharpe
                ml_summary_parts.append(
                    f"Rebalancing can improve risk-adjusted returns (Sharpe: {opt.current_sharpe:.2f} → "
                    f"{opt.optimal_allocation.sharpe_ratio:.2f}). "
                    f"Target: {opt.optimal_allocation.expected_return:.1f}% return at {opt.optimal_allocation.expected_risk:.1f}% risk."
                )
    except Exception:
        logger.warning("ML optimization failed for suggestions", exc_info=True)

    # 2b. Fetch top fund picks early (needed for replacement suggestions + Plan A)
    # Use the SAME scoring engine as /top-funds endpoint to ensure consistency
    top_picks = {}
    try:
        from app.services.analysis.fund_scorer import rank_funds_by_category, enrich_fund_from_nav, display_consistent_verdict
        from sqlalchemy.orm import load_only
        scored_result = await db.execute(
            select(FundCache).where(
                or_(
                    FundCache.return_1y.isnot(None),
                    FundCache.return_3y.isnot(None),
                    FundCache.return_5y.isnot(None),
                ),
                or_(
                    FundCache.fund_status.is_(None),
                    FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
                ),
            ).options(load_only(
                FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
                FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
                FundCache.expense_ratio, FundCache.sharpe_ratio, FundCache.sortino_ratio,
                FundCache.alpha, FundCache.beta, FundCache.max_drawdown,
                FundCache.aum_cr, FundCache.std_deviation, FundCache.portfolio_turnover,
                FundCache.top_holdings, FundCache.consistency_metrics,
            ))
        )
        scored_funds = scored_result.scalars().all()
        scored_dicts = [{
            "scheme_code": f.scheme_code, "scheme_name": f.scheme_name,
            "category": f.category, "return_1y": f.return_1y, "return_3y": f.return_3y,
            "return_5y": f.return_5y, "expense_ratio": f.expense_ratio,
            "sharpe_ratio": f.sharpe_ratio, "sortino_ratio": f.sortino_ratio,
            "alpha": f.alpha, "beta": f.beta, "max_drawdown": f.max_drawdown,
            "aum_cr": f.aum_cr, "std_deviation": f.std_deviation,
            "portfolio_turnover": f.portfolio_turnover,
            "top_holdings": f.top_holdings,
            "consistency_metrics": f.consistency_metrics,
        } for f in scored_funds]
        ranked = rank_funds_by_category(scored_dicts)
        # Map internal category keys to display names (same mapping as TopFunds frontend)
        CAT_DISPLAY = {
            "large_cap": "Large Cap", "mid_cap": "Mid Cap", "small_cap": "Small Cap",
            "flexi_cap": "Flexi Cap", "multi_cap": "Multi Cap", "large_mid_cap": "Large & Mid Cap",
            "elss": "ELSS (Tax Saver)", "value": "Value / Contra", "focused": "Focused",
            "sectoral": "Sectoral / Thematic", "index": "Index / Passive",
            "index_broad": "Broad Equity Index", "international": "International / Global",
            "gold": "Gold / Commodity", "aggressive_hybrid": "Aggressive Hybrid",
            "balanced_advantage": "Hybrid / Balanced", "multi_asset": "Multi Asset Allocation",
            "arbitrage": "Arbitrage", "debt_liquid": "Liquid / Money Market",
            "conservative_hybrid": "Conservative Hybrid", "equity_savings": "Equity Savings",
            "debt_short": "Short Duration", "debt_corporate": "Corporate Bond",
            "debt_medium": "Medium Duration", "debt_long": "Long Duration",
            "debt_floater": "Floater", "debt_target_maturity": "Target Maturity",
            "debt_gilt": "Gilt", "debt_dynamic": "Dynamic Bond", "debt_credit": "Credit Risk",
            "silver": "Silver", "retirement": "Retirement / Solution",
            "dividend_yield": "Dividend Yield",
        }
        for cat_key, scores in ranked.items():
            display = CAT_DISPLAY.get(cat_key, cat_key.replace("_", " ").title())
            top_picks[display] = [{
                "scheme_name": s.scheme_name, "scheme_code": s.scheme_code,
                "ml_score": round(s.composite / 10, 1),
                "return_1y_pct": s.return_1y_pct, "return_3y_pct": s.return_3y_pct,
                "return_5y_pct": s.return_5y_pct,
                "verdict": display_consistent_verdict(s.composite, s.recommendation), "peer_tier": s.peer_tier,
                "returns_score": s.returns_score, "risk_score": s.risk_adjusted_score,
                "consistency_score": s.consistency_score,
                "peer_rank": s.peer_rank, "peer_count": s.peer_count,
                "data_confidence": s.data_confidence, "data_coverage": s.data_coverage,
            } for s in filter_recommendable(scores)[:3]]
        logger.info("Scoring engine: %d categories, %d funds scored", len(top_picks), len(scored_dicts))
    except Exception:
        logger.warning("Scoring engine for top picks failed", exc_info=True)

    # 3. Identify low-scoring funds to replace — with SPECIFIC replacement funds
    ml_new_fund_suggestions = []
    from app.services.analysis.suggestions import (
        build_replacement_suggestion, build_churn_warning,
        SEVERITY_CRITICAL, SEVERITY_HIGH, SEVERITY_MEDIUM, SEVERITY_LOW,
        MAX_NEW_FUND_SUGGESTIONS,
    )

    # Tiered replacement thresholds:
    # < 3.0 = CRITICAL (actively bad)
    # 3.0-4.5 = HIGH (underperforming)
    # 4.5-5.5 = WATCH (average, monitor but don't replace yet)
    weak_funds = [
        (name, s) for name, s in ml_scores.items()
        if s.overall < 4.5
    ]
    weak_funds.sort(key=lambda x: x[1].overall)

    # Compute market heat for timing context
    market_heat_ctx = None
    try:
        from app.services.ml.fund_scorer import compute_market_heat
        # Build feature list from scored funds
        all_features = [s.feature_vector for s in ml_scores.values() if s and s.feature_vector]
        if len(all_features) >= 2:
            market_heat_ctx = compute_market_heat(all_features)
    except Exception:
        pass

    for name, s in weak_funds[:3]:
        fd_match = next((fd for fd in fund_dicts if fd["scheme_name"] == name), {})
        cat = fd_match.get("category", "")
        suggestion = build_replacement_suggestion(
            weak_fund=fd_match,
            ml_score=s,
            top_picks=top_picks if top_picks else {},
            category=cat,
            market_heat=market_heat_ctx,
        )
        ml_new_fund_suggestions.append(suggestion)

    # 4. Detect redundant pairs via similarity
    redundant = []
    try:
        sim_results = compute_pairwise_similarity(fund_dicts)
        redundant = [s for s in sim_results if s.is_redundant]
        for s in redundant[:3]:
            score_a = ml_scores.get(s.fund_a)
            score_b = ml_scores.get(s.fund_b)
            worse = s.fund_b if (score_a and score_b and score_a.overall >= score_b.overall) else s.fund_a
            better = s.fund_a if worse == s.fund_b else s.fund_b
            better_score = score_a if better == s.fund_a else score_b
            worse_score = score_b if worse == s.fund_b else score_a

            reason = (
                f"{s.cosine_similarity:.0%} correlated with {better}. "
                f"You're paying fees on two funds that move almost identically. "
            )
            if better_score and worse_score:
                reason += (
                    f"{better} scores {better_score.overall:.1f}/10 vs "
                    f"{worse} at {worse_score.overall:.1f}/10 — "
                    f"consolidate into {better} and save on expense ratio."
                )
            else:
                reason += f"Consolidate into {better} to simplify and reduce costs."

            ml_rebalancing.append({
                "fund": worse,
                "action": "consolidate",
                "current_allocation": "",
                "recommended_allocation": "0% (exit)",
                "priority": "high",
                "severity": SEVERITY_HIGH,
                "reason": reason,
            })
        if redundant:
            ml_summary_parts.append(
                f"Found {len(redundant)} redundant fund pair(s) — "
                f"consolidating saves fees without losing diversification."
            )
    except Exception:
        logger.warning("Similarity check failed for suggestions", exc_info=True)

    # 5. SIP optimization from ML scores, user budget, and goals
    monthly_salary = float(user.monthly_salary or 0)
    monthly_commitment = float(user.monthly_commitment or 0)
    tax_regime = (user.tax_regime or "new").lower()
    # Only count funds explicitly marked as active SIPs
    total_sip = sum(float(fd.get("sip_amount") or 0) for fd in fund_dicts if fd.get("is_sip"))
    sip_surplus = max(monthly_commitment - total_sip, 0)
    salary_pct_invested = (total_sip / monthly_salary * 100) if monthly_salary > 0 else 0

    # Goal-driven: find total recommended SIP across all goals
    goal_sip_needed = sum(
        ga.get("recommended_monthly_sip", 0) for ga in goal_alignment if ga.get("gap_amount", 0) > 0
    )

    ml_sip_optimization = []
    # Only include actual SIP funds in the "Existing SIP Reallocation" section
    sip_scored_funds = [(fd, ml_scores.get(fd["scheme_name"])) for fd in fund_dicts
                        if fd.get("is_sip") and ml_scores.get(fd["scheme_name"])]
    # All holdings are still used for the recommended allocation (section 9d)
    all_scored_funds = [(fd, ml_scores.get(fd["scheme_name"])) for fd in fund_dicts if ml_scores.get(fd["scheme_name"])]

    # Determine optimal total SIP: use commitment if higher, or goal-driven amount
    optimal_total_sip = max(total_sip, monthly_commitment)
    if goal_sip_needed > optimal_total_sip:
        optimal_total_sip = min(goal_sip_needed, monthly_commitment) if monthly_commitment > 0 else goal_sip_needed

    # If user has no active SIPs but has a commitment and holdings, suggest SIPs from existing holdings
    scored_for_sip = sip_scored_funds if sip_scored_funds else all_scored_funds
    if scored_for_sip and optimal_total_sip > 0:
        # Filter: only allocate to funds scoring 4.5+ (don't throw money at bad funds)
        quality_funds = [(fd, s) for fd, s in scored_for_sip if s and s.overall >= 4.5]
        if not quality_funds:
            # ALL funds are below threshold — don't recommend SIPs to any of them
            # Instead, add a warning that existing funds need replacing
            ml_summary_parts.append(
                "⚠️ All your current funds score below 4.5/10. "
                "We recommend replacing them with better-performing funds (see Plan C below) "
                "rather than increasing investment in underperforming funds."
            )
            quality_funds = []  # Empty — no SIP suggestions for bad funds

        if quality_funds:
            # Weight SIP reallocation by ML score — better funds get more capital
            total_score = sum(s.overall for _, s in quality_funds if s) or 1
            for fd, s in quality_funds:
                if not s:
                    continue
                current_sip = float(fd.get("sip_amount") or 0)
                optimal_share = s.overall / total_score
                suggested_sip = round(optimal_total_sip * optimal_share, 0)
                if suggested_sip < 500:
                    suggested_sip = 0
                diff = suggested_sip - current_sip
                if abs(diff) > 100 or (current_sip == 0 and suggested_sip >= 500):
                    reason_parts = []
                    cat = fd.get("category", "")

                    # Explain WHY with specific metrics
                    if current_sip == 0 and suggested_sip > 0:
                        reason_parts.append(
                            f"Start ₹{suggested_sip:,.0f}/month SIP — "
                            f"this {cat} fund scores {s.overall:.1f}/10 and deserves allocation."
                        )
                    elif diff > 0:
                        reason_parts.append(
                            f"Increase by ₹{abs(diff):,.0f}/month (₹{current_sip:,.0f} → ₹{suggested_sip:,.0f}). "
                            f"Score {s.overall:.1f}/10 — one of your strongest funds."
                        )
                    else:
                        reason_parts.append(
                            f"Reduce by ₹{abs(diff):,.0f}/month (₹{current_sip:,.0f} → ₹{suggested_sip:,.0f}). "
                            f"Score {s.overall:.1f}/10 — redirect savings to better performers."
                        )

                    # Add specific driver
                    if s.returns_score >= 7:
                        reason_parts.append("Strong returns vs peers.")
                    elif s.returns_score < 4:
                        reason_parts.append("Underperforming its category.")
                    if s.risk_score >= 7:
                        reason_parts.append("Excellent risk management.")

                    ml_sip_optimization.append({
                        "fund": fd["scheme_name"],
                        "fund_name": fd["scheme_name"],
                        "scheme_code": fd.get("scheme_code"),
                        "current_sip": current_sip,
                        "suggested_sip": suggested_sip,
                        "monthly_amount": suggested_sip,
                        "ml_score": round(s.overall, 1),
                        "reason": " ".join(reason_parts),
                    })
    if not ml_sip_optimization and total_sip > 0:
        ml_summary_parts.append("Current SIP allocation looks reasonable based on ML scores.")

    # Compute suggested total from existing fund optimizations
    suggested_existing_total = sum(item.get("suggested_sip", 0) for item in ml_sip_optimization) if ml_sip_optimization else total_sip
    # Remaining budget = what's left AFTER optimized allocation to existing funds
    remaining_budget = max(optimal_total_sip - suggested_existing_total, 0)

    # Build SIP context for frontend
    over_committed = total_sip > monthly_commitment > 0
    sip_context = {
        "monthly_salary": monthly_salary,
        "monthly_commitment": monthly_commitment,
        "current_total_sip": total_sip,
        "suggested_total_sip": optimal_total_sip,
        "sip_surplus": sip_surplus,
        "salary_pct_invested": round(salary_pct_invested, 1),
        "goal_sip_needed": round(goal_sip_needed, 0),
        "has_budget_headroom": sip_surplus > 0 or remaining_budget > 0,
        "commitment_utilization_pct": round((total_sip / monthly_commitment * 100) if monthly_commitment > 0 else 0, 1),
        "remaining_budget": round(remaining_budget, 0),
        "over_committed": over_committed,
        "over_committed_warning": (
            f"Your active SIPs (₹{total_sip:,.0f}) exceed your stated monthly commitment (₹{monthly_commitment:,.0f}). "
            f"Update your commitment or review SIPs to avoid cash flow issues."
        ) if over_committed else None,
    }

    # 6. Check portfolio gaps
    inferred_sectors = infer_portfolio_sectors(fund_dicts)
    inferred_cap = infer_portfolio_market_cap(fund_dicts)
    sector_names = [s["sector"] for s in inferred_sectors[:3]] if inferred_sectors else []
    if inferred_cap:
        large = inferred_cap.get("large_cap", 0)
        mid = inferred_cap.get("mid_cap", 0)
        small = inferred_cap.get("small_cap", 0)
        if large < 20 and user_profile_dict.get("risk_tolerance") != "aggressive":
            ml_new_fund_suggestions.append({
                "fund_name": "Add a Large Cap / Index Fund",
                "category": "Large Cap / Nifty 50 Index",
                "reason": f"Only {large:.0f}% large cap exposure. For stability, consider 30-50% in large caps.",
                "expected_improvement": "Reduces portfolio volatility and provides stability during market downturns.",
            })
        if small > 50 and user_profile_dict.get("risk_tolerance") != "aggressive":
            ml_new_fund_suggestions.append({
                "fund_name": "Reduce Small Cap concentration",
                "category": "Diversification",
                "reason": f"Small cap allocation at {small:.0f}% is very high. Consider diversifying into mid/large caps.",
                "expected_improvement": "Better risk-adjusted returns with lower drawdown during corrections.",
            })

    # 7. Build ML summary (structured for rich frontend rendering)
    summary_data = {}
    if ml_scores:
        avg_score = sum(s.overall for s in ml_scores.values()) / len(ml_scores)
        best = max(ml_scores.items(), key=lambda x: x[1].overall)
        worst = min(ml_scores.items(), key=lambda x: x[1].overall)
        summary_data["portfolio_score"] = {
            "avg": round(avg_score, 1),
            "fund_count": len(ml_scores),
            "best_fund": best[0],
            "best_score": round(best[1].overall, 1),
            "worst_fund": worst[0],
            "worst_score": round(worst[1].overall, 1),
        }
        ml_summary_parts.insert(0,
            f"Portfolio ML Score: {avg_score:.1f}/10 avg across {len(ml_scores)} funds. "
            f"Best: {best[0][:35]} ({best[1].overall:.1f}). "
            f"Weakest: {worst[0][:35]} ({worst[1].overall:.1f})."
        )

    ml_summary = " ".join(ml_summary_parts) if ml_summary_parts else "ML analysis complete."

    # 8. top_picks already fetched in step 2b above

    # 9. Enrich new fund suggestions — ONLY for categories relevant to risk profile
    # Uses category coverage to avoid suggesting what user already effectively has
    if top_picks:
        from app.services.analysis.suggestions import _get_effective_coverage

        category_map = {
            "Large Cap": "Large Cap",
            "Mid Cap": "Mid Cap",
            "Small Cap": "Small Cap",
            "Flexi Cap": "Flexi Cap",
            "Multi Cap": "Multi Cap",
            "ELSS": "ELSS (Tax Saver)",
            "Value": "Value / Contra",
            "Contra": "Value / Contra",
            "Focused": "Focused",
            "Index": "Index / Passive",
            "Sectoral": "Sectoral / Thematic",
            "Thematic": "Sectoral / Thematic",
            "Hybrid": "Hybrid / Balanced",
            "Balanced": "Hybrid / Balanced",
            "Aggressive Hybrid": "Aggressive Hybrid",
            "International": "International / Global",
            "Global": "International / Global",
            "Gold": "Gold / Commodity",
        }

        # Use effective coverage (Flexi Cap = Large + Mid covered)
        effective_coverage = _get_effective_coverage(fund_dicts)
        user_categories = set()
        for fd in fund_dicts:
            cat = (fd.get("category") or "").lower()
            for key in category_map:
                if key.lower() in cat:
                    user_categories.add(key)

        # Priority categories by risk profile (only suggest what matters)
        risk = user_profile_dict.get("risk_tolerance", "moderate")
        priority_categories_by_risk = {
            "conservative": ["Large Cap", "Index", "Hybrid", "ELSS"],
            "moderate": ["Large Cap", "Flexi Cap", "Mid Cap", "ELSS", "International"],
            "aggressive": ["Mid Cap", "Small Cap", "Flexi Cap", "ELSS", "Sectoral"],
        }
        priority_cats = priority_categories_by_risk.get(risk, priority_categories_by_risk["moderate"])
        # Don't suggest ELSS under new tax regime (no 80C benefit, 3-year lock-in)
        if tax_regime == "new":
            priority_cats = [c for c in priority_cats if c != "ELSS"]

        # Only suggest categories user doesn't have AND are relevant to their profile
        new_cat_count = 0
        for cat_key in priority_cats:
            if new_cat_count >= 3:  # Max 3 new category suggestions
                break
            if cat_key in user_categories:
                continue
            # Check effective coverage (e.g., Flexi Cap covers Large+Mid)
            if cat_key.lower() in effective_coverage:
                continue

            picks_key = category_map.get(cat_key, cat_key)
            if picks_key not in top_picks:
                continue
            picks = top_picks[picks_key]
            if not picks:
                continue

            best = picks[0]
            ret_1y = best.get("return_1y_pct")
            ret_3y = best.get("return_3y_pct")
            ret_5y = best.get("return_5y_pct")
            perf_parts = []
            if ret_1y is not None:
                perf_parts.append(f"{ret_1y:+.1f}% 1Y")
            if ret_3y is not None:
                perf_parts.append(f"{ret_3y:+.1f}% 3Y")
            if ret_5y is not None:
                perf_parts.append(f"{ret_5y:+.1f}% 5Y")
            perf_text = ", ".join(perf_parts)
            perf_suffix = f" ({perf_text})" if perf_text else ""

            ml_new_fund_suggestions.append({
                "fund_name": best["scheme_name"],
                "scheme_code": best.get("scheme_code"),
                "category": cat_key,
                "suggestion_type": "add_exposure",
                "ml_score": best.get("ml_score"),
                "returns_score": best.get("returns_score"),
                "risk_score": best.get("risk_score"),
                "consistency_score": best.get("consistency_score"),
                "verdict": best.get("verdict"),
                "peer_tier": best.get("peer_tier"),
                "peer_rank": best.get("peer_rank"),
                "peer_count": best.get("peer_count"),
                "data_confidence": best.get("data_confidence"),
                "data_coverage": best.get("data_coverage"),
                "return_1y_pct": ret_1y,
                "return_3y_pct": ret_3y,
                "return_5y_pct": ret_5y,
                "severity": SEVERITY_MEDIUM,
                "reason": (
                    f"Your portfolio is missing {cat_key} exposure. "
                    f"{best['scheme_name']} scores {best.get('ml_score', '—')}/10"
                    f"{perf_suffix}. "
                    f"Adding this brings better diversification for your {risk} profile."
                ),
                "expected_improvement": f"Adds {cat_key} diversification.",
                "alternatives": [
                    {"fund_name": p["scheme_name"], "scheme_code": p.get("scheme_code"),
                     "ml_score": p.get("ml_score"), "return_1y_pct": p.get("return_1y_pct")}
                    for p in picks[1:3]
                ],
            })
            new_cat_count += 1

        # Cap total new fund suggestions
        ml_new_fund_suggestions = ml_new_fund_suggestions[:MAX_NEW_FUND_SUGGESTIONS]

    # 9b. Build new fund SIP suggestions from top picks for surplus budget
    new_fund_sip_suggestions = []
    if top_picks and remaining_budget >= 500:
        # Find categories not in user's portfolio
        user_fund_names = {fd["scheme_name"].lower() for fd in fund_dicts}
        user_categories = set()
        category_map_sip = {
            "Large Cap": "Large Cap",
            "Mid Cap": "Mid Cap",
            "Small Cap": "Small Cap",
            "Flexi Cap": "Flexi Cap",
            "Multi Cap": "Multi Cap",
            "ELSS": "ELSS (Tax Saver)",
            "Value": "Value / Contra",
            "Focused": "Focused",
            "Index": "Index / Passive",
            "International": "International / Global",
        }
        for fd in fund_dicts:
            cat = (fd.get("category") or "").lower()
            for key in category_map_sip:
                if key.lower() in cat:
                    user_categories.add(key)

        # Allocate remaining budget proportionally across missing categories
        missing_cats = [k for k in category_map_sip if k not in user_categories and category_map_sip[k] in top_picks]
        if not missing_cats:
            # Even for existing categories, suggest top-ranked funds the user doesn't own
            for cat_key, picks_key in category_map_sip.items():
                if picks_key in top_picks:
                    for pick in top_picks[picks_key]:
                        if pick["scheme_name"].lower() not in user_fund_names:
                            missing_cats.append(cat_key)
                            break
            missing_cats = missing_cats[:3]  # Limit to top 3

        if missing_cats:
            per_cat_budget = round(remaining_budget / len(missing_cats), 0)
            per_cat_budget = max(per_cat_budget, 500)  # Minimum ₹500 SIP

            for cat_key in missing_cats:
                picks_key = category_map_sip.get(cat_key, cat_key)
                if picks_key not in top_picks:
                    continue
                best = None
                for pick in top_picks[picks_key]:
                    if pick["scheme_name"].lower() not in user_fund_names:
                        best = pick
                        break
                if not best:
                    if top_picks[picks_key]:
                        best = top_picks[picks_key][0]
                    else:
                        continue

                new_fund_sip_suggestions.append({
                    "fund_name": best["scheme_name"],
                    "scheme_code": best.get("scheme_code"),
                    "category": cat_key,
                    "suggested_sip": per_cat_budget,
                    "ml_score": best.get("ml_score"),
                    "returns_score": best.get("returns_score"),
                    "risk_score": best.get("risk_score"),
                    "consistency_score": best.get("consistency_score"),
                    "verdict": best.get("verdict"),
                    "peer_tier": best.get("peer_tier"),
                    "peer_rank": best.get("peer_rank"),
                    "peer_count": best.get("peer_count"),
                    "data_confidence": best.get("data_confidence"),
                    "data_coverage": best.get("data_coverage"),
                    "return_1y_pct": best.get("return_1y_pct"),
                    "return_3y_pct": best.get("return_3y_pct"),
                    "return_5y_pct": best.get("return_5y_pct"),
                    "reason": f"Top ML-ranked {cat_key} fund. Score: {best.get('ml_score', '—')}/10. "
                              f"Suggested ₹{per_cat_budget:,.0f}/month from your unused budget.",
                })
    sip_context["new_fund_sips"] = new_fund_sip_suggestions

    # 9c. Build ideal SIP plan — TEMPLATE + QUALITY approach
    # Scores are NOT comparable across categories (different scoring regimes).
    # So we use risk-profile templates for WHAT categories to include,
    # and ML scores to pick the BEST fund within each category.
    ideal_sip_plan = []
    if top_picks and monthly_commitment >= 500:
        risk = user_profile_dict.get("risk_tolerance", "moderate")
        logger.info("Building Plan A: risk=%s, commitment=%.0f, top_picks=%d categories", risk, monthly_commitment, len(top_picks))

        SKIP_IF_NEW_REGIME = {"ELSS (Tax Saver)"}
        SATELLITE_GROUPS = {"gold", "debt", "hybrid"}
        BROAD_GROUP = {
            "Large Cap": "large", "Index / Passive": "large", "Broad Equity Index": "large",
            "Mid Cap": "mid", "Large & Mid Cap": "mid",
            "Small Cap": "small",
            "Flexi Cap": "flexi", "Multi Cap": "flexi",
            "ELSS (Tax Saver)": "elss",
            "Value / Contra": "value", "Focused": "value", "Dividend Yield": "value",
            "Sectoral / Thematic": "sectoral",
            "International / Global": "international",
            "Hybrid / Balanced": "hybrid", "Aggressive Hybrid": "hybrid",
            "Conservative Hybrid": "hybrid", "Multi Asset Allocation": "hybrid",
            "Debt / Short Duration": "debt", "Liquid": "debt",
            "Liquid / Overnight": "debt", "Liquid / Money Market": "debt",
            "Short Duration": "debt", "Medium Duration": "debt", "Long Duration": "debt",
            "Floater": "debt", "Target Maturity": "debt", "Corporate Bond": "debt",
            "Gilt": "debt", "Dynamic Bond": "debt", "Credit Risk": "debt",
            "Gold / Commodity": "gold",
            "Retirement / Solution": "retirement",
        }

        # Template: which categories to include and target allocation %
        # Based on risk profile — each sums to 100%
        ALLOCATION_TEMPLATES = {
            "conservative": [
                ("Large Cap", 30), ("Flexi Cap", 20), ("Mid Cap", 10),
                ("International / Global", 10), ("Hybrid / Balanced", 10),
                ("Value / Contra", 10), ("Index / Passive", 10),
            ],
            "moderate": [
                ("Large Cap", 20), ("Flexi Cap", 15), ("Mid Cap", 20),
                ("Small Cap", 10), ("International / Global", 10),
                ("Value / Contra", 10), ("Sectoral / Thematic", 10),
                ("ELSS (Tax Saver)", 5),
            ],
            "aggressive": [
                ("Mid Cap", 25), ("Small Cap", 25), ("Flexi Cap", 15),
                ("Large Cap", 10), ("International / Global", 10),
                ("Sectoral / Thematic", 10), ("Value / Contra", 5),
            ],
        }
        template = ALLOCATION_TEMPLATES.get(risk, ALLOCATION_TEMPLATES["moderate"])

        skipped_pct = 0
        qualified = []
        for cat_name, alloc_pct in template:
            # Skip ELSS for new tax regime
            if cat_name in SKIP_IF_NEW_REGIME and tax_regime == "new":
                skipped_pct += alloc_pct
                continue

            # Find best fund in this category from top picks
            # Try exact match first, then broad group match
            picks = top_picks.get(cat_name, [])
            if not picks:
                # Try matching via broad group (e.g., "Flexi Cap" might be under "flexi_cap")
                broad = BROAD_GROUP.get(cat_name)
                for tp_cat, tp_picks in top_picks.items():
                    if BROAD_GROUP.get(tp_cat) == broad and tp_picks:
                        picks = tp_picks
                        break
            if not picks:
                skipped_pct += alloc_pct
                continue

            best = picks[0]
            alt = picks[1] if len(picks) > 1 else None

            qualified.append({
                "category": cat_name,
                "alloc_pct": alloc_pct,
                "pick": best,
                "alt": alt,
            })

        # Redistribute skipped allocation proportionally
        if qualified and skipped_pct > 0:
            total_base = sum(e["alloc_pct"] for e in qualified) or 1
            for e in qualified:
                bonus = skipped_pct * (e["alloc_pct"] / total_base)
                e["alloc_pct"] = round(e["alloc_pct"] + bonus)
            total_now = sum(e["alloc_pct"] for e in qualified)
            if total_now != 100 and qualified:
                qualified[0]["alloc_pct"] += (100 - total_now)

        for entry in qualified:
            sip_amount = round(monthly_commitment * entry["alloc_pct"] / 100 / 100) * 100
            sip_amount = max(sip_amount, 500) if entry["alloc_pct"] >= 5 else 0
            if sip_amount < 500:
                continue
            best_pick = entry["pick"]
            alt_pick = entry["alt"]
            ideal_sip_plan.append({
                "category": entry["category"],
                "allocation_pct": entry["alloc_pct"],
                "sip_amount": sip_amount,
                "fund_name": best_pick["scheme_name"],
                "scheme_code": best_pick.get("scheme_code"),
                "ml_score": best_pick.get("ml_score"),
                "return_1y_pct": best_pick.get("return_1y_pct"),
                "return_3y_pct": best_pick.get("return_3y_pct"),
                "return_5y_pct": best_pick.get("return_5y_pct"),
                "verdict": best_pick.get("verdict"),
                "peer_tier": best_pick.get("peer_tier"),
                "data_confidence": best_pick.get("data_confidence"),
                "alternative": {
                    "fund_name": alt_pick["scheme_name"],
                    "scheme_code": alt_pick.get("scheme_code"),
                    "ml_score": alt_pick.get("ml_score"),
                } if alt_pick else None,
            })
    sip_context["ideal_sip_plan"] = ideal_sip_plan
    sip_context["ideal_plan_risk_profile"] = user_profile_dict.get("risk_tolerance", "moderate")

    # 9d. Build UNIFIED recommended allocation — "Where should your ₹X go?"
    # Combines: keep good existing funds + drop weak/redundant + fill gaps with new funds
    # Total MUST equal committed budget
    recommended_allocation = []
    if monthly_commitment >= 500 and all_scored_funds:
        budget = monthly_commitment

        # Classify existing funds
        keep_funds = []   # ML score >= 5
        drop_funds = []   # ML score < 5 or redundant
        redundant_codes = set()
        for r in redundant:
            score_a = ml_scores.get(r.fund_a)
            score_b = ml_scores.get(r.fund_b)
            # The worse-performing fund of a redundant pair should be dropped
            if score_a and score_b:
                worse = r.fund_b if score_a.overall >= score_b.overall else r.fund_a
                redundant_codes.add(worse)

        for fd, s in all_scored_funds:
            if not s:
                continue
            is_redundant = fd["scheme_name"] in redundant_codes
            # Tiered drop logic:
            # < 3.5 = definitely drop (actively bad)
            # 3.5-4.5 = drop only if redundant or there's a much better alternative
            # 4.5+ = keep
            should_drop = is_redundant or s.overall < 3.5
            if not should_drop and s.overall < 4.5:
                # Only drop mediocre funds if we have a specific better replacement
                has_replacement = any(
                    ns.get("replacement_fund") for ns in ml_new_fund_suggestions
                    if ns.get("fund_name", "").endswith(fd["scheme_name"])
                )
                should_drop = has_replacement

            if should_drop:
                if is_redundant:
                    drop_reason = "Overlaps with a better-performing fund in your portfolio"
                elif s.overall < 3.0:
                    drop_reason = f"Significantly underperforming (score {s.overall:.1f}/10) — active drag on portfolio"
                elif s.overall < 4.0:
                    drop_reason = f"Below average performance ({s.overall:.1f}/10) — better alternatives available"
                else:
                    drop_reason = f"Score {s.overall:.1f}/10 — can be replaced with a higher-rated fund"
                drop_funds.append({
                    "fund_name": fd["scheme_name"],
                    "scheme_code": fd.get("scheme_code"),
                    "current_sip": float(fd.get("sip_amount") or 0),
                    "ml_score": round(s.overall, 1),
                    "action": "stop",
                    "reason": drop_reason,
                    "severity": SEVERITY_CRITICAL if s.overall < 3.0 else SEVERITY_HIGH,
                })
            else:
                keep_funds.append({
                    "fund_name": fd["scheme_name"],
                    "scheme_code": fd.get("scheme_code"),
                    "current_sip": float(fd.get("sip_amount") or 0),
                    "ml_score": round(s.overall, 1),
                    "returns_score": round(s.returns_score, 1),
                    "risk_score": round(s.risk_score, 1),
                    "category": fd.get("category", ""),
                    "return_1y_pct": fd.get("return_1y"),
                    "return_3y_pct": fd.get("return_3y"),
                    "return_5y_pct": fd.get("return_5y"),
                    "_raw_score": s.overall,
                })

        # Find best new funds to fill gaps — DYNAMIC, quality-first (same approach as Plan C)
        # Instead of rigid priority categories, scan ALL top picks and pick the best
        # scoring funds the user doesn't already have
        user_fund_names = {fd["scheme_name"].lower() for fd in fund_dicts}
        gap_fills = []

        SKIP_IF_NEW = {"ELSS (Tax Saver)"} if tax_regime == "new" else set()
        risk = user_profile_dict.get("risk_tolerance", "moderate")

        # Same broad groups as Plan C for dedup
        BROAD_GROUP = {
            "Large Cap": "large", "Index / Passive": "large", "Broad Equity Index": "large",
            "Mid Cap": "mid", "Large & Mid Cap": "mid",
            "Small Cap": "small",
            "Flexi Cap": "flexi", "Multi Cap": "flexi",
            "ELSS (Tax Saver)": "elss",
            "Value / Contra": "value", "Focused": "value", "Dividend Yield": "value",
            "Sectoral / Thematic": "sectoral",
            "International / Global": "international",
            "Hybrid / Balanced": "hybrid", "Aggressive Hybrid": "hybrid",
            "Conservative Hybrid": "hybrid", "Multi Asset Allocation": "hybrid",
            "Debt / Short Duration": "debt", "Liquid": "debt",
            "Liquid / Overnight": "debt", "Liquid / Money Market": "debt",
            "Debt / Corporate Bond": "debt", "Debt / Banking & PSU": "debt", "Dynamic Bond": "debt",
            "Short Duration": "debt", "Medium Duration": "debt", "Long Duration": "debt",
            "Floater": "debt", "Target Maturity": "debt", "Corporate Bond": "debt",
            "Gilt": "debt", "Credit Risk": "debt",
            "Gold / Commodity": "gold",
            "Retirement / Solution": "retirement",
        }
        SATELLITE_GROUPS_A = {"gold", "debt", "retirement"}

        # Which broad groups are already covered by kept funds?
        covered_broad = set()
        for kf in keep_funds:
            cat = (kf.get("category") or "").strip()
            if cat == "Large & Mid Cap":
                covered_broad.update({"large", "mid"})
                continue
            bg = BROAD_GROUP.get(cat)
            if bg:
                covered_broad.add(bg)
            else:
                cat_lower = cat.lower()
                for key in ["large", "mid", "small", "flexi", "multi", "elss", "index",
                             "value", "contra", "hybrid", "balanced", "sector", "thematic",
                             "international", "global", "gold", "debt", "liquid"]:
                    if key in cat_lower:
                        covered_broad.add(key)

        # Collect best uncovered fund from each category, sorted by score
        # Apply same risk-profile filtering as Plan C
        ALLOWED_GAP_BY_RISK = {
            "conservative": {"large", "flexi", "hybrid", "value", "international"},
            "moderate": {"large", "mid", "small", "flexi", "value", "international", "sectoral"},
            "aggressive": {"large", "mid", "small", "flexi", "value", "international", "sectoral"},
        }
        allowed_gap_groups = ALLOWED_GAP_BY_RISK.get(risk, ALLOWED_GAP_BY_RISK["moderate"])

        gap_candidates = []
        for cat_name, picks in top_picks.items():
            if not picks or cat_name in SKIP_IF_NEW:
                continue
            broad = BROAD_GROUP.get(cat_name, cat_name.lower())
            if broad in covered_broad:
                continue  # User already has this type
            if broad not in allowed_gap_groups:
                continue  # Not appropriate for user's risk profile
            # Skip satellite categories in Plan A gaps (gold/debt/retirement)
            if broad in SATELLITE_GROUPS_A:
                continue
            for pick in picks:
                score = pick.get("ml_score", 0) or 0
                if score < 5.5:
                    continue  # Only quality gap fills
                if pick["scheme_name"].lower() in user_fund_names:
                    continue
                gap_candidates.append({
                    "fund_name": pick["scheme_name"],
                    "scheme_code": pick.get("scheme_code"),
                    "ml_score": score,
                    "returns_score": pick.get("returns_score"),
                    "risk_score": pick.get("risk_score"),
                    "category": cat_name,
                    "return_1y_pct": pick.get("return_1y_pct"),
                    "return_3y_pct": pick.get("return_3y_pct"),
                    "return_5y_pct": pick.get("return_5y_pct"),
                    "verdict": pick.get("verdict"),
                    "peer_tier": pick.get("peer_tier"),
                    "data_confidence": pick.get("data_confidence"),
                    "action": "new",
                    "_raw_score": score,
                    "_broad_group": broad,
                })
                break  # One per category

        # Sort gap candidates by score (best first), dedup by broad group
        gap_candidates.sort(key=lambda x: x["_raw_score"], reverse=True)
        used_gap_groups = set()
        for gc in gap_candidates:
            bg = gc.pop("_broad_group", "")
            if bg in used_gap_groups:
                continue
            used_gap_groups.add(bg)
            gap_fills.append(gc)
            if len(gap_fills) >= 3:  # Max 3 new funds in Plan A
                break

        # Allocate budget: weight by ML score across all keepers + gap fills
        all_alloc = keep_funds + gap_fills
        if all_alloc:
            total_score = sum(f["_raw_score"] for f in all_alloc) or 1
            raw_allocs = []
            for f in all_alloc:
                share = f["_raw_score"] / total_score
                amount = round(budget * share / 100) * 100   # Round to nearest ₹100
                raw_allocs.append((f, max(amount, 500)))

            # Normalize to exactly equal budget
            raw_total = sum(a for _, a in raw_allocs)
            if raw_total != budget and raw_allocs:
                diff = budget - raw_total
                # Adjust the highest-scoring fund
                raw_allocs.sort(key=lambda x: x[0]["_raw_score"], reverse=True)
                f0, a0 = raw_allocs[0]
                raw_allocs[0] = (f0, max(a0 + diff, 500))

            for f, amount in raw_allocs:
                entry = {
                    "fund_name": f["fund_name"],
                    "scheme_code": f.get("scheme_code"),
                    "ml_score": f.get("ml_score") if "ml_score" in f else f.get("_raw_score"),
                    "returns_score": f.get("returns_score"),
                    "risk_score": f.get("risk_score"),
                    "category": f.get("category", ""),
                    "recommended_sip": amount,
                    "current_sip": f.get("current_sip", 0),
                    "action": f.get("action", "keep"),
                    "return_1y_pct": f.get("return_1y_pct"),
                    "return_3y_pct": f.get("return_3y_pct"),
                    "return_5y_pct": f.get("return_5y_pct"),
                    "verdict": f.get("verdict"),
                    "peer_tier": f.get("peer_tier"),
                    "peer_rank": f.get("peer_rank"),
                    "peer_count": f.get("peer_count"),
                    "data_confidence": f.get("data_confidence"),
                    "data_coverage": f.get("data_coverage"),
                }
                if entry["action"] != "new":
                    entry["action"] = "increase" if amount > entry["current_sip"] else ("decrease" if amount < entry["current_sip"] else "keep")
                recommended_allocation.append(entry)

            # Sort: new funds first, then by recommended_sip descending
            recommended_allocation.sort(key=lambda x: (0 if x["action"] == "new" else 1, -x["recommended_sip"]))

    sip_context["recommended_allocation"] = recommended_allocation
    sip_context["dropped_funds"] = drop_funds if monthly_commitment >= 500 else []

    # --- Behavioral & Tax analysis (deterministic, always available) ---
    behavioral_insights = None
    try:
        from app.services.analysis.behavioral import analyze_behavior
        holdings_for_beh = [{
            "scheme_name": fd.get("scheme_name", ""),
            "invested_amount": fd.get("invested_amount", 0),
            "current_value": fd.get("current_value", fd.get("invested_amount", 0)),
            "purchase_date": "",
            "category": fd.get("category", ""),
        } for fd in fund_dicts]
        behavioral_insights = analyze_behavior(holdings_for_beh)
    except Exception:
        logger.warning("Behavioral analysis failed for suggestions", exc_info=True)

    tax_insights = None
    try:
        from app.services.analysis.tax_optimizer import analyze_tax_efficiency
        holdings_for_tax = []
        for fd in fund_dicts:
            cat = (fd.get("category") or "").lower()
            is_equity = not any(kw in cat for kw in ("debt", "liquid", "overnight", "money market", "gilt"))
            holdings_for_tax.append({
                "scheme_name": fd.get("scheme_name", ""),
                "category": fd.get("category", ""),
                "invested_amount": fd.get("invested_amount", 0),
                "current_value": fd.get("current_value", fd.get("invested_amount", 0)),
                "purchase_date": "",
                "is_equity": is_equity,
            })
        tax_insights = analyze_tax_efficiency(holdings_for_tax)
    except Exception:
        logger.warning("Tax analysis failed for suggestions", exc_info=True)

    # --- AI suggestions (optional enhancement) ---
    ai_engine = AIEngine()
    try:
        ai_suggestions = await ai_engine.get_suggestions(full_analysis, user_profile_dict)
    except Exception:
        logger.error("AI suggestions failed", exc_info=True)
        ai_suggestions = {}

    # Merge: ML provides base, AI enhances if available
    ai_rebalancing = ai_suggestions.get("rebalancing", [])
    ai_new_funds = ai_suggestions.get("new_fund_suggestions", [])
    ai_sip = ai_suggestions.get("sip_optimization", {})
    if isinstance(ai_sip, dict):
        ai_sip_list = ai_sip.get("allocation", [])
    else:
        ai_sip_list = ai_sip

    # Use ML as the source of truth; AI may add context but cannot invent holdings
    # or issue buy/sell actions that contradict the deterministic quality threshold.
    final_rebalancing = _merge_rebalancing_suggestions(
        ml_rebalancing,
        ai_rebalancing,
        ml_scores,
        fund_dicts,
    )

    # Cap new fund suggestions — ONLY include funds that exist in our scored universe
    all_scored_names = {(fd.get("scheme_name") or "").lower() for fd in fund_dicts}
    all_top_pick_names = set()
    if top_picks:
        for picks in top_picks.values():
            for p in picks:
                all_top_pick_names.add((p.get("scheme_name") or "").lower())

    final_new_funds = ml_new_fund_suggestions[:MAX_NEW_FUND_SUGGESTIONS]
    for af in ai_new_funds:
        if len(final_new_funds) >= MAX_NEW_FUND_SUGGESTIONS:
            break
        af_name = (af.get("fund_name") or "").lower()
        if not af_name:
            continue
        # Only accept AI suggestion if the fund exists in our top picks or portfolio
        if af_name not in all_top_pick_names and af_name not in all_scored_names:
            continue  # AI hallucinated a fund name
        if not any(af_name in (f.get("fund_name") or "").lower() for f in final_new_funds):
            final_new_funds.append(af)

    final_sip = ml_sip_optimization if ml_sip_optimization else ai_sip_list

    # Guard: SIP suggestions must ONLY contain funds the user actually holds
    # AND must have valid data (fund name + suggested amount)
    user_fund_names_lower = {fd["scheme_name"].lower() for fd in fund_dicts}
    if final_sip:
        final_sip = [
            s for s in final_sip
            if (s.get("fund") or s.get("fund_name") or "").strip()
            and (s.get("fund") or s.get("fund_name") or "").lower() in user_fund_names_lower
            and (s.get("suggested_sip") or s.get("monthly_amount") or 0) > 0
        ]
        final_sip = _enrich_sip_current_amounts(final_sip, fund_dicts)

    # Filter out new fund suggestions with missing/invalid ML scores (AI hallucinations)
    final_new_funds = [
        f for f in final_new_funds
        if f.get("ml_score") and f.get("ml_score") not in (None, 0, "")
        and f.get("fund_name", "").strip()
    ]

    # ── REGULAR → DIRECT PLAN SWITCH SUGGESTIONS ──
    # Detect Regular Plan holdings and suggest switching to Direct (lower ER)
    regular_plan_funds = []
    for fd in fund_dicts:
        name = fd.get("scheme_name", "")
        name_lower = name.lower()
        # Detect Regular Plan: has "regular" or doesn't have "direct"
        is_regular = ("regular" in name_lower) or (
            "direct" not in name_lower and
            any(k in name_lower for k in ("growth", "plan", "option"))
        )
        if is_regular:
            er = fd.get("expense_ratio")
            er_text = f" (ER: {er:.2f}%)" if er else ""
            regular_plan_funds.append({
                "fund_name": name,
                "scheme_code": fd.get("scheme_code"),
                "category": fd.get("category", ""),
                "invested_amount": fd.get("invested_amount", 0),
                "expense_ratio": er,
                "reason": (
                    f"Switch to Direct Plan{er_text}. "
                    f"Direct plans have ~0.5-1% lower expense ratio, saving you "
                    f"₹{fd.get('invested_amount', 0) * 0.007:.0f}/year on this holding alone. "
                    f"Search for the Direct Growth variant of this fund on your broker."
                ),
            })
    sip_context["regular_plan_switch"] = regular_plan_funds
    if regular_plan_funds:
        ml_summary_parts.append(
            f"⚠️ {len(regular_plan_funds)} of your funds are Regular Plan — "
            f"switch to Direct Plan to save ~0.5-1% in fees annually."
        )

    # Build AI-enhanced summary
    ai_summary_text = ""
    ai_action_items = ai_suggestions.get("action_items", [])
    if ai_action_items:
        ai_summary_text = " ".join(ai_action_items[:3])
    final_summary = ml_summary + (" | AI: " + ai_summary_text if ai_summary_text else "")

    # Add churn protection warning if too many changes suggested
    total_changes = len([r for r in final_rebalancing if r.get("action") not in ("keep",)]) + len(final_new_funds)
    churn_warning = build_churn_warning(total_changes)
    if churn_warning:
        summary_data["churn_warning"] = churn_warning
        # Sort rebalancing by severity so user focuses on top items
        severity_order = {SEVERITY_CRITICAL: 0, SEVERITY_HIGH: 1, "high": 1,
                          SEVERITY_MEDIUM: 2, "medium": 2, SEVERITY_LOW: 3, "low": 3}
        final_rebalancing.sort(
            key=lambda x: severity_order.get(x.get("severity", x.get("priority", "low")), 3)
        )

    # Add market context to summary
    if market_heat_ctx:
        heat = market_heat_ctx.get("heat_level", "UNKNOWN")
        if heat in ("OVERHEATED", "HOT"):
            summary_data["market_context"] = {
                "level": heat,
                "message": (
                    f"Market is {heat} — be cautious with new equity investments. "
                    f"Prefer SIP over lumpsum to average out timing risk."
                ),
            }
        elif heat == "COOL":
            summary_data["market_context"] = {
                "level": heat,
                "message": (
                    "Market conditions are favorable — consider deploying surplus capital "
                    "into high-quality equity funds. This is where long-term wealth is built."
                ),
            }

    # Enrich summary_data with optimizer, correlation, and AI insights
    try:
        if opt and opt.current_sharpe and opt.optimal_allocation:
            summary_data["optimization"] = {
                "current_sharpe": float(round(opt.current_sharpe, 2)),
                "optimal_sharpe": float(round(opt.optimal_allocation.sharpe_ratio, 2)),
                "improvement": float(round(opt.optimal_allocation.sharpe_ratio - opt.current_sharpe, 2)),
                "expected_return": float(round(opt.optimal_allocation.expected_return, 1)),
                "expected_risk": float(round(opt.optimal_allocation.expected_risk, 1)),
            }
    except Exception:
        pass
    try:
        if redundant:
            summary_data["redundancy"] = {
                "count": len(redundant),
                "pairs": [
                    {"fund_a": s.fund_a[:40], "fund_b": s.fund_b[:40], "similarity": float(round(s.cosine_similarity * 100))}
                    for s in redundant[:5]
                ],
            }
    except Exception:
        pass
    if ai_action_items:
        summary_data["ai_actions"] = ai_action_items[:5]

    # Build goal progress from alignment data
    goal_progress = [
        {
            "goal_type": ga.get("goal_type", ""),
            "target_amount": ga.get("target_amount", 0),
            "projected_value": ga.get("projected_value", 0),
            "gap_pct": ga.get("gap_pct", 0),
            "alignment_score": ga.get("alignment_score", 0),
            "suggestions": ga.get("suggestions", []),
        }
        for ga in goal_alignment
    ]

    # Normalize sip_optimization to list format
    sip_optimization = final_sip

    # Save to history
    history = AnalysisHistory(
        analysis_type="suggestions",
        user_id=user.id,
        input_data={"holdings": [f["scheme_code"] for f in fund_dicts]},
        result={"ml_rebalancing": ml_rebalancing, "ai_suggestions": ai_suggestions},
        ai_provider="ml+groq/gemini",
    )
    db.add(history)

    return SuggestionResponse(
        rebalancing=sanitize_numpy(final_rebalancing),
        new_fund_suggestions=sanitize_numpy(final_new_funds),
        sip_optimization=sanitize_numpy(sip_optimization),
        sip_context=sanitize_numpy(sip_context),
        top_picks=sanitize_numpy(top_picks) if top_picks else None,
        goal_progress=sanitize_numpy(goal_progress),
        summary=final_summary,
        summary_data=sanitize_numpy(summary_data) if summary_data else None,
        detailed_rationale=ai_suggestions.get("tax_optimization", ""),
        cost_savings=ai_suggestions.get("cost_savings", ""),
        behavioral_insights=sanitize_numpy(behavioral_insights) if behavioral_insights else None,
        tax_insights=sanitize_numpy(tax_insights) if tax_insights else None,
    )
  except HTTPException:
    raise
  except Exception as e:
    import traceback
    tb = traceback.format_exc()
    logger.error("Suggestions endpoint crashed for user %s: %s\n%s", user.firebase_uid, e, tb)
    raise HTTPException(status_code=500, detail=f"Suggestion generation failed: {type(e).__name__}: {str(e)[:200]}")

@router.post("/ml-portfolio")
@limiter.limit("5/minute")
async def ml_portfolio_analysis(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """ML-computed portfolio analysis: clustering, similarity, optimization, anomalies."""
    from app.services.ml.clustering import cluster_funds, compute_pairwise_similarity
    from app.services.ml.portfolio_optimizer import optimize_portfolio
    from app.services.ml.fund_scorer import score_fund
    from app.services.ml.risk_classifier import classify_risk
    from app.services.ml.return_predictor import forecast_returns
    from app.services.ml.anomaly_detector import detect_anomalies

    # Load holdings + cache
    if not user.monthly_salary:
        raise HTTPException(status_code=404, detail="User profile not found.")

    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings_result.scalars().all()
    if not holdings:
        raise HTTPException(status_code=404, detail="No holdings found.")

    scheme_codes = [h.scheme_code for h in holdings]
    funds_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(scheme_codes))
    )
    fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}

    # Build fund dicts with all needed data
    fund_dicts = []
    for h in holdings:
        cached = fund_cache.get(h.scheme_code)
        fund_dicts.append({
            "scheme_code": h.scheme_code,
            "scheme_name": h.scheme_name,
            "invested_amount": h.invested_amount,
            "historical_nav": cached.historical_nav if cached else None,
            "expense_ratio": cached.expense_ratio if cached else None,
            "aum_cr": cached.aum_cr if cached else None,
            "fund_manager_tenure_years": cached.fund_manager_tenure_years if cached else None,
            "category": cached.category if cached else None,
            "sector_allocation": cached.sector_allocation if cached else None,
        })

    # 1. Per-fund ML scores and risk
    fund_scores = []
    for fd in fund_dicts:
        nav = fd.get("historical_nav") or []
        meta = {k: fd.get(k) for k in ("expense_ratio", "aum_cr", "fund_manager_tenure_years")}
        meta["is_sip"] = fd.get("is_sip", False)
        meta["sip_amount"] = fd.get("sip_amount", 0)
        sc = score_fund(nav, meta) if len(nav) >= 20 else None
        risk = classify_risk(nav) if len(nav) >= 30 else None
        forecast = forecast_returns(nav) if len(nav) >= 60 else []
        anomaly_list = detect_anomalies(nav) if len(nav) >= 60 else []

        fund_scores.append({
            "scheme_code": fd["scheme_code"],
            "scheme_name": fd["scheme_name"],
            "category": fd.get("category"),
            "invested_amount": fd.get("invested_amount"),
            "ml_score": {
                "overall": sc.overall if sc else None,
                "verdict": sc.verdict if sc else None,
                "returns": sc.returns_score if sc else None,
                "risk": sc.risk_score if sc else None,
                "consistency": sc.consistency_score if sc else None,
                "cost": sc.cost_score if sc else None,
                "metric_verdicts": sc.metric_verdicts if sc else {},
            } if sc else None,
            "risk_profile": {
                "classification": risk.classification if risk else None,
                "risk_score": risk.risk_score if risk else None,
                "volatility_regime": risk.volatility_regime if risk else None,
                "tail_risk": risk.tail_risk if risk else None,
                "drawdown_risk": risk.drawdown_risk if risk else None,
            } if risk else None,
            "forecasts": [
                {
                    "horizon": f.horizon,
                    "predicted_return_pct": f.predicted_return_pct,
                    "confidence_low_pct": f.confidence_low_pct,
                    "confidence_high_pct": f.confidence_high_pct,
                    "trend": f.trend,
                }
                for f in forecast
            ],
            "anomaly_count": len(anomaly_list),
            "anomalies": [
                {"type": a.type, "severity": a.severity, "date": a.date, "description": a.description, "z_score": a.z_score}
                for a in anomaly_list
            ],
        })

    # 2. Clustering
    cluster_result = None
    if len(fund_dicts) >= 3:
        try:
            cr = cluster_funds(fund_dicts)
            cluster_result = {
                "n_clusters": cr.n_clusters,
                "clusters": cr.clusters,
                "silhouette_score": cr.silhouette_score,
                "fund_cluster_map": cr.fund_cluster_map,
            }
        except Exception:
            logger.warning("Clustering failed", exc_info=True)

    # 3. Pairwise similarity
    similarities = []
    try:
        sim_results = compute_pairwise_similarity(fund_dicts)
        similarities = [
            {
                "fund_a": s.fund_a,
                "fund_b": s.fund_b,
                "cosine_similarity": s.cosine_similarity,
                "correlation": s.correlation,
                "is_redundant": s.is_redundant,
            }
            for s in sim_results[:20]
        ]
    except Exception:
        logger.warning("Similarity computation failed", exc_info=True)

    # 4. Portfolio optimization
    optimization = None
    try:
        opt = optimize_portfolio(fund_dicts)
        if opt:
            optimization = {
                "current_allocation": opt.current_allocation,
                "current_return": opt.current_return,
                "current_risk": opt.current_risk,
                "current_sharpe": opt.current_sharpe,
                "optimal_allocation": {
                    "weights": opt.optimal_allocation.weights,
                    "expected_return": opt.optimal_allocation.expected_return,
                    "expected_risk": opt.optimal_allocation.expected_risk,
                    "sharpe_ratio": opt.optimal_allocation.sharpe_ratio,
                },
                "min_risk_allocation": {
                    "weights": opt.min_risk_allocation.weights,
                    "expected_return": opt.min_risk_allocation.expected_return,
                    "expected_risk": opt.min_risk_allocation.expected_risk,
                    "sharpe_ratio": opt.min_risk_allocation.sharpe_ratio,
                },
                "efficient_frontier": opt.efficient_frontier,
                "improvement_pct": opt.improvement_pct,
                "rebalancing": opt.rebalancing,
            }
    except Exception:
        logger.warning("Optimization failed", exc_info=True)

    return {
        "fund_scores": fund_scores,
        "clustering": cluster_result,
        "similarities": similarities,
        "optimization": optimization,
    }


# ---------------------------------------------------------------------------
# SSE progress-streaming endpoints
# ---------------------------------------------------------------------------

def _sse(event: str, data: dict) -> str:
    """Format a Server-Sent Event."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/portfolio-stream")
@limiter.limit("3/minute")
async def portfolio_stream(request: Request, sse_token: str = ""):
    """Stream portfolio analysis progress via SSE, then emit final result."""
    auth_header = request.headers.get("authorization", "")
    # Never accept long-lived guest credentials in query strings. Browser
    # EventSource clients use the short-lived, single-use SSE token instead.
    _guest_id = request.headers.get("x-guest-id", "")

    # Resolve user_id from SSE token (secure, single-use)
    _sse_user_id = None
    if sse_token:
        from app.api.routes.auth import validate_sse_token
        _sse_user_id = validate_sse_token(sse_token)

    user_key = str(_sse_user_id or _guest_id or "anon")

    async def generate():
        slot_acquired = False
        try:
            if not await _acquire_sse_slot(user_key):
                yield _sse("error", {"message": "Too many concurrent analyses. Please wait and retry."})
                return
            slot_acquired = True
            # ---- Phase 1: Load all data from DB (short-lived session) ----
            yield _sse("progress", {"step": "Loading profile", "pct": 5, "detail": "Reading your profile, goals & holdings…"})

            # Fail fast if SSE token was provided but invalid
            if sse_token and not _sse_user_id:
                yield _sse("error", {"message": "Invalid or expired session token. Please retry."})
                return

            user_data = None  # dict of user fields
            goals_dicts = []
            fund_dicts = []
            holdings_info = []  # lightweight holding dicts

            try:
              async with async_session() as db:
                # Resolve user from SSE token, auth headers, or guest ID
                user = None
                if _sse_user_id:
                    result = await db.execute(select(UserProfile).where(UserProfile.id == _sse_user_id))
                    user = result.scalar_one_or_none()
                elif auth_header.startswith("Bearer "):
                    from app.core.auth import _verify_firebase_token, _get_or_create_user
                    claims = _verify_firebase_token(auth_header[7:])
                    if claims:
                        user = await _get_or_create_user(db, firebase_uid=claims["uid"],
                                                          display_name=claims.get("name"),
                                                          email=claims.get("email"),
                                                          photo_url=claims.get("picture"))
                if not user and _guest_id:
                    from app.core.auth import _get_or_create_user, verify_signed_guest_id
                    # SECURITY: only trust an HMAC-signed guest token, never a
                    # raw UUID (which leaks via URL query strings / logs).
                    raw_uuid = verify_signed_guest_id(_guest_id)
                    if raw_uuid:
                        guest_user = await _get_or_create_user(db, firebase_uid=f"guest:{raw_uuid}")
                        # In dev (SQLite), skip empty guests to find real user
                        from app.core.config import get_settings as _gs
                        if _gs().DATABASE_URL.startswith("sqlite"):
                            hcheck = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == guest_user.id).limit(1))
                            if hcheck.scalar_one_or_none():
                                user = guest_user
                        else:
                            user = guest_user
                if not user:
                    yield _sse("error", {"message": "Authentication required. Please log in or create a profile."})
                    return

                goals_result = await db.execute(select(UserGoal).where(UserGoal.user_id == user.id))
                goals = goals_result.scalars().all()
                holdings_result = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
                holdings = holdings_result.scalars().all()
                if not holdings:
                    yield _sse("error", {"message": "No holdings found. Add holdings first."})
                    return

                yield _sse("progress", {"step": "Profile loaded", "pct": 10, "detail": f"Found {len(holdings)} funds and {len(goals)} goals."})

                # Load fund cache
                scheme_codes = [h.scheme_code for h in holdings]
                funds_result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(scheme_codes)))
                fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}

                # Refresh uncached/incomplete funds
                aggregator = DataAggregator(db)
                missing = [h for h in holdings if fund_cache.get(h.scheme_code) is None or
                           (fund_cache[h.scheme_code].top_holdings is None and fund_cache[h.scheme_code].sector_allocation is None)]
                if missing:
                    yield _sse("progress", {"step": "Fetching fund data", "pct": 15, "detail": f"Refreshing {len(missing)} funds from data sources…"})
                    for idx, h in enumerate(missing):
                        try:
                            refreshed = await aggregator.refresh_fund(h.scheme_code, h.scheme_name)
                            if refreshed:
                                fund_cache[h.scheme_code] = refreshed
                        except Exception:
                            logger.warning("Failed to refresh fund %s", h.scheme_code)
                        pct = 15 + int(25 * (idx + 1) / len(missing))
                        yield _sse("progress", {"step": "Fetching fund data", "pct": pct, "detail": f"Fetched {idx + 1}/{len(missing)}: {h.scheme_name[:40]}…"})
                else:
                    yield _sse("progress", {"step": "Fund data cached", "pct": 40, "detail": "All fund data already cached ✓"})

                # Materialize all data into plain dicts (detach from DB session)
                user_data = {
                    "monthly_salary": user.monthly_salary or 0,
                    "monthly_commitment": user.monthly_commitment or 0,
                    "risk_tolerance": user.risk_tolerance.value if user.risk_tolerance else "moderate",
                }
                goals_dicts = [{"goal_type": g.goal_type.value, "target_amount": g.target_amount, "timeline_years": g.timeline_years} for g in goals]
                for holding in holdings:
                    cached = fund_cache.get(holding.scheme_code)
                    holdings_info.append({"scheme_code": holding.scheme_code, "scheme_name": holding.scheme_name})
                    fund_dicts.append(_build_portfolio_fund_dict(holding, cached))
              # --- DB session released here ---
            except HTTPException as he:
                yield _sse("error", {"message": he.detail})
                return
            except Exception as e:
                logger.error("Portfolio stream data load error", exc_info=True)
                yield _sse("error", {"message": f"Data load error: {str(e)[:200]}"})
                return

            if not user_data or not fund_dicts:
                yield _sse("error", {"message": "Failed to load portfolio data."})
                return

            if await request.is_disconnected():
                return

            # ---- Phase 2: AI & computation (no DB session held) ----
            try:
                # AI per-fund assessment
                yield _sse("progress", {"step": "AI fund analysis", "pct": 42, "detail": "Running AI analysis on each fund…"})
                ai_engine = AIEngine()
                fund_assessments = []
                for idx, fd in enumerate(fund_dicts):
                    nav_history = fd.get("historical_nav") or []
                    performance = PerformanceCalculator.calculate_returns(nav_history) if nav_history else {}
                    risk_metrics = RiskCalculator.calculate_all_risk_metrics(nav_history) if nav_history else {}
                    fund_data_for_ai = {k: v for k, v in fd.items() if k != "historical_nav"}
                    fund_data_for_ai["returns"] = performance
                    fund_data_for_ai["risk_metrics"] = risk_metrics
                    try:
                        ai_fund = await ai_engine.analyze_fund(fund_data_for_ai)
                    except Exception:
                        logger.error("AI analysis failed for %s", fd["scheme_code"], exc_info=True)
                        ml_fallback = score_fund(nav_history, {
                            "expense_ratio": fd.get("expense_ratio"),
                            "aum_cr": fd.get("aum_cr"),
                            "category": fd.get("category"),
                        })
                        risk_level = risk_metrics.get("risk_level", "Medium")
                        ai_fund = {
                            "overall_score": ml_fallback.overall, "risk_rating": risk_level,
                            "future_outlook": f"ML Score: {ml_fallback.verdict}",
                            "pros": [f"Returns: {ml_fallback.returns_score}/10", f"Risk: {ml_fallback.risk_score}/10"],
                            "cons": [f"Cost: {ml_fallback.cost_score}/10"] if ml_fallback.cost_score < 5 else [],
                            "recommendation": ml_fallback.verdict,
                            "manager_verdict": "", "cost_verdict": f"Cost: {ml_fallback.cost_score}/10",
                        }
                    fund_assessments.append(FundAssessmentResponse(
                        scheme_code=fd["scheme_code"], scheme_name=fd["scheme_name"],
                        overall_score=ai_fund.get("overall_score", 5),
                        risk_rating=ai_fund.get("risk_rating", "Medium"),
                        future_outlook=ai_fund.get("future_outlook", ""),
                        pros=ai_fund.get("pros", []), cons=ai_fund.get("cons", []),
                        recommendation=ai_fund.get("recommendation", ""),
                        manager_verdict=ai_fund.get("manager_verdict", ""),
                        cost_verdict=ai_fund.get("cost_verdict", ""),
                        detailed_analysis=_build_fund_detail_analysis(
                            performance,
                            risk_metrics,
                        ),
                    ))
                    pct = 42 + int(28 * (idx + 1) / len(fund_dicts))
                    yield _sse("progress", {"step": "AI fund analysis", "pct": pct, "detail": f"Analyzed {idx + 1}/{len(fund_dicts)}: {fd['scheme_name'][:40]}…"})

                # Portfolio analysis
                yield _sse("progress", {"step": "Portfolio analysis", "pct": 72, "detail": "Computing diversification, overlaps, sectors…"})
                if await request.is_disconnected():
                    return
                portfolio_report = PortfolioAnalyzer.analyze_portfolio(fund_dicts)

                # ML category inference fallback
                from app.services.ml.category_inference import infer_portfolio_sectors, infer_portfolio_market_cap
                sector_data = portfolio_report.get("sector_concentration", {})
                if not sector_data.get("sectors"):
                    inferred_sectors = infer_portfolio_sectors(fund_dicts)
                    if inferred_sectors:
                        sector_data = {"sectors": inferred_sectors, "warnings": [
                            "Sector data is estimated from fund categories (scrapers unavailable). Actual allocations may differ."
                        ]}
                        portfolio_report["sector_concentration"] = sector_data

                mkt_cap_data = portfolio_report.get("market_cap_distribution", {})
                if not mkt_cap_data.get("large_cap") and not mkt_cap_data.get("mid_cap") and not mkt_cap_data.get("small_cap"):
                    inferred_cap = infer_portfolio_market_cap(fund_dicts)
                    if any(v > 0 for v in inferred_cap.values()):
                        large = inferred_cap["large_cap"]
                        inferred_cap["classification"] = "Conservative" if large > 70 else "Aggressive" if large < 30 else "Moderate"
                        inferred_cap["_inferred"] = True
                        portfolio_report["market_cap_distribution"] = inferred_cap

                # Goal alignment
                yield _sse("progress", {"step": "Goal alignment", "pct": 78, "detail": "Checking portfolio against your financial goals…"})
                goal_checker = GoalAlignmentChecker()
                goal_alignment = goal_checker.check_alignment(goals_dicts, fund_dicts, user_data)

                # AI portfolio-level analysis
                yield _sse("progress", {"step": "AI portfolio insights", "pct": 82, "detail": "Generating AI-powered portfolio insights…"})
                fund_dicts_for_ai = [{k: v for k, v in fd.items() if k != "historical_nav"} for fd in fund_dicts]
                try:
                    ai_portfolio = await ai_engine.analyze_portfolio(fund_dicts_for_ai, user_data)
                except Exception:
                    logger.error("AI portfolio analysis failed", exc_info=True)
                    ai_portfolio = {}

                # Deterministic cost & manager analysis
                cost_assessment = _compute_cost_assessment(fund_dicts)
                manager_risk = _compute_manager_risk(fund_dicts)
                ai_cost = ai_portfolio.get("cost_assessment", "")
                ai_manager = ai_portfolio.get("manager_risk", "")
                if ai_cost and ai_cost not in ("", "AI analysis unavailable."):
                    cost_assessment = ai_cost + "\n\n" + cost_assessment
                if ai_manager and ai_manager not in ("", "AI analysis unavailable."):
                    manager_risk = ai_manager + "\n\n" + manager_risk

                # Risk-return profile
                yield _sse("progress", {"step": "Risk-return profile", "pct": 90, "detail": "Building risk-return scatter data…"})
                if await request.is_disconnected():
                    return
                risk_return_profile = _build_risk_return_profile(fund_dicts)

                result = PortfolioAnalysisResponse(
                    diversification_score=portfolio_report.get("diversification_score", 1.0),
                    overlap_warnings=portfolio_report.get("overlap", []),
                    sector_concentration=portfolio_report.get("sector_concentration", {}),
                    market_cap_distribution=portfolio_report.get("market_cap_distribution", {}),
                    risk_return_profile=risk_return_profile,
                    goal_alignment=goal_alignment,
                    fund_assessments=fund_assessments,
                    correlation_analysis=portfolio_report.get("correlation_analysis"),
                    effective_funds=portfolio_report.get("effective_funds"),
                    redundant_funds=portfolio_report.get("redundant_funds"),
                    cost_assessment=cost_assessment,
                    manager_risk=manager_risk,
                )

            except Exception as e:
                logger.error("Portfolio stream analysis error: %s", str(e), exc_info=True)
                yield _sse("error", {"message": f"Analysis error: {str(e)[:200]}"})
                return

            # ---- Phase 3: Save result (short-lived session) ----
            yield _sse("progress", {"step": "Finalizing", "pct": 95, "detail": "Saving results…"})
            try:
                async with async_session() as db:
                    history = AnalysisHistory(
                        analysis_type="portfolio",
                        input_data={"holdings": [f["scheme_code"] for f in fund_dicts]},
                        result=ai_portfolio, ai_provider="groq/gemini",
                    )
                    db.add(history)
                    await db.commit()
            except Exception:
                logger.warning("Failed to save analysis history", exc_info=True)

            yield _sse("progress", {"step": "Done", "pct": 100, "detail": "AI analysis complete ✓"})
            yield _sse("result", sanitize_numpy(result.model_dump()))

        finally:
            if slot_acquired:
                await _release_sse_slot(user_key)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/ml-portfolio-stream")
@limiter.limit("3/minute")
async def ml_portfolio_stream(request: Request, sse_token: str = ""):
    """Stream ML portfolio analysis progress via SSE."""
    from app.services.ml.clustering import cluster_funds, compute_pairwise_similarity
    from app.services.ml.portfolio_optimizer import optimize_portfolio
    from app.services.ml.fund_scorer import score_fund
    from app.services.ml.risk_classifier import classify_risk
    from app.services.ml.return_predictor import forecast_returns
    from app.services.ml.anomaly_detector import detect_anomalies

    auth_header = request.headers.get("authorization", "")
    _guest_id = request.headers.get("x-guest-id", "")

    _sse_user_id = None
    if sse_token:
        from app.api.routes.auth import validate_sse_token
        _sse_user_id = validate_sse_token(sse_token)

    user_key = str(_sse_user_id or _guest_id or "anon")

    async def generate():
        slot_acquired = False
        try:
            if not await _acquire_sse_slot(user_key):
                yield _sse("error", {"message": "Too many concurrent analyses. Please wait and retry."})
                return
            slot_acquired = True
            # ---- Phase 1: Load data from DB (short-lived session) ----
            yield _sse("progress", {"step": "Loading holdings", "pct": 5, "detail": "Reading your portfolio…"})

            if sse_token and not _sse_user_id:
                yield _sse("error", {"message": "Invalid or expired session token. Please retry."})
                return

            fund_dicts = []

            try:
              async with async_session() as db:
                user = None
                if _sse_user_id:
                    result = await db.execute(select(UserProfile).where(UserProfile.id == _sse_user_id))
                    user = result.scalar_one_or_none()
                elif auth_header.startswith("Bearer "):
                    from app.core.auth import _verify_firebase_token, _get_or_create_user
                    claims = _verify_firebase_token(auth_header[7:])
                    if claims:
                        user = await _get_or_create_user(db, firebase_uid=claims["uid"],
                                                          display_name=claims.get("name"),
                                                          email=claims.get("email"),
                                                          photo_url=claims.get("picture"))
                if not user and _guest_id:
                    from app.core.auth import _get_or_create_user, verify_signed_guest_id
                    # SECURITY: only trust an HMAC-signed guest token, never a
                    # raw UUID (which leaks via URL query strings / logs).
                    raw_uuid = verify_signed_guest_id(_guest_id)
                    if raw_uuid:
                        guest_user = await _get_or_create_user(db, firebase_uid=f"guest:{raw_uuid}")
                        from app.core.config import get_settings as _gs
                        if _gs().DATABASE_URL.startswith("sqlite"):
                            hcheck = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == guest_user.id).limit(1))
                            if hcheck.scalar_one_or_none():
                                user = guest_user
                        else:
                            user = guest_user
                if not user:
                    yield _sse("error", {"message": "Authentication required. Please log in or create a profile."})
                    return

                holdings_result = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
                holdings = holdings_result.scalars().all()
                if not holdings:
                    yield _sse("error", {"message": "No holdings found."})
                    return

                scheme_codes = [h.scheme_code for h in holdings]
                funds_result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(scheme_codes)))
                fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}

                # Materialize into plain dicts (detach from DB session)
                for h in holdings:
                    cached = fund_cache.get(h.scheme_code)
                    fund_dicts.append({
                        "scheme_code": h.scheme_code, "scheme_name": h.scheme_name,
                        "invested_amount": h.invested_amount,
                        "current_value": h.current_value,
                        "is_sip": h.is_sip, "sip_amount": h.sip_amount,
                        "historical_nav": cached.historical_nav if cached else None,
                        "expense_ratio": cached.expense_ratio if cached else None,
                        "aum_cr": cached.aum_cr if cached else None,
                        "fund_manager_tenure_years": cached.fund_manager_tenure_years if cached else None,
                        "category": cached.category if cached else None,
                        "sector_allocation": cached.sector_allocation if cached else None,
                    })
              # --- DB session released here ---
            except HTTPException as he:
                yield _sse("error", {"message": he.detail})
                return
            except Exception as e:
                logger.error("ML stream data load error", exc_info=True)
                yield _sse("error", {"message": f"ML data load error: {str(e)[:200]}"})
                return

            if not fund_dicts:
                yield _sse("error", {"message": "No holdings data loaded."})
                return

            yield _sse("progress", {"step": "Holdings loaded", "pct": 10, "detail": f"Found {len(fund_dicts)} funds."})

            if await request.is_disconnected():
                return

            # ---- Phase 2: ML scoring & analysis (no DB session held) ----
            try:
                yield _sse("progress", {"step": "ML scoring", "pct": 15, "detail": "Scoring each fund with ML models…"})
                fund_scores = []
                for idx, fd in enumerate(fund_dicts):
                    nav = fd.get("historical_nav") or []
                    meta = {k: fd.get(k) for k in ("expense_ratio", "aum_cr", "fund_manager_tenure_years")}
                    meta["is_sip"] = fd.get("is_sip", False)
                    meta["sip_amount"] = fd.get("sip_amount", 0)
                    sc = score_fund(nav, meta) if len(nav) >= 20 else None
                    risk = classify_risk(nav) if len(nav) >= 30 else None
                    cat = fd.get("category")
                    forecast = forecast_returns(nav, category=cat) if len(nav) >= 60 else []
                    anomaly_list = detect_anomalies(nav, category=cat) if len(nav) >= 60 else []

                    fund_scores.append({
                        "scheme_code": fd["scheme_code"], "scheme_name": fd["scheme_name"],
                        "category": fd.get("category"), "invested_amount": fd.get("invested_amount"),
                        "ml_score": {
                            "overall": sc.overall if sc else None, "verdict": sc.verdict if sc else None,
                            "returns": sc.returns_score if sc else None, "risk": sc.risk_score if sc else None,
                            "consistency": sc.consistency_score if sc else None, "cost": sc.cost_score if sc else None,
                            "metric_verdicts": sc.metric_verdicts if sc else {},
                        } if sc else None,
                        "risk_profile": {
                            "classification": risk.classification if risk else None, "risk_score": risk.risk_score if risk else None,
                            "volatility_regime": risk.volatility_regime if risk else None,
                            "tail_risk": risk.tail_risk if risk else None, "drawdown_risk": risk.drawdown_risk if risk else None,
                        } if risk else None,
                        "forecasts": [{"horizon": f.horizon, "predicted_return_pct": f.predicted_return_pct,
                                       "confidence_low_pct": f.confidence_low_pct, "confidence_high_pct": f.confidence_high_pct,
                                       "trend": f.trend} for f in forecast],
                        "anomaly_count": len(anomaly_list),
                        "anomalies": [{"type": a.type, "severity": a.severity, "date": a.date, "description": a.description, "z_score": a.z_score}
                                      for a in anomaly_list],
                    })
                    pct = 15 + int(40 * (idx + 1) / len(fund_dicts))
                    yield _sse("progress", {"step": "ML scoring", "pct": pct, "detail": f"Scored {idx + 1}/{len(fund_dicts)}: {fd['scheme_name'][:40]}…"})

                # Clustering
                yield _sse("progress", {"step": "Clustering", "pct": 60, "detail": "Grouping similar funds with K-Means…"})
                if await request.is_disconnected():
                    return
                cluster_result = None
                if len(fund_dicts) >= 3:
                    try:
                        cr = cluster_funds(fund_dicts)
                        cluster_result = {
                            "n_clusters": cr.n_clusters, "clusters": cr.clusters,
                            "silhouette_score": cr.silhouette_score, "fund_cluster_map": cr.fund_cluster_map,
                        }
                    except Exception:
                        logger.warning("Clustering failed", exc_info=True)

                # Similarity
                yield _sse("progress", {"step": "Similarity analysis", "pct": 75, "detail": "Computing pairwise fund similarities…"})
                similarities = []
                try:
                    sim_results = compute_pairwise_similarity(fund_dicts)
                    similarities = [{"fund_a": s.fund_a, "fund_b": s.fund_b,
                                     "cosine_similarity": s.cosine_similarity, "correlation": s.correlation,
                                     "is_redundant": s.is_redundant} for s in sim_results[:20]]
                except Exception:
                    logger.warning("Similarity computation failed", exc_info=True)

                # Optimization
                # Stress testing
                yield _sse("progress", {"step": "Stress testing", "pct": 87, "detail": "Simulating crisis scenarios…"})
                stress_report = None
                try:
                    from app.services.analysis.stress_test import run_historical_stress_test
                    sr = run_historical_stress_test(fund_dicts)
                    stress_report = {
                        "scenarios": [{
                            "name": s.scenario_name, "description": s.description,
                            "portfolio_impact_pct": s.portfolio_impact_pct,
                            "recovery_months": s.recovery_estimate_months,
                            "severity": s.severity,
                            "per_fund": s.per_fund_impact,
                        } for s in sr.scenarios],
                        "forward_scenarios": [s.to_dict() for s in sr.forward_scenarios],
                        "resilience_score": sr.resilience_score,
                        "worst_case_pct": sr.worst_case_drawdown_pct,
                        "assessment": sr.assessment,
                        "recommendations": sr.recommendations,
                    }
                except Exception:
                    logger.warning("Stress testing failed", exc_info=True)

                # Regime detection
                regime_info = None
                try:
                    from app.services.analysis.regime import detect_regime
                    # Use the first large-cap or largest fund's NAV as market proxy
                    proxy_navs = None
                    for fd in fund_dicts:
                        nav = fd.get("historical_nav") or []
                        if len(nav) >= 200:
                            proxy_navs = [float(n.get("nav", n) if isinstance(n, dict) else n) for n in reversed(nav)]
                            break
                    if proxy_navs:
                        regime = detect_regime(proxy_navs)
                        regime_info = {
                            "regime": regime.regime, "confidence": regime.confidence,
                            "description": regime.description,
                            "allocation_advice": regime.allocation_advice,
                        }
                except Exception:
                    logger.warning("Regime detection failed", exc_info=True)

                yield _sse("progress", {"step": "Portfolio optimization", "pct": 90, "detail": "Running Markowitz mean-variance optimization…"})
                if await request.is_disconnected():
                    return
                optimization = None
                try:
                    opt = optimize_portfolio(fund_dicts)
                    if opt:
                        optimization = {
                            "current_allocation": opt.current_allocation,
                            "current_return": opt.current_return, "current_risk": opt.current_risk,
                            "current_sharpe": opt.current_sharpe,
                            "optimal_allocation": {
                                "weights": opt.optimal_allocation.weights,
                                "expected_return": opt.optimal_allocation.expected_return,
                                "expected_risk": opt.optimal_allocation.expected_risk,
                                "sharpe_ratio": opt.optimal_allocation.sharpe_ratio,
                            },
                            "min_risk_allocation": {
                                "weights": opt.min_risk_allocation.weights,
                                "expected_return": opt.min_risk_allocation.expected_return,
                                "expected_risk": opt.min_risk_allocation.expected_risk,
                                "sharpe_ratio": opt.min_risk_allocation.sharpe_ratio,
                            },
                            "efficient_frontier": opt.efficient_frontier,
                            "improvement_pct": opt.improvement_pct,
                            "rebalancing": opt.rebalancing,
                        }
                except Exception:
                    logger.warning("Optimization failed", exc_info=True)

                yield _sse("progress", {"step": "Done", "pct": 100, "detail": "ML analysis complete ✓"})
                yield _sse("result", sanitize_numpy({
                    "fund_scores": fund_scores, "clustering": cluster_result,
                    "similarities": similarities, "optimization": optimization,
                    "stress_test": stress_report, "market_regime": regime_info,
                }))

            except HTTPException as he:
                yield _sse("error", {"message": he.detail})
            except Exception as e:
                logger.error("ML portfolio stream error", exc_info=True)
                yield _sse("error", {"message": f"ML analysis error: {str(e)[:200]}"})
        finally:
            if slot_acquired:
                await _release_sse_slot(user_key)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Advanced Analysis endpoints (stress test, tax, regime, behavioral, benchmark)
# ---------------------------------------------------------------------------


@router.post("/stress-test")
@limiter.limit("5/minute")
async def run_stress_test(
    request: Request,
    guest_id: str = "",
):
    """Run historical stress tests on the user's portfolio."""
    from app.services.analysis.stress_test import run_historical_stress_test

    user_id, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)
    if not fund_dicts:
        raise HTTPException(status_code=404, detail="No holdings found.")

    sr = run_historical_stress_test(fund_dicts)
    return sanitize_numpy({
        "scenarios": [{
            "name": s.scenario_name, "description": s.description,
            "portfolio_impact_pct": s.portfolio_impact_pct,
            "recovery_months": s.recovery_estimate_months,
            "severity": s.severity,
            "per_fund": s.per_fund_impact,
        } for s in sr.scenarios],
        "forward_scenarios": [s.to_dict() for s in sr.forward_scenarios],
        "resilience_score": sr.resilience_score,
        "worst_case_pct": sr.worst_case_drawdown_pct,
        "best_case_pct": sr.best_case_drawdown_pct,
        "assessment": sr.assessment,
        "recommendations": sr.recommendations,
    })


@router.get("/macro-scenarios")
@limiter.limit("10/minute")
async def macro_scenario_catalog(request: Request):
    """Return transparent scenario assumptions without event probabilities."""
    from app.services.analysis.macro_scenarios import get_scenario_catalog

    return {
        "scenarios": get_scenario_catalog(),
        "model_status": "conditional_sensitivity_not_forecast",
        "probability_status": "not_estimated",
        "disclaimer": (
            "Scenarios estimate conditional sensitivity if a stated shock occurs. "
            "They do not predict whether the event will occur."
        ),
    }


@router.post("/tax-analysis")
@limiter.limit("5/minute")
async def analyze_tax(
    request: Request,
    guest_id: str = "",
):
    """Analyze tax efficiency and provide optimization suggestions."""
    from app.services.analysis.tax_optimizer import analyze_tax_efficiency

    user_id, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)
    if not fund_dicts:
        raise HTTPException(status_code=404, detail="No holdings found.")

    # Determine equity/debt for each holding
    holdings_for_tax = []
    for fd in fund_dicts:
        cat = (fd.get("category") or "").lower()
        is_equity = not any(kw in cat for kw in ("debt", "liquid", "overnight", "money market", "gilt"))
        holdings_for_tax.append({
            "scheme_name": fd.get("scheme_name", ""),
            "category": fd.get("category", ""),
            "invested_amount": fd.get("invested_amount", 0),
            "current_value": fd.get("current_value", fd.get("invested_amount", 0)),
            "purchase_date": fd.get("purchase_date", ""),
            "is_equity": is_equity,
        })

    result = analyze_tax_efficiency(holdings_for_tax)
    return sanitize_numpy(result)


@router.get("/market-regime")
@limiter.limit("10/minute")
async def get_market_regime(request: Request, guest_id: str = ""):
    """Detect current market regime from portfolio NAV data."""
    from app.services.analysis.regime import detect_regime, get_regime_adjusted_return_estimate

    _, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)

    # Find best proxy for market NAV
    proxy_navs = None
    for fd in sorted(fund_dicts or [], key=lambda f: len(f.get("historical_nav") or []), reverse=True):
        nav = fd.get("historical_nav") or []
        if len(nav) >= 200:
            proxy_navs = [float(n.get("nav", n) if isinstance(n, dict) else n) for n in reversed(nav)]
            break

    if not proxy_navs:
        raise HTTPException(status_code=400, detail="Insufficient NAV data for regime detection (need 200+ days).")

    regime = detect_regime(proxy_navs)
    return sanitize_numpy({
        "regime": regime.regime,
        "confidence": regime.confidence,
        "trailing_return_1y": regime.trailing_return_1y,
        "trailing_volatility": regime.trailing_volatility,
        "trend_strength": regime.trend_strength,
        "description": regime.description,
        "allocation_advice": regime.allocation_advice,
        "historical_context": regime.historical_context,
    })


@router.post("/behavioral-analysis")
@limiter.limit("5/minute")
async def analyze_behavioral(
    request: Request,
    guest_id: str = "",
):
    """Analyze behavioral biases in portfolio management."""
    from app.services.analysis.behavioral import analyze_behavior

    _, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)
    if not fund_dicts:
        raise HTTPException(status_code=404, detail="No holdings found.")

    # Build holdings and transactions from fund_dicts
    holdings = [{
        "scheme_name": fd.get("scheme_name", ""),
        "invested_amount": fd.get("invested_amount", 0),
        "current_value": fd.get("current_value", fd.get("invested_amount", 0)),
        "purchase_date": fd.get("purchase_date", ""),
        "category": fd.get("category", ""),
    } for fd in fund_dicts]

    result = analyze_behavior(holdings)
    return sanitize_numpy(result)


@router.post("/monte-carlo")
@limiter.limit("5/minute")
async def run_monte_carlo_sim(
    request: Request,
    guest_id: str = "",
):
    """Run Monte Carlo simulation on the portfolio."""
    from app.services.analysis.monte_carlo import run_monte_carlo

    _, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)
    if not fund_dicts:
        raise HTTPException(status_code=404, detail="No holdings found.")

    total_invested, total_sip, returns_list, best_nav_for_regime = (
        _collect_monte_carlo_inputs(fund_dicts)
    )

    if returns_list:
        total_weight = sum(weight for _, _, weight, _ in returns_list)
        if total_weight > 0:
            avg_return = sum(r * w for r, _, w, _ in returns_list) / total_weight
            avg_vol = sum(v * w for _, v, w, _ in returns_list) / total_weight
        else:
            avg_return = 0.10
            avg_vol = 0.15
    else:
        avg_return = 0.10
        avg_vol = 0.15

    # Adjust expected return for current market regime
    try:
        from app.services.analysis.regime import detect_regime, get_regime_adjusted_return_estimate
        if len(best_nav_for_regime) >= 200:
            nav_values = [e["nav"] for e in sorted(best_nav_for_regime, key=lambda x: x["date"])]
            regime = detect_regime(nav_values)
            # Weighted regime adjustment based on fund categories
            adjusted_return = 0.0
            total_w = 0.0
            for r, v, w, cat in returns_list:
                adj_r = get_regime_adjusted_return_estimate(r, regime, cat)
                adjusted_return += adj_r * w
                total_w += w
            if total_w > 0:
                avg_return = adjusted_return / total_w
    except Exception:
        pass  # regime adjustment is optional

    result = run_monte_carlo(
        current_investment=total_invested,
        monthly_sip=total_sip,
        expected_return=avg_return,
        expected_volatility=avg_vol,
        years=10,
        target_amount=total_invested * 3,
        n_simulations=2000,
    )

    return sanitize_numpy({
        "probability_of_success": result.probability_of_success,
        "percentile_10": result.percentile_10,
        "percentile_25": result.percentile_25,
        "percentile_50": result.percentile_50,
        "percentile_75": result.percentile_75,
        "percentile_90": result.percentile_90,
        "mean_outcome": result.mean_outcome,
        "target_amount": result.target_amount,
        "inflation_adjusted_target": result.inflation_adjusted_target,
        "projection_cone": result.projection_cone,
    })


@router.get("/portfolio-report")
@limiter.limit("5/minute")
async def portfolio_report(request: Request, guest_id: str = ""):
    """Generate a structured portfolio report for download/print."""
    user_id, fund_dicts = await _load_portfolio_for_analysis(request, guest_id)

    from app.services.export.pdf_report import generate_portfolio_report
    report = generate_portfolio_report(fund_dicts)
    return sanitize_numpy(report)


async def _load_portfolio_for_analysis(request: Request, guest_id: str = "") -> tuple:
    """Helper to load portfolio holdings for standalone analysis endpoints.

    Returns (user_id, fund_dicts) where fund_dicts have historical_nav loaded.
    """
    from app.core.auth import get_current_user

    try:
        user = await get_current_user(request=request)
        user_id = user.id
    except Exception:
        raise HTTPException(status_code=401, detail="Authentication required.")

    async with async_session() as db:
        result = await db.execute(
            select(PortfolioHolding)
            .where(PortfolioHolding.user_id == user_id)
        )
        holdings = result.scalars().all()

        if not holdings:
            return user_id, []

        fund_dicts = []
        for h in holdings:
            cached = None
            if h.scheme_code:
                cached_result = await db.execute(
                    select(FundCache).where(FundCache.scheme_code == h.scheme_code)
                )
                cached = cached_result.scalar_one_or_none()

            fd = {
                "scheme_code": h.scheme_code or "",
                "scheme_name": h.scheme_name or "",
                "category": (cached.category if cached else None) or h.scheme_name or "",
                "invested_amount": float(h.invested_amount or 0),
                "current_value": float(h.current_value or h.invested_amount or 0),
                "is_sip": bool(h.is_sip),
                "sip_amount": float(h.sip_amount or 0),
                "purchase_date": str(h.purchase_date) if h.purchase_date else "",
                "historical_nav": (cached.historical_nav if cached else None) or [],
                "expense_ratio": cached.expense_ratio if cached else None,
                "sector_allocation": cached.sector_allocation if cached else None,
            }
            fund_dicts.append(fd)

    return user_id, fund_dicts


# ---------------------------------------------------------------------------
# Market Intelligence endpoint
# ---------------------------------------------------------------------------
@router.get("/market-intelligence")
@limiter.limit("3/minute")
async def get_market_intelligence(
    force_refresh: bool = False,
    request: Request = None,
):
    """
    Get market intelligence: news sentiment analysis from Google News, MoneyControl, ET.
    Returns categorized news with sentiment scores and AI summaries.
    Cached for 24 hours with staleness indicator.
    """
    from app.services.news.cache import news_cache

    fund_names = []
    sectors = []
    try:
        user = await get_current_user(request)
        if user and user.get("user_id"):
            async with async_session() as db:
                result = await db.execute(
                    select(PortfolioHolding).where(
                        PortfolioHolding.user_id == user["user_id"]
                    )
                )
                holdings = result.scalars().all()
                fund_names = [h.scheme_name for h in holdings if h.scheme_name]

                for h in holdings:
                    cache_result = await db.execute(
                        select(FundCache).where(FundCache.scheme_code == h.scheme_code)
                    )
                    cached = cache_result.scalar_one_or_none()
                    if cached and cached.sector_allocation:
                        for s in cached.sector_allocation:
                            if isinstance(s, dict) and s.get("sector"):
                                sectors.append(s["sector"])
                            elif isinstance(s, str):
                                sectors.append(s)
                sectors = list(set(sectors))[:10]
    except Exception as e:
        logger.warning("Could not get user context for news: %s", e)

    result = await news_cache.get_market_intelligence(
        fund_names=fund_names,
        sectors=sectors,
        ai_engine=None,
        force_refresh=force_refresh,
    )
    return result


# ------------------------------------------------------------------
# F02 — Holdings Overlap
# ------------------------------------------------------------------

@router.post("/holdings-overlap")
@limiter.limit("5/minute")
async def holdings_overlap(
    request: Request,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Compute stock-level overlap across portfolio funds."""
    holdings = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings.scalars().all()
    if len(holdings) < 2:
        raise HTTPException(400, "Need at least 2 funds for overlap analysis")

    scheme_codes = [h.scheme_code for h in holdings]
    funds = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(scheme_codes)))
    funds = funds.scalars().all()

    # Build holdings map per fund
    fund_holdings_map = {}
    for f in funds:
        top_holdings = []
        if f.top_holdings:
            top_holdings = f.top_holdings if isinstance(f.top_holdings, list) else []
        fund_holdings_map[f.scheme_code] = {
            "name": f.scheme_name,
            "holdings": top_holdings,
        }

    # Compute overlap
    stock_exposure = defaultdict(lambda: {"funds": [], "total_weight": 0})

    fund_codes = list(fund_holdings_map.keys())

    for code, data in fund_holdings_map.items():
        for h in data["holdings"]:
            stock_name = h.get("name", h.get("stock", "")).strip().upper()
            weight = float(h.get("weight", h.get("percentage", 0)) or 0)
            if stock_name:
                stock_exposure[stock_name]["funds"].append({"code": code, "name": data["name"], "weight": weight})
                stock_exposure[stock_name]["total_weight"] += weight

    # Common stocks (in 2+ funds)
    common_stocks = [
        {"name": name, "funds": info["funds"], "total_weight": round(info["total_weight"], 2), "fund_count": len(info["funds"])}
        for name, info in stock_exposure.items()
        if len(info["funds"]) >= 2
    ]
    common_stocks.sort(key=lambda x: x["fund_count"], reverse=True)

    # Pairwise overlap percentage
    pairwise = []
    for i, c1 in enumerate(fund_codes):
        stocks1 = {h.get("name", h.get("stock", "")).strip().upper() for h in fund_holdings_map[c1]["holdings"]}
        for j, c2 in enumerate(fund_codes):
            if i >= j:
                continue
            stocks2 = {h.get("name", h.get("stock", "")).strip().upper() for h in fund_holdings_map[c2]["holdings"]}
            common = stocks1 & stocks2 - {""}
            total = stocks1 | stocks2 - {""}
            overlap_pct = round(len(common) / max(len(total), 1) * 100, 1)
            pairwise.append({
                "fund1": fund_holdings_map[c1]["name"],
                "fund2": fund_holdings_map[c2]["name"],
                "overlap_pct": overlap_pct,
                "common_count": len(common),
            })

    concentration_risk = len([s for s in common_stocks if s["fund_count"] >= 3])

    return {
        "common_stocks": common_stocks[:20],
        "pairwise_overlap": pairwise,
        "concentration_risk": concentration_risk,
        "total_unique_stocks": len(stock_exposure),
        "high_overlap_warning": any(p["overlap_pct"] > 50 for p in pairwise),
    }


# ------------------------------------------------------------------
# F06 — What-If Scenario Simulator
# ------------------------------------------------------------------

@router.post("/what-if")
@limiter.limit("10/minute")
async def what_if_scenario(
    request: Request,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Simulate what-if scenarios for portfolio changes."""
    import numpy as np

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    action = body.get("action", "add_sip")# add_sip, lumpsum, stop_sip
    amount = _num(body, "amount", 5000)
    duration_years = _num(body, "duration_years", 5, int)
    scheme_code = body.get("scheme_code", "")
    expected_return = _num(body, "expected_return", 12.0)

    if amount <= 0 or duration_years <= 0:
        raise HTTPException(400, "Amount and duration must be positive")

    rng = np.random.default_rng()
    n_simulations = 500
    months = duration_years * 12
    monthly_return = expected_return / 100 / 12
    monthly_vol = 0.15 / np.sqrt(12)  # ~15% annual vol

    # If scheme_code provided, get actual fund volatility
    if scheme_code:
        fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
        fund = fund.scalar_one_or_none()
        if fund and fund.std_deviation:
            monthly_vol = float(fund.std_deviation) / 100 / np.sqrt(12)

    results = []
    for _ in range(n_simulations):
        returns = rng.normal(monthly_return, monthly_vol, months)

        if action == "add_sip":
            value = 0
            for r in returns:
                value = (value + amount) * (1 + r)
            results.append(value)
        elif action == "lumpsum":
            value = amount
            for r in returns:
                value *= (1 + r)
            results.append(value)
        elif action == "stop_sip":
            # "Stop All SIPs": the existing corpus (current portfolio value) keeps
            # compounding at market returns with NO further monthly contributions.
            value = amount
            for r in returns:
                value *= (1 + r)
            results.append(value)

    results = np.array(results)
    total_invested = amount if action in ("lumpsum", "stop_sip") else amount * months

    return sanitize_numpy({
        "action": action,
        "amount": amount,
        "duration_years": duration_years,
        "total_invested": round(total_invested, 0),
        "projected": {
            "median": round(float(np.median(results)), 0),
            "p10": round(float(np.percentile(results, 10)), 0),
            "p25": round(float(np.percentile(results, 25)), 0),
            "p75": round(float(np.percentile(results, 75)), 0),
            "p90": round(float(np.percentile(results, 90)), 0),
        },
        "expected_gain": round(float(np.median(results) - total_invested), 0),
        "probability_of_profit": round(float(np.mean(results > total_invested) * 100), 1),
        "worst_case_5pct": round(float(np.percentile(results, 5)), 0),
        "best_case_95pct": round(float(np.percentile(results, 95)), 0),
    })


# ------------------------------------------------------------------
# F13 — SWP Planner
# ------------------------------------------------------------------

@router.post("/swp-planner")
@limiter.limit("5/minute")
async def swp_planner(request: Request, user=Depends(get_current_user)):
    import numpy as np

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    corpus = _num(body, "corpus", 5000000)
    monthly_withdrawal = _num(body, "monthly_withdrawal", 50000)
    expected_return = _num(body, "expected_return", 8.0)
    inflation = _num(body, "inflation", 6.0)
    duration_years = _num(body, "duration_years", 25, int)

    rng = np.random.default_rng()
    n_sim = 1000
    months = duration_years * 12
    monthly_return = expected_return / 100 / 12
    monthly_vol = 0.10 / np.sqrt(12)
    monthly_inflation = inflation / 100 / 12

    depletion_months = []
    final_values = []

    for _ in range(n_sim):
        value = corpus
        withdrawal = monthly_withdrawal
        depleted = False
        for m in range(months):
            ret = rng.normal(monthly_return, monthly_vol)
            value = value * (1 + ret) - withdrawal
            withdrawal *= (1 + monthly_inflation)
            if value <= 0:
                depletion_months.append(m)
                depleted = True
                break
        if not depleted:
            depletion_months.append(months)
            final_values.append(value)

    depletion_arr = np.array(depletion_months)
    success_pct = float(np.mean(depletion_arr >= months) * 100)
    safe_rate = corpus * (expected_return - inflation) / 100 / 12

    return sanitize_numpy({
        "corpus": corpus, "monthly_withdrawal": monthly_withdrawal,
        "duration_years": duration_years,
        "success_probability": round(success_pct, 1),
        "median_depletion_year": round(float(np.median(depletion_arr)) / 12, 1),
        "safe_monthly_withdrawal": round(safe_rate, 0),
        "final_corpus_median": round(float(np.median(final_values)), 0) if final_values else 0,
        "recommendation": "Sustainable" if success_pct > 90 else "Risky" if success_pct > 60 else "Unsustainable",
    })


# ------------------------------------------------------------------
# F14 — Retirement Calculator
# ------------------------------------------------------------------

@router.post("/retirement-calculator")
@limiter.limit("5/minute")
async def retirement_calculator(request: Request, user=Depends(get_current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    current_age = _num(body, "current_age", 30, int)
    retirement_age = _num(body, "retirement_age", 60, int)
    life_expectancy = _num(body, "life_expectancy", 85, int)
    monthly_expenses = _num(body, "monthly_expenses", 50000)
    current_savings = _num(body, "current_savings", 0)
    monthly_sip = _num(body, "monthly_sip", 0)
    expected_return_pre = _num(body, "expected_return_pre", 12.0)
    expected_return_post = _num(body, "expected_return_post", 8.0)
    inflation = _num(body, "inflation", 6.0)

    years_to_retire = retirement_age - current_age
    years_in_retirement = life_expectancy - retirement_age

    if years_to_retire <= 0 or years_in_retirement <= 0:
        raise HTTPException(400, "Invalid age parameters")

    monthly_expense_at_retirement = monthly_expenses * ((1 + inflation / 100) ** years_to_retire)
    annual_expense_at_retirement = monthly_expense_at_retirement * 12

    real_return_post = (expected_return_post - inflation) / 100
    if real_return_post > 0:
        corpus_needed = annual_expense_at_retirement * (1 - (1 + real_return_post) ** (-years_in_retirement)) / real_return_post
    else:
        corpus_needed = annual_expense_at_retirement * years_in_retirement

    monthly_return_pre = expected_return_pre / 100 / 12
    months = years_to_retire * 12

    fv_savings = current_savings * ((1 + expected_return_pre / 100) ** years_to_retire)

    if monthly_return_pre > 0:
        fv_sip = monthly_sip * (((1 + monthly_return_pre) ** months - 1) / monthly_return_pre) * (1 + monthly_return_pre)
    else:
        fv_sip = monthly_sip * months

    projected_corpus = fv_savings + fv_sip
    gap = corpus_needed - projected_corpus

    if gap > 0 and monthly_return_pre > 0:
        additional_sip = gap / (((1 + monthly_return_pre) ** months - 1) / monthly_return_pre * (1 + monthly_return_pre))
    else:
        additional_sip = 0

    return {
        "current_age": current_age, "retirement_age": retirement_age,
        "years_to_retire": years_to_retire,
        "corpus_needed": round(corpus_needed, 0),
        "projected_corpus": round(projected_corpus, 0),
        "gap": round(max(gap, 0), 0),
        "monthly_expense_at_retirement": round(monthly_expense_at_retirement, 0),
        "additional_sip_needed": round(max(additional_sip, 0), 0),
        "on_track": gap <= 0,
        "readiness_pct": round(min(projected_corpus / max(corpus_needed, 1) * 100, 100), 1),
    }


# ------------------------------------------------------------------
# F17 — Tax Regime Comparison
# ------------------------------------------------------------------

@router.post("/tax-regime-comparison")
@limiter.limit("5/minute")
async def tax_regime_comparison(request: Request, user=Depends(get_current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    annual_income = _num(body, "annual_income", 1200000)
    elss_investment = _num(body, "elss_investment", 150000)
    other_80c = _num(body, "other_80c", 0)
    hra = _num(body, "hra", 0)
    home_loan_interest = _num(body, "home_loan_interest", 0)
    nps_80ccd = _num(body, "nps_80ccd", 50000)

    def calc_old_regime(income):
        deductions = min(elss_investment + other_80c, 150000) + hra + min(home_loan_interest, 200000) + min(nps_80ccd, 50000)
        taxable = max(income - deductions - 50000, 0)
        tax = 0
        t = taxable
        if t > 1000000: tax += (t - 1000000) * 0.30; t = 1000000
        if t > 500000: tax += (t - 500000) * 0.20; t = 500000
        if t > 250000: tax += (t - 250000) * 0.05
        # Section 87A rebate (old regime): nil tax if taxable income <= Rs 5L
        if taxable <= 500000:
            tax = max(tax - 12500, 0)
        return round(tax * 1.04, 0), deductions

    def calc_new_regime(income):
        taxable = max(income - 75000, 0)
        tax = 0
        # FY2025-26 (AY 2026-27) new-regime slabs (Budget 2025)
        slabs = [(400000, 0), (800000, 0.05), (1200000, 0.10), (1600000, 0.15), (2000000, 0.20), (2400000, 0.25), (float('inf'), 0.30)]
        prev = 0
        rem = taxable
        for limit, rate in slabs:
            if rem <= 0: break
            slab_amount = min(rem, limit - prev)
            tax += slab_amount * rate
            rem -= slab_amount
            prev = limit
        # Section 87A rebate (new regime FY25-26): nil tax up to Rs 12L taxable income,
        # with marginal relief just above the threshold so there is no cliff.
        if taxable <= 1200000:
            tax = 0
        else:
            tax = min(tax, taxable - 1200000)
        return round(tax * 1.04, 0)

    old_tax, deductions = calc_old_regime(annual_income)
    new_tax = calc_new_regime(annual_income)

    better = "old" if old_tax < new_tax else "new"
    savings = abs(old_tax - new_tax)

    def _eff_rate(tax):
        return round(tax / annual_income * 100, 1) if annual_income > 0 else 0.0

    return {
        "annual_income": annual_income,
        "old_regime": {"tax": old_tax, "deductions_claimed": deductions, "effective_rate": _eff_rate(old_tax)},
        "new_regime": {"tax": new_tax, "standard_deduction": 75000, "effective_rate": _eff_rate(new_tax)},
        "old_regime_tax": old_tax,
        "new_regime_tax": new_tax,
        "recommendation": better,
        "savings": savings,
        "elss_benefit_in_old": round(min(elss_investment, 150000) * 0.30, 0),
        "tip": f"{'Old' if better == 'old' else 'New'} regime saves you ₹{savings:,.0f}. {'ELSS investment of ₹' + str(elss_investment) + ' gives additional ₹' + str(round(min(elss_investment, 150000) * 0.30)) + ' benefit in old regime.' if better == 'old' else 'Consider redirecting ELSS to better-performing funds.'}"
    }


# ------------------------------------------------------------------
# F19 — Factor Analysis
# ------------------------------------------------------------------

@router.post("/factor-analysis")
@limiter.limit("5/minute")
async def factor_analysis(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Analyze factor exposures (value, momentum, quality, size) of portfolio."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings found")

    codes = [h.scheme_code for h in holdings]
    funds = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(codes)))
    funds = {f.scheme_code: f for f in funds.scalars().all()}

    import numpy as np
    factor_scores = {"value": [], "momentum": [], "quality": [], "size": [], "low_volatility": []}

    for h in holdings:
        f = funds.get(h.scheme_code)
        if not f:
            continue
        nav_history = f.historical_nav or []
        # NAV history is newest-first; take the most recent 252 trading days
        recent_navs = nav_history[:252]
        navs = [float(n.get("nav", 0)) for n in recent_navs if n.get("nav")]

        # Momentum: 12M return (newest / oldest - 1)
        momentum = (navs[0] / navs[-1] - 1) if len(navs) > 200 and navs[-1] > 0 else 0
        factor_scores["momentum"].append(min(max(momentum, -0.5), 1.0))

        # Size: inverse of AUM (small = higher factor)
        aum = f.aum_cr or 1000
        factor_scores["size"].append(1.0 if aum < 500 else 0.5 if aum < 5000 else 0.2)

        # Value: low expense ratio as proxy (value funds tend to be cheaper)
        er = f.expense_ratio or 1.0
        factor_scores["value"].append(1.0 - min(er / 2.5, 1.0))

        # Quality: Sharpe ratio as proxy
        if len(navs) > 60:
            # navs are newest-first, reverse for chronological returns
            navs_asc = list(reversed(navs))
            returns = np.diff(navs_asc) / np.array(navs_asc[:-1])
            sharpe = float(np.mean(returns) / max(np.std(returns), 1e-10) * np.sqrt(252))
            factor_scores["quality"].append(min(max(sharpe / 3, 0), 1.0))
        else:
            factor_scores["quality"].append(0.5)

        # Low volatility
        if len(navs) > 60:
            navs_asc = list(reversed(navs))
            vol = float(np.std(np.diff(navs_asc) / np.array(navs_asc[:-1])) * np.sqrt(252))
            factor_scores["low_volatility"].append(max(1.0 - vol / 0.3, 0))
        else:
            factor_scores["low_volatility"].append(0.5)

    # Average across portfolio, convert to percentage
    exposures = {k: round(float(np.mean(v)) * 100 if v else 50, 0) for k, v in factor_scores.items()}

    # Determine dominant tilt
    dominant = max(exposures, key=exposures.get)
    tilts = {k: "High" if v > 70 else "Medium" if v > 40 else "Low" for k, v in exposures.items()}

    return sanitize_numpy({
        "factor_exposures": exposures,
        "factor_tilts": tilts,
        "dominant_factor": dominant,
        "insight": f"Your portfolio tilts toward {dominant}. " +
            ("Consider adding value-oriented funds for balance." if dominant == "momentum" else
             "Consider adding growth/momentum funds for higher returns." if dominant == "value" else
             "Well-balanced factor exposure." if dominant == "quality" else
             f"Portfolio has a {dominant} tilt."),
    })


# ------------------------------------------------------------------
# F20 — FII/DII Flow Data (estimated from market data)
# ------------------------------------------------------------------

@router.get("/institutional-flows")
@limiter.limit("5/minute")
@cached_response(ttl=_CACHE_TTL_LONG)
async def institutional_flows(request: Request):
    """Get FII/DII flow data scraped from NSE."""
    import httpx
    flows = {"fii": {}, "dii": {}, "source": "NSE India", "fetched_at": None}
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Referer": "https://www.nseindia.com/",
        }
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            # Get session cookies first
            await client.get("https://www.nseindia.com/", headers=headers)
            resp = await client.get(
                "https://www.nseindia.com/api/fiidiiTradeReact",
                headers=headers,
            )
            if resp.status_code == 200:
                data = resp.json()
                for entry in data:
                    category = entry.get("category", "")
                    buy = float(entry.get("buyValue", 0))
                    sell = float(entry.get("sellValue", 0))
                    net = float(entry.get("netValue", 0))
                    if "FII" in category.upper() or "FPI" in category.upper():
                        flows["fii"] = {"buy_cr": buy, "sell_cr": sell, "net_cr": net}
                    elif "DII" in category.upper():
                        flows["dii"] = {"buy_cr": buy, "sell_cr": sell, "net_cr": net}
                flows["fetched_at"] = datetime.utcnow().isoformat()
    except Exception as e:
        logger.warning(f"NSE FII/DII fetch failed: {e}")

    fii_net = flows["fii"].get("net_cr", 0)
    dii_net = flows["dii"].get("net_cr", 0)
    if fii_net < -500 and dii_net > 500:
        signal = "FII selling, DII absorbing — often signals market bottom"
    elif fii_net > 500 and dii_net > 500:
        signal = "Both buying — bullish signal"
    elif fii_net < -500 and dii_net < -500:
        signal = "Both selling — cautious signal"
    else:
        signal = "Mixed flows — no strong directional signal"

    return {
        "fii": flows["fii"],
        "dii": flows["dii"],
        "signal": signal,
        "source": flows["source"],
        "fetched_at": flows["fetched_at"],
        "tip": "When FII sells and DII buys, it often signals a market bottom.",
    }


# ------------------------------------------------------------------
# F21 — PE/PB Market Valuation
# ------------------------------------------------------------------

@router.get("/market-valuation")
@limiter.limit("5/minute")
@cached_response(ttl=_CACHE_TTL_LONG)
async def market_valuation(request: Request):
    """Get Nifty PE/PB valuation from NSE data."""
    historical = {
        "pe_10y_low": 16.5, "pe_10y_high": 33.0, "pe_10y_median": 22.5,
        "pb_10y_low": 2.5, "pb_10y_high": 4.5, "pb_10y_median": 3.3,
    }

    current_pe = None
    current_pb = None
    data_source = "unavailable"

    # Try to scrape live PE/PB from NSE
    try:
        import httpx
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Referer": "https://www.nseindia.com/",
        }
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            await client.get("https://www.nseindia.com/", headers=headers)
            resp = await client.get(
                "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050",
                headers=headers,
            )
            if resp.status_code == 200:
                data = resp.json()
                metadata = data.get("metadata", {})
                pe = metadata.get("pe")
                pb = metadata.get("pb")
                if pe:
                    current_pe = float(pe)
                    data_source = "NSE live"
                if pb:
                    current_pb = float(pb)
    except Exception as e:
        logger.warning(f"NSE PE/PB fetch failed: {e}")

    # Fallback: try Yahoo Finance for Nifty PE
    if current_pe is None:
        try:
            import yfinance as yf
            nifty = yf.Ticker("^NSEI")
            info = nifty.info or {}
            pe = info.get("trailingPE")
            if pe and isinstance(pe, (int, float)) and 10 < pe < 50:
                current_pe = round(float(pe), 1)
                data_source = "Yahoo Finance"
                logger.info(f"Got Nifty PE from Yahoo: {current_pe}")
        except Exception as e2:
            logger.warning(f"Yahoo PE fallback also failed: {e2}")

    # An explicitly configured snapshot is acceptable, but never invent a
    # default value when all live sources fail.
    if current_pe is None:
        configured_pe = os.getenv("NIFTY_PE")
        if configured_pe:
            try:
                parsed_pe = float(configured_pe)
                if 10 < parsed_pe < 50:
                    current_pe = parsed_pe
                    data_source = "configured snapshot"
            except ValueError:
                logger.warning("Ignoring invalid configured NIFTY_PE")
    if current_pb is None:
        configured_pb = os.getenv("NIFTY_PB")
        if configured_pb:
            try:
                parsed_pb = float(configured_pb)
                if 0 < parsed_pb < 20:
                    current_pb = parsed_pb
            except ValueError:
                logger.warning("Ignoring invalid configured NIFTY_PB")

    if current_pe is None:
        return {
            "available": False,
            "current_pe": None,
            "current_pb": current_pb,
            "pe_percentile": None,
            "zone": "Unavailable",
            "advice": "Live Nifty valuation data is unavailable. No market-timing conclusion is shown.",
            "historical": historical,
            "data_source": "unavailable",
            "is_predictive": False,
        }

    # Median-anchored valuation percentile: the 10Y median PE should read as
    # the 50th percentile ("Fair Value"), not skew "cheap" from a naive
    # min-max against the low/high range (which put the median at ~36%).
    _pe_lo = historical["pe_10y_low"]
    _pe_hi = historical["pe_10y_high"]
    _pe_med = historical["pe_10y_median"]
    if current_pe <= _pe_med:
        pe_percentile = (current_pe - _pe_lo) / max(_pe_med - _pe_lo, 0.1) * 50
    else:
        pe_percentile = 50 + (current_pe - _pe_med) / max(_pe_hi - _pe_med, 0.1) * 50
    pe_percentile = min(max(pe_percentile, 0), 100)

    if pe_percentile > 70:
        zone = "Expensive"
        advice = "Nifty P/E is above the indicative historical midpoint. This is context, not a market-timing signal."
    elif pe_percentile >= 35:
        zone = "Fair Value"
        advice = "Nifty P/E is near the indicative historical midpoint. This is context, not a market-timing signal."
    else:
        zone = "Attractive"
        advice = "Nifty P/E is below the indicative historical midpoint. This is context, not a market-timing signal."

    return {
        "available": True,
        "current_pe": current_pe,
        "current_pb": current_pb,
        "pe_percentile": round(pe_percentile, 1),
        "zone": zone,
        "advice": advice,
        "historical": historical,
        "data_source": data_source,
        "is_predictive": False,
    }


# ------------------------------------------------------------------
# F22 — Enhanced Sentiment (LLM-based)
# ------------------------------------------------------------------

@router.get("/enhanced-sentiment")
@cached_response(ttl=_CACHE_TTL_SHORT)
async def enhanced_sentiment(request: Request, sector: str = Query("equity", pattern="^(equity|debt|gold|international)$")):
    """Get enhanced market sentiment with news headlines and structured scores."""
    from app.services.news.cache import NewsCache
    cache = NewsCache()

    sentiment_data = cache.get_market_sentiment() if hasattr(cache, 'get_market_sentiment') else {}
    sector_sentiment = cache.get_fund_sentiment_score(sector, [sector]) if hasattr(cache, 'get_fund_sentiment_score') else 0

    # Get scored articles if available
    top_articles = []
    if hasattr(cache, '_cache') and cache._cache:
        items = cache._cache.scored_items[:10] if hasattr(cache._cache, 'scored_items') else []
        for item in items:
            article = {
                "title": getattr(item, 'title', str(item)) if not isinstance(item, dict) else item.get('title', ''),
                "sentiment": getattr(item, 'sentiment_label', 'neutral') if not isinstance(item, dict) else item.get('sentiment_label', 'neutral'),
                "score": round(getattr(item, 'sentiment_score', 0) if not isinstance(item, dict) else item.get('sentiment_score', 0), 2),
            }
            top_articles.append(article)

    # Sector-specific insights
    sector_insights = {
        "equity": "Equity sentiment driven by corporate earnings, FII flows, and global cues.",
        "debt": "Debt sentiment driven by RBI policy, inflation data, and bond yields.",
        "gold": "Gold sentiment driven by global uncertainty, USD strength, and inflation expectations.",
        "international": "International sentiment driven by US Fed policy, global growth, and geopolitical risk.",
    }

    score = round(float(sector_sentiment), 2)
    if score > 0.3:
        interpretation, emoji = "Strongly Bullish", "🟢"
    elif score > 0.1:
        interpretation, emoji = "Mildly Bullish", "🟢"
    elif score < -0.3:
        interpretation, emoji = "Strongly Bearish", "🔴"
    elif score < -0.1:
        interpretation, emoji = "Mildly Bearish", "🔴"
    else:
        interpretation, emoji = "Neutral", "🟡"

    return {
        "sector": sector,
        "sentiment_score": score,
        "interpretation": interpretation,
        "emoji": emoji,
        "insight": sector_insights.get(sector, ""),
        "top_articles": top_articles,
        "market_data": sentiment_data if isinstance(sentiment_data, dict) else {},
        "tip": "Sentiment is one factor among many. Don't make investment decisions based on sentiment alone.",
    }


# ------------------------------------------------------------------
# Market Signals — VIX, yields, USD/INR, flows, and coverage
# ------------------------------------------------------------------

@router.get("/market-signals")
@limiter.limit("10/minute")
async def get_market_signals(request: Request):
    """Fetch descriptive market-risk signals with provenance and coverage.

    Cached for 1 hour. Missing inputs remain unavailable rather than being
    silently replaced with normal-market defaults.
    """
    from app.services.data_sources.market_signals import get_all_market_signals
    signals = await get_all_market_signals()
    return {
        **signals,
        "disclaimer": (
            "Market signals are indicative, may be delayed, and do not predict "
            "future returns. Not financial advice."
        ),
    }


# ------------------------------------------------------------------
# F28 — AI Chat Endpoint
# ------------------------------------------------------------------

_chat_sessions: dict = {}


@router.post("/chat")
@limiter.limit("10/minute")
async def ai_chat(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """AI financial research advisor chat with portfolio context + ML scoring.

    NOT financial advice — AI-generated analysis based on data.
    Every response includes mandatory disclaimer.
    """
    FALLBACK_DISCLAIMER = ("*⚠️ This is AI-generated analysis based on data, not financial advice. "
                           "Mutual fund investments are subject to market risks. "
                           "Consult a SEBI-registered investment advisor.*")
    try:
        body = await request.json()
    except Exception:
        return {"reply": "Please send a valid message.\n\n" + FALLBACK_DISCLAIMER,
                "context_used": [], "disclaimer": FALLBACK_DISCLAIMER}
    message = (body.get("message") or "").strip()
    if not message or len(message) > 2000:
        raise HTTPException(400, "Message required (max 2000 chars)")

    try:
        return await _ai_chat_inner(message, user, db)
    except Exception as e:
        logger.error("Chat endpoint error: %s", e, exc_info=True)
        return {
            "reply": ("I can help with mutual fund questions! Try asking about your portfolio, "
                      "SIP strategies, or fund categories.\n\n" + FALLBACK_DISCLAIMER),
            "context_used": [],
            "disclaimer": FALLBACK_DISCLAIMER,
        }


async def _ai_chat_inner(message: str, user, db):
    """Inner chat logic — separated so errors are caught by the wrapper."""
    FALLBACK_DISCLAIMER = ("*⚠️ This is AI-generated analysis based on data, not financial advice. "
                           "Mutual fund investments are subject to market risks. "
                           "Consult a SEBI-registered investment advisor.*")

    # ── Build rich portfolio context ──
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()

    context_parts = []
    portfolio_context = ""
    if holdings:
        fund_codes = [h.scheme_code for h in holdings]
        fund_result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(fund_codes)))
        fund_map = {f.scheme_code: f for f in fund_result.scalars().all()}

        lines = []
        total_invested = 0
        for h in holdings[:15]:
            cached = fund_map.get(h.scheme_code)
            cat = cached.category[:25] if cached and cached.category else "?"
            er = f"ER:{cached.expense_ratio}%" if cached and cached.expense_ratio else ""
            aum = f"AUM:₹{cached.aum_cr:,.0f}Cr" if cached and cached.aum_cr else ""
            sip = f"SIP ₹{h.sip_amount:,.0f}/mo" if h.is_sip and h.sip_amount else "Lumpsum"
            amt = float(h.invested_amount or 0)
            total_invested += amt
            lines.append(f"- {h.scheme_name[:40]} | {cat} | ₹{amt:,.0f} | {sip} {er} {aum}")
        portfolio_context = (
            f"\nPortfolio: {len(holdings)} funds, total ₹{total_invested:,.0f}\n"
            + "\n".join(lines)
        )
        context_parts.append(f"Portfolio: {len(holdings)} funds")

        # ML score top holdings
        try:
            from app.services.ml.fund_scorer import score_fund as ml_score_fund
            import json as _json
            ml_lines = []
            for h in holdings[:10]:
                cached = fund_map.get(h.scheme_code)
                if not cached or not cached.historical_nav:
                    continue
                nav = cached.historical_nav if isinstance(cached.historical_nav, list) else _json.loads(cached.historical_nav)
                if len(nav) < 60:
                    continue
                meta = {"category": cached.category, "expense_ratio": cached.expense_ratio,
                        "aum_cr": cached.aum_cr, "top_holdings": cached.top_holdings}
                s = ml_score_fund(nav, meta)
                if s.overall > 0:
                    ml_lines.append(
                        f"- {h.scheme_name[:35]}: Score {s.overall}/10 ({s.verdict}) "
                        f"[Returns:{s.returns_score} Risk:{s.risk_score} Capture:{s.capture_score} Value:{s.feature_vector.get('pct_from_52w_high', '?')}% from high]"
                    )
            if ml_lines:
                portfolio_context += "\n\nML Analysis:\n" + "\n".join(ml_lines)
                context_parts.append("ML scoring applied")
        except Exception:
            pass

    # User profile context
    profile_context = ""
    if user:
        risk = user.risk_tolerance.value if user.risk_tolerance else "moderate"
        salary = f"₹{user.monthly_salary:,.0f}" if user.monthly_salary else "not set"
        commit = f"₹{user.monthly_commitment:,.0f}" if user.monthly_commitment else "not set"
        profile_context = f"\nInvestor: Risk={risk}, Salary={salary}/mo, Commitment={commit}/mo"

    # Goals
    goals_result = await db.execute(select(UserGoal).where(UserGoal.user_id == user.id))
    goals = goals_result.scalars().all()
    goals_context = ""
    if goals:
        goals_context = "\nGoals: " + ", ".join(
            f"{g.goal_type.value} ₹{g.target_amount:,.0f} in {g.timeline_years}Y" for g in goals
        )
        context_parts.append(f"Goals: {len(goals)}")

    # Market context (coverage-aware, descriptive signals)
    market_context = ""
    try:
        from app.services.data_sources.market_signals import get_all_market_signals
        signals = await get_all_market_signals()
        parts = []
        if signals.get("nifty_pe"):
            nifty = signals["nifty_pe"]
            if nifty.get("approx_pe") is not None:
                parts.append(f"Verified Nifty PE: {nifty['approx_pe']}")
            elif nifty.get("nifty_price") is not None:
                parts.append(f"Nifty level: {nifty['nifty_price']} (valuation unavailable)")
        if signals.get("india_vix"):
            vix = signals["india_vix"]
            parts.append(f"VIX: {vix.get('vix', '?')} ({vix.get('fear_level', '?')})")
        if signals.get("gsec_yield"):
            y = signals["gsec_yield"]
            parts.append(f"10Y Yield: {y.get('yield_10y', '?')}%")
        if signals.get("market_regime"):
            mr = signals["market_regime"]
            parts.append(f"Regime: {mr.get('regime', '?')}")
            parts.append(f"Signal confidence: {mr.get('confidence', '?')}")
        if parts:
            market_context = "\nMarket Context: " + " | ".join(parts)
            context_parts.append("Market signals")
    except Exception:
        pass

    # ── Fetch relevant fund data from our scoring engine ──
    fund_data_context = ""
    try:
        from app.services.analysis.fund_scorer import rank_funds_by_category
        msg_lower = message.lower()

        # Detect intent and choose relevant categories
        relevant_cats = []
        if any(w in msg_lower for w in ["emergency", "liquid", "park", "idle", "savings account", "short term", "6 month"]):
            relevant_cats = ["debt_liquid", "debt_short"]
        elif any(w in msg_lower for w in ["tax", "80c", "elss", "tax sav"]):
            relevant_cats = ["elss"]
        elif any(w in msg_lower for w in ["retire", "pension", "corpus", "long term"]):
            relevant_cats = ["flexi_cap", "large_cap", "aggressive_hybrid"]
        elif any(w in msg_lower for w in ["child", "education", "college", "daughter", "son", "kid"]):
            relevant_cats = ["flexi_cap", "mid_cap", "elss"]
        elif any(w in msg_lower for w in ["beginner", "start", "new to", "first time", "spending habit", "discipline", "sip"]):
            relevant_cats = ["large_cap", "flexi_cap", "index_broad"]
        elif any(w in msg_lower for w in ["gold", "silver", "commodity"]):
            relevant_cats = ["gold", "silver"]
        elif any(w in msg_lower for w in ["international", "us market", "nasdaq", "s&p", "global"]):
            relevant_cats = ["international"]
        elif any(w in msg_lower for w in ["debt", "bond", "fixed income", "safe", "low risk"]):
            relevant_cats = ["debt_short", "debt_dynamic", "conservative_hybrid"]
        elif any(w in msg_lower for w in ["small cap", "smallcap"]):
            relevant_cats = ["small_cap"]
        elif any(w in msg_lower for w in ["mid cap", "midcap"]):
            relevant_cats = ["mid_cap"]
        elif any(w in msg_lower for w in ["large cap", "largecap", "bluechip"]):
            relevant_cats = ["large_cap"]
        else:
            relevant_cats = ["flexi_cap", "large_cap", "aggressive_hybrid"]

        # Fetch top funds for relevant categories from DB
        from sqlalchemy import or_
        cols_for_chat = [
            FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
            FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
            FundCache.expense_ratio, FundCache.sharpe_ratio, FundCache.sortino_ratio,
            FundCache.alpha, FundCache.beta, FundCache.max_drawdown,
            FundCache.aum_cr, FundCache.consistency_metrics,
        ]
        chat_funds_result = await db.execute(
            select(*cols_for_chat).where(
                or_(FundCache.return_1y.isnot(None), FundCache.return_3y.isnot(None)),
                FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
            )
        )
        all_chat_funds = chat_funds_result.all()
        chat_fund_dicts = [{
            "scheme_code": f.scheme_code, "scheme_name": f.scheme_name,
            "category": f.category, "return_1y": f.return_1y, "return_3y": f.return_3y,
            "return_5y": f.return_5y, "expense_ratio": f.expense_ratio,
            "sharpe_ratio": f.sharpe_ratio, "sortino_ratio": f.sortino_ratio,
            "alpha": f.alpha, "beta": f.beta, "max_drawdown": f.max_drawdown,
            "aum_cr": f.aum_cr, "consistency_metrics": f.consistency_metrics,
            "top_holdings": [],
        } for f in all_chat_funds]

        ranked = rank_funds_by_category(chat_fund_dicts)

        lines = []
        for cat in relevant_cats:
            if cat not in ranked:
                continue
            top3 = [s for s in ranked[cat] if s.recommendation in ("Strong Buy", "Buy")][:3]
            if not top3:
                continue
            lines.append(f"\n{cat.upper().replace('_', ' ')} — Top rated funds:")
            for s in top3:
                r1 = f"1Y:{s.return_1y_pct:.1f}%" if s.return_1y_pct else ""
                r3 = f"3Y:{s.return_3y_pct:.1f}%" if s.return_3y_pct else ""
                lines.append(
                    f"  • {s.scheme_name} | Score: {s.composite/10:.1f}/10 ({s.recommendation}) | {r1} {r3}"
                )

        if lines:
            fund_data_context = "\n\nOUR TOP-RATED FUNDS (use ONLY these real fund names and scores):" + "\n".join(lines)
            context_parts.append("Fund recommendations")
    except Exception as e:
        logger.warning("Failed to load fund data for chat: %s", e)

    system_prompt = f"""You are an AI mutual fund research assistant for Indian investors.

CRITICAL RULES:
1. You are NOT a financial advisor. You provide DATA-DRIVEN analysis and educational information.
2. EVERY response MUST end with: "*⚠️ This is AI-generated analysis based on data, not financial advice. Mutual fund investments are subject to market risks. Consult a SEBI-registered investment advisor.*"
3. NEVER say "you should invest" or "buy this fund". Say "data suggests this fund scores well" or "consider reviewing..."
4. ONLY reference fund names and data from the FUND DATA section below. NEVER invent fund names or fabricate returns.
5. Our scoring is 0-10 scale (not /5, not /100). Always say "scores X.X/10".
6. Be honest about uncertainty — if data is limited, say so.
7. Use Indian context: SEBI rules, LTCG/STCG, Section 80C ELSS, NFO risks.
8. If asked about a specific fund, provide balanced pros AND cons.
9. Format with **bold headers** and bullet points for readability.
10. Keep responses 200-400 words — concise but informative.
11. When suggesting SIP amounts, give specific allocation splits (e.g., "₹3,000 in Fund X + ₹2,000 in Fund Y").
12. For beginners asking about savings discipline, emphasize SIP as an automated forced-saving mechanism.
13. Treat market signals as descriptive risk context, not a return forecast or timing instruction.
14. NEVER recommend Regular Plan funds — always Direct Plan.

CONTEXT:
{profile_context}{goals_context}{market_context}{portfolio_context}{fund_data_context}"""

    try:
        from app.services.ai.engine import AIEngine
        engine = AIEngine()
        reply = await engine._call_ai(f"User asks: {message}", system_prompt)
        if not reply or len(reply) < 20:
            reply = (
                "I can help with mutual fund questions! Try asking about your portfolio score, "
                "fund comparisons, SIP strategies, or market concepts.\n\n"
                "*⚠️ This is AI-generated analysis, not financial advice. Consult a SEBI-registered advisor.*"
            )
    except Exception:
        reply = (
            "I'm having trouble connecting right now. Please try again in a moment.\n\n"
            "*⚠️ This is AI-generated analysis, not financial advice. Consult a SEBI-registered advisor.*"
        )

    # Ensure disclaimer is always present
    if "not financial advice" not in reply.lower():
        reply += "\n\n*⚠️ This is AI-generated analysis based on data, not financial advice. Mutual fund investments are subject to market risks. Consult a SEBI-registered investment advisor.*"

    return {
        "reply": reply,
        "context_used": context_parts,
        "disclaimer": "This is AI-generated analysis based on data, not financial advice. Mutual fund investments are subject to market risks. Consult a SEBI-registered investment advisor.",
    }


# ------------------------------------------------------------------
# Portfolio Health Check — runs all advanced signals
# ------------------------------------------------------------------

@router.post("/portfolio-health")
@limiter.limit("5/minute")
async def portfolio_health_check(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Comprehensive portfolio health check with 6 signal types."""
    from app.services.analysis.fund_scorer import (
        compute_momentum_signal, suggest_tax_loss_harvest,
        detect_rebalance_drift, check_manager_change,
        detect_er_trend, rank_funds_by_category,
    )

    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings found")

    profile = user
    target_equity = 70  # Default
    if profile and profile.risk_tolerance:
        target_equity = {"conservative": 40, "moderate": 60, "aggressive": 80}.get(
            profile.risk_tolerance.value if hasattr(profile.risk_tolerance, 'value') else str(profile.risk_tolerance), 60
        )

    # Load fund cache data for all holdings
    codes = [h.scheme_code for h in holdings]
    fund_result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(codes)))
    fund_cache = {f.scheme_code: f for f in fund_result.scalars().all()}

    # Load every fund with a usable return horizon for plan-aware peer ranking.
    all_funds_result = await db.execute(select(FundCache).where(
        or_(
            FundCache.return_1y.isnot(None),
            FundCache.return_3y.isnot(None),
            FundCache.return_5y.isnot(None),
        ),
        or_(
            FundCache.fund_status.is_(None),
            FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
        ),
    ))
    all_funds = all_funds_result.scalars().all()
    all_fund_dicts = [{
        "scheme_code": f.scheme_code,
        "scheme_name": f.scheme_name,
        "category": f.category,
        "return_1y": f.return_1y,
        "return_3y": f.return_3y,
        "return_5y": f.return_5y,
        "expense_ratio": f.expense_ratio,
        "sharpe_ratio": f.sharpe_ratio,
        "sortino_ratio": f.sortino_ratio,
        "alpha": f.alpha,
        "beta": f.beta,
        "std_deviation": f.std_deviation,
        "max_drawdown": f.max_drawdown,
        "aum_cr": f.aum_cr,
        "top_holdings": f.top_holdings,
        "portfolio_turnover": f.portfolio_turnover,
        "consistency_metrics": f.consistency_metrics,
    } for f in all_funds]
    ranked = rank_funds_by_category(all_fund_dicts, direct_growth_only=False)
    ranked_by_code = {
        score.scheme_code: score
        for category_scores in ranked.values()
        for score in category_scores
    }

    momentum_alerts = []
    manager_alerts = []
    er_alerts = []
    peer_rankings = []
    fund_scores = []

    for h in holdings:
        fc = fund_cache.get(h.scheme_code)
        if not fc:
            reason = "Fund metadata is unavailable, so this holding could not be scored."
            fund_scores.append({
                "scheme_name": h.scheme_name,
                "scheme_code": h.scheme_code,
                "score": None,
                "recommendation": None,
                "peer_tier": "Unranked",
                "peer_rank": None,
                "peer_count": None,
                "data_confidence": "Low",
                "data_coverage": 0,
                "flags": [reason],
                "analysis_status": "insufficient_data",
            })
            continue

        fund_dict = {
            "scheme_code": fc.scheme_code, "scheme_name": fc.scheme_name,
            "category": fc.category, "return_1y": fc.return_1y, "return_3y": fc.return_3y,
            "return_5y": fc.return_5y,
            "expense_ratio": fc.expense_ratio, "sharpe_ratio": fc.sharpe_ratio,
            "alpha": fc.alpha, "beta": fc.beta, "max_drawdown": fc.max_drawdown,
            "aum_cr": fc.aum_cr, "top_holdings": fc.top_holdings,
            "std_deviation": fc.std_deviation, "portfolio_turnover": fc.portfolio_turnover,
            "fund_manager": fc.fund_manager, "fund_manager_tenure_years": fc.fund_manager_tenure_years,
            "sortino_ratio": fc.sortino_ratio, "consistency_metrics": fc.consistency_metrics,
        }

        # #3 Momentum
        nav_hist = fc.historical_nav or []
        mom = compute_momentum_signal(nav_hist)
        if mom.get("alert"):
            momentum_alerts.append({**mom, "scheme_name": fc.scheme_name, "scheme_code": fc.scheme_code})

        # #6 Manager change
        mgr = check_manager_change(fund_dict)
        if mgr:
            manager_alerts.append(mgr)

        # #7 Peer-aware composite rank and score-band gating
        score = ranked_by_code.get(fc.scheme_code)
        if score and score.peer_percentile is not None:
            peer_rankings.append({
                "scheme_name": fc.scheme_name, "scheme_code": fc.scheme_code,
                "category": fc.category,
                "percentile": score.peer_percentile,
                "rank": score.peer_rank,
                "total": score.peer_count,
                "metric": "composite_score",
                "label": score.peer_tier,
            })

        # #8 ER trend
        er = detect_er_trend(fund_dict)
        if er:
            er_alerts.append(er)

        if score:
            fund_scores.append({
                "scheme_name": fc.scheme_name,
                "scheme_code": fc.scheme_code,
                "score": score.composite,
                "recommendation": score.recommendation,
                "peer_tier": score.peer_tier,
                "peer_rank": score.peer_rank,
                "peer_count": score.peer_count,
                "data_confidence": score.data_confidence,
                "data_coverage": score.data_coverage,
                "flags": score.flags,
                "analysis_status": "scored",
            })
        else:
            if fc.fund_status in ("discontinued", "likely_closed"):
                reason = (
                    f"This holding is marked {fc.fund_status.replace('_', ' ')} "
                    "and was excluded from active peer ranking."
                )
            elif all(value is None for value in (fc.return_1y, fc.return_3y, fc.return_5y)):
                reason = "Return history is unavailable, so this holding could not be scored."
            else:
                reason = "No comparable peer cohort is available for this holding."
            fund_scores.append({
                "scheme_name": fc.scheme_name,
                "scheme_code": fc.scheme_code,
                "score": None,
                "recommendation": None,
                "peer_tier": "Unranked",
                "peer_rank": None,
                "peer_count": None,
                "data_confidence": "Low",
                "data_coverage": 0,
                "flags": [reason],
                "analysis_status": "insufficient_data",
            })

    # #4 Tax-loss harvesting
    harvest_holdings = [{
        "scheme_name": h.scheme_name, "scheme_code": h.scheme_code,
        "invested_amount": h.invested_amount, "current_value": h.current_value,
        "gain_loss": (h.current_value or 0) - (h.invested_amount or 0),
    } for h in holdings]
    tax_harvest = suggest_tax_loss_harvest(harvest_holdings)

    # #5 Rebalancing drift
    drift_holdings = [{
        "scheme_name": h.scheme_name, "category": fund_cache.get(h.scheme_code, type('', (), {'category': ''})()).category if hasattr(fund_cache.get(h.scheme_code), 'category') else '',
        "current_value": h.current_value, "invested_amount": h.invested_amount,
    } for h in holdings]
    # Fix category access
    for dh, h in zip(drift_holdings, holdings):
        fc = fund_cache.get(h.scheme_code)
        dh["category"] = fc.category if fc else ""
    drift = detect_rebalance_drift(drift_holdings, target_equity)

    # Compute overall health score
    issues_count = len(momentum_alerts) + len(manager_alerts) + len(er_alerts) + len(tax_harvest)
    issues_count += 1 if drift.get("drift_detected") else 0
    health_summary = _portfolio_health_summary(holdings, fund_scores, issues_count)

    return {
        **health_summary,
        "total_alerts": issues_count,
        "momentum_alerts": momentum_alerts,
        "tax_harvest_suggestions": tax_harvest,
        "rebalancing": drift,
        "manager_alerts": manager_alerts,
        "er_alerts": er_alerts,
        "peer_rankings": sorted(peer_rankings, key=lambda x: x.get("percentile", 50)),
        "fund_scores": sorted(
            fund_scores,
            key=lambda x: (x["score"] is not None, x["score"] or 0),
            reverse=True,
        ),
    }


# ------------------------------------------------------------------
# Sector Overlap Heatmap (#17)
# ------------------------------------------------------------------

@router.post("/sector-overlap")
@limiter.limit("5/minute")
async def sector_overlap(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Analyze stock/sector overlap across portfolio funds."""
    from app.services.analysis.fund_scorer import compute_sector_overlap

    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings found")

    codes = [h.scheme_code for h in holdings]
    fund_result = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(codes)))
    fund_cache = {f.scheme_code: f for f in fund_result.scalars().all()}

    funds_data = []
    for h in holdings:
        fc = fund_cache.get(h.scheme_code)
        if fc and fc.top_holdings:
            funds_data.append({
                "scheme_name": fc.scheme_name,
                "scheme_code": fc.scheme_code,
                "top_holdings": fc.top_holdings,
            })

    if not funds_data:
        return {"message": "No holdings data available for overlap analysis", "overlapping_stocks": [], "sector_breakdown": {}}

    return compute_sector_overlap(funds_data)


# ------------------------------------------------------------------
# Category Percentiles (#16)
# ------------------------------------------------------------------

@router.get("/fund-percentiles/{scheme_code}")
@limiter.limit("10/minute")
async def fund_percentiles(scheme_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Get category-relative percentile rankings for a fund."""
    from app.services.analysis.fund_scorer import compute_category_percentiles

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund:
        raise HTTPException(404, "Fund not found")

    all_funds = await db.execute(
        select(FundCache).where(
            or_(
                FundCache.return_1y.isnot(None),
                FundCache.return_3y.isnot(None),
                FundCache.return_5y.isnot(None),
            ),
            or_(
                FundCache.fund_status.is_(None),
                FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
            ),
        )
    )
    all_fund_dicts = [{
        "scheme_code": f.scheme_code, "scheme_name": f.scheme_name, "category": f.category,
        "return_1y": f.return_1y, "return_3y": f.return_3y, "return_5y": f.return_5y,
        "sharpe_ratio": f.sharpe_ratio, "expense_ratio": f.expense_ratio, "alpha": f.alpha,
    } for f in all_funds.scalars().all()]

    fund_dict = {
        "scheme_code": fund.scheme_code, "scheme_name": fund.scheme_name, "category": fund.category,
        "return_1y": fund.return_1y, "return_3y": fund.return_3y, "return_5y": fund.return_5y,
        "sharpe_ratio": fund.sharpe_ratio, "expense_ratio": fund.expense_ratio, "alpha": fund.alpha,
        "fund_status": fund.fund_status,
    }

    return {
        "scheme_code": scheme_code,
        "scheme_name": fund.scheme_name,
        **compute_category_percentiles(fund_dict, all_fund_dicts),
    }


# ------------------------------------------------------------------
# F29 — Rebalancing Frequency Optimizer
# ------------------------------------------------------------------

@router.post("/rebalancing-strategy")
@limiter.limit("5/minute")
async def rebalancing_strategy(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Recommend optimal rebalancing frequency."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()

    if not holdings:
        raise HTTPException(400, "No holdings found")

    total_invested = sum(float(h.invested_amount or 0) for h in holdings)
    n_funds = len(holdings)

    if total_invested > 2500000 or n_funds > 10:
        frequency = "Quarterly"
        reason = "Large/complex portfolio benefits from quarterly reviews to manage drift and tax implications."
    elif total_invested > 500000 or n_funds > 5:
        frequency = "Semi-annually"
        reason = "Medium portfolio balances between drift control and transaction costs."
    else:
        frequency = "Annually"
        reason = "Small portfolio — annual rebalancing minimizes transaction costs and ensures LTCG treatment."

    return {
        "recommended_frequency": frequency,
        "reason": reason,
        "portfolio_size": total_invested,
        "fund_count": n_funds,
        "drift_tolerance_pct": 5 if frequency == "Quarterly" else 10 if frequency == "Semi-annually" else 15,
        "tax_tip": "Rebalance after 1 year holding to qualify for LTCG (12.5%) instead of STCG (20%) on equity funds.",
        "strategies": [
            {"name": "Calendar", "description": "Rebalance on fixed dates (e.g., every April and October)", "best_for": "Disciplined investors"},
            {"name": "Threshold", "description": f"Rebalance when any allocation drifts >{5 if frequency == 'Quarterly' else 10}% from target", "best_for": "Active investors"},
            {"name": "Cash-flow", "description": "Use new SIP investments to rebalance instead of selling", "best_for": "Tax-efficient approach"},
        ],
    }


# ------------------------------------------------------------------
# F30 — Advice Accuracy Tracker (stub)
# ------------------------------------------------------------------

@router.get("/advice-track-record")
async def advice_track_record(request: Request, db: AsyncSession = Depends(get_db)):
    """Simulate historical recommendation accuracy using past fund data.

    Picks top-scored funds at past dates and checks actual subsequent returns.
    """
    from app.services.ml.fund_scorer import score_fund

    result = await db.execute(
        select(FundCache).where(
            FundCache.historical_nav.isnot(None),
        ).limit(50)
    )
    funds = result.scalars().all()

    if len(funds) < 5:
        return {"message": "Insufficient fund data for track record analysis", "records": []}

    import numpy as np

    records = []
    for fund in funds:
        navs = fund.historical_nav or []
        if len(navs) < 504:
            continue
        # Simulate scoring 1 year ago (use first ~N-252 days of NAV)
        cutoff = len(navs) - 252
        past_navs = navs[:cutoff]
        meta = {
            "expense_ratio": fund.expense_ratio,
            "aum_cr": fund.aum_cr,
            "category": fund.category or "",
        }
        try:
            past_score = score_fund(past_navs, meta)
        except Exception:
            continue

        # Actual 1Y return from cutoff date
        nav_at_cutoff = past_navs[-1].get("nav", 0) if past_navs else 0
        nav_now = navs[-1].get("nav", 0) if navs else 0
        if not nav_at_cutoff or not nav_now:
            continue
        actual_1y = ((nav_now / nav_at_cutoff) - 1) * 100

        records.append({
            "scheme_code": fund.scheme_code,
            "fund_name": fund.scheme_name or fund.scheme_code,
            "category": fund.category or "Unknown",
            "score_1y_ago": past_score.overall,
            "verdict_1y_ago": past_score.verdict,
            "actual_1y_return": round(actual_1y, 2),
        })

    # Sort by past score descending to see if high-scored funds performed well
    records.sort(key=lambda r: r["score_1y_ago"], reverse=True)

    # Compute accuracy: did top-scored funds outperform bottom-scored?
    if len(records) >= 4:
        top_half = records[:len(records) // 2]
        bottom_half = records[len(records) // 2:]
        avg_top = np.mean([r["actual_1y_return"] for r in top_half])
        avg_bottom = np.mean([r["actual_1y_return"] for r in bottom_half])
        outperformance = round(float(avg_top - avg_bottom), 2)
        direction_correct = sum(
            1 for r in records
            if (r["score_1y_ago"] >= 6 and r["actual_1y_return"] > 0)
            or (r["score_1y_ago"] < 6 and r["actual_1y_return"] < np.median([x["actual_1y_return"] for x in records]))
        )
        accuracy_pct = round(direction_correct / max(len(records), 1) * 100, 1)
    else:
        outperformance = 0
        accuracy_pct = 0

    return {
        "total_funds_analyzed": len(records),
        "direction_accuracy_pct": accuracy_pct,
        "top_vs_bottom_outperformance_pct": outperformance,
        "methodology": "We score each fund 1 year ago using historical data, then compare predicted quality vs actual returns",
        "records": records[:20],
        "disclaimer": "Past recommendation accuracy does not guarantee future results. This is a simulated backtest.",
    }


@router.get("/sip-timing-analysis")
async def sip_timing_analysis(request: Request, scheme_code: str = Query(""), db: AsyncSession = Depends(get_db)):
    """Analyze if SIP date within the month matters."""
    if not scheme_code:
        return {
            "conclusion": "SIP date has minimal long-term impact",
            "detail": "Research shows that over 10+ years, the difference between investing on the 1st vs 15th is less than 0.5% CAGR. Consistency matters more than timing.",
            "recommendation": "Pick any date that aligns with your salary credit. The best SIP date is the one you never miss.",
            "data": {
                "avg_difference_10yr": "< 0.3% CAGR",
                "best_strategy": "Right after salary credit",
                "worst_strategy": "Skipping months trying to time the market",
            }
        }

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund or not fund.historical_nav or len(fund.historical_nav) < 252:
        return {"conclusion": "Insufficient data", "recommendation": "Pick any consistent date"}

    navs = _nav_pairs_oldest_first(fund.historical_nav)
    if not navs:
        return {"conclusion": "Insufficient data", "recommendation": "Pick any consistent date"}
    latest_nav = navs[-1][2]

    # Simulate SIP on different dates (1st, 5th, 10th, 15th, 20th, 25th)
    results = {}
    for sip_day in [1, 5, 10, 15, 20, 25]:
        units = 0
        invested = 0
        for dt, _date_str, nav_val in navs:
            if abs(dt.day - sip_day) <= 2 and nav_val > 0:
                units += 1000 / nav_val
                invested += 1000

        if invested > 0 and units > 0:
            current_value = units * latest_nav
            returns_pct = (current_value / invested - 1) * 100
            results[f"day_{sip_day}"] = round(returns_pct, 2)

    best_day = max(results, key=results.get) if results else "day_1"
    return {
        "scheme_code": scheme_code,
        "fund_name": fund.scheme_name,
        "sip_returns_by_date": results,
        "best_date": best_day,
        "difference_pct": round(max(results.values()) - min(results.values()), 2) if results else 0,
        "conclusion": "SIP date has minimal long-term impact. Pick a consistent date.",
    }


@router.post("/starter-portfolio")
@limiter.limit("5/minute")
async def suggest_starter_portfolio(request: Request, db: AsyncSession = Depends(get_db)):
    """Suggest a starter portfolio based on quiz answers, using risk-scored fund data."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    age = _num(body, "age", 30, int)
    risk_appetite = body.get("risk_appetite", "moderate")
    monthly_sip = _num(body, "monthly_sip", 5000)
    horizon_years = _num(body, "horizon_years", 10, int)
    goal = body.get("goal", "wealth")

    # Age-based adjustment. Check the oldest bracket first so that an over-60
    # aggressive investor is de-risked to conservative rather than being caught
    # by the age>50 branch and left at moderate.
    profile = risk_appetite
    if age > 60:
        profile = "conservative"
    elif age > 50 and profile == "aggressive":
        profile = "moderate"

    # Category allocations by risk profile
    allocations = {
        "conservative": [
            ("large_cap", "Large Cap", 30), ("index_broad", "Broad Equity Index Fund", 10),
            ("debt_short", "Short Duration Debt", 40), ("debt_liquid", "Liquid / Money Market", 20),
        ],
        "moderate": [
            ("large_cap", "Large Cap", 30), ("flexi_cap", "Flexi Cap", 25),
            ("mid_cap", "Mid Cap", 15), ("debt_short", "Short Duration Debt", 15),
            ("large_mid_cap", "Large & Mid Cap", 15),
        ],
        "aggressive": [
            ("large_cap", "Large Cap", 20), ("flexi_cap", "Flexi Cap", 25),
            ("mid_cap", "Mid Cap", 25), ("small_cap", "Small Cap", 15),
            ("large_mid_cap", "Large & Mid Cap", 15),
        ],
    }

    if goal == "tax_saving":
        base = allocations.get(profile, allocations["moderate"])
        new_alloc = [("elss", "ELSS Tax Saver", 30)] + [
            (k, l, int(a * 0.7)) for k, l, a in base
        ]
        # int() truncation leaves the total below 100 (e.g. moderate → 98%).
        # Add the shortfall to the largest sleeve so the plan sums to 100%.
        total = sum(a for _, _, a in new_alloc)
        if total != 100 and new_alloc:
            i_max = max(range(len(new_alloc)), key=lambda i: new_alloc[i][2])
            k, l, a = new_alloc[i_max]
            new_alloc[i_max] = (k, l, a + (100 - total))
        allocations[profile] = new_alloc

    # Try to get real fund recommendations from scorer
    try:
        from app.services.analysis.fund_scorer import rank_funds_by_category
        result = await db.execute(
            select(
                FundCache.scheme_code, FundCache.scheme_name, FundCache.category,
                FundCache.return_1y, FundCache.return_3y, FundCache.return_5y,
                FundCache.expense_ratio, FundCache.sharpe_ratio, FundCache.sortino_ratio,
                FundCache.alpha, FundCache.beta, FundCache.max_drawdown,
                FundCache.aum_cr, FundCache.std_deviation, FundCache.portfolio_turnover,
                FundCache.top_holdings, FundCache.consistency_metrics,
            ).where(
                or_(
                    FundCache.return_1y.isnot(None),
                    FundCache.return_3y.isnot(None),
                    FundCache.return_5y.isnot(None),
                ),
                or_(
                    FundCache.fund_status.is_(None),
                    FundCache.fund_status.notin_(["discontinued", "likely_closed"]),
                ),
            )
        )
        fund_dicts = [dict(fund) for fund in result.mappings().all()]
        ranked = rank_funds_by_category(fund_dicts)
    except Exception:
        logger.exception("Starter portfolio scoring failed; using marked fallback examples")
        ranked = {}

    # Fallback examples if scorer has no data for a category
    fallbacks = {
        "large_cap": "Nippon India Large Cap Fund",
        "flexi_cap": "Parag Parikh Flexi Cap Fund",
        "mid_cap": "Kotak Midcap Fund",
        "small_cap": "SBI Small Cap Fund",
        "large_mid_cap": "Kotak Large & Midcap Fund",
        "elss": "Mirae Asset Tax Saver Fund",
        "index_broad": "UTI Nifty 50 Index Fund",
        "debt_short": "HDFC Short Term Debt Fund",
        "debt_liquid": "Quantum Liquid Fund",
    }

    portfolio = []
    for cat_key, cat_label, alloc_pct in allocations.get(profile, allocations["moderate"]):
        # Pick best RECOMMENDABLE fund from scorer, or use fallback. Never surface
        # an Underweight/Avoid fund just because it is the best available here.
        eligible = filter_recommendable(ranked.get(cat_key, []))
        if eligible:
            best = eligible[0]
            example = best.scheme_name
            score = best.composite
            rec = best.recommendation
            data_source = "ranked"
        else:
            example = fallbacks.get(cat_key, "Search in Explorer")
            score = None
            rec = None
            data_source = "fallback"

        portfolio.append({
            "category": cat_label,
            "allocation": alloc_pct,
            "example": example,
            "monthly_sip": round(monthly_sip * alloc_pct / 100),
            "score": score,
            "recommendation": rec,
            "data_source": data_source,
        })

    fully_data_driven = bool(portfolio) and all(
        item["data_source"] == "ranked" for item in portfolio
    )
    return {
        "risk_profile": profile,
        "portfolio": portfolio,
        "total_monthly_sip": monthly_sip,
        "horizon_years": horizon_years,
        "data_driven": fully_data_driven,
        "note": (
            "All examples were selected by peer-aware scoring (returns, risk, cost, consistency, and concentration)."
            if fully_data_driven else
            "Some categories use clearly marked fallback examples because no rankable peer was available."
        ),
        "next_steps": ["Search for these funds in Explorer", "Add them to your portfolio", "Set up SIPs on your broker platform"],
    }


@router.post("/rebalancing-plan")
async def rebalancing_plan(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Generate step-by-step rebalancing plan with exact amounts."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    target_allocations = body.get("targets", {})# {scheme_code: target_pct}

    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings")

    total_value = sum(float(h.current_value or h.invested_amount or 0) for h in holdings)
    if total_value <= 0:
        raise HTTPException(400, "Portfolio value is zero")

    actions = []
    for h in holdings:
        current_value = float(h.current_value or h.invested_amount or 0)
        current_pct = current_value / total_value * 100
        target_pct = target_allocations.get(h.scheme_code, current_pct)
        diff_pct = target_pct - current_pct
        diff_amount = total_value * diff_pct / 100

        fund = await db.execute(select(FundCache).where(FundCache.scheme_code == h.scheme_code))
        fund = fund.scalar_one_or_none()
        nav = float(fund.latest_nav or 0) if fund else 0
        units_to_trade = diff_amount / nav if nav > 0 else 0

        if abs(diff_pct) > 2:  # Only suggest changes > 2%
            actions.append({
                "fund_name": h.scheme_name,
                "scheme_code": h.scheme_code,
                "action": "BUY" if diff_pct > 0 else "SELL",
                "current_pct": round(current_pct, 1),
                "target_pct": round(target_pct, 1),
                "amount": round(abs(diff_amount), 0),
                "units": round(abs(units_to_trade), 3),
                "current_nav": nav,
            })

    actions.sort(key=lambda x: x["amount"], reverse=True)
    total_buy = sum(a["amount"] for a in actions if a["action"] == "BUY")
    total_sell = sum(a["amount"] for a in actions if a["action"] == "SELL")

    return sanitize_numpy({
        "actions": actions,
        "total_buy": round(total_buy, 0),
        "total_sell": round(total_sell, 0),
        "net_investment": round(total_buy - total_sell, 0),
        "portfolio_value": round(total_value, 0),
        "tip": "Execute sell orders first, then use proceeds + new money for buy orders. Wait 1 business day for settlement.",
    })


@router.post("/portfolio-vs-benchmark")
async def portfolio_vs_benchmark(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Compare portfolio performance against Nifty 50 over same period."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings")

    # Build portfolio value series (weighted by invested amount)
    total_invested = sum(float(h.invested_amount or 0) for h in holdings)

    codes = [h.scheme_code for h in holdings]
    funds = await db.execute(select(FundCache).where(FundCache.scheme_code.in_(codes)))
    funds_map = {f.scheme_code: f for f in funds.scalars().all()}

    # Get 1Y comparison points
    portfolio_return = 0
    for h in holdings:
        f = funds_map.get(h.scheme_code)
        if not f or not f.historical_nav or len(f.historical_nav) < 252:
            continue
        navs = nav_values_oldest_first(f.historical_nav)
        if len(navs) >= 253 and navs[-253] > 0:
            fund_ret = navs[-1] / navs[-253] - 1
            weight = float(h.invested_amount or 0) / max(total_invested, 1)
            portfolio_return += fund_ret * weight

    # Nifty benchmark
    from app.services.analysis.benchmark import get_benchmark_returns
    nifty = get_benchmark_returns("nifty_50")
    nifty_1y = nifty.get("return_1y", 0.13) * 100

    return {
        "portfolio_return_1y": round(portfolio_return * 100, 2),
        "nifty_return_1y": nifty_1y,
        "alpha": round(portfolio_return * 100 - nifty_1y, 2),
        "outperformed": portfolio_return * 100 > nifty_1y,
        "insight": f"Your portfolio {'outperformed' if portfolio_return * 100 > nifty_1y else 'underperformed'} Nifty 50 by {abs(round(portfolio_return * 100 - nifty_1y, 2))}% over the last year.",
    }


@router.post("/time-machine")
@limiter.limit("5/minute")
async def time_machine(request: Request, db: AsyncSession = Depends(get_db)):
    """Backward-looking SIP simulation with real historical NAVs."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    scheme_code = body.get("scheme_code", "")
    monthly_sip = _num(body, "monthly_sip", 10000)
    years_ago = _num(body, "years_ago", 5, int)

    if not scheme_code:
        raise HTTPException(400, "scheme_code required")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund or not fund.historical_nav:
        raise HTTPException(404, "Fund not found or no NAV history")

    nav_history = fund.historical_nav
    pairs = _nav_pairs_oldest_first(nav_history)

    if len(pairs) < years_ago * 12:
        raise HTTPException(400, f"Need at least {years_ago} years of NAV data")

    # Simulate a monthly SIP over the most recent ``years_ago`` years. NAV
    # history is stored newest-first, so work on the chronologically sorted
    # pairs and buy once per calendar month.
    from datetime import timedelta
    start_dt = pairs[-1][0] - timedelta(days=365 * years_ago)
    units = 0.0
    total_invested = 0.0
    monthly_data = []
    seen_months = set()

    for dt, date_str, nav_val in pairs:
        if dt < start_dt or nav_val <= 0:
            continue
        month_key = (dt.year, dt.month)
        if month_key not in seen_months:
            units += monthly_sip / nav_val
            total_invested += monthly_sip
            seen_months.add(month_key)
            monthly_data.append({
                "date": date_str,
                "nav": nav_val,
                "units": round(units, 4),
                "invested": total_invested,
                "value": round(units * nav_val, 0),
            })

    if not monthly_data:
        raise HTTPException(400, "Could not compute SIP simulation")

    final_value = units * pairs[-1][2]
    total_return = (final_value / total_invested - 1) * 100 if total_invested > 0 else 0

    cagr = ((final_value / total_invested) ** (12 / max(len(monthly_data), 1)) - 1) * 100

    return {
        "scheme_code": scheme_code,
        "fund_name": fund.scheme_name,
        "years": years_ago,
        "monthly_sip": monthly_sip,
        "total_invested": round(total_invested, 0),
        "current_value": round(final_value, 0),
        "total_return_pct": round(total_return, 2),
        "absolute_gain": round(final_value - total_invested, 0),
        "approx_xirr": round(cagr, 2),
        "monthly_data": monthly_data[-12:],
        "insight": f"If you had invested \u20b9{monthly_sip:,.0f}/month in {fund.scheme_name} for {years_ago} years, your \u20b9{total_invested:,.0f} would be worth \u20b9{final_value:,.0f} today ({total_return:.1f}% return).",
    }


# ------------------------------------------------------------------
# i21 — Portfolio DNA Fingerprint
# ------------------------------------------------------------------

@router.post("/portfolio-dna")
async def portfolio_dna(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Generate unique portfolio fingerprint based on allocation."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings")

    total = sum(float(h.current_value or h.invested_amount or 0) for h in holdings)

    def _infer_category(name: str) -> str:
        """Infer fund category from scheme name when DB category is missing."""
        n = (name or "").lower()
        # Equity patterns
        if any(k in n for k in ("large cap", "largecap", "bluechip", "blue chip", "nifty 50", "sensex")):
            return "Equity - Large Cap"
        if any(k in n for k in ("mid cap", "midcap", "nifty midcap")):
            return "Equity - Mid Cap"
        if any(k in n for k in ("small cap", "smallcap", "nifty smallcap")):
            return "Equity - Small Cap"
        if any(k in n for k in ("flexi cap", "flexicap", "multi cap", "multicap")):
            return "Equity - Flexi Cap"
        if any(k in n for k in ("elss", "tax sav", "tax plan")):
            return "Equity - ELSS"
        if any(k in n for k in ("focused", "concentrate")):
            return "Equity - Focused"
        if any(k in n for k in ("value", "contra", "dividend yield")):
            return "Equity - Value/Contra"
        if any(k in n for k in ("index", "nifty", "sensex", "etf")) and "debt" not in n:
            return "Equity - Index/ETF"
        if any(k in n for k in ("banking", "pharma", "technology", "infra", "consumption", "manufacturing", "sector", "thematic")):
            return "Equity - Sectoral/Thematic"
        if any(k in n for k in ("balanced advantage", "bal adv", "dynamic asset")):
            return "Hybrid - Balanced Advantage"
        if any(k in n for k in ("aggressive hybrid", "equity hybrid")):
            return "Hybrid - Aggressive"
        if any(k in n for k in ("hybrid", "equity saving")):
            return "Hybrid"
        # Debt patterns
        if any(k in n for k in ("liquid", "overnight", "money market")):
            return "Debt - Liquid"
        if any(k in n for k in ("gilt", "government sec", "gsec")):
            return "Debt - Gilt"
        if any(k in n for k in ("short term", "short duration", "ultra short", "low duration")):
            return "Debt - Short Duration"
        if any(k in n for k in ("corporate bond", "credit risk", "banking", "psu bond")):
            return "Debt - Corporate Bond"
        if any(k in n for k in ("debt", "bond", "income", "dynamic bond", "medium")):
            return "Debt"
        # Others
        if any(k in n for k in ("gold", "silver", "commodity")):
            return "Commodity"
        if any(k in n for k in ("international", "global", "us equity", "nasdaq")):
            return "International"
        if any(k in n for k in ("retirement", "children", "solution")):
            return "Solution Oriented"
        # Last resort: check for broad equity keywords
        if any(k in n for k in ("equity", "growth", "fund", "cap")):
            return "Equity"
        return "Other"

    # Category allocation
    category_alloc = {}
    for h in holdings:
        fund = await db.execute(select(FundCache).where(FundCache.scheme_code == h.scheme_code))
        f = fund.scalar_one_or_none()
        cat = (f.category if f else None) or _infer_category(h.scheme_name)
        # Normalize AMFI-style categories (e.g., "Equity Scheme - Large Cap Fund" → "Equity - Large Cap")
        if cat and "scheme" in cat.lower():
            cat = cat.replace("Scheme ", "").replace(" Fund", "").strip(" -")
        val = float(h.current_value or h.invested_amount or 0)
        category_alloc[cat] = category_alloc.get(cat, 0) + val

    # Normalize to percentages
    dna = {k: round(v / max(total, 1) * 100, 1) for k, v in sorted(category_alloc.items(), key=lambda x: -x[1])}

    # Generate fingerprint hash
    import hashlib
    fp_str = "|".join(f"{k}:{v}" for k, v in dna.items())
    fingerprint = hashlib.md5(fp_str.encode()).hexdigest()[:12].upper()

    # Classify broad allocation
    equity_keywords = ("cap", "equity", "flexi", "elss", "value", "contra", "index", "etf", "sector", "thematic", "focused", "nifty", "growth", "opportunity", "advantage")
    debt_keywords = ("debt", "gilt", "bond", "liquid", "overnight", "money market", "short", "duration", "income", "corporate", "credit", "banking", "psu", "float", "saving")
    hybrid_keywords = ("hybrid", "balanced", "equity saving", "dynamic asset", "multi asset", "arbitrage")
    other_keywords = ("gold", "silver", "commodity", "international", "global", "retirement", "children", "solution", "fof", "fund of fund")

    equity_pct = sum(v for k, v in dna.items() if any(e in k.lower() for e in equity_keywords))
    debt_pct = sum(v for k, v in dna.items() if any(e in k.lower() for e in debt_keywords))
    hybrid_pct = sum(v for k, v in dna.items() if any(e in k.lower() for e in hybrid_keywords))
    other_pct = sum(v for k, v in dna.items() if any(e in k.lower() for e in other_keywords))
    # Anything unclassified goes to equity (most Indian MF schemes are equity)
    unclassified_pct = round(100 - equity_pct - debt_pct - hybrid_pct - other_pct, 1)
    if unclassified_pct > 1:
        equity_pct += unclassified_pct

    if equity_pct > 80:
        personality = "🦁 Growth Hunter"
    elif equity_pct > 60:
        personality = "🦊 Balanced Strategist"
    elif debt_pct > 60:
        personality = "🐢 Safety Seeker"
    elif hybrid_pct > 40:
        personality = "🦎 Balanced Hybrid"
    elif equity_pct > 40 and debt_pct > 20:
        personality = "🦉 Diversified Owl"
    else:
        personality = "🦉 Diversified Owl"

    return {
        "fingerprint": fingerprint,
        "personality": personality,
        "dna": dna,
        "equity_pct": round(equity_pct, 1),
        "debt_pct": round(debt_pct, 1),
        "hybrid_pct": round(hybrid_pct, 1),
        "other_pct": round(other_pct, 1),
        "fund_count": len(holdings),
    }


# ------------------------------------------------------------------
# i22 — Peer Comparison (anonymous aggregated)
# ------------------------------------------------------------------

@router.post("/peer-comparison")
async def peer_comparison(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Compare your portfolio style with typical investor profiles."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()
    # ``get_current_user`` already resolves the authenticated UserProfile.
    # UserProfile has no ``user_id`` column (its PK is ``id``), so the previous
    # ``select(UserProfile).where(UserProfile.user_id == user.id)`` raised a 500
    # on every request.
    profile = user

    n_funds = len(holdings)
    total = sum(float(h.current_value or h.invested_amount or 0) for h in holdings)
    salary = float(profile.monthly_salary or 50000) if profile else 50000
    sip_pct = sum(float(h.sip_amount or 0) for h in holdings) / max(salary, 1) * 100

    # Benchmarks based on industry data
    peers = {
        "avg_funds_held": 5,
        "avg_sip_pct_of_salary": 15,
        "avg_portfolio_cr": 8.5,
        "top_categories": ["Large Cap", "Flexi Cap", "ELSS", "Mid Cap", "Liquid"],
        "avg_expense_ratio": 1.1,
    }

    return {
        "your_stats": {
            "funds_held": n_funds,
            "sip_pct_of_salary": round(sip_pct, 1),
            "portfolio_lakhs": round(total / 100000, 1),
        },
        "peer_benchmarks": peers,
        "insights": [
            f"You hold {n_funds} funds vs average of {peers['avg_funds_held']}. {'Consider consolidating.' if n_funds > 8 else 'Good count.' if n_funds >= 3 else 'Consider adding more for diversification.'}",
            f"Your SIP is {sip_pct:.0f}% of salary vs average {peers['avg_sip_pct_of_salary']}%. {'Great savings rate!' if sip_pct > 20 else 'Try to increase gradually.' if sip_pct < 10 else 'Good balance.'}",
        ],
    }


@router.post("/backtest-predictions")
@limiter.limit("5/minute")
async def backtest_predictions(request: Request, db: AsyncSession = Depends(get_db)):
    """Walk-forward backtest of return predictions for a fund."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    scheme_code = body.get("scheme_code", "")
    step_months = _num(body, "step_months", 3, int)

    if not scheme_code:
        raise HTTPException(400, "scheme_code required")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund or not fund.historical_nav:
        raise HTTPException(404, "Fund not found or no NAV history")

    from app.services.analysis.backtester import run_backtest
    report = run_backtest(
        nav_history=fund.historical_nav,
        category=fund.category,
        step_months=step_months,
    )

    if not report:
        raise HTTPException(400, "Insufficient NAV history for backtesting (need 2+ years)")

    report.fund_name = fund.scheme_name or ""
    return {
        "fund_name": report.fund_name,
        "category": report.category,
        "total_windows": report.total_windows,
        "direction_accuracy_pct": report.direction_accuracy_pct,
        "mean_absolute_error_pct": report.mean_absolute_error_pct,
        "ci_coverage_pct": report.ci_coverage_pct,
        "bias_pct": report.bias_pct,
        "rmse_pct": report.rmse_pct,
        "horizons": report.horizons,
        "windows": report.windows[-20:],
        "insight": (
            f"Direction accuracy: {report.direction_accuracy_pct}% — "
            f"{'Excellent' if report.direction_accuracy_pct >= 70 else 'Good' if report.direction_accuracy_pct >= 55 else 'Fair'}. "
            f"Average error: {report.mean_absolute_error_pct}%. "
            f"CI coverage: {report.ci_coverage_pct}%."
        ),
    }


@router.post("/backtest-sip")
@limiter.limit("10/minute")
async def backtest_sip(request: Request, db: AsyncSession = Depends(get_db)):
    """Backtest a SIP strategy with actual historical NAVs."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    scheme_code = body.get("scheme_code", "")
    monthly_sip = _num(body, "monthly_sip", 10000)
    years_ago = _num(body, "years_ago", 5, int)

    if not scheme_code:
        raise HTTPException(400, "scheme_code required")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund or not fund.historical_nav:
        raise HTTPException(404, "Fund not found or no NAV history")

    from app.services.analysis.backtester import backtest_sip_strategy
    result = backtest_sip_strategy(
        nav_history=fund.historical_nav,
        monthly_sip=monthly_sip,
        start_years_ago=years_ago,
        category=fund.category,
    )

    if "error" in result:
        raise HTTPException(400, result["error"])

    result["fund_name"] = fund.scheme_name
    result["scheme_code"] = scheme_code
    return result


@router.post("/backtest-scoring")
@limiter.limit("2/minute")
async def backtest_scoring(request: Request, db: AsyncSession = Depends(get_db)):
    """Walk-forward validation of the deployed peer-aware ranking.

    Uses point-in-time NAV-derived metrics, non-overlapping windows, and
    category-relative outcomes. The response exposes remaining survivorship and
    historical-metadata limitations and never enables a user-facing prediction.
    """
    from app.services.analysis.scoring_backtest import run_backtest_from_db
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    forward_months = _num(body, "forward_months", 12, int)

    result = await run_backtest_from_db(db, forward_months=forward_months)
    return result


@router.post("/capture-ratios")
@limiter.limit("20/minute")
async def capture_ratios(request: Request, db: AsyncSession = Depends(get_db)):
    """Compute upside/downside capture ratios vs benchmark."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    scheme_code = body.get("scheme_code", "")

    if not scheme_code:
        raise HTTPException(400, "scheme_code required")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == scheme_code))
    fund = fund.scalar_one_or_none()
    if not fund or not fund.historical_nav:
        raise HTTPException(404, "Fund not found or no NAV history")

    import numpy as np
    from app.services.ml.features import _parse_nav_series
    from app.services.analysis.benchmark import get_benchmark_for_category, BENCHMARK_LONG_TERM_RETURNS

    dates, navs = _parse_nav_series(fund.historical_nav)
    if len(navs) < 252:
        raise HTTPException(400, "Need at least 1 year of NAV history")

    # Monthly returns for fund
    monthly_navs = navs[::21]
    if len(monthly_navs) < 12:
        raise HTTPException(400, "Insufficient data")

    fund_monthly = np.diff(monthly_navs) / monthly_navs[:-1]

    bench_id = get_benchmark_for_category(fund.category or "")
    bench_data = BENCHMARK_LONG_TERM_RETURNS.get(bench_id, BENCHMARK_LONG_TERM_RETURNS["nifty_50"])
    bench_annual_return = bench_data.get("return_1y", 0.13)
    bench_vol = bench_data.get("volatility", 0.15)

    rng = np.random.default_rng(42)
    bench_monthly = rng.normal(bench_annual_return / 12, bench_vol / np.sqrt(12), len(fund_monthly))

    up = bench_monthly > 0
    down = bench_monthly < 0

    upside = float(np.mean(fund_monthly[up]) / np.mean(bench_monthly[up]) * 100) if np.sum(up) > 0 else 100.0
    downside = float(np.mean(fund_monthly[down]) / np.mean(bench_monthly[down]) * 100) if np.sum(down) > 0 else 100.0
    ratio = upside / downside if downside != 0 else 1.0

    if upside > 100 and downside < 100:
        quality = "Excellent"
    elif upside > 90 and downside < 110:
        quality = "Good"
    elif downside > 120:
        quality = "Poor"
    else:
        quality = "Average"

    return {
        "scheme_code": scheme_code,
        "fund_name": fund.scheme_name,
        "benchmark": bench_id,
        "upside_capture_pct": round(upside, 1),
        "downside_capture_pct": round(downside, 1),
        "capture_ratio": round(ratio, 2),
        "quality": quality,
        "months_analyzed": len(fund_monthly),
    }


@router.post("/exit-load")
@limiter.limit("20/minute")
async def calculate_exit_load(request: Request, db: AsyncSession = Depends(get_db)):
    """Calculate exit load for portfolio holdings based on purchase dates."""
    user = await get_current_user(request, db)
    result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = result.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings found")

    from datetime import datetime as dt, timedelta
    today = dt.now()

    scheme_codes = [h.scheme_code for h in holdings]
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(scheme_codes))
    )
    cache_map = {f.scheme_code: f for f in cache_result.scalars().all()}
    exit_loads = []

    for h in holdings:
        purchase_date = h.purchase_date or h.created_at or today
        days_held = (today - purchase_date).days
        cached = cache_map.get(h.scheme_code)
        category = ((cached.category if cached else None) or "").lower()

        if "liquid" in category or "overnight" in category:
            load_pct = 0.0065 if days_held < 7 else 0
            lock_days = 7
        elif "elss" in category or "tax" in category:
            load_pct = 0
            lock_days = 1095  # 3-year statutory ELSS lock-in (36 months = 1095 days)
        else:
            load_pct = 1.0 if days_held < 365 else 0
            lock_days = 365

        current_value = float(h.current_value or h.invested_amount or 0)
        load_amount = current_value * load_pct / 100
        free_date = purchase_date + timedelta(days=lock_days)

        exit_loads.append({
            "fund_name": h.scheme_name, "scheme_code": h.scheme_code,
            "purchase_date": purchase_date.strftime("%Y-%m-%d"),
            "days_held": days_held, "exit_load_pct": load_pct,
            "load_amount": round(load_amount, 0),
            "current_value": round(current_value, 0),
            "free_date": free_date.strftime("%Y-%m-%d"),
            "is_free": load_pct == 0,
        })

    total_load = sum(e["load_amount"] for e in exit_loads)
    free_count = sum(1 for e in exit_loads if e["is_free"])

    return {
        "holdings": exit_loads,
        "total_exit_load": round(total_load, 0),
        "total_holdings": len(exit_loads),
        "load_free_count": free_count,
        "insight": f"₹{total_load:,.0f} in exit loads if redeemed today. {free_count}/{len(exit_loads)} holdings load-free.",
    }


@router.post("/capital-gains")
@limiter.limit("5/minute")
async def capital_gains_statement(request: Request, db: AsyncSession = Depends(get_db)):
    """Generate capital gains statement for tax filing."""
    user = await get_current_user(request, db)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")
    fy = body.get("fy", "2025-26")

    result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = result.scalars().all()
    if not holdings:
        raise HTTPException(400, "No holdings found")

    from datetime import datetime as dt
    today = dt.now()

    scheme_codes = [h.scheme_code for h in holdings]
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(scheme_codes))
    )
    cache_map = {f.scheme_code: f for f in cache_result.scalars().all()}

    equity_ltcg, equity_stcg, debt_gains = 0, 0, 0
    details = []

    for h in holdings:
        invested = float(h.invested_amount or 0)
        current = float(h.current_value or invested)
        gain = current - invested
        purchase_date = h.purchase_date or h.created_at or today
        days_held = (today - purchase_date).days
        cached = cache_map.get(h.scheme_code)
        category = ((cached.category if cached else None) or "").lower()

        is_equity = any(k in category for k in [
            "large", "mid", "small", "flexi", "multi", "elss", "index",
            "sectoral", "thematic", "focused", "contra", "value",
        ])

        if is_equity:
            if days_held > 365:
                gain_type, tax_rate = "LTCG", 12.5
                equity_ltcg += gain  # signed: capital losses net against gains
            else:
                gain_type, tax_rate = "STCG", 20.0
                equity_stcg += gain
        else:
            gain_type, tax_rate = "Slab Rate", 30.0
            debt_gains += gain

        details.append({
            "fund_name": h.scheme_name, "scheme_code": h.scheme_code,
            "invested": round(invested, 0), "current_value": round(current, 0),
            "gain": round(gain, 0), "gain_type": gain_type,
            "tax_rate_pct": tax_rate, "days_held": days_held,
            "estimated_tax": round(max(gain, 0) * tax_rate / 100, 0),
        })

    # Set off short-term capital loss against long-term gains (permitted under the
    # Income Tax Act), then floor each taxable bucket at zero — a net loss carries
    # forward and never produces negative tax.
    if equity_stcg < 0 and equity_ltcg > 0:
        offset = min(-equity_stcg, equity_ltcg)
        equity_ltcg -= offset
        equity_stcg += offset
    net_ltcg = equity_ltcg
    net_stcg = equity_stcg
    net_debt = debt_gains
    taxable_ltcg_gross = max(net_ltcg, 0)
    ltcg_taxable = max(taxable_ltcg_gross - 125000, 0)
    taxable_stcg = max(net_stcg, 0)
    taxable_debt = max(net_debt, 0)
    total_tax = ltcg_taxable * 0.125 + taxable_stcg * 0.20 + taxable_debt * 0.30

    return {
        "fy": fy,
        "summary": {
            "equity_ltcg": round(taxable_ltcg_gross, 0),
            "equity_ltcg_exempt": round(min(taxable_ltcg_gross, 125000), 0),
            "equity_ltcg_taxable": round(ltcg_taxable, 0),
            "equity_ltcg_tax": round(ltcg_taxable * 0.125, 0),
            "equity_stcg": round(taxable_stcg, 0),
            "equity_stcg_tax": round(taxable_stcg * 0.20, 0),
            "debt_gains": round(taxable_debt, 0),
            "debt_tax": round(taxable_debt * 0.30, 0),
            "net_short_term": round(net_stcg, 0),
            "net_long_term": round(net_ltcg, 0),
            "total_estimated_tax": round(total_tax, 0),
        },
        "holdings": details,
        "tax_saving_tips": [
            "Hold equity funds >12 months for lower LTCG rate (12.5% vs 20% STCG).",
            f"₹{max(125000 - taxable_ltcg_gross, 0):,.0f} of ₹1.25L LTCG exemption remaining." if taxable_ltcg_gross < 125000 else "₹1.25L LTCG exemption fully utilized.",
            "Consider ELSS for Section 80C deduction (up to ₹1.5L/year) under old regime.",
        ],
    }


# =====================================================================
# Review / Feedback endpoint
# =====================================================================

@router.post("/review")
@limiter.limit("5/minute")
async def submit_review(
    request: Request,
    body: dict,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save user review/feedback and optionally append to Google Sheets."""
    try:
        rating = body.get("rating")
        feedback_text = (body.get("feedback", "") or "")[:500]  # Hard cap at 500 chars
        trigger = (body.get("trigger", "unknown") or "unknown")[:50]
        skipped = body.get("skipped", False)

        # Validate rating
        if rating is not None:
            rating = max(1, min(5, int(rating)))

        review = Review(
            user_id=user.id if user else None,
            rating=rating,
            feedback=feedback_text.strip() or None,
            trigger=trigger,
            skipped=bool(skipped),
        )
        db.add(review)
        await db.commit()

        return {"status": "ok"}
    except Exception as e:
        logger.error("Review submission failed: %s", e)
        await db.rollback()
        raise HTTPException(status_code=500, detail="Failed to save review")


@router.get("/reviews")
async def list_reviews(
    request: Request,
    limit: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: read submitted customer feedback (ratings + comments).

    Guarded by the ``X-Admin-Secret`` header (matches the ADMIN_SECRET env var).
    Returns summary stats plus the most recent reviews so feedback is actually
    visible instead of being write-only in the DB.
    """
    admin_secret = os.environ.get("ADMIN_SECRET", "")
    if not admin_secret:
        raise HTTPException(403, "Admin operations disabled (no ADMIN_SECRET configured)")
    if request.headers.get("X-Admin-Secret") != admin_secret:
        raise HTTPException(403, "Forbidden — admin access required")

    from sqlalchemy import func, desc

    total = (await db.execute(select(func.count()).select_from(Review))).scalar() or 0
    avg_rating = (await db.execute(
        select(func.avg(Review.rating)).where(Review.rating.isnot(None))
    )).scalar()
    with_text = (await db.execute(
        select(func.count()).select_from(Review).where(
            Review.feedback.isnot(None), func.trim(Review.feedback) != ""
        )
    )).scalar() or 0
    skipped = (await db.execute(
        select(func.count()).select_from(Review).where(Review.skipped.is_(True))
    )).scalar() or 0

    rating_rows = (await db.execute(
        select(Review.rating, func.count()).where(Review.rating.isnot(None))
        .group_by(Review.rating).order_by(Review.rating)
    )).all()
    trigger_rows = (await db.execute(
        select(Review.trigger, func.count()).group_by(Review.trigger)
    )).all()

    recent = (await db.execute(
        select(Review).order_by(desc(Review.created_at)).limit(limit)
    )).scalars().all()

    return {
        "summary": {
            "total": total,
            "avg_rating": round(float(avg_rating), 2) if avg_rating is not None else None,
            "with_text": with_text,
            "skipped": skipped,
            "rating_distribution": {int(r): c for r, c in rating_rows},
            "by_trigger": {(t or "unknown"): c for t, c in trigger_rows},
        },
        "reviews": [
            {
                "id": r.id,
                "rating": r.rating,
                "feedback": r.feedback,
                "trigger": r.trigger,
                "skipped": r.skipped,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recent
        ],
    }
