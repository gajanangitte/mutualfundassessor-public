"""Experimental statistical projections with mean-reversion and ranges.

Combines SMA, EMA, and Holt's methods with mean-reversion adjustment.
Uses a block bootstrap for historical-simulation ranges. The output is not a
calibrated probability forecast.
"""

from dataclasses import dataclass

import numpy as np

from .features import _parse_nav_series, TRADING_DAYS


@dataclass
class ReturnForecast:
    """Experimental projection with an uncalibrated simulation range."""
    horizon: str  # "1M", "3M", "6M", "1Y"
    predicted_return_pct: float
    confidence_low_pct: float  # 95% CI lower
    confidence_high_pct: float  # 95% CI upper
    trend: str  # "Bullish", "Neutral", "Bearish"
    method: str = "holt_ema_sma_mean_reversion"
    interval_type: str = "uncalibrated_historical_simulation_range"
    calibration_status: str = "not_validated"


# Category-specific long-term mean returns for mean-reversion
_LONG_TERM_MEANS: dict[str, float] = {
    "large cap": 13.0, "mid cap": 17.0, "small cap": 20.0,
    "flexi cap": 14.0, "index": 13.0, "elss": 15.0,
    "hybrid": 10.0, "debt": 7.0, "liquid": 6.0,
}

# Category-specific smoothing parameters
_CATEGORY_PARAMS: dict[str, dict[str, float]] = {
    "large cap": {"alpha": 0.2, "beta": 0.08, "mr_strength": 0.3},
    "mid cap": {"alpha": 0.25, "beta": 0.10, "mr_strength": 0.25},
    "small cap": {"alpha": 0.25, "beta": 0.12, "mr_strength": 0.20},
    "debt": {"alpha": 0.15, "beta": 0.05, "mr_strength": 0.5},
    "liquid": {"alpha": 0.10, "beta": 0.03, "mr_strength": 0.6},
    "hybrid": {"alpha": 0.20, "beta": 0.08, "mr_strength": 0.35},
}
_DEFAULT_PARAMS = {"alpha": 0.20, "beta": 0.08, "mr_strength": 0.3}


def _get_params(category: str | None) -> dict:
    """Get smoothing parameters for a category."""
    if not category:
        return _DEFAULT_PARAMS
    cat = category.strip().lower()
    for key, params in _CATEGORY_PARAMS.items():
        if key in cat or cat in key:
            return params
    return _DEFAULT_PARAMS


def _get_long_term_mean(category: str | None) -> float:
    """Get long-term mean return for mean-reversion."""
    if not category:
        return 12.0
    cat = category.strip().lower()
    for key, val in _LONG_TERM_MEANS.items():
        if key in cat or cat in key:
            return val
    return 12.0


def _holt_forecast(weekly_navs: np.ndarray, alpha: float, beta: float) -> tuple[float, float, np.ndarray]:
    """Holt's exponential smoothing. Returns (level, trend, fitted)."""
    level = weekly_navs[0]
    trend = (weekly_navs[1] - weekly_navs[0]) if len(weekly_navs) > 1 else 0

    fitted = [level]
    for i in range(1, len(weekly_navs)):
        new_level = alpha * weekly_navs[i] + (1 - alpha) * (level + trend)
        new_trend = beta * (new_level - level) + (1 - beta) * trend
        level, trend = new_level, new_trend
        fitted.append(level)

    return level, trend, np.array(fitted)


def _sma_forecast(weekly_navs: np.ndarray, window: int = 12) -> float:
    """Simple moving average extrapolation."""
    if len(weekly_navs) < window:
        window = len(weekly_navs)
    recent = weekly_navs[-window:]
    # Fit linear trend to SMA window
    x = np.arange(len(recent))
    slope = np.polyfit(x, recent, 1)[0]
    return float(slope)


def _ema_forecast(weekly_navs: np.ndarray, span: int = 12) -> tuple[float, float]:
    """Exponential moving average. Returns (last_ema, weekly_trend)."""
    decay = 2 / (span + 1)
    ema = weekly_navs[0]
    for val in weekly_navs[1:]:
        ema = decay * val + (1 - decay) * ema
    # Estimate trend from EMA slope
    if len(weekly_navs) > span:
        ema_old = weekly_navs[0]
        for val in weekly_navs[1:-span]:
            ema_old = decay * val + (1 - decay) * ema_old
        trend = (ema - ema_old) / span
    else:
        trend = 0.0
    return float(ema), float(trend)


