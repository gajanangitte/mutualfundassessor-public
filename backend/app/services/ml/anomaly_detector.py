"""Anomaly detection using MAD, CUSUM, and peer-relative methods.

Replaces simple Z-scores (which assume normality) with robust methods
that handle the fat-tailed distribution of equity returns.
"""

from dataclasses import dataclass

import numpy as np

from .features import _parse_nav_series, daily_returns, TRADING_DAYS


@dataclass
class Anomaly:
    """A detected anomaly in fund behavior."""
    type: str  # "volatility_spike", "abnormal_return", "regime_change", "nav_gap"
    severity: str  # "Low", "Medium", "High"
    date: str
    description: str
    z_score: float  # modified z-score (MAD-based)


def _modified_z_score(x: np.ndarray) -> np.ndarray:
    """Compute Modified Z-scores using Median Absolute Deviation.

    MAD is robust to outliers and doesn't assume normality.
    Modified Z = 0.6745 * (x - median) / MAD
    """
    median = np.median(x)
    mad = np.median(np.abs(x - median))
    if mad == 0:
        # Fall back to standard Z if MAD is zero
        std = np.std(x, ddof=1)
        if std == 0:
            return np.zeros_like(x)
        return (x - np.mean(x)) / std
    return 0.6745 * (x - median) / mad


def _cusum_detect(x: np.ndarray, threshold: float = 4.0) -> list[int]:
    """CUSUM (Cumulative Sum) change-point detection.

    Detects structural breaks in the mean of a series.
    Returns indices where regime changes are detected.
    """
    mean = np.mean(x)
    s_pos = np.zeros(len(x))
    s_neg = np.zeros(len(x))
    change_points = []

    for i in range(1, len(x)):
        s_pos[i] = max(0, s_pos[i - 1] + (x[i] - mean))
        s_neg[i] = max(0, s_neg[i - 1] - (x[i] - mean))

        if s_pos[i] > threshold or s_neg[i] > threshold:
            change_points.append(i)
            s_pos[i] = 0
            s_neg[i] = 0

    return change_points


def detect_anomalies(
    nav_history: list[dict],
    sensitivity: float = 2.5,
    category: str | None = None,
) -> list[Anomaly]:
    """Detect anomalies using MAD-based modified Z-scores, CUSUM, and volatility analysis.

    Methods:
    1. Modified Z-score (MAD) on daily returns — robust to fat tails
    2. CUSUM regime change detection — detects structural breaks
    3. Rolling volatility spikes — identifies sudden risk regime changes
    4. NAV gaps — missing data or suspicious jumps

    Args:
        nav_history: List of {date, nav} dicts.
        sensitivity: Modified Z-score threshold (default 2.5).
        category: Fund category for peer-relative thresholds.

    Returns:
        List of Anomaly objects sorted by date descending.
    """
    dates, navs = _parse_nav_series(nav_history)
    if len(navs) < 60:
        return []

    rets = daily_returns(navs)
    anomalies = []

    # Adjust sensitivity based on category volatility
    cat = (category or "").lower()
    if any(k in cat for k in ("small", "mid", "sectoral", "thematic")):
        sensitivity *= 1.2  # higher threshold for volatile categories
    elif any(k in cat for k in ("debt", "liquid", "overnight")):
        sensitivity *= 0.7  # lower threshold for stable categories

    # --- 1. Abnormal daily returns (Modified Z-score / MAD) ---
    if len(rets) >= 30:
        mod_z = _modified_z_score(rets)
        for i, mz in enumerate(mod_z):
            if abs(mz) >= sensitivity:
                dt = dates[i + 1]
                ret_pct = rets[i] * 100
                severity = "High" if abs(mz) >= 4 else "Medium" if abs(mz) >= 3 else "Low"
                direction = "spike" if mz > 0 else "drop"
                anomalies.append(Anomaly(
                    type="abnormal_return",
                    severity=severity,
                    date=dt.strftime("%Y-%m-%d"),
                    description=f"Abnormal daily {direction}: {ret_pct:+.2f}% (MAD z-score: {mz:.1f})",
                    z_score=round(float(mz), 2),
                ))

    # --- 2. CUSUM regime change detection ---
    if len(rets) >= 60:
        # Standardize returns for CUSUM
        std_rets = (rets - np.mean(rets)) / (np.std(rets, ddof=1) + 1e-10)
        change_points = _cusum_detect(std_rets, threshold=sensitivity * 2)

        for cp in change_points:
            if cp + 1 < len(dates):
                dt = dates[cp + 1]
                # Compare mean before and after change point
                before = np.mean(rets[max(0, cp - 21):cp]) * 252 * 100
                after = np.mean(rets[cp:min(len(rets), cp + 21)]) * 252 * 100
                direction = "improvement" if after > before else "deterioration"

                anomalies.append(Anomaly(
                    type="regime_change",
                    severity="Medium",
                    date=dt.strftime("%Y-%m-%d"),
                    description=(
                        f"Regime {direction}: annualized return shifted from "
                        f"{before:.1f}% to {after:.1f}%"
                    ),
                    z_score=round(float(abs(after - before)) / 10, 2),
                ))

    # --- 3. Volatility regime changes ---
    window = 21
    if len(rets) >= window * 3:
        roll_vol = np.array([
            np.std(rets[i:i + window], ddof=1) * np.sqrt(TRADING_DAYS)
            for i in range(len(rets) - window + 1)
        ])

        # Use MAD-based z-score for volatility too
        vol_mod_z = _modified_z_score(roll_vol)
        for i, vz in enumerate(vol_mod_z):
            if vz >= sensitivity:
                dt_idx = i + window
                if dt_idx < len(dates):
                    dt = dates[dt_idx]
                    anomalies.append(Anomaly(
                        type="volatility_spike",
                        severity="High" if vz >= 4 else "Medium" if vz >= 3 else "Low",
                        date=dt.strftime("%Y-%m-%d"),
                        description=(
                            f"Volatility spike: {roll_vol[i]*100:.1f}% annualized "
                            f"(MAD z-score: {vz:.1f})"
                        ),
                        z_score=round(float(vz), 2),
                    ))

    # --- 4. NAV gaps ---
    for i in range(1, len(dates)):
        day_diff = (dates[i] - dates[i - 1]).days
        if day_diff > 5:
            nav_change = abs(navs[i] / navs[i - 1] - 1) * 100
            if nav_change > 3:
                anomalies.append(Anomaly(
                    type="nav_gap",
                    severity="Medium" if nav_change > 5 else "Low",
                    date=dates[i].strftime("%Y-%m-%d"),
                    description=f"NAV gap: {day_diff} days, {nav_change:.1f}% change",
                    z_score=float(round(nav_change / 3, 2)),
                ))

    # Deduplicate by date (keep highest severity)
    seen_dates: dict[str, Anomaly] = {}
    severity_order = {"High": 3, "Medium": 2, "Low": 1}
    for a in anomalies:
        key = f"{a.date}_{a.type}"
        if key not in seen_dates or severity_order.get(a.severity, 0) > severity_order.get(seen_dates[key].severity, 0):
            seen_dates[key] = a

    result = list(seen_dates.values())
    result.sort(key=lambda a: a.date, reverse=True)
    return result[:25]
