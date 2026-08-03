"""
scoring_backtest.py — Walk-forward validation of MF scoring engine.

Tests whether high-ranked funds are associated with better category-relative
future outcomes. Results are validation evidence, not a promise of returns.

Approach:
  1. For each test date (quarterly, going back 2 years):
     - Truncate NAV history to only data available at that date
     - Score all funds using only past data (no lookahead bias)
     - Partition into quintiles by score
  2. Measure actual returns over the next 6/12 months
  3. Compare: top quintile return vs bottom quintile return
  4. Report: spread, win rate, correlation

The production peer-ranking validation path deliberately excludes current AUM,
expense ratio, holdings, and manager metadata when historical vintages are not
available.
"""
import logging
from datetime import datetime, timedelta

import numpy as np

logger = logging.getLogger(__name__)


def _parse_nav_date(date_str):
    """Parse NAV date strings used by current and legacy providers."""
    for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, date_format)
        except (ValueError, TypeError):
            continue
    return None


def _truncate_nav(nav_history, cutoff_date):
    """Return only NAV entries on or before cutoff_date."""
    result = []
    for entry in nav_history:
        dt = _parse_nav_date(entry.get("date", ""))
        if dt and dt <= cutoff_date:
            result.append(entry)
    return result


def _get_nav_at_date(nav_history, target_date, tolerance_days=5):
    """Find the NAV closest to target_date within tolerance."""
    best = None
    best_diff = float("inf")
    for entry in nav_history:
        dt = _parse_nav_date(entry.get("date", ""))
        if dt is None:
            continue
        diff = abs((dt - target_date).days)
        if diff < best_diff:
            best_diff = diff
            try:
                best = float(entry["nav"])
            except (ValueError, TypeError):
                continue
    if best_diff <= tolerance_days and best and best > 0:
        return best
    return None


def _score_fund_from_nav(nav_history, fund_meta=None, market_heat=None):
    """Score a single fund using our ML scorer."""
    from app.services.ml.fund_scorer import score_fund
    try:
        result = score_fund(nav_history, fund_meta, market_heat=market_heat)
        if result.verdict == "Insufficient Data":
            return None
        return result.overall
    except Exception:
        return None


# Categories that are true equity (used for equity-only backtest metrics)
_PURE_EQUITY_KEYWORDS = {
    "large cap", "mid cap", "small cap", "flexi cap", "multi cap", "elss",
    "value", "contra", "focused", "dividend yield", "large & mid",
    "sectoral", "thematic",
}

# Categories that look like equity but behave like debt/alternatives
_PSEUDO_DEBT_KEYWORDS = {
    "arbitrage", "idf", "infrastructure debt", "income", "fof domestic",
    "fof overseas", "equity savings",
}


def _is_pure_equity(category: str) -> bool:
    """Check if a fund category is genuine equity (not pseudo-debt)."""
    cat_lower = (category or "").lower()
    # Exclude pseudo-debt first
    for kw in _PSEUDO_DEBT_KEYWORDS:
        if kw in cat_lower:
            return False
    # Check for equity keywords
    for kw in _PURE_EQUITY_KEYWORDS:
        if kw in cat_lower:
            return True
    return False


def _build_point_in_time_fund(fund: dict, test_date: datetime) -> dict | None:
    """Build only features observable from NAV as of the test date.

    Current AUM, expense ratio, holdings, manager tenure, and portfolio turnover
    are intentionally omitted because the database does not retain their
    historical vintages.
    """
    from app.services.backtest.simulator import compute_metrics_at_date

    metrics = compute_metrics_at_date(fund.get("historical_nav") or [], test_date)
    if not metrics or metrics.get("return_1y") is None:
        return None
    return {
        "scheme_code": fund.get("scheme_code", ""),
        "scheme_name": fund.get("scheme_name", ""),
        "category": fund.get("category", ""),
        "fund_status": fund.get("fund_status"),
        **metrics,
        "expense_ratio": None,
        "aum_cr": None,
        "fund_manager_tenure_years": None,
        "portfolio_turnover": None,
        "top_holdings": [],
    }