def _block_bootstrap_ci(
    returns: np.ndarray,
    current_nav: float,
    weeks_ahead: int,
    n_bootstrap: int = 2000,
    block_size: int = 4,
) -> tuple[float, float]:
    """Block bootstrap confidence intervals for return forecasts.

    Uses overlapping blocks of weekly returns to preserve autocorrelation.
    """
    n = len(returns)
    if n < block_size * 2:
        std = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0
        ci = 1.96 * std * np.sqrt(weeks_ahead)
        return (-ci * 100, ci * 100)

    rng = np.random.default_rng()
    final_navs = np.zeros(n_bootstrap)

    for b in range(n_bootstrap):
        nav = current_nav
        weeks_done = 0
        while weeks_done < weeks_ahead:
            start = rng.integers(0, max(1, n - block_size))
            block = returns[start:start + block_size]
            for r in block:
                if weeks_done >= weeks_ahead:
                    break
                nav *= (1 + r)
                weeks_done += 1
        final_navs[b] = nav

    returns_pct = (final_navs / current_nav - 1) * 100
    return (float(np.percentile(returns_pct, 2.5)), float(np.percentile(returns_pct, 97.5)))


def forecast_returns(
    nav_history: list[dict],
    category: str | None = None,
) -> list[ReturnForecast]:
    """Forecast returns using an ensemble of SMA, EMA, and Holt's methods.

    Applies mean-reversion adjustment: if trailing returns are far above
    the long-term average, predicted returns are pulled downward (and vice versa).
    Uses block bootstrap for confidence intervals.

    Args:
        nav_history: List of {date, nav} dicts.
        category: Fund category for parameter selection.

    Returns:
        List of ReturnForecast for 1M, 3M, 6M, 1Y horizons.
    """
    dates, navs = _parse_nav_series(nav_history)
    if len(navs) < 60:
        return []

    weekly_navs = navs[::5]
    if len(weekly_navs) < 12:
        return []

    params = _get_params(category)
    alpha, beta, mr_strength = params["alpha"], params["beta"], params["mr_strength"]

    # 1. Holt's forecast
    holt_level, holt_trend, holt_fitted = _holt_forecast(weekly_navs, alpha, beta)

    # 2. SMA trend
    sma_trend = _sma_forecast(weekly_navs)

    # 3. EMA forecast
    ema_val, ema_trend = _ema_forecast(weekly_navs)

    # Ensemble weights: Holt 0.5, EMA 0.3, SMA 0.2
    ensemble_level = 0.5 * holt_level + 0.3 * ema_val + 0.2 * float(weekly_navs[-1])
    ensemble_trend = 0.5 * holt_trend + 0.3 * ema_trend + 0.2 * sma_trend

    # Mean-reversion adjustment
    long_term_mean = _get_long_term_mean(category)
    n_years = len(navs) / TRADING_DAYS
    if len(navs) == 0:
        trailing_1y_return = 0
    elif n_years >= 1:
        trailing_1y_return = (navs[-1] / navs[max(0, len(navs) - TRADING_DAYS)] - 1) * 100
    else:
        trailing_1y_return = (navs[-1] / navs[0] - 1) * 100

    # Mean-reversion: pull toward long-term mean
    excess = trailing_1y_return - long_term_mean
    mr_adjustment_annual = -excess * mr_strength  # revert proportionally

    current_nav = float(navs[-1])
    weekly_returns = np.diff(weekly_navs) / weekly_navs[:-1]
    weekly_returns = np.nan_to_num(weekly_returns, nan=0.0)

    forecasts = []
    for label, weeks_ahead in [("1M", 4), ("3M", 13), ("6M", 26), ("1Y", 52)]:
        # Base prediction from ensemble
        predicted_nav = ensemble_level + ensemble_trend * weeks_ahead

        # Apply mean-reversion (proportional to horizon)
        mr_factor = mr_adjustment_annual * (weeks_ahead / 52)
        predicted_nav *= (1 + mr_factor / 100)

        predicted_return = (predicted_nav / current_nav - 1) * 100

        # Bootstrap confidence intervals
        ci_low, ci_high = _block_bootstrap_ci(
            weekly_returns, current_nav, weeks_ahead,
        )

        # Center bootstrap CIs around the predicted return
        ci_center = (ci_high + ci_low) / 2
        ci_shift = predicted_return - ci_center
        ci_low += ci_shift
        ci_high += ci_shift

        if predicted_return > 2:
            trend_label = "Bullish"
        elif predicted_return < -2:
            trend_label = "Bearish"
        else:
            trend_label = "Neutral"

        forecasts.append(ReturnForecast(
            horizon=label,
            predicted_return_pct=float(round(predicted_return, 2)),
            confidence_low_pct=float(round(ci_low, 2)),
            confidence_high_pct=float(round(ci_high, 2)),
            trend=trend_label,
        ))

    return forecasts
