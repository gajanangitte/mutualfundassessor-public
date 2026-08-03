"""Risk metrics calculator for mutual funds using historical NAV data."""

import logging
import os

import numpy as np

logger = logging.getLogger(__name__)

# Dynamic risk-free rate (India 10Y bond proxy)
_DEFAULT_RFR = float(os.environ.get("RISK_FREE_RATE", "0.073"))


def _risk_band_from_volatility(std_deviation) -> str | None:
    """Map annualized volatility (%) to a SEBI Risk-o-meter band."""
    if std_deviation is None:
        return None
    try:
        s = float(std_deviation)
    except (TypeError, ValueError):
        return None
    if s <= 0:
        return None
    if s >= 22:
        return "Very High"
    if s >= 15:
        return "High"
    if s >= 9:
        return "Moderately High"
    if s >= 5:
        return "Moderate"
    if s >= 2.5:
        return "Low to Moderate"
    return "Low"


def derive_risk_label(category: str | None, std_deviation=None) -> str | None:
    """Approximate the SEBI Risk-o-meter band for a fund.

    SEBI Risk-o-meter bands: Low, Low to Moderate, Moderate, Moderately High,
    High, Very High. AMCs assign these primarily by scheme category, so we map
    category first (the authoritative signal) and fall back to realized
    annualized volatility for ambiguous wrappers (index/FoF/ETF) or corrupted
    category strings. Returns ``None`` when nothing usable is available.
    """
    cat = (category or "").lower().strip()

    if cat:
        # Ambiguous wrappers — underlying asset class varies, so trust realized
        # volatility; fall back to equity default (the common case here).
        if any(k in cat for k in ("index", "fof", "fund of fund", "etf")):
            band = _risk_band_from_volatility(std_deviation)
            if band:
                return band
            if "gold" in cat:
                return "High"
            return "Very High"

        # --- Debt (check most specific tokens first) ---
        if "overnight" in cat:
            return "Low"
        if "liquid" in cat or "arbitrage" in cat or "ultra short" in cat:
            return "Low to Moderate"
        if (
            "money market" in cat
            or "low duration" in cat
            or "short duration" in cat
            or "banking and psu" in cat
            or "banking & psu" in cat
            or "corporate bond" in cat
            or "floater" in cat
        ):
            return "Moderate"
        if "credit risk" in cat:
            return "High"
        if (
            "medium to long" in cat
            or "medium duration" in cat
            or "long duration" in cat
            or "dynamic bond" in cat
            or "gilt" in cat
            or "idf" in cat
            or "infrastructure debt" in cat
        ):
            return "Moderately High"

        # --- Hybrid ---
        if "conservative hybrid" in cat or "equity savings" in cat:
            return "Moderately High"
        if "balanced hybrid" in cat:
            return "High"
        if (
            "aggressive hybrid" in cat
            or "balanced advantage" in cat
            or "dynamic asset" in cat
            or "multi asset" in cat
        ):
            return "Very High"

        # --- Equity (all Very High per SEBI, >=65% equity exposure) ---
        equity_kw = (
            "large cap", "large & mid", "large and mid", "mid cap", "small cap",
            "multi cap", "flexi cap", "focused", "value fund", "contra",
            "dividend yield", "elss", "sectoral", "thematic", "equity",
        )
        if any(k in cat for k in equity_kw):
            return "Very High"

        # Solution-oriented schemes are equity-oriented in our universe.
        if "retirement" in cat or "children" in cat or "solution oriented" in cat:
            return "Very High"

        # Generic debt buckets (Income / Bond / Debt).
        if "income" in cat or "debt" in cat or "bond" in cat:
            return "Moderately High"

    # No usable category signal — fall back to volatility.
    return _risk_band_from_volatility(std_deviation)


