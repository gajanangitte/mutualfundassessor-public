"""Walk-forward backtesting engine for return prediction validation.

Simulates being at a historical date, uses only data available at that point
to predict returns via the ensemble forecaster, then validates against actual
outcomes. Produces accuracy metrics across multiple time windows.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from ..ml.features import _parse_nav_series, TRADING_DAYS
from ..ml.return_predictor import forecast_returns, ReturnForecast


def _sip_xirr(monthly_sip: float, n_months: int, final_value: float) -> float:
    """Annualized money-weighted return (%) of a monthly SIP cash-flow stream.

    Cash flows are an outflow of ``monthly_sip`` at the start of each of the
    ``n_months`` months and a single terminal inflow of ``final_value``. The
    monthly rate is solved by bisection and then annualized. This is the
    correct XIRR for a SIP; the old ``(final/invested) ** (12/n)`` formula
    treated every contribution as if it were invested on day one, which
    understated the true return by roughly half.
    """
    if n_months <= 0 or monthly_sip <= 0 or final_value <= 0:
        return 0.0

    def npv(monthly_rate: float) -> float:
        total = 0.0
        base = 1.0 + monthly_rate
        for t in range(n_months):
            total -= monthly_sip / (base ** t)
        total += final_value / (base ** (n_months - 1))
        return total

    lo, hi = -0.5, 1.0  # monthly-rate search bracket
    try:
        f_lo, f_hi = npv(lo), npv(hi)
    except (ZeroDivisionError, OverflowError):
        f_lo = f_hi = 0.0
    if not f_lo or not f_hi or f_lo * f_hi > 0:
        # No sign change in range — fall back to the money-multiple estimate.
        invested = monthly_sip * n_months
        return round(((final_value / invested) ** (12.0 / n_months) - 1) * 100, 2)

    for _ in range(200):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-6:
            break
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo = mid
            f_lo = f_mid

    monthly_rate = (lo + hi) / 2.0
    return round(((1.0 + monthly_rate) ** 12 - 1.0) * 100, 2)


@dataclass
class BacktestWindow:
    """Result of one backtest window."""
    prediction_date: str
    horizon: str
    predicted_return_pct: float
    actual_return_pct: float
    error_pct: float  # predicted - actual
    direction_correct: bool  # did we get bull/bear right?
    within_ci: bool  # was actual within confidence interval?
    ci_low: float
    ci_high: float


@dataclass
class BacktestReport:
    """Aggregate backtesting results."""
    fund_name: str
    category: str
    total_windows: int
    direction_accuracy_pct: float  # % of times we predicted the right direction
    mean_absolute_error_pct: float  # average |predicted - actual|
    ci_coverage_pct: float  # % of times actual fell within confidence interval
    bias_pct: float  # average (predicted - actual), positive = overoptimistic
    rmse_pct: float  # root mean squared error
    windows: list[dict]  # individual window results
    horizons: dict  # per-horizon stats


def _truncate_nav_at_date(
    nav_history: list[dict],
    cutoff_date: datetime,
) -> list[dict]:
    """Return only NAV entries on or before cutoff_date."""
    truncated = []
    for entry in nav_history:
        d = entry.get("date", "")
        try:
            dt = datetime.strptime(d, "%d-%m-%Y")
            if dt <= cutoff_date:
                truncated.append(entry)
        except (ValueError, TypeError):
            continue
    return truncated


def _get_actual_return(
    nav_history: list[dict],
    start_date: datetime,
    horizon_weeks: int,
) -> float | None:
    """Get actual return from start_date over horizon_weeks."""
    dates, navs = _parse_nav_series(nav_history)
    if len(navs) < 2:
        return None

    end_date = start_date + timedelta(weeks=horizon_weeks)

    # Find closest NAV to start_date
    start_idx = np.argmin(np.abs(dates - start_date))
    end_idx = np.argmin(np.abs(dates - end_date))

    # Don't use if closest date is > 10 days away
    if abs((dates[start_idx] - start_date).days) > 10:
        return None
    if abs((dates[end_idx] - end_date).days) > 10:
        return None

    start_nav = navs[start_idx]
    end_nav = navs[end_idx]

    if start_nav <= 0:
        return None

    return float((end_nav / start_nav - 1) * 100)


def run_backtest(
    nav_history: list[dict],
    category: str | None = None,
    step_months: int = 3,
    min_history_days: int = 504,
) -> BacktestReport | None:
    """Run walk-forward backtest across multiple prediction windows.

    Simulates being at each historical date, makes predictions using only
    data available at that point, then validates against actual outcomes.

    Args:
        nav_history: Full NAV history [{date, nav}].
        category: Fund category for prediction tuning.
        step_months: Months between prediction windows (default 3).
        min_history_days: Minimum NAV history needed before first prediction.

    Returns:
        BacktestReport with aggregate and per-window results.
    """
    dates, navs = _parse_nav_series(nav_history)
    if len(navs) < min_history_days + TRADING_DAYS:
        return None

    earliest = dates[0]
    latest = dates[-1]

    # Start predictions after min_history_days of data
    first_prediction_date = earliest + timedelta(days=min_history_days)
    # Stop predictions 1 year before end (need actual outcomes for 1Y horizon)
    last_prediction_date = latest - timedelta(days=365)

    if first_prediction_date >= last_prediction_date:
        return None

    horizon_map = {"1M": 4, "3M": 13, "6M": 26, "1Y": 52}
    windows: list[BacktestWindow] = []

    current_date = first_prediction_date
    step_delta = timedelta(days=step_months * 30)

    while current_date <= last_prediction_date:
        # Truncate NAV to only data available at current_date
        truncated_nav = _truncate_nav_at_date(nav_history, current_date)

        if len(truncated_nav) < 60:
            current_date += step_delta
            continue

        # Run prediction using only data known at current_date
        forecasts = forecast_returns(truncated_nav, category)

        for fc in forecasts:
            weeks = horizon_map.get(fc.horizon)
            if not weeks:
                continue

            # Check if we have enough future data for this horizon
            horizon_end = current_date + timedelta(weeks=weeks)
            if horizon_end > latest:
                continue

            actual = _get_actual_return(nav_history, current_date, weeks)
            if actual is None:
                continue

            error = fc.predicted_return_pct - actual
            direction_correct = (
                (fc.predicted_return_pct >= 0 and actual >= 0) or
                (fc.predicted_return_pct < 0 and actual < 0)
            )
            within_ci = fc.confidence_low_pct <= actual <= fc.confidence_high_pct

            windows.append(BacktestWindow(
                prediction_date=current_date.strftime("%Y-%m-%d"),
                horizon=fc.horizon,
                predicted_return_pct=fc.predicted_return_pct,
                actual_return_pct=round(actual, 2),
                error_pct=round(error, 2),
                direction_correct=direction_correct,
                within_ci=within_ci,
                ci_low=fc.confidence_low_pct,
                ci_high=fc.confidence_high_pct,
            ))

        current_date += step_delta

    if not windows:
        return None

    # Aggregate metrics
    errors = [w.error_pct for w in windows]
    abs_errors = [abs(e) for e in errors]
    direction_hits = sum(1 for w in windows if w.direction_correct)
    ci_hits = sum(1 for w in windows if w.within_ci)

    # Per-horizon breakdown
    horizons = {}
    for h in ["1M", "3M", "6M", "1Y"]:
        h_windows = [w for w in windows if w.horizon == h]
        if h_windows:
            h_errors = [w.error_pct for w in h_windows]
            h_abs_errors = [abs(e) for e in h_errors]
            horizons[h] = {
                "count": len(h_windows),
                "direction_accuracy_pct": round(
                    sum(1 for w in h_windows if w.direction_correct) / len(h_windows) * 100, 1
                ),
                "mae_pct": round(np.mean(h_abs_errors), 2),
                "bias_pct": round(np.mean(h_errors), 2),
                "rmse_pct": round(float(np.sqrt(np.mean(np.square(h_errors)))), 2),
                "ci_coverage_pct": round(
                    sum(1 for w in h_windows if w.within_ci) / len(h_windows) * 100, 1
                ),
            }

    return BacktestReport(
        fund_name="",  # filled by caller
        category=category or "",
        total_windows=len(windows),
        direction_accuracy_pct=round(direction_hits / max(len(windows), 1) * 100, 1),
        mean_absolute_error_pct=round(float(np.mean(abs_errors)), 2),
        ci_coverage_pct=round(ci_hits / max(len(windows), 1) * 100, 1),
        bias_pct=round(float(np.mean(errors)), 2),
        rmse_pct=round(float(np.sqrt(np.mean(np.square(errors)))), 2),
        windows=[{
            "date": w.prediction_date,
            "horizon": w.horizon,
            "predicted": w.predicted_return_pct,
            "actual": w.actual_return_pct,
            "error": w.error_pct,
            "direction_correct": w.direction_correct,
            "within_ci": w.within_ci,
        } for w in windows],
        horizons=horizons,
    )


def backtest_sip_strategy(
    nav_history: list[dict],
    monthly_sip: float = 10000,
    start_years_ago: int = 5,
    category: str | None = None,
) -> dict:
    """Backtest a SIP strategy: simulate investing from start_date to present.

    Uses actual historical NAVs for perfect hindsight SIP simulation,
    then compares against what the ML predictor would have suggested.

    Returns:
        Dict with SIP simulation results, XIRR, and comparison metrics.
    """
    dates, navs = _parse_nav_series(nav_history)
    if len(navs) < start_years_ago * TRADING_DAYS:
        return {"error": f"Need {start_years_ago}+ years of NAV history"}

    start_idx = max(0, len(navs) - start_years_ago * TRADING_DAYS)
    start_date = dates[start_idx]

    # Simulate monthly SIP purchases at actual NAVs
    units = 0.0
    total_invested = 0.0
    monthly_data = []
    last_month = ""

    for i in range(start_idx, len(navs)):
        dt = dates[i]
        nav_val = float(navs[i])
        month_key = f"{dt.year}-{dt.month:02d}"

        if month_key != last_month and nav_val > 0:
            new_units = monthly_sip / nav_val
            units += new_units
            total_invested += monthly_sip
            last_month = month_key
            monthly_data.append({
                "date": dt.strftime("%Y-%m-%d"),
                "nav": round(nav_val, 4),
                "units_bought": round(new_units, 4),
                "cumulative_units": round(units, 4),
                "invested": round(total_invested, 0),
                "value": round(units * nav_val, 0),
                "return_pct": round((units * nav_val / total_invested - 1) * 100, 2)
                if total_invested > 0 else 0,
            })

    if not monthly_data:
        return {"error": "Could not compute SIP simulation"}

    final_nav = float(navs[-1])
    final_value = units * final_nav
    total_return = (final_value / total_invested - 1) * 100 if total_invested > 0 else 0
    n_months = len(monthly_data)

    # Compute XIRR from the actual SIP cash-flow stream (each month is a
    # separate contribution), not a lump-sum money-multiple approximation.
    xirr = _sip_xirr(monthly_sip, n_months, final_value)

    # Compute max drawdown during SIP period
    peak = 0
    max_dd = 0
    for md in monthly_data:
        val = md["value"]
        if val > peak:
            peak = val
        dd = (peak - val) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    # What would lumpsum have returned?
    lumpsum_invested = total_invested
    lumpsum_nav_start = float(navs[start_idx])
    lumpsum_units = lumpsum_invested / lumpsum_nav_start if lumpsum_nav_start > 0 else 0
    lumpsum_value = lumpsum_units * final_nav
    lumpsum_return = (lumpsum_value / lumpsum_invested - 1) * 100 if lumpsum_invested > 0 else 0

    return {
        "start_date": start_date.strftime("%Y-%m-%d"),
        "end_date": dates[-1].strftime("%Y-%m-%d"),
        "years": round(n_months / 12, 1),
        "monthly_sip": monthly_sip,
        "total_invested": round(total_invested, 0),
        "current_value": round(final_value, 0),
        "absolute_gain": round(final_value - total_invested, 0),
        "total_return_pct": round(total_return, 2),
        "xirr_pct": round(xirr, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sip_vs_lumpsum": {
            "sip_value": round(final_value, 0),
            "lumpsum_value": round(lumpsum_value, 0),
            "sip_return_pct": round(total_return, 2),
            "lumpsum_return_pct": round(lumpsum_return, 2),
            "better_strategy": "SIP" if final_value > lumpsum_value else "Lumpsum",
        },
        "monthly_data": monthly_data[-36:],  # last 3 years for chart
        "n_months": n_months,
    }
