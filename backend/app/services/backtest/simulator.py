"""Scoring simulator — run our scorer at any historical date.

Given NAV history and a date, compute what metrics the scorer would have
seen at that point, then run score_fund() to get the historical score.
"""
import logging
import math
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


def _parse_nav_date(value: str) -> datetime:
    for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue
    raise ValueError(f"Unsupported NAV date: {value}")


def compute_metrics_at_date(nav_entries: list[dict], as_of_date: datetime) -> dict | None:
    """Compute fund metrics using only NAV data available up to as_of_date.

    Returns a dict compatible with score_fund(), or None if insufficient data.
    """
    # Parse and filter NAVs up to as_of_date
    navs = []
    for entry in nav_entries:
        try:
            d = _parse_nav_date(entry["date"])
            nav = float(entry["nav"])
            if d <= as_of_date and nav > 0:
                navs.append((d, nav))
        except (ValueError, KeyError):
            continue

    navs.sort(key=lambda x: x[0])  # oldest first
    if len(navs) < 60:  # need at least ~3 months of data
        return None

    latest_date, latest_nav = navs[-1]

    def _find_nav_at(target_date):
        """Find NAV closest to target_date within ±15 days."""
        best = None
        best_diff = 999
        for d, n in navs:
            diff = abs((d - target_date).days)
            if diff < best_diff:
                best_diff = diff
                best = n
            if diff > 30 and d > target_date:
                break
        return best if best_diff <= 20 else None

    # 1Y return
    nav_1y = _find_nav_at(latest_date - timedelta(days=365))
    return_1y = None
    if nav_1y and nav_1y > 0:
        return_1y = round((latest_nav / nav_1y - 1) * 100, 2)

    # 3Y CAGR
    nav_3y = _find_nav_at(latest_date - timedelta(days=365 * 3))
    return_3y = None
    if nav_3y and nav_3y > 0:
        return_3y = round(((latest_nav / nav_3y) ** (1 / 3) - 1) * 100, 2)

    # 5Y CAGR
    nav_5y = _find_nav_at(latest_date - timedelta(days=365 * 5))
    return_5y = None
    if nav_5y and nav_5y > 0:
        return_5y = round(((latest_nav / nav_5y) ** (1 / 5) - 1) * 100, 2)

    # Max drawdown (3Y window)
    window_start = latest_date - timedelta(days=365 * 3)
    window_navs = [n for d, n in navs if d >= window_start]
    max_dd = 0
    if window_navs:
        peak = window_navs[0]
        for n in window_navs[1:]:
            if n > peak:
                peak = n
            dd = (n - peak) / peak * 100
            if dd < max_dd:
                max_dd = dd

    # Volatility (annualized std dev of daily returns, 1Y window)
    one_year_navs = [(d, n) for d, n in navs if d >= latest_date - timedelta(days=365)]
    daily_returns = []
    for i in range(1, len(one_year_navs)):
        prev_nav = one_year_navs[i - 1][1]
        curr_nav = one_year_navs[i][1]
        if prev_nav > 0:
            daily_returns.append(curr_nav / prev_nav - 1)

    std_dev = None
    sharpe = None
    if len(daily_returns) >= 100:
        mean_r = sum(daily_returns) / len(daily_returns)
        variance = sum((r - mean_r) ** 2 for r in daily_returns) / len(daily_returns)
        daily_std = math.sqrt(variance)
        std_dev = round(daily_std * math.sqrt(252) * 100, 2)  # annualized
        # Sharpe: (annualized return - risk-free) / annualized std dev
        risk_free = 6.0  # approximate Indian risk-free rate
        if std_dev > 0 and return_1y is not None:
            sharpe = round((return_1y - risk_free) / std_dev, 2)

    return {
        "return_1y": return_1y,
        "return_3y": return_3y,
        "return_5y": return_5y,
        "max_drawdown": round(max_dd, 2) if window_navs else None,
        "sharpe_ratio": sharpe,
        "std_deviation": std_dev,
        "latest_nav": latest_nav,
        "nav_date": latest_date.strftime("%Y-%m-%d"),
        # Fields we can't compute from NAV alone — leave as None
        "alpha": None,
        "beta": None,
        "sortino_ratio": None,
        "expense_ratio": None,  # would need historical ER data
        "aum_cr": None,         # would need historical AUM data
        "consistency_metrics": {},
        "top_holdings": [],
    }


def compute_forward_return(nav_entries: list[dict], from_date: datetime, months: int = 12) -> float | None:
    """Compute the actual return from from_date over the next N months.

    This is the "ground truth" we measure our picks against.
    """
    to_date = from_date + timedelta(days=months * 30.44)

    navs = []
    for entry in nav_entries:
        try:
            d = _parse_nav_date(entry["date"])
            navs.append((d, float(entry["nav"])))
        except (ValueError, KeyError):
            continue

    navs.sort(key=lambda x: x[0])

    def _closest(target):
        best = None
        best_diff = 999
        for d, n in navs:
            diff = abs((d - target).days)
            if diff < best_diff:
                best_diff = diff
                best = n
        return best if best_diff <= 20 else None

    start_nav = _closest(from_date)
    end_nav = _closest(to_date)

    if start_nav and end_nav and start_nav > 0:
        return round((end_nav / start_nav - 1) * 100, 2)
    return None


def run_backtest_year(
    year: int,
    universe: dict,
    nav_cache: dict,
    score_fn,
) -> dict:
    """Run backtest for a single year.

    Args:
        year: The year to simulate (picks made Jan 1 of this year)
        universe: {category: [(code, name), ...]}
        nav_cache: {scheme_code: [nav_entries]}
        score_fn: The scoring function (score_fund from our engine)

    Returns dict with picks, actual returns, and statistics.
    """
    as_of = datetime(year, 1, 1)
    results = {}

    for category, funds in universe.items():
        scored = []
        for code, name in funds:
            navs = nav_cache.get(code, [])
            if not navs:
                continue

            metrics = compute_metrics_at_date(navs, as_of)
            if not metrics or metrics.get("return_1y") is None:
                continue

            # Build fund dict for scorer
            fund_dict = {
                "scheme_code": code,
                "scheme_name": name,
                "category": f"Equity Scheme - {category.replace('_', ' ').title()} Fund",
                **metrics,
            }

            try:
                score = score_fn(fund_dict)
                forward_1y = compute_forward_return(navs, as_of, months=12)

                scored.append({
                    "code": code,
                    "name": name,
                    "score": round(score.composite / 10, 1),
                    "verdict": score.recommendation,
                    "metrics_at_pick": {
                        "return_1y": metrics.get("return_1y"),
                        "return_3y": metrics.get("return_3y"),
                        "sharpe": metrics.get("sharpe_ratio"),
                        "max_dd": metrics.get("max_drawdown"),
                    },
                    "forward_1y": forward_1y,
                })
            except Exception as e:
                logger.debug("Score failed for %s: %s", name, e)

        # Sort by score descending
        scored.sort(key=lambda x: x["score"], reverse=True)

        # Category average forward return
        all_fwd = [s["forward_1y"] for s in scored if s["forward_1y"] is not None]
        cat_avg = round(sum(all_fwd) / len(all_fwd), 2) if all_fwd else None

        results[category] = {
            "picks": scored[:3],  # top 3
            "all_scored": scored,
            "category_avg_fwd": cat_avg,
        }

    return results