class RiskCalculator:
    """Calculates risk metrics for mutual funds from historical NAV data."""

    @staticmethod
    def calculate_daily_returns(nav_history: list[dict]) -> list[float]:
        """Convert NAV history to daily returns.

        Args:
            nav_history: List of dicts with 'date' and 'nav' keys,
                         sorted newest first.

        Returns:
            Daily returns as a list of floats (oldest to newest).
        """
        if len(nav_history) < 2:
            return []

        # Reverse to oldest-first for chronological calculation
        navs = []
        for entry in reversed(nav_history):
            try:
                navs.append(float(entry["nav"]))
            except (ValueError, TypeError, KeyError):
                continue
        if len(navs) < 2:
            return []
        returns = []
        for i in range(1, len(navs)):
            if navs[i - 1] == 0:
                returns.append(0.0)
            else:
                returns.append((navs[i] - navs[i - 1]) / navs[i - 1])
        return returns

    @staticmethod
    def calculate_std_deviation(nav_history: list[dict], annualize: bool = True) -> float:
        """Calculate standard deviation of daily returns.

        Args:
            nav_history: List of dicts with 'date' and 'nav' keys.
            annualize: If True, multiply by sqrt(252) for annualized value.

        Returns:
            Standard deviation of returns.
        """
        returns = RiskCalculator.calculate_daily_returns(nav_history)
        if not returns:
            return 0.0

        std = float(np.std(returns, ddof=1))
        if annualize:
            std *= np.sqrt(252)
        return std

    @staticmethod
    def calculate_sharpe_ratio(
        nav_history: list[dict], risk_free_rate: float = _DEFAULT_RFR
    ) -> float:
        """Calculate annualized Sharpe ratio.

        Args:
            nav_history: List of dicts with 'date' and 'nav' keys.
            risk_free_rate: Annual risk-free rate (default 7.0%% Indian 10Y govt bond).

        Returns:
            Sharpe ratio, clamped to [-5, 5] range.
            Values outside this are mathematically possible but practically
            meaningless (e.g., overnight funds with tiny StdDev).
        """
        returns = RiskCalculator.calculate_daily_returns(nav_history)
        if not returns:
            return 0.0

        annualized_return = float(np.mean(returns)) * 252
        annualized_std = float(np.std(returns, ddof=1)) * np.sqrt(252)

        if annualized_std == 0:
            return 0.0

        sharpe = (annualized_return - risk_free_rate) / annualized_std
        return max(-5.0, min(5.0, sharpe))

    @staticmethod
    def calculate_sortino_ratio(
        nav_history: list[dict], risk_free_rate: float = _DEFAULT_RFR
    ) -> float:
        """Calculate annualized Sortino ratio (uses downside deviation only).

        Args:
            nav_history: List of dicts with 'date' and 'nav' keys.
            risk_free_rate: Annual risk-free rate (default 7.0%% Indian 10Y govt bond).

        Returns:
            Sortino ratio.
        """
        returns = RiskCalculator.calculate_daily_returns(nav_history)
        if not returns:
            return 0.0

        returns_arr = np.array(returns)
        daily_rf = risk_free_rate / 252
        # Target downside deviation: RMS of shortfalls below the risk-free
        # target across ALL observations (not the std-dev of the downside subset,
        # which wrongly subtracts the downside mean and understates stable losses).
        downside_diff = np.minimum(0.0, returns_arr - daily_rf)

        if not np.any(downside_diff < 0):
            # No returns below the risk-free rate — cap at a reasonable high value
            annualized_return = float(np.mean(returns)) * 252
            return min(10.0, annualized_return / 0.01) if annualized_return > risk_free_rate else 0.0

        downside_dev = float(np.sqrt(np.mean(downside_diff ** 2))) * np.sqrt(252)
        if downside_dev == 0:
            return 0.0

        annualized_return = float(np.mean(returns)) * 252
        sortino = (annualized_return - risk_free_rate) / downside_dev
        return max(-10.0, min(10.0, sortino))

    @staticmethod
    def calculate_max_drawdown(nav_history: list[dict]) -> float:
        """Calculate maximum peak-to-trough decline as a percentage.

        Args:
            nav_history: List of dicts with 'date' and 'nav' keys,
                         sorted newest first.

        Returns:
            Maximum drawdown as a positive percentage (e.g. 0.25 = 25%% decline).
        """
        if len(nav_history) < 2:
            return 0.0

        # Oldest first for chronological traversal
        navs = np.array([entry["nav"] for entry in reversed(nav_history)], dtype=float)
        peak = navs[0]
        max_dd = 0.0

        for nav in navs[1:]:
            if nav > peak:
                peak = nav
            drawdown = (peak - nav) / peak if peak != 0 else 0.0
            if drawdown > max_dd:
                max_dd = drawdown

        return float(max_dd)

    @staticmethod
    def calculate_beta(
        fund_nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate beta relative to a benchmark.

        Beta = Cov(fund, benchmark) / Var(benchmark).

        Args:
            fund_nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            Beta coefficient.
        """
        fund_returns = RiskCalculator.calculate_daily_returns(fund_nav_history)
        bench_returns = RiskCalculator.calculate_daily_returns(benchmark_nav_history)

        if not fund_returns or not bench_returns:
            return 0.0

        # Align to the shorter series
        length = min(len(fund_returns), len(bench_returns))
        fund_arr = np.array(fund_returns[-length:])
        bench_arr = np.array(bench_returns[-length:])

        bench_var = float(np.var(bench_arr, ddof=1))
        if bench_var == 0:
            return 0.0

        covariance = float(np.cov(fund_arr, bench_arr, ddof=1)[0][1])
        return covariance / bench_var

    @staticmethod
    def calculate_alpha(
        fund_nav_history: list[dict],
        benchmark_nav_history: list[dict],
        risk_free_rate: float = _DEFAULT_RFR,
    ) -> float:
        """Calculate Jensen's Alpha.

        Alpha = Fund_return - [Rf + Beta * (Benchmark_return - Rf)]

        Args:
            fund_nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.
            risk_free_rate: Annual risk-free rate (default 7.0%%).

        Returns:
            Annualized Jensen's Alpha.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(
            fund_nav_history, benchmark_nav_history
        )

        if fund_arr.size == 0 or bench_arr.size == 0:
            return 0.0

        beta = RiskCalculator.calculate_beta(fund_nav_history, benchmark_nav_history)
        # Mean fund and benchmark returns must be measured over the SAME window,
        # otherwise alpha compares a fund's full history against a shorter (or
        # longer) benchmark history and is not a valid excess-return figure.
        annualized_fund = float(np.mean(fund_arr)) * 252
        annualized_bench = float(np.mean(bench_arr)) * 252

        return annualized_fund - (risk_free_rate + beta * (annualized_bench - risk_free_rate))

    @staticmethod
    def _aligned_returns(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return fund and benchmark daily return arrays aligned to the shorter series."""
        fund_returns = RiskCalculator.calculate_daily_returns(nav_history)
        bench_returns = RiskCalculator.calculate_daily_returns(benchmark_nav_history)
        if not fund_returns or not bench_returns:
            return np.array([]), np.array([])
        length = min(len(fund_returns), len(bench_returns))
        return np.array(fund_returns[-length:]), np.array(bench_returns[-length:])

    @staticmethod
    def calculate_tracking_error(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate annualized tracking error (std dev of excess returns).

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            Annualized tracking error.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) < 2:
            return 0.0
        excess = fund_arr - bench_arr
        return float(np.std(excess, ddof=1)) * np.sqrt(252)

    @staticmethod
    def calculate_treynor_ratio(
        nav_history: list[dict],
        benchmark_nav_history: list[dict],
        risk_free_rate: float = _DEFAULT_RFR,
    ) -> float:
        """Calculate Treynor ratio: (annualized fund return - risk_free_rate) / beta.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.
            risk_free_rate: Annual risk-free rate (default 6.5%).

        Returns:
            Treynor ratio.
        """
        fund_arr, _ = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) == 0:
            return 0.0
        beta = RiskCalculator.calculate_beta(nav_history, benchmark_nav_history)
        if beta == 0:
            return 0.0
        annualized_return = float(np.mean(fund_arr)) * 252
        return (annualized_return - risk_free_rate) / beta

    @staticmethod
    def calculate_information_ratio(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate information ratio: (fund return - benchmark return) / tracking error.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            Information ratio.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) == 0:
            return 0.0
        tracking_error = RiskCalculator.calculate_tracking_error(nav_history, benchmark_nav_history)
        if tracking_error == 0:
            return 0.0
        annualized_fund = float(np.mean(fund_arr)) * 252
        annualized_bench = float(np.mean(bench_arr)) * 252
        return (annualized_fund - annualized_bench) / tracking_error

    @staticmethod
    def calculate_r_squared(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate R-squared (correlation coefficient squared) as a percentage.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            R-squared as percentage (0-100). >85 = index-like, <70 = truly active.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) < 2:
            return 0.0
        corr_matrix = np.corrcoef(fund_arr, bench_arr)
        r = corr_matrix[0][1]
        if np.isnan(r):
            logger.debug("Correlation undefined (constant series) for fund, returning 0")
            return 0.0
        return float(r ** 2) * 100

    @staticmethod
    def calculate_upside_capture(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate upside capture ratio.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            Upside capture ratio (%). >100 = outperforms in bull markets.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) == 0:
            return 0.0
        up_mask = bench_arr > 0
        if not np.any(up_mask):
            return 0.0
        bench_up_sum = float(np.sum(bench_arr[up_mask]))
        if bench_up_sum == 0:
            return 0.0
        return float(np.sum(fund_arr[up_mask])) / bench_up_sum * 100

    @staticmethod
    def calculate_downside_capture(
        nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> float:
        """Calculate downside capture ratio.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Benchmark NAV history sorted newest first.

        Returns:
            Downside capture ratio (%). <100 = better downside protection.
        """
        fund_arr, bench_arr = RiskCalculator._aligned_returns(nav_history, benchmark_nav_history)
        if len(fund_arr) == 0:
            return 0.0
        down_mask = bench_arr < 0
        if not np.any(down_mask):
            return 0.0
        bench_down_sum = float(np.sum(bench_arr[down_mask]))
        if bench_down_sum == 0:
            return 0.0
        return float(np.sum(fund_arr[down_mask])) / bench_down_sum * 100

    @staticmethod
    def calculate_all_risk_metrics(
        nav_history: list[dict], benchmark_nav_history: list[dict] | None = None
    ) -> dict:
        """Calculate all available risk metrics.

        Args:
            nav_history: Fund NAV history sorted newest first.
            benchmark_nav_history: Optional benchmark NAV history.

        Returns:
            Dict with keys: std_deviation, sharpe_ratio, sortino_ratio,
            max_drawdown, and optionally beta and alpha.
        """
        metrics: dict = {
            "std_deviation": RiskCalculator.calculate_std_deviation(nav_history),
            "sharpe_ratio": RiskCalculator.calculate_sharpe_ratio(nav_history),
            "sortino_ratio": RiskCalculator.calculate_sortino_ratio(nav_history),
            "max_drawdown": RiskCalculator.calculate_max_drawdown(nav_history),
        }

        if benchmark_nav_history and len(benchmark_nav_history) >= 2:
            metrics["beta"] = RiskCalculator.calculate_beta(nav_history, benchmark_nav_history)
            metrics["alpha"] = RiskCalculator.calculate_alpha(nav_history, benchmark_nav_history)
            metrics["treynor_ratio"] = RiskCalculator.calculate_treynor_ratio(
                nav_history, benchmark_nav_history
            )
            metrics["information_ratio"] = RiskCalculator.calculate_information_ratio(
                nav_history, benchmark_nav_history
            )
            metrics["r_squared"] = RiskCalculator.calculate_r_squared(
                nav_history, benchmark_nav_history
            )
            metrics["tracking_error"] = RiskCalculator.calculate_tracking_error(
                nav_history, benchmark_nav_history
            )
            metrics["upside_capture"] = RiskCalculator.calculate_upside_capture(
                nav_history, benchmark_nav_history
            )
            metrics["downside_capture"] = RiskCalculator.calculate_downside_capture(
                nav_history, benchmark_nav_history
            )

        # Advanced risk metrics (NAV-only, no benchmark needed)
        returns = RiskCalculator.calculate_daily_returns(nav_history)
        if len(returns) >= 30:
            returns_arr = np.array(returns)
            metrics["var_95"] = RiskCalculator._calculate_var(returns_arr, 0.05)
            metrics["var_99"] = RiskCalculator._calculate_var(returns_arr, 0.01)
            metrics["cvar_95"] = RiskCalculator._calculate_cvar(returns_arr, 0.05)
            metrics["cvar_99"] = RiskCalculator._calculate_cvar(returns_arr, 0.01)
            metrics["calmar_ratio"] = RiskCalculator._calculate_calmar(returns_arr, metrics.get("max_drawdown", 0))
            metrics["omega_ratio"] = RiskCalculator._calculate_omega(returns_arr)
            metrics["ulcer_index"] = RiskCalculator._calculate_ulcer_index(nav_history)
            # Tail risk: VaR99/VaR95 — values >1.5 indicate dangerous tail behavior
            if metrics["var_95"] != 0:
                metrics["tail_risk_ratio"] = round(abs(metrics["var_99"]) / abs(metrics["var_95"]), 2)
            else:
                metrics["tail_risk_ratio"] = 0.0

        metrics["risk_level"] = RiskCalculator.classify_risk_level(metrics)
        return metrics

    @staticmethod
    def _calculate_var(returns: np.ndarray, alpha: float) -> float:
        """Historical simulation Value-at-Risk.

        Returns annualized VaR using overlapping multi-day returns for accuracy.
        alpha=0.05 → 95% VaR, alpha=0.01 → 99% VaR.
        """
        # Use 21-day overlapping returns for more realistic annualization
        if len(returns) >= 21:
            monthly_returns = np.array([
                np.prod(1 + returns[i:i+21]) - 1
                for i in range(len(returns) - 20)
            ])
            var_monthly = float(np.percentile(monthly_returns, alpha * 100))
            return round(var_monthly * 12, 4)  # 12 months
        # Fallback for short histories
        var_daily = float(np.percentile(returns, alpha * 100))
        return round(var_daily * np.sqrt(252), 4)

    @staticmethod
    def _calculate_cvar(returns: np.ndarray, alpha: float) -> float:
        """Conditional VaR (Expected Shortfall).

        Average loss when VaR is exceeded. Uses 21-day overlapping returns
        consistent with _calculate_var for scale compatibility.
        """
        if len(returns) >= 21:
            monthly_returns = np.array([
                np.prod(1 + returns[i:i+21]) - 1
                for i in range(len(returns) - 20)
            ])
            cutoff = np.percentile(monthly_returns, alpha * 100)
            tail_losses = monthly_returns[monthly_returns <= cutoff]
            if len(tail_losses) == 0:
                return 0.0
            return round(float(np.mean(tail_losses)) * 12, 4)
        # Fallback for short histories
        cutoff = np.percentile(returns, alpha * 100)
        tail_losses = returns[returns <= cutoff]
        if len(tail_losses) == 0:
            return 0.0
        return round(float(np.mean(tail_losses)) * np.sqrt(252), 4)

    @staticmethod
    def _calculate_calmar(returns: np.ndarray, max_drawdown: float) -> float:
        """Calmar Ratio = Annualized Return / Max Drawdown.

        Crucial for drawdown-sensitive investors.
        """
        if max_drawdown == 0:
            return 0.0
        annualized = float(np.mean(returns)) * 252
        return round(annualized / max_drawdown, 4)

    @staticmethod
    def _calculate_omega(returns: np.ndarray, threshold: float = 0.0) -> float:
        """Omega Ratio = Sum of gains above threshold / Sum of losses below threshold.

        A ratio > 1.0 means gains exceed losses at the given threshold.
        """
        gains = returns[returns > threshold] - threshold
        losses = threshold - returns[returns < threshold]
        sum_losses = float(np.sum(losses))
        if sum_losses == 0:
            return min(10.0, float(np.sum(gains)) / 0.001)  # cap instead of magic 99
        return round(float(np.sum(gains)) / sum_losses, 4)

    @staticmethod
    def _calculate_ulcer_index(nav_history: list[dict]) -> float:
        """Ulcer Index — duration-weighted drawdown measure.

        Captures both depth and duration of drawdowns.
        Lower is better (0 = no drawdowns).
        """
        if len(nav_history) < 2:
            return 0.0

        navs = np.array([entry["nav"] for entry in reversed(nav_history)], dtype=float)
        peak = navs[0]
        dd_sq_sum = 0.0

        for nav in navs:
            if nav > peak:
                peak = nav
            dd_pct = ((peak - nav) / peak * 100) if peak > 0 else 0.0
            dd_sq_sum += dd_pct ** 2

        return round(float(np.sqrt(dd_sq_sum / len(navs))), 4)

    @staticmethod
    def classify_risk_level(metrics: dict) -> str:
        """Classify overall risk as Low, Medium, or High.

        Uses std_deviation, max_drawdown, and beta (if available).

        Args:
            metrics: Dict containing risk metric values.

        Returns:
            'Low', 'Medium', or 'High'.
        """
        score = 0

        std = metrics.get("std_deviation", 0)
        if std > 0.25:
            score += 2
        elif std > 0.15:
            score += 1

        mdd = metrics.get("max_drawdown", 0)
        if mdd > 0.30:
            score += 2
        elif mdd > 0.15:
            score += 1

        beta = metrics.get("beta")
        if beta is not None:
            if beta > 1.2:
                score += 2
            elif beta > 0.8:
                score += 1

        if beta is not None:
            if score >= 4:
                return "High"
            elif score >= 2:
                return "Medium"
            return "Low"
        else:
            if score >= 3:
                return "High"
            elif score >= 1:
                return "Medium"
            return "Low"


def calculate_drawdown_recovery(nav_history: list[dict]) -> list[dict]:
    """Track each drawdown >5% and its recovery time."""
    navs_raw = [float(n.get("nav", 0)) for n in nav_history if n.get("nav")]
    dates_raw = [n.get("date", "") for n in nav_history if n.get("nav")]
    if len(navs_raw) < 30:
        return []

    # Ensure oldest-first order (accumulate requires chronological order)
    # If first NAV date > last NAV date, data is newest-first — reverse it
    try:
        from datetime import datetime as _dt
        first_d = _dt.strptime(dates_raw[0], "%d-%m-%Y")
        last_d = _dt.strptime(dates_raw[-1], "%d-%m-%Y")
        if first_d > last_d:
            navs_raw = navs_raw[::-1]
            dates_raw = dates_raw[::-1]
    except (ValueError, IndexError):
        pass

    arr = np.array(navs_raw)
    running_max = np.maximum.accumulate(arr)
    drawdowns = (arr - running_max) / running_max * 100

    events = []
    in_drawdown = False
    start_idx = 0
    max_dd = 0

    for i, dd in enumerate(drawdowns):
        if dd < -5 and not in_drawdown:
            in_drawdown = True
            start_idx = i
            max_dd = dd
        elif in_drawdown:
            max_dd = min(max_dd, dd)
            if dd >= -0.5:  # Recovered (within 0.5% of peak)
                recovery_days = i - start_idx
                events.append({
                    "start_date": dates_raw[start_idx] if start_idx < len(dates_raw) else "",
                    "recovery_date": dates_raw[i] if i < len(dates_raw) else "",
                    "max_drawdown_pct": round(float(max_dd), 1),
                    "recovery_days": recovery_days,
                    "recovery_months": round(recovery_days / 30, 1),
                })
                in_drawdown = False

    # If still in drawdown
    if in_drawdown:
        events.append({
            "start_date": dates_raw[start_idx] if start_idx < len(dates_raw) else "",
            "recovery_date": None,
            "max_drawdown_pct": round(float(max_dd), 1),
            "recovery_days": len(navs_raw) - start_idx,
            "recovery_months": round((len(navs_raw) - start_idx) / 30, 1),
            "still_recovering": True,
        })

    return events
