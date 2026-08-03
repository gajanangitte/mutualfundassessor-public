"""ML-based risk classification using NAV-derived features."""

from dataclasses import dataclass

import numpy as np

from .features import extract_features, _parse_nav_series, daily_returns, TRADING_DAYS


@dataclass
class RiskProfile:
    """Complete risk profile computed from NAV history."""
    classification: str  # "Low", "Medium", "High", "Very High"
    risk_score: float  # 0-100 (higher = riskier)
    volatility_regime: str  # "Low Vol", "Normal", "High Vol", "Extreme"
    tail_risk: str  # "Low", "Moderate", "Elevated", "High"
    drawdown_risk: str  # "Minimal", "Moderate", "Significant", "Severe"
    var_95: float | None  # Daily Value-at-Risk (95%)
    cvar_95: float | None  # Conditional VaR (95%)
    max_drawdown_pct: float | None
    recovery_days_avg: float | None
    metrics: dict


def classify_risk(nav_history: list[dict]) -> RiskProfile:
    """Classify fund risk using multiple NAV-derived features.

    Uses a weighted scoring system across 5 risk dimensions:
    1. Volatility level and regime
    2. Tail risk (VaR, CVaR, skewness, kurtosis)
    3. Drawdown severity and frequency
    4. Recovery speed
    5. Downside deviation

    Returns a RiskProfile with classification and detailed breakdown.
    """
    features = extract_features(nav_history)
    dates, navs = _parse_nav_series(nav_history)
    rets = daily_returns(navs)

    if len(rets) < 30:
        return RiskProfile(
            classification="Insufficient Data",
            risk_score=50.0,
            volatility_regime="Unknown",
            tail_risk="Unknown",
            drawdown_risk="Unknown",
            var_95=None,
            cvar_95=None,
            max_drawdown_pct=None,
            recovery_days_avg=None,
            metrics=features,
        )

    risk_score = 0.0

    # --- 1. Volatility dimension (0-25 points) ---
    ann_vol = features.get("annualized_volatility") or 0
    if ann_vol > 30:
        vol_score = 25
        vol_regime = "Extreme"
    elif ann_vol > 22:
        vol_score = 20
        vol_regime = "High Vol"
    elif ann_vol > 15:
        vol_score = 12
        vol_regime = "Normal"
    elif ann_vol > 8:
        vol_score = 6
        vol_regime = "Low Vol"
    else:
        vol_score = 2
        vol_regime = "Low Vol"

    # Penalize increasing volatility trend
    vol_trend = features.get("vol_trend")
    if vol_trend is not None and vol_trend > 0:
        vol_score += min(5, vol_trend * 2)

    risk_score += vol_score

    # --- 2. Tail risk dimension (0-25 points) ---
    var_95 = features.get("var_95_daily")
    cvar_95 = features.get("cvar_95_daily")
    skewness = features.get("skewness")
    excess_kurt = features.get("excess_kurtosis")

    tail_score = 0
    if var_95 is not None:
        if var_95 < -3:
            tail_score += 12
        elif var_95 < -2:
            tail_score += 8
        elif var_95 < -1:
            tail_score += 4
        else:
            tail_score += 1

    if cvar_95 is not None and var_95 is not None:
        # CVaR much worse than VaR indicates fat tails
        ratio = abs(cvar_95 / var_95) if var_95 != 0 else 1
        if ratio > 2:
            tail_score += 5
        elif ratio > 1.5:
            tail_score += 3

    if skewness is not None and skewness < -0.5:
        tail_score += min(4, abs(skewness) * 2)

    if excess_kurt is not None and excess_kurt > 3:
        tail_score += min(4, excess_kurt)

    tail_score = min(25, tail_score)
    risk_score += tail_score

    if tail_score >= 18:
        tail_label = "High"
    elif tail_score >= 12:
        tail_label = "Elevated"
    elif tail_score >= 6:
        tail_label = "Moderate"
    else:
        tail_label = "Low"

    # --- 3. Drawdown dimension (0-25 points) ---
    max_dd = features.get("max_drawdown_pct") or 0
    dd_freq = features.get("drawdown_frequency_pa", 0)

    dd_score = 0
    if max_dd < -40:
        dd_score += 15
    elif max_dd < -25:
        dd_score += 10
    elif max_dd < -15:
        dd_score += 6
    elif max_dd < -8:
        dd_score += 3
    else:
        dd_score += 1

    dd_score += min(10, dd_freq * 3)
    dd_score = min(25, dd_score)
    risk_score += dd_score

    if dd_score >= 18:
        dd_label = "Severe"
    elif dd_score >= 12:
        dd_label = "Significant"
    elif dd_score >= 6:
        dd_label = "Moderate"
    else:
        dd_label = "Minimal"

    # --- 4. Recovery analysis (0-15 points) ---
    recovery_days = _compute_recovery_days(navs)
    avg_recovery = float(np.mean(recovery_days)) if recovery_days else None

    rec_score = 0
    if avg_recovery is not None:
        if avg_recovery > 120:
            rec_score = 15
        elif avg_recovery > 60:
            rec_score = 10
        elif avg_recovery > 30:
            rec_score = 5
        else:
            rec_score = 2
    risk_score += rec_score

    # --- 5. Downside consistency (0-10 points) ---
    neg_days = features.get("positive_day_ratio")
    if neg_days is not None:
        neg_pct = 1 - neg_days
        if neg_pct > 0.55:
            risk_score += 10
        elif neg_pct > 0.50:
            risk_score += 6
        elif neg_pct > 0.45:
            risk_score += 3
        else:
            risk_score += 1

    risk_score = min(100, max(0, risk_score))

    # Classification
    if risk_score >= 70:
        classification = "Very High"
    elif risk_score >= 50:
        classification = "High"
    elif risk_score >= 30:
        classification = "Medium"
    else:
        classification = "Low"

    return RiskProfile(
        classification=classification,
        risk_score=round(risk_score, 1),
        volatility_regime=vol_regime,
        tail_risk=tail_label,
        drawdown_risk=dd_label,
        var_95=features.get("var_95_daily"),
        cvar_95=features.get("cvar_95_daily"),
        max_drawdown_pct=features.get("max_drawdown_pct"),
        recovery_days_avg=round(avg_recovery, 0) if avg_recovery else None,
        metrics=features,
    )


def _compute_recovery_days(navs: np.ndarray, threshold: float = 0.05) -> list[float]:
    """Find recovery times from drawdowns exceeding threshold."""
    if len(navs) < 20:
        return []

    peak = navs[0]
    in_dd = False
    dd_start = 0
    recoveries = []

    for i in range(1, len(navs)):
        if navs[i] > peak:
            if in_dd:
                recoveries.append(i - dd_start)
                in_dd = False
            peak = navs[i]
        elif (peak - navs[i]) / peak >= threshold and not in_dd:
            in_dd = True
            dd_start = i

    return recoveries
