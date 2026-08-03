"""Performance metrics calculator for mutual fund NAV data."""

from datetime import datetime, timedelta
from typing import Optional

import numpy as np
from scipy.optimize import brentq


class PerformanceCalculator:
    """Calculates performance metrics for mutual funds using historical NAV data."""

    DATE_FORMAT = "%d-%m-%Y"

    @staticmethod
    def calculate_cagr(start_value: float, end_value: float, years: float) -> float:
        """Calculate Compound Annual Growth Rate.

        Args:
            start_value: Initial investment value.
            end_value: Final investment value.
            years: Number of years.

        Returns:
            CAGR as a decimal (e.g., 0.12 for 12%).
        """
        if start_value <= 0 or end_value <= 0 or years <= 0:
            return 0.0
        return (end_value / start_value) ** (1 / years) - 1

    @classmethod
    def calculate_returns(cls, nav_history: list[dict]) -> dict:
        """Calculate 1Y, 3Y, 5Y, and 10Y CAGR returns from NAV history.

        Args:
            nav_history: List of {date: "DD-MM-YYYY", nav: float} dicts,
                         sorted newest first.

        Returns:
            Dict with keys return_1y, return_3y, return_5y, return_10y.
            Values are None when insufficient data exists for a period.
        """
        if not nav_history:
            return {
                "return_1y": None,
                "return_3y": None,
                "return_5y": None,
                "return_10y": None,
            }

        parsed = cls._parse_nav_history(nav_history)
        if not parsed:
            return {
                "return_1y": None,
                "return_3y": None,
                "return_5y": None,
                "return_10y": None,
            }

        latest_date, latest_nav = parsed[0]
        results: dict[str, Optional[float]] = {}

        for label, years in [
            ("return_1y", 1),
            ("return_3y", 3),
            ("return_5y", 5),
            ("return_10y", 10),
        ]:
            target_date = latest_date - timedelta(days=years * 365)
            past_nav = cls._find_closest_nav(parsed, target_date)
            if past_nav is not None:
                results[label] = cls.calculate_cagr(past_nav, latest_nav, years)
            else:
                results[label] = None

        return results

    @classmethod
    def calculate_rolling_returns(
        cls,
        nav_history: list[dict],
        period_years: int = 1,
        window_months: int = 1,
    ) -> list[dict]:
        """Calculate rolling returns over a specified period.

        Args:
            nav_history: List of {date: "DD-MM-YYYY", nav: float} dicts,
                         sorted newest first.
            period_years: The return period in years (e.g., 1 for 1-year rolling).
            window_months: Step size in months between each rolling calculation.

        Returns:
            List of {date: str, return_pct: float} dicts.
        """
        if not nav_history:
            return []

        parsed = cls._parse_nav_history(nav_history)
        if len(parsed) < 2:
            return []

        # Sort oldest first for chronological iteration
        parsed_asc = list(reversed(parsed))
        earliest_date = parsed_asc[0][0]
        latest_date = parsed_asc[-1][0]
        period_delta = timedelta(days=period_years * 365)

        results = []
        current_date = earliest_date + period_delta

        while current_date <= latest_date:
            end_nav = cls._find_closest_nav(parsed, current_date)
            start_date = current_date - period_delta
            start_nav = cls._find_closest_nav(parsed, start_date)

            if start_nav is not None and end_nav is not None and start_nav > 0:
                cagr = cls.calculate_cagr(start_nav, end_nav, period_years)
                results.append({
                    "date": current_date.strftime(cls.DATE_FORMAT),
                    "return_pct": cagr,
                })

            current_date += timedelta(days=window_months * 30)

        return results

    @classmethod
    def calculate_sip_returns(
        cls,
        nav_history: list[dict],
        monthly_amount: float = 10000,
    ) -> dict:
        """Simulate SIP (Systematic Investment Plan) returns.

        Args:
            nav_history: List of {date: "DD-MM-YYYY", nav: float} dicts,
                         sorted newest first.
            monthly_amount: Monthly SIP investment amount.

        Returns:
            Dict with total_invested, current_value, xirr, absolute_return_pct.
        """
        if not nav_history:
            return {
                "total_invested": 0,
                "current_value": 0,
                "xirr": 0.0,
                "absolute_return_pct": 0.0,
            }

        parsed = cls._parse_nav_history(nav_history)
        # Sort oldest first
        parsed_asc = list(reversed(parsed))

        latest_date, latest_nav = parsed[0]
        earliest_date = parsed_asc[0][0]

        # Build monthly SIP dates (first of each month)
        total_units = 0.0
        total_invested = 0.0
        cashflows: list[tuple[datetime, float]] = []

        current = datetime(earliest_date.year, earliest_date.month, 1)
        end = datetime(latest_date.year, latest_date.month, 1)

        while current <= end:
            nav_at_date = cls._find_closest_nav(parsed, current)
            if nav_at_date is not None and nav_at_date > 0:
                units = monthly_amount / nav_at_date
                total_units += units
                total_invested += monthly_amount
                cashflows.append((current, -monthly_amount))

            # Advance by one month
            if current.month == 12:
                current = datetime(current.year + 1, 1, 1)
            else:
                current = datetime(current.year, current.month + 1, 1)

        current_value = total_units * latest_nav

        # Add final redemption cashflow
        cashflows.append((latest_date, current_value))

        xirr = cls.calculate_xirr(cashflows)
        absolute_return_pct = (
            ((current_value - total_invested) / total_invested) if total_invested > 0 else 0.0
        )

        return {
            "total_invested": round(total_invested, 2),
            "current_value": round(current_value, 2),
            "xirr": xirr,
            "absolute_return_pct": round(absolute_return_pct, 4),
        }

    @staticmethod
    def calculate_xirr(cashflows: list[tuple[datetime, float]]) -> float:
        """Calculate XIRR (Extended Internal Rate of Return).

        Args:
            cashflows: List of (date, amount) tuples. Negative amounts are
                       investments, positive amounts are redemptions.

        Returns:
            XIRR as a decimal (e.g., 0.12 for 12%).
        """
        if len(cashflows) < 2:
            return 0.0

        dates = [cf[0] for cf in cashflows]
        amounts = [cf[1] for cf in cashflows]
        base_date = min(dates)
        # Year fractions from the earliest date
        years = np.array([(d - base_date).days / 365.0 for d in dates])
        amounts_arr = np.array(amounts)

        def npv(rate: float) -> float:
            return float(np.sum(amounts_arr / (1 + rate) ** years))

        try:
            return float(brentq(npv, -0.99, 10.0, xtol=1e-6, maxiter=1000))
        except (ValueError, RuntimeError):
            return 0.0

    @staticmethod
    def calculate_benchmark_comparison(
        fund_returns: dict,
        benchmark_returns: dict,
    ) -> dict:
        """Compare fund returns against benchmark returns.

        Args:
            fund_returns: Dict of period returns (e.g., {return_1y: 0.12, ...}).
            benchmark_returns: Dict of benchmark returns with the same keys.

        Returns:
            Dict with excess returns for each period present in both inputs.
        """
        result = {}
        for key in fund_returns:
            fund_val = fund_returns.get(key)
            bench_val = benchmark_returns.get(key)
            if fund_val is not None and bench_val is not None:
                result[key] = round(fund_val - bench_val, 6)
            else:
                result[key] = None
        return result

    @classmethod
    def calculate_win_rate(
        cls, nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> dict:
        """Calculate what percentage of months the fund beat the benchmark.

        Args:
            nav_history: Fund NAV history (list of {date, nav} dicts).
            benchmark_nav_history: Benchmark NAV history (same format).

        Returns:
            Dict with win_rate_pct, total_months, winning_months, losing_months.
        """
        fund_monthly = cls._to_monthly_returns(nav_history)
        bench_monthly = cls._to_monthly_returns(benchmark_nav_history)

        if not fund_monthly or not bench_monthly:
            return {
                "win_rate_pct": 0.0,
                "total_months": 0,
                "winning_months": 0,
                "losing_months": 0,
            }

        common_months = sorted(set(fund_monthly) & set(bench_monthly))
        if not common_months:
            return {
                "win_rate_pct": 0.0,
                "total_months": 0,
                "winning_months": 0,
                "losing_months": 0,
            }

        winning = sum(
            1 for m in common_months if fund_monthly[m] > bench_monthly[m]
        )
        total = len(common_months)
        losing = total - winning

        return {
            "win_rate_pct": round(winning / total * 100, 2),
            "total_months": total,
            "winning_months": winning,
            "losing_months": losing,
        }

    @classmethod
    def calculate_up_down_market_performance(
        cls, nav_history: list[dict], benchmark_nav_history: list[dict]
    ) -> dict:
        """Analyse fund performance in up-market vs down-market months.

        Up-market months are those where the benchmark return is positive;
        down-market months are those where it is negative.

        Args:
            nav_history: Fund NAV history.
            benchmark_nav_history: Benchmark NAV history.

        Returns:
            Dict with average returns and outperformance in both regimes.
        """
        fund_monthly = cls._to_monthly_returns(nav_history)
        bench_monthly = cls._to_monthly_returns(benchmark_nav_history)
        empty = {
            "up_market_avg_return": 0.0,
            "down_market_avg_return": 0.0,
            "up_market_months": 0,
            "down_market_months": 0,
            "up_market_outperformance": 0.0,
            "down_market_outperformance": 0.0,
        }

        if not fund_monthly or not bench_monthly:
            return empty

        common_months = sorted(set(fund_monthly) & set(bench_monthly))
        if not common_months:
            return empty

        up_fund, up_bench, down_fund, down_bench = [], [], [], []
        for m in common_months:
            if bench_monthly[m] >= 0:
                up_fund.append(fund_monthly[m])
                up_bench.append(bench_monthly[m])
            else:
                down_fund.append(fund_monthly[m])
                down_bench.append(bench_monthly[m])

        up_fund_avg = float(np.mean(up_fund)) if up_fund else 0.0
        up_bench_avg = float(np.mean(up_bench)) if up_bench else 0.0
        down_fund_avg = float(np.mean(down_fund)) if down_fund else 0.0
        down_bench_avg = float(np.mean(down_bench)) if down_bench else 0.0

        return {
            "up_market_avg_return": round(up_fund_avg, 6),
            "down_market_avg_return": round(down_fund_avg, 6),
            "up_market_months": len(up_fund),
            "down_market_months": len(down_fund),
            "up_market_outperformance": round(up_fund_avg - up_bench_avg, 6),
            "down_market_outperformance": round(down_fund_avg - down_bench_avg, 6),
        }

    @classmethod
    def calculate_recovery_speed(cls, nav_history: list[dict]) -> dict:
        """Measure how quickly the fund recovers from drawdowns exceeding 5%.

        Args:
            nav_history: Fund NAV history.

        Returns:
            Dict with avg/max/fastest recovery days, number of drawdowns,
            and a list of individual recovery records.
        """
        parsed = cls._parse_nav_history(nav_history)
        empty = {
            "avg_recovery_days": 0,
            "max_recovery_days": 0,
            "num_drawdowns": 0,
            "fastest_recovery_days": 0,
            "recoveries": [],
        }

        if len(parsed) < 2:
            return empty

        # Chronological order
        series = list(reversed(parsed))
        navs = np.array([n for _, n in series])
        dates = [d for d, _ in series]

        peak = navs[0]
        peak_idx = 0
        in_drawdown = False
        trough = peak
        trough_idx = 0
        recoveries: list[dict] = []

        for i in range(1, len(navs)):
            if navs[i] > peak:
                if in_drawdown:
                    # Recovered
                    drawdown_pct = (trough - peak) / peak
                    if abs(drawdown_pct) > 0.05:
                        recoveries.append({
                            "start_date": dates[peak_idx].strftime(cls.DATE_FORMAT),
                            "trough_date": dates[trough_idx].strftime(cls.DATE_FORMAT),
                            "recovery_date": dates[i].strftime(cls.DATE_FORMAT),
                            "drawdown_pct": float(round(drawdown_pct, 6)),
                            "days_to_recover": (dates[i] - dates[peak_idx]).days,
                        })
                    in_drawdown = False
                peak = navs[i]
                peak_idx = i
                trough = navs[i]
                trough_idx = i
            elif navs[i] < trough:
                trough = navs[i]
                trough_idx = i
                if (trough - peak) / peak < -0.05:
                    in_drawdown = True
            elif navs[i] >= peak and in_drawdown:
                # Exactly recovered to peak
                drawdown_pct = (trough - peak) / peak
                recoveries.append({
                    "start_date": dates[peak_idx].strftime(cls.DATE_FORMAT),
                    "trough_date": dates[trough_idx].strftime(cls.DATE_FORMAT),
                    "recovery_date": dates[i].strftime(cls.DATE_FORMAT),
                    "drawdown_pct": float(round(drawdown_pct, 6)),
                    "days_to_recover": (dates[i] - dates[peak_idx]).days,
                })
                in_drawdown = False
                peak = navs[i]
                peak_idx = i
                trough = navs[i]
                trough_idx = i

        if not recoveries:
            return empty

        days_list = [r["days_to_recover"] for r in recoveries]
        return {
            "avg_recovery_days": int(np.mean(days_list)),
            "max_recovery_days": int(np.max(days_list)),
            "num_drawdowns": len(recoveries),
            "fastest_recovery_days": int(np.min(days_list)),
            "recoveries": recoveries,
        }

    @classmethod
    def calculate_return_consistency(
        cls, nav_history: list[dict], period_years: int = 1
    ) -> dict:
        """Measure the consistency of rolling returns over a given period.

        Args:
            nav_history: Fund NAV history.
            period_years: Rolling-return window in years (default 1).

        Returns:
            Dict with avg, std, min, max rolling return, a consistency score
            (0-10), and the percentage of negative rolling periods.
        """
        empty = {
            "avg_rolling_return": 0.0,
            "std_of_rolling_returns": 0.0,
            "consistency_score": 0.0,
            "min_rolling_return": 0.0,
            "max_rolling_return": 0.0,
            "negative_periods_pct": 0.0,
        }

        parsed = cls._parse_nav_history(nav_history)
        if len(parsed) < 2:
            return empty

        # Chronological
        series = list(reversed(parsed))
        period_days = period_years * 252  # trading days approximation

        if len(series) <= period_days:
            return empty

        navs = np.array([n for _, n in series])
        rolling_returns = []
        for i in range(period_days, len(navs)):
            start_nav = navs[i - period_days]
            end_nav = navs[i]
            if start_nav > 0:
                cagr = cls.calculate_cagr(start_nav, end_nav, period_years)
                rolling_returns.append(cagr)

        if not rolling_returns:
            return empty

        arr = np.array(rolling_returns)
        std = float(np.std(arr))
        # Consistency score: lower std → higher score, capped at 10
        # Use an exponential decay: score = 10 * exp(-20 * std)
        consistency_score = float(min(10.0, round(10.0 * np.exp(-20.0 * std), 2)))
        neg_pct = float(np.sum(arr < 0) / len(arr) * 100)

        return {
            "avg_rolling_return": round(float(np.mean(arr)), 6),
            "std_of_rolling_returns": round(std, 6),
            "consistency_score": consistency_score,
            "min_rolling_return": round(float(np.min(arr)), 6),
            "max_rolling_return": round(float(np.max(arr)), 6),
            "negative_periods_pct": round(neg_pct, 2),
        }

    @classmethod
    def calculate_volatility_trend(
        cls, nav_history: list[dict], window_days: int = 63
    ) -> list[dict]:
        """Compute rolling annualised volatility over time.

        Args:
            nav_history: Fund NAV history.
            window_days: Rolling window in trading days (default 63 ≈ 3 months).

        Returns:
            List of {date, volatility, assessment} dicts.
        """
        parsed = cls._parse_nav_history(nav_history)
        if len(parsed) < window_days + 1:
            return []

        # Chronological
        series = list(reversed(parsed))
        navs = np.array([n for _, n in series])
        dates = [d for d, _ in series]

        # Daily log returns
        log_returns = np.diff(np.log(navs))

        results = []
        for i in range(window_days - 1, len(log_returns)):
            window = log_returns[i - window_days + 1 : i + 1]
            vol = float(np.std(window) * np.sqrt(252))
            results.append({
                "date": dates[i + 1].strftime(cls.DATE_FORMAT),
                "volatility": round(vol, 6),
            })

        # Assess overall trend using linear regression on volatility values
        if len(results) >= 2:
            vols = np.array([r["volatility"] for r in results])
            x = np.arange(len(vols), dtype=float)
            slope = float(np.polyfit(x, vols, 1)[0])
            # Normalise slope relative to mean volatility
            mean_vol = float(np.mean(vols))
            if mean_vol > 0:
                rel_slope = slope / mean_vol
            else:
                rel_slope = 0.0
            if rel_slope > 0.001:
                assessment = "Increasing"
            elif rel_slope < -0.001:
                assessment = "Decreasing"
            else:
                assessment = "Stable"
        else:
            assessment = "Stable"

        for r in results:
            r["assessment"] = assessment

        return results

    # ---- internal helpers ----

    @classmethod
    def _parse_nav_history(
        cls, nav_history: list[dict]
    ) -> list[tuple[datetime, float]]:
        """Parse raw nav_history dicts into sorted (date, nav) tuples (newest first)."""
        parsed = []
        for entry in nav_history:
            try:
                d = datetime.strptime(entry["date"], cls.DATE_FORMAT)
                n = float(entry["nav"])
                parsed.append((d, n))
            except (KeyError, ValueError, TypeError):
                continue
        parsed.sort(key=lambda x: x[0], reverse=True)
        return parsed

    @staticmethod
    def _find_closest_nav(
        parsed: list[tuple[datetime, float]],
        target_date: datetime,
        max_days: int = 15,
    ) -> Optional[float]:
        """Find the NAV closest to target_date within max_days tolerance.

        Args:
            parsed: Sorted (newest first) list of (date, nav) tuples.
            target_date: The date to look up.
            max_days: Maximum allowed gap in days.

        Returns:
            The NAV value of the closest date, or None if nothing is within range.
        """
        best_nav = None
        best_gap = max_days + 1
        for d, n in parsed:
            gap = abs((d - target_date).days)
            if gap < best_gap:
                best_gap = gap
                best_nav = n
        return best_nav if best_gap <= max_days else None

    @classmethod
    def _to_monthly_returns(
        cls, nav_history: list[dict]
    ) -> dict[tuple[int, int], float]:
        """Convert daily NAV history to monthly returns.

        Returns:
            Dict mapping (year, month) to the month's decimal return.
        """
        parsed = cls._parse_nav_history(nav_history)
        if len(parsed) < 2:
            return {}

        # Chronological order
        series = list(reversed(parsed))

        # Group by (year, month), keep last NAV of each month
        month_end: dict[tuple[int, int], float] = {}
        for d, n in series:
            month_end[(d.year, d.month)] = n

        sorted_months = sorted(month_end)
        if len(sorted_months) < 2:
            return {}

        monthly_returns: dict[tuple[int, int], float] = {}
        for i in range(1, len(sorted_months)):
            prev_nav = month_end[sorted_months[i - 1]]
            cur_nav = month_end[sorted_months[i]]
            if prev_nav > 0:
                monthly_returns[sorted_months[i]] = (cur_nav - prev_nav) / prev_nav
        return monthly_returns