def _spearman_correlation(values_a: list[float], values_b: list[float]) -> float:
    if len(values_a) < 3 or len(values_a) != len(values_b):
        return 0.0
    if len(set(values_a)) < 2 or len(set(values_b)) < 2:
        return 0.0
    from scipy.stats import spearmanr

    result = spearmanr(values_a, values_b)
    correlation = float(result.statistic)
    return 0.0 if np.isnan(correlation) else correlation


def _assign_tie_aware_percentiles(outcomes: list[dict]) -> None:
    """Rank equal composites equally when historical tie-break data is absent."""
    count = len(outcomes)
    if count <= 1:
        for outcome in outcomes:
            outcome["validation_percentile"] = 100.0
        return

    composites = [item["composite"] for item in outcomes]
    for outcome in outcomes:
        value = outcome["composite"]
        lower_count = sum(candidate < value for candidate in composites)
        tied_count = sum(candidate == value for candidate in composites)
        average_index = lower_count + (tied_count - 1) / 2
        outcome["validation_percentile"] = average_index / (count - 1) * 100


def _select_extreme_groups(outcomes: list[dict]) -> tuple[list[dict], list[dict]]:
    """Select quintile tails without splitting funds tied at a cutoff."""
    ordered = sorted(
        outcomes,
        key=lambda item: (item["validation_percentile"], item["composite"]),
        reverse=True,
    )
    quintile_size = max(2, len(ordered) // 5)
    top_cutoff = ordered[quintile_size - 1]["validation_percentile"]
    bottom_cutoff = ordered[-quintile_size]["validation_percentile"]
    top = [item for item in ordered if item["validation_percentile"] >= top_cutoff]
    bottom = [item for item in ordered if item["validation_percentile"] <= bottom_cutoff]
    return top, bottom


def _default_non_overlapping_dates(
    funds_data: list[dict],
    forward_months: int,
    max_lookback_months: int = 72,
) -> list[datetime]:
    latest_dates = [
        parsed
        for fund in funds_data
        for entry in (fund.get("historical_nav") or [])
        if (parsed := _parse_nav_date(entry.get("date", ""))) is not None
    ]
    if not latest_dates:
        return []
    latest = max(latest_dates)
    step_months = max(1, forward_months)
    dates = [
        latest - timedelta(days=months_ago * 30.44)
        for months_ago in range(forward_months, max_lookback_months + 1, step_months)
    ]
    return sorted(dates)


def run_peer_ranking_backtest(
    funds_data: list[dict],
    test_dates: list[datetime] | None = None,
    forward_months: int = 12,
    min_nav_days: int = 252,
    direct_growth_only: bool = True,
) -> dict:
    """Walk forward the deployed peer-aware ranking without metadata leakage."""
    from app.services.analysis.fund_scorer import rank_funds_by_category
    from app.services.backtest.simulator import compute_forward_return

    if forward_months <= 0:
        raise ValueError("forward_months must be positive")
    if test_dates is None:
        test_dates = _default_non_overlapping_dates(funds_data, forward_months)

    by_code = {str(fund.get("scheme_code", "")): fund for fund in funds_data}
    results_by_date = {}
    spreads = []
    correlations = []

    for test_date in sorted(test_dates):
        point_in_time_funds = []
        for fund in funds_data:
            truncated = _truncate_nav(fund.get("historical_nav") or [], test_date)
            if len(truncated) < min_nav_days:
                continue
            point_in_time = _build_point_in_time_fund(fund, test_date)
            if point_in_time:
                point_in_time_funds.append(point_in_time)

        ranked = rank_funds_by_category(
            point_in_time_funds,
            direct_growth_only=direct_growth_only,
        )
        outcomes = []
        for normalized_category, scores in ranked.items():
            category_outcomes = []
            for score in scores:
                source = by_code.get(str(score.scheme_code))
                if not source or (score.peer_count or 0) < 5:
                    continue
                actual_return = compute_forward_return(
                    source.get("historical_nav") or [],
                    test_date,
                    months=forward_months,
                )
                if actual_return is None:
                    continue
                category_outcomes.append({
                    "code": score.scheme_code,
                    "name": score.scheme_name,
                    "category": normalized_category,
                    "composite": score.composite,
                    "peer_percentile": score.peer_percentile or 0.0,
                    "actual_return": actual_return,
                })
            if len(category_outcomes) < 5:
                continue
            category_mean = float(np.mean([item["actual_return"] for item in category_outcomes]))
            for item in category_outcomes:
                item["category_excess_return"] = item["actual_return"] - category_mean
            _assign_tie_aware_percentiles(category_outcomes)
            outcomes.extend(category_outcomes)

        if len(outcomes) < 10:
            continue

        outcomes.sort(
            key=lambda item: (item["validation_percentile"], item["composite"]),
            reverse=True,
        )
        top, bottom = _select_extreme_groups(outcomes)
        top_avg = float(np.mean([item["category_excess_return"] for item in top]))
        bottom_avg = float(np.mean([item["category_excess_return"] for item in bottom]))
        spread = top_avg - bottom_avg
        correlation = _spearman_correlation(
            [item["validation_percentile"] for item in outcomes],
            [item["category_excess_return"] for item in outcomes],
        )

        date_key = test_date.strftime("%Y-%m-%d")
        results_by_date[date_key] = {
            "funds_scored": len(outcomes),
            "categories_tested": len({item["category"] for item in outcomes}),
            "top_quintile_category_excess_return_pct": round(top_avg, 2),
            "bottom_quintile_category_excess_return_pct": round(bottom_avg, 2),
            "spread_top_vs_bottom_pct": round(spread, 2),
            "spearman_rank_correlation": round(correlation, 3),
            "top_ranked_examples": [
                (item["name"][:40], round(item["validation_percentile"], 1), round(item["actual_return"], 2))
                for item in top[:3]
            ],
        }
        spreads.append(spread)
        correlations.append(correlation)

    validation = {
        "scorer": "production_peer_aware_ranking",
        "target": "category_relative_forward_return",
        "point_in_time_nav": True,
        "point_in_time_numeric_metadata": False,
        "current_aum_used": False,
        "current_expense_ratio_used": False,
        "overlapping_windows": False,
        "survivorship_bias_controlled": False,
        "user_facing_prediction_allowed": False,
        "limitations": [
            "The database contains the current surviving fund universe, so dead and merged funds are missing.",
            "Historical category and scheme identity use current classifications.",
            "Historical AUM, expense ratio, holdings, turnover, and manager vintages are unavailable and excluded.",
            "A positive association does not establish persistent future predictive power.",
        ],
    }
    if not spreads:
        return {
            "error": "No valid non-overlapping test dates with enough peer outcomes",
            "by_date": {},
            "validation": validation,
        }

    average_spread = float(np.mean(spreads))
    average_correlation = float(np.mean(correlations))
    win_rate = sum(spread > 0 for spread in spreads) / len(spreads) * 100
    evidence_status = (
        "preliminary_positive_association"
        if average_spread > 0 and average_correlation > 0 and win_rate > 50
        else "no_stable_positive_association"
    )
    return {
        "by_date": results_by_date,
        "aggregate": {
            "test_count": len(spreads),
            "avg_category_relative_spread_pct": round(average_spread, 2),
            "avg_spearman_rank_correlation": round(average_correlation, 3),
            "positive_spread_rate_pct": round(win_rate, 1),
            "evidence_status": evidence_status,
            "forward_months": forward_months,
        },
        "validation": validation,
    }


def run_scoring_backtest(
    funds_data: list[dict],
    test_dates: list[datetime] = None,
    forward_months: int = 12,
    min_nav_days: int = 252,
):
    """Walk-forward backtest of MF scoring engine.

    Args:
        funds_data: List of dicts with 'scheme_code', 'scheme_name',
                    'historical_nav', 'expense_ratio', 'category', etc.
        test_dates: Dates to test at. If None, uses quarterly for last 2 years.
        forward_months: How far forward to measure actual returns.
        min_nav_days: Minimum NAV entries needed to score a fund.

    Returns:
        Dict with per-date results and aggregate statistics.
    """
    if test_dates is None:
        # Generate MONTHLY test dates going back as far as data allows
        now = datetime.now()
        test_dates = []
        for months_ago in range(forward_months + 1, 36, 1):  # Monthly, up to 3 years back
            test_dates.append(now - timedelta(days=months_ago * 30))
        test_dates.sort()

    results_by_date = {}
    all_spreads = []
    all_correlations = []

    for test_date in test_dates:
        forward_end = test_date + timedelta(days=forward_months * 30)
        scored_funds = []

        # Compute market-wide heat signal from ALL funds at this date
        from app.services.ml.fund_scorer import compute_market_heat
        all_features = []
        truncated_cache = {}
        for fund in funds_data:
            nav_history = fund.get("historical_nav", [])
            if not nav_history or len(nav_history) < min_nav_days:
                continue
            truncated = _truncate_nav(nav_history, test_date)
            if len(truncated) < min_nav_days:
                continue
            truncated_cache[fund.get("scheme_code", "")] = truncated
            from app.services.ml.features import extract_features
            all_features.append(extract_features(truncated))

        market_heat = compute_market_heat(all_features) if all_features else None

        for fund in funds_data:
            code = fund.get("scheme_code", "")
            truncated = truncated_cache.get(code)
            if truncated is None:
                continue

            # Score with truncated data + market heat context
            meta = {
                "expense_ratio": fund.get("expense_ratio"),
                "aum_cr": fund.get("aum_cr"),
                "category": fund.get("category"),
                "fund_manager_tenure_years": fund.get("fund_manager_tenure_years"),
            }
            score = _score_fund_from_nav(truncated, meta, market_heat=market_heat)
            if score is None or score <= 0:
                continue

            # 3. Compute actual future return (using FULL nav history, not truncated)
            full_nav = fund.get("historical_nav", [])
            nav_at_test = _get_nav_at_date(full_nav, test_date)
            nav_at_end = _get_nav_at_date(full_nav, forward_end)
            if nav_at_test is None or nav_at_end is None:
                continue
            if nav_at_test <= 0:
                continue

            actual_return = (nav_at_end - nav_at_test) / nav_at_test * 100

            scored_funds.append({
                "code": code,
                "name": fund.get("scheme_name", code),
                "category": fund.get("category", ""),
                "score": score,
                "actual_return": round(actual_return, 2),
            })

        if len(scored_funds) < 10:
            continue

        # 4. Partition into quintiles (all funds)
        scored_funds.sort(key=lambda x: x["score"], reverse=True)
        n = len(scored_funds)
        q = max(2, n // 5)

        top = scored_funds[:q]
        q2 = scored_funds[q:2*q]
        bot = scored_funds[-q:]

        top_avg = np.mean([f["actual_return"] for f in top])
        bot_avg = np.mean([f["actual_return"] for f in bot])
        all_avg = np.mean([f["actual_return"] for f in scored_funds])
        spread = top_avg - bot_avg
        alpha = top_avg - all_avg

        # Correlation between score and future return
        scores_arr = np.array([f["score"] for f in scored_funds])
        returns_arr = np.array([f["actual_return"] for f in scored_funds])
        corr = float(np.corrcoef(scores_arr, returns_arr)[0, 1])
        if np.isnan(corr):
            corr = 0

        # 4b. Pure equity quintile analysis (excludes pseudo-debt like IDF/Arbitrage)
        equity_funds = [f for f in scored_funds if _is_pure_equity(f.get("category", ""))]
        eq_spread = None
        eq_corr = None
        if len(equity_funds) >= 10:
            eq_n = len(equity_funds)
            eq_q = max(2, eq_n // 5)
            eq_top = equity_funds[:eq_q]
            eq_bot = equity_funds[-eq_q:]
            eq_top_avg = np.mean([f["actual_return"] for f in eq_top])
            eq_bot_avg = np.mean([f["actual_return"] for f in eq_bot])
            eq_spread = eq_top_avg - eq_bot_avg
            eq_scores = np.array([f["score"] for f in equity_funds])
            eq_returns = np.array([f["actual_return"] for f in equity_funds])
            ec = float(np.corrcoef(eq_scores, eq_returns)[0, 1])
            eq_corr = 0 if np.isnan(ec) else ec

        date_str = test_date.strftime("%Y-%m-%d")
        results_by_date[date_str] = {
            "funds_scored": n,
            "top_quintile_avg": round(top_avg, 2),
            "q2_avg": round(np.mean([f["actual_return"] for f in q2]), 2) if q2 else None,
            "bottom_quintile_avg": round(bot_avg, 2),
            "market_avg": round(all_avg, 2),
            "spread_top_vs_bottom": round(spread, 2),
            "alpha_vs_avg": round(alpha, 2),
            "correlation": round(corr, 3),
            "equity_only_spread": round(eq_spread, 2) if eq_spread is not None else None,
            "equity_only_corr": round(eq_corr, 3) if eq_corr is not None else None,
            "equity_fund_count": len(equity_funds),
            "top_picks": [(f["name"][:30], f["score"], f["actual_return"]) for f in top[:3]],
            "worst_picks": [(f["name"][:30], f["score"], f["actual_return"]) for f in bot[:3]],
        }
        all_spreads.append(spread)
        all_correlations.append(corr)

    # Aggregate
    if not all_spreads:
        return {"error": "No valid test dates with enough fund data"}

    n_tests = len(all_spreads)
    avg_spread = np.mean(all_spreads)
    avg_corr = np.mean(all_correlations)
    positive_spreads = sum(1 for s in all_spreads if s > 0)
    win_pct = positive_spreads / n_tests * 100

    # Equity-only aggregate
    eq_spreads = [
        v.get("equity_only_spread") for v in results_by_date.values()
        if v.get("equity_only_spread") is not None
    ]
    eq_wins = sum(1 for s in eq_spreads if s > 0) if eq_spreads else 0
    eq_n = len(eq_spreads) if eq_spreads else 0
    eq_win_pct = eq_wins / eq_n * 100 if eq_n else 0
    eq_avg_spread = np.mean(eq_spreads) if eq_spreads else 0

    if avg_spread > 3 and win_pct > 60:
        verdict = "GOOD — scoring has predictive power"
    elif avg_spread > 1 and win_pct > 50:
        verdict = "MODERATE — some signal, room for improvement"
    elif avg_spread > 0:
        verdict = "WEAK — barely predictive, needs work"
    else:
        verdict = "NO SIGNAL — scoring doesn't predict future returns"

    return {
        "by_date": results_by_date,
        "aggregate": {
            "test_count": n_tests,
            "avg_spread_pct": round(avg_spread, 2),
            "avg_correlation": round(avg_corr, 3),
            "win_rate_pct": round(win_pct, 1),
            "equity_only_win_rate_pct": round(eq_win_pct, 1),
            "equity_only_avg_spread_pct": round(float(eq_avg_spread), 2),
            "verdict": verdict,
            "forward_months": forward_months,
        },
    }


async def run_backtest_from_db(db_session, forward_months=12):
    """Run the deployed peer-ranking backtest using funds from the database."""
    from sqlalchemy import select
    from app.models.models import FundCache

    result = await db_session.execute(
        select(FundCache).where(FundCache.historical_nav.isnot(None))
    )
    funds = result.scalars().all()

    funds_data = []
    for f in funds:
        nav = f.historical_nav
        if nav and len(nav) >= 252:
            funds_data.append({
                "scheme_code": f.scheme_code,
                "scheme_name": f.scheme_name,
                "category": f.category,
                "historical_nav": nav,
                "expense_ratio": f.expense_ratio,
                "aum_cr": f.aum_cr,
                "fund_manager_tenure_years": f.fund_manager_tenure_years,
                "fund_status": f.fund_status,
            })

    logger.info(f"Running scoring backtest on {len(funds_data)} funds "
                f"with {forward_months}m forward horizon")
    return run_peer_ranking_backtest(funds_data, forward_months=forward_months)
