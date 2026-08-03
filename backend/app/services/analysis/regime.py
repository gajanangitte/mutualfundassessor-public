"""Market regime detection for context-aware portfolio analysis.

Classifies the current market environment as Bull, Bear, Sideways, or
Recovery using trailing returns, volatility, and valuation indicators.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class MarketRegime:
    """Current market regime classification."""
    regime: str  # "Bull", "Bear", "Sideways", "Recovery"
    confidence: float  # 0-100%
    trailing_return_1y: float
    trailing_volatility: float
    trend_strength: float  # 0-1
    description: str
    allocation_advice: str
    historical_context: str


# Regime thresholds
BULL_RETURN_THRESHOLD = 0.15  # >15% trailing 1Y
BEAR_RETURN_THRESHOLD = 0.0   # <0% trailing 1Y
HIGH_VOL_THRESHOLD = 0.22     # >22% annualized vol
LOW_VOL_THRESHOLD = 0.12      # <12% annualized vol


def detect_regime(
    nav_series: list[float],
    dates: list = None,
) -> MarketRegime:
    """Detect current market regime from NAV/index data.

    Uses a combination of:
    1. Trailing 1-year return
    2. Rolling volatility
    3. Trend strength (slope of 200-day moving average)
    4. Drawdown from peak

    Args:
        nav_series: List of daily NAV values (oldest first).
        dates: Optional list of dates corresponding to NAVs.

    Returns:
        MarketRegime classification.
    """
    navs = np.array(nav_series, dtype=float)

    if len(navs) < 60:
        return _default_regime()

    # Calculate daily returns
    rets = np.diff(navs) / navs[:-1]
    rets = np.nan_to_num(rets, nan=0.0)

    # Trailing 1Y return
    lookback = min(252, len(navs) - 1)
    trailing_1y = float(navs[-1] / navs[-lookback - 1] - 1) if lookback > 0 else 0.0

    # Trailing volatility (63-day rolling, annualized)
    vol_window = min(63, len(rets))
    recent_rets = rets[-vol_window:]
    trailing_vol = float(np.std(recent_rets, ddof=1) * np.sqrt(252))

    # Trend strength: slope of 200-DMA normalized by price
    ma_window = min(200, len(navs))
    if ma_window >= 50:
        ma = np.convolve(navs, np.ones(ma_window) / ma_window, mode='valid')
        if len(ma) >= 2:
            slope = (ma[-1] - ma[0]) / max(len(ma), 1)
            trend_strength = float(slope / np.mean(navs[-ma_window:]))
        else:
            trend_strength = 0.0
    else:
        trend_strength = 0.0

    # Drawdown from peak
    peak = np.max(navs)
    current_dd = float(navs[-1] / peak - 1)

    # Classify regime
    regime, confidence, description, allocation, context = _classify(
        trailing_1y, trailing_vol, trend_strength, current_dd,
    )

    return MarketRegime(
        regime=regime,
        confidence=round(confidence, 1),
        trailing_return_1y=round(trailing_1y * 100, 2),
        trailing_volatility=round(trailing_vol * 100, 2),
        trend_strength=round(abs(trend_strength) * 1000, 2),
        description=description,
        allocation_advice=allocation,
        historical_context=context,
    )


def _classify(
    ret_1y: float, vol: float, trend: float, dd: float,
) -> tuple[str, float, str, str, str]:
    """Classify regime and return (regime, confidence, desc, advice, context)."""

    # Recovery: after a bear market, positive momentum
    if dd < -0.15 and ret_1y > 0 and trend > 0:
        confidence = min(90, 60 + abs(ret_1y) * 100)
        return (
            "Recovery",
            confidence,
            f"Market is recovering from a {abs(dd)*100:.0f}% drawdown with "
            f"{ret_1y*100:.1f}% trailing returns. Volatility is elevated.",
            "Review whether current risk exposure still matches the investor's "
            "documented plan; do not infer a guaranteed recovery.",
            "Historical recoveries (2009, 2020) saw broad-based rallies "
            "with mid/small-caps eventually outperforming.",
        )

    # Bear market
    if ret_1y < BEAR_RETURN_THRESHOLD and (vol > HIGH_VOL_THRESHOLD or trend < 0):
        confidence = min(90, 50 + abs(ret_1y) * 150 + (vol - 0.15) * 100)
        return (
            "Bear",
            confidence,
            f"Market is in bearish territory with {ret_1y*100:.1f}% trailing "
            f"returns and {vol*100:.1f}% volatility.",
            "Review downside capacity and liquidity needs against the planned "
            "asset allocation; this classification is not a timing instruction.",
            "Bear markets historically last 12-18 months in India. "
            "Markets have always recovered to new highs eventually.",
        )

    # Bull market
    if ret_1y > BULL_RETURN_THRESHOLD and trend > 0:
        confidence = min(90, 50 + ret_1y * 150)
        overheated = vol > HIGH_VOL_THRESHOLD or ret_1y > 0.30
        desc = (
            f"Market is in a strong bull phase with {ret_1y*100:.1f}% trailing "
            f"returns."
        )
        if overheated:
            desc += " Valuations appear stretched — caution warranted."
        return (
            "Bull",
            confidence,
            desc,
            "Review concentration and rebalance only against the documented "
            "asset-allocation policy; do not treat the regime label as a sell signal."
            if overheated else
            "Keep the documented asset allocation in focus and avoid extrapolating "
            "recent returns into a guaranteed forecast.",
            "Bull markets can last 2-5 years. The key risk is not participating, "
            "not the eventual correction.",
        )

    # Sideways
    confidence = max(40, 70 - abs(ret_1y) * 200)
    return (
        "Sideways",
        confidence,
        f"Market is range-bound with {ret_1y*100:.1f}% trailing returns "
        f"and {vol*100:.1f}% volatility.",
        "Use the investor's time horizon and documented allocation rather than "
        "attempting to trade a low-directionality regime.",
        "Sideways markets often precede directional moves. "
        "Focus on quality funds with strong risk-adjusted returns.",
    )


def get_regime_adjusted_return_estimate(
    base_return: float,
    regime: MarketRegime,
    fund_category: str,
) -> float:
    """Adjust expected return estimate based on current market regime.

    In expensive/bull markets, reduce forward expectations.
    In bear/recovery markets, increase them (mean reversion).

    Args:
        base_return: Base expected annual return (decimal).
        regime: Current market regime.
        fund_category: Fund category string.

    Returns:
        Adjusted expected return.
    """
    cat = (fund_category or "").lower()
    is_equity = not any(k in cat for k in ("debt", "liquid", "overnight", "bond", "gilt"))

    if not is_equity:
        return base_return  # debt funds less affected by equity regime

    adjustments = {
        "Bull": -0.02,      # lower expectations after strong run
        "Bear": 0.03,       # higher expectations (mean reversion)
        "Recovery": 0.02,   # above-average during recovery
        "Sideways": 0.0,    # no adjustment
    }

    return base_return + adjustments.get(regime.regime, 0.0)


def analyze_regime_history(
    nav_series: list[float],
    window_days: int = 252,
) -> list[dict]:
    """Analyze historical market regimes over time.

    Args:
        nav_series: Daily NAV values (oldest first).
        window_days: Lookback window for regime classification.

    Returns:
        List of regime periods with start/end indices and regime type.
    """
    navs = np.array(nav_series, dtype=float)
    if len(navs) < window_days + 60:
        return []

    regimes = []
    step = 21  # Monthly regime checks

    for i in range(window_days, len(navs), step):
        window = navs[max(0, i - window_days):i + 1]
        regime = detect_regime(window.tolist())
        regimes.append({
            "index": i,
            "regime": regime.regime,
            "trailing_return": regime.trailing_return_1y,
            "volatility": regime.trailing_volatility,
        })

    # Consolidate consecutive same-regime periods
    consolidated = []
    if regimes:
        current = regimes[0].copy()
        for r in regimes[1:]:
            if r["regime"] == current["regime"]:
                current["end_index"] = r["index"]
            else:
                current["end_index"] = current.get("end_index", current["index"])
                consolidated.append(current)
                current = r.copy()
        current["end_index"] = current.get("end_index", current["index"])
        consolidated.append(current)

    return consolidated


def _default_regime() -> MarketRegime:
    return MarketRegime(
        regime="Sideways",
        confidence=30.0,
        trailing_return_1y=0.0,
        trailing_volatility=0.0,
        trend_strength=0.0,
        description="Insufficient data to determine market regime.",
        allocation_advice="Maintain a balanced allocation across asset classes.",
        historical_context="",
    )
