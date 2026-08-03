"""Benchmark NAV data integration for proper alpha/beta/IR computation.

Maps mutual fund categories to appropriate benchmark indices and provides
benchmark return data for relative performance analysis.
"""

from datetime import datetime, timedelta
import numpy as np

# Category -> Benchmark mapping for Indian mutual funds
CATEGORY_BENCHMARK_MAP: dict[str, str] = {
    # Equity - Large Cap
    "large cap": "nifty_50",
    "large cap fund": "nifty_50",
    "bluechip": "nifty_50",
    # Equity - Large & Mid
    "large & mid cap": "nifty_largemidcap_250",
    "large and mid cap": "nifty_largemidcap_250",
    # Equity - Mid Cap
    "mid cap": "nifty_midcap_150",
    "mid cap fund": "nifty_midcap_150",
    "midcap": "nifty_midcap_150",
    # Equity - Small Cap
    "small cap": "nifty_smallcap_250",
    "small cap fund": "nifty_smallcap_250",
    "smallcap": "nifty_smallcap_250",
    # Multi/Flexi Cap
    "multi cap": "nifty_500",
    "flexi cap": "nifty_500",
    "multi cap fund": "nifty_500",
    "flexi cap fund": "nifty_500",
    # Index
    "index": "nifty_50",
    "index fund": "nifty_50",
    "index funds": "nifty_50",
    # ELSS
    "elss": "nifty_500",
    "tax saving": "nifty_500",
    # Sectoral/Thematic
    "sectoral": "nifty_500",
    "thematic": "nifty_500",
    "pharma": "nifty_500",
    "banking": "nifty_500",
    "technology": "nifty_500",
    "infrastructure": "nifty_500",
    "it": "nifty_500",
    # Hybrid
    "hybrid": "nifty_50",
    "balanced": "nifty_50",
    "aggressive hybrid": "nifty_50",
    "balanced advantage": "nifty_50",
    "conservative hybrid": "crisil_composite_bond",
    "equity savings": "nifty_50",
    "dynamic asset allocation": "nifty_50",
    "multi asset": "nifty_50",
    # Debt
    "debt": "crisil_composite_bond",
    "liquid": "crisil_liquid",
    "overnight": "crisil_liquid",
    "ultra short": "crisil_composite_bond",
    "short duration": "crisil_composite_bond",
    "medium duration": "crisil_composite_bond",
    "long duration": "crisil_composite_bond",
    "corporate bond": "crisil_composite_bond",
    "credit risk": "crisil_composite_bond",
    "banking & psu": "crisil_composite_bond",
    "gilt": "crisil_composite_bond",
    "money market": "crisil_liquid",
    "fixed income": "crisil_composite_bond",
    # International
    "international": "nifty_500",
    "global": "nifty_500",
    "overseas": "nifty_500",
    "us equity": "nifty_500",
    "foreign": "nifty_500",
    # Commodity
    "gold": "nifty_50",
    "commodities": "nifty_50",
    "commodity": "nifty_50",
    "silver": "nifty_50",
}

# Historical annualized returns for benchmarks (long-term averages)
# Used as fallback when live data isn't available
BENCHMARK_LONG_TERM_RETURNS: dict[str, dict[str, float]] = {
    "nifty_50": {
        "return_1y": 0.13, "return_3y": 0.15, "return_5y": 0.14,
        "return_10y": 0.13, "volatility": 0.15,
    },
    "nifty_midcap_150": {
        "return_1y": 0.18, "return_3y": 0.20, "return_5y": 0.17,
        "return_10y": 0.16, "volatility": 0.20,
    },
    "nifty_smallcap_250": {
        "return_1y": 0.22, "return_3y": 0.22, "return_5y": 0.18,
        "return_10y": 0.17, "volatility": 0.26,
    },
    "nifty_500": {
        "return_1y": 0.14, "return_3y": 0.16, "return_5y": 0.15,
        "return_10y": 0.14, "volatility": 0.16,
    },
    "nifty_largemidcap_250": {
        "return_1y": 0.16, "return_3y": 0.18, "return_5y": 0.16,
        "return_10y": 0.15, "volatility": 0.18,
    },
    "crisil_composite_bond": {
        "return_1y": 0.07, "return_3y": 0.07, "return_5y": 0.07,
        "return_10y": 0.08, "volatility": 0.04,
    },
    "crisil_liquid": {
        "return_1y": 0.06, "return_3y": 0.06, "return_5y": 0.06,
        "return_10y": 0.07, "volatility": 0.01,
    },
}

# Historical crisis periods for stress testing
CRISIS_PERIODS: dict[str, dict] = {
    "2008_gfc": {
        "name": "2008 Global Financial Crisis",
        "start": "2008-01-01",
        "end": "2009-03-31",
        "nifty_50_drawdown": -0.52,
        "nifty_midcap_150_drawdown": -0.65,
        "nifty_smallcap_250_drawdown": -0.72,
        "crisil_composite_bond_drawdown": -0.05,
        "description": "Worst global financial crisis since the Great Depression",
    },
    "2013_taper_tantrum": {
        "name": "2013 Taper Tantrum",
        "start": "2013-05-01",
        "end": "2013-08-31",
        "nifty_50_drawdown": -0.12,
        "nifty_midcap_150_drawdown": -0.18,
        "nifty_smallcap_250_drawdown": -0.22,
        "crisil_composite_bond_drawdown": -0.08,
        "description": "Fed signaled tapering of QE, emerging market sell-off",
    },
    "2016_demonetization": {
        "name": "2016 Demonetization",
        "start": "2016-11-01",
        "end": "2017-02-28",
        "nifty_50_drawdown": -0.08,
        "nifty_midcap_150_drawdown": -0.12,
        "nifty_smallcap_250_drawdown": -0.15,
        "crisil_composite_bond_drawdown": -0.02,
        "description": "Indian demonetization of ₹500 and ₹1000 notes",
    },
    "2020_covid_crash": {
        "name": "2020 COVID Crash",
        "start": "2020-02-01",
        "end": "2020-04-30",
        "nifty_50_drawdown": -0.38,
        "nifty_midcap_150_drawdown": -0.40,
        "nifty_smallcap_250_drawdown": -0.45,
        "crisil_composite_bond_drawdown": -0.10,
        "description": "COVID-19 pandemic market crash",
    },
    "2022_rate_hikes": {
        "name": "2022 Global Rate Hikes",
        "start": "2022-01-01",
        "end": "2022-06-30",
        "nifty_50_drawdown": -0.15,
        "nifty_midcap_150_drawdown": -0.18,
        "nifty_smallcap_250_drawdown": -0.25,
        "crisil_composite_bond_drawdown": -0.06,
        "description": "Aggressive rate hikes by global central banks",
    },
}


def get_benchmark_for_category(category: str) -> str:
    """Map a fund category to its appropriate benchmark index.

    Handles both the short keys in ``CATEGORY_BENCHMARK_MAP`` and the
    full AMFI-style category strings actually stored on funds
    (e.g. ``"Equity Scheme - Large Cap Fund"``,
    ``"Debt Scheme - Liquid Fund"``) via substring inference. Without this
    inference nearly every fund fell through to the ``nifty_500`` default.

    Args:
        category: Fund category string (case-insensitive).

    Returns:
        Benchmark identifier string.
    """
    if not category:
        return "nifty_500"
    c = category.strip().lower()
    if c in CATEGORY_BENCHMARK_MAP:
        return CATEGORY_BENCHMARK_MAP[c]

    def has(*words: str) -> bool:
        return any(w in c for w in words)

    # --- Debt (money-market/liquid before generic duration/bond) ---
    if has("liquid", "overnight", "money market"):
        return "crisil_liquid"
    if has("gilt", "bond", "debt", "duration", "credit", "psu",
           "floater", "fixed income", "fmp", "fixed maturity"):
        return "crisil_composite_bond"

    # --- Hybrid ---
    if "conservative hybrid" in c:
        return "crisil_composite_bond"
    if has("balanced advantage", "dynamic asset", "aggressive hybrid",
           "equity savings", "multi asset", "arbitrage", "balanced", "hybrid"):
        return "nifty_50"

    # --- Equity size buckets (large & mid before large/mid) ---
    if has("large & mid", "large and mid", "largemidcap", "large mid"):
        return "nifty_largemidcap_250"
    if has("small cap", "smallcap"):
        return "nifty_smallcap_250"
    if has("mid cap", "midcap"):
        return "nifty_midcap_150"
    if "next 50" in c:
        return "nifty_next_50"
    if has("large cap", "bluechip", "blue chip"):
        return "nifty_50"
    if "sensex" in c:
        return "sensex"

    # --- Commodity ---
    if has("gold", "silver", "commodit"):
        return "nifty_50"

    # Flexi/multi/ELSS/sectoral/thematic/focused/value/contra/international
    # and any remaining equity -> broad market.
    return "nifty_500"


def get_benchmark_returns(benchmark_id: str) -> dict:
    """Get long-term return data for a benchmark.

    Args:
        benchmark_id: Benchmark identifier (e.g., 'nifty_50').

    Returns:
        Dict with return_1y, return_3y, return_5y, return_10y, volatility.
    """
    return BENCHMARK_LONG_TERM_RETURNS.get(benchmark_id, {
        "return_1y": 0.10, "return_3y": 0.12, "return_5y": 0.11,
        "return_10y": 0.11, "volatility": 0.16,
    })


def compute_alpha_beta(
    fund_returns: np.ndarray,
    benchmark_returns: np.ndarray,
    risk_free_rate: float = 0.07,
) -> dict:
    """Compute Jensen's alpha, beta, and related metrics.

    Args:
        fund_returns: Array of fund daily returns.
        benchmark_returns: Array of benchmark daily returns (aligned).
        risk_free_rate: Annual risk-free rate.

    Returns:
        Dict with alpha, beta, r_squared, tracking_error, information_ratio,
        upside_capture, downside_capture.
    """
    if len(fund_returns) < 30 or len(benchmark_returns) < 30:
        return _empty_alpha_beta()

    n = min(len(fund_returns), len(benchmark_returns))
    fr = fund_returns[-n:]
    br = benchmark_returns[-n:]

    # Beta = Cov(fund, bench) / Var(bench)
    cov_matrix = np.cov(fr, br, ddof=1)
    bench_var = cov_matrix[1, 1]
    beta = float(cov_matrix[0, 1] / bench_var) if bench_var > 0 else 1.0

    # Annualized returns
    ann_fund = float(np.mean(fr)) * 252
    ann_bench = float(np.mean(br)) * 252
    # Jensen's Alpha
    alpha = ann_fund - (risk_free_rate + beta * (ann_bench - risk_free_rate))

    # R-squared
    corr = np.corrcoef(fr, br)[0, 1]
    r_squared = float(corr ** 2) * 100 if not np.isnan(corr) else 0.0

    # Tracking error
    excess = fr - br
    tracking_error = float(np.std(excess, ddof=1)) * np.sqrt(252)

    # Information ratio
    info_ratio = (ann_fund - ann_bench) / tracking_error if tracking_error > 0 else 0.0

    # Upside/Downside capture
    up_mask = br > 0
    down_mask = br < 0

    if np.any(up_mask):
        upside_capture = float(np.mean(fr[up_mask]) / np.mean(br[up_mask])) * 100
    else:
        upside_capture = 100.0

    if np.any(down_mask):
        downside_capture = float(np.mean(fr[down_mask]) / np.mean(br[down_mask])) * 100
    else:
        downside_capture = 100.0

    # Rolling alpha (trailing 1Y windows)
    rolling_alphas = []
    window = min(252, n)
    if n >= window:
        for i in range(0, n - window + 1, 21):  # monthly steps
            w_fr = fr[i:i + window]
            w_br = br[i:i + window]
            w_cov = np.cov(w_fr, w_br, ddof=1)
            w_var = w_cov[1, 1]
            w_beta = float(w_cov[0, 1] / w_var) if w_var > 0 else 1.0
            w_ann_f = float(np.mean(w_fr)) * 252
            w_ann_b = float(np.mean(w_br)) * 252
            w_alpha = w_ann_f - (risk_free_rate + w_beta * (w_ann_b - risk_free_rate))
            rolling_alphas.append(round(w_alpha * 100, 2))

    return {
        "alpha": round(alpha * 100, 4),
        "beta": round(beta, 4),
        "r_squared": round(r_squared, 2),
        "tracking_error": round(tracking_error * 100, 4),
        "information_ratio": round(info_ratio, 4),
        "upside_capture": round(upside_capture, 2),
        "downside_capture": round(downside_capture, 2),
        "rolling_alphas": rolling_alphas[-12:],  # last 12 months
    }


def _empty_alpha_beta() -> dict:
    return {
        "alpha": 0.0, "beta": 1.0, "r_squared": 0.0,
        "tracking_error": 0.0, "information_ratio": 0.0,
        "upside_capture": 100.0, "downside_capture": 100.0,
        "rolling_alphas": [],
    }


def generate_synthetic_benchmark_navs(
    benchmark_id: str,
    start_date: datetime,
    end_date: datetime,
) -> list[dict]:
    """Generate synthetic benchmark NAV data based on historical return/volatility.

    Uses geometric Brownian motion calibrated to the benchmark's
    long-term characteristics. This is used when live benchmark data
    is unavailable.

    Args:
        benchmark_id: Benchmark identifier.
        start_date: Start date for NAV generation.
        end_date: End date for NAV generation.

    Returns:
        List of {date, nav} dicts (oldest first).
    """
    params = get_benchmark_returns(benchmark_id)
    ann_return = params.get("return_5y", 0.12)
    ann_vol = params.get("volatility", 0.15)

    daily_return = ann_return / 252
    daily_vol = ann_vol / np.sqrt(252)

    nav = 1000.0
    navs = []
    current = start_date

    rng = np.random.default_rng(hash(benchmark_id) % (2**31))

    while current <= end_date:
        if current.weekday() < 5:  # Skip weekends
            navs.append({
                "date": current.strftime("%d-%m-%Y"),
                "nav": round(nav, 4),
            })
            # GBM step
            shock = rng.normal(daily_return, daily_vol)
            nav *= (1 + shock)
            nav = max(nav, 1.0)
        current += timedelta(days=1)

    return navs


def nav_values_oldest_first(nav_history: list[dict]) -> list[float]:
    """Return valid NAV values ordered chronologically."""
    parsed = []
    for entry in nav_history or []:
        try:
            nav = float(entry.get("nav", entry.get("value")))
            date_value = entry.get("date")
            if not date_value or nav <= 0:
                continue
            date_text = str(date_value)
            try:
                date = datetime.strptime(date_text, "%d-%m-%Y")
            except ValueError:
                date = datetime.strptime(date_text[:10], "%Y-%m-%d")
            parsed.append((date, nav))
        except (TypeError, ValueError):
            continue
    parsed.sort(key=lambda item: item[0])
    return [nav for _, nav in parsed]


def nav_pairs_oldest_first(nav_history: list[dict]) -> list[tuple[datetime, float]]:
    """Return valid ``(date, nav)`` pairs ordered chronologically (oldest first).

    Unlike :func:`nav_values_oldest_first`, this keeps the date so two NAV
    series can be aligned on their common trading days.
    """
    parsed = []
    for entry in nav_history or []:
        try:
            nav = float(entry.get("nav", entry.get("value")))
            date_value = entry.get("date")
            if not date_value or nav <= 0:
                continue
            date_text = str(date_value)
            try:
                date = datetime.strptime(date_text, "%d-%m-%Y")
            except ValueError:
                date = datetime.strptime(date_text[:10], "%Y-%m-%d")
            parsed.append((date, nav))
        except (TypeError, ValueError):
            continue
    parsed.sort(key=lambda item: item[0])
    return parsed


def aligned_daily_returns(
    fund_nav_history: list[dict],
    benchmark_nav_history: list[dict],
) -> tuple[np.ndarray, np.ndarray, int]:
    """Compute date-aligned daily returns for a fund and its benchmark.

    Both NAV histories are intersected on their common trading dates *before*
    differencing, so alpha/beta/capture are computed on genuinely
    contemporaneous observations. The previous implementation truncated both
    series to ``min(len)`` from the end, which silently paired mismatched
    calendars (funds skip market holidays, synthetic benchmarks do not) and
    collapsed beta toward zero.

    Returns:
        ``(fund_returns, benchmark_returns, n_common_dates)``. The return
        arrays have length ``n_common_dates - 1`` (empty when < 2 common days).
    """
    fund_by_date = dict(nav_pairs_oldest_first(fund_nav_history))
    bench_by_date = dict(nav_pairs_oldest_first(benchmark_nav_history))
    common = sorted(set(fund_by_date) & set(bench_by_date))
    if len(common) < 2:
        return np.array([]), np.array([]), len(common)
    fund_series = np.array([fund_by_date[d] for d in common], dtype=float)
    bench_series = np.array([bench_by_date[d] for d in common], dtype=float)
    fund_returns = np.diff(fund_series) / fund_series[:-1]
    bench_returns = np.diff(bench_series) / bench_series[:-1]
    return fund_returns, bench_returns, len(common)
# Verified against the production fund universe (2026-07): each code exists,
# tracks the named index, and carries multi-year Direct/Growth NAV history.
# The previous table pointed at wrong/404 codes (e.g. 120505 is Axis Midcap,
# not UTI Nifty 50), so the "live benchmark" path never worked and every fund
# silently fell back to a synthetic random walk.
INDEX_FUND_CODES = {
    "nifty_50": ["120716", "119063", "147794"],          # UTI / HDFC / Motilal Nifty 50 Index
    "nifty_midcap_150": ["148723", "149390"],            # Nippon / ICICI Nifty Midcap 150 Index
    "nifty_smallcap_250": ["147623"],                    # Motilal Nifty Smallcap 250 Index
    "nifty_next_50": ["120684"],                         # ICICI Nifty Next 50 Index
    "sensex": ["118791", "119287"],                      # Nippon / Tata BSE Sensex Index
    "nifty_500": ["152908", "154088"],                   # SBI / DSP Nifty 500 Index
}


async def get_live_benchmark_navs(benchmark_id: str, db_session) -> list[dict]:
    """Fetch actual NAV history from index fund in our database."""
    from sqlalchemy import select as sa_select
    from app.models.models import FundCache

    codes = INDEX_FUND_CODES.get(benchmark_id, [])
    for code in codes:
        result = await db_session.execute(sa_select(FundCache).where(FundCache.scheme_code == code))
        fund = result.scalar_one_or_none()
        if fund and fund.historical_nav and len(fund.historical_nav) > 60:
            return fund.historical_nav
    return []  # Fall back to synthetic


async def compute_benchmark_returns_from_db(benchmark_id: str, db_session) -> dict:
    """Compute actual benchmark returns from index fund NAVs in database."""
    navs_data = await get_live_benchmark_navs(benchmark_id, db_session)
    if not navs_data or len(navs_data) < 252:
        return get_benchmark_returns(benchmark_id)  # Fallback to hardcoded

    navs = nav_values_oldest_first(navs_data)
    if len(navs) < 252:
        return get_benchmark_returns(benchmark_id)

    # Compute actual returns
    result = {}
    for label, days in [("1Y", 252), ("3Y", 756), ("5Y", 1260)]:
        if len(navs) >= days:
            ret = (navs[-1] / navs[-days] - 1) * 100
            result[label] = round(ret, 2)

    # Annualized volatility
    daily_returns = np.diff(navs[-252:]) / np.array(navs[-253:-1])
    result["volatility"] = round(float(np.std(daily_returns) * np.sqrt(252) * 100), 2)
    result["source"] = "live"
    return result


BENCHMARK_NAMES = {
    "nifty_50": "Nifty 50",
    "nifty_midcap_150": "Nifty Midcap 150",
    "nifty_smallcap_250": "Nifty Smallcap 250",
    "nifty_500": "Nifty 500",
    "nifty_largemidcap_250": "Nifty LargeMidcap 250",
    "nifty_next_50": "Nifty Next 50",
    "sensex": "BSE Sensex",
    "crisil_composite_bond": "CRISIL Composite Bond",
    "crisil_liquid": "CRISIL Liquid",
}


async def get_benchmark_data_for_fund_async(
    fund_category: str,
    fund_nav_history: list[dict],
    db_session=None,
) -> dict:
    """Get benchmark comparison data using REAL index fund NAVs from DB.

    Falls back to synthetic only when no DB session or no index fund data.
    """
    benchmark_id = get_benchmark_for_category(fund_category)
    benchmark_returns = get_benchmark_returns(benchmark_id)
    benchmark_navs = []
    navs_source = "synthetic"

    # Try real index fund NAVs first
    if db_session:
        try:
            live_navs = await get_live_benchmark_navs(benchmark_id, db_session)
            if live_navs and len(live_navs) > 60:
                benchmark_navs = live_navs
                navs_source = "live"
                # Also compute real returns
                real_returns = await compute_benchmark_returns_from_db(benchmark_id, db_session)
                if real_returns.get("source") == "live":
                    return_1y = real_returns.get("1Y")
                    return_3y = real_returns.get("3Y")
                    volatility = real_returns.get("volatility")
                    benchmark_returns = {
                        "return_1y": (
                            return_1y / 100
                            if return_1y is not None
                            else benchmark_returns.get("return_1y", 0)
                        ),
                        "return_3y": (
                            return_3y / 100
                            if return_3y is not None
                            else benchmark_returns.get("return_3y", 0)
                        ),
                        "return_5y": benchmark_returns.get("return_5y", 0),
                        "return_10y": benchmark_returns.get("return_10y", 0),
                        "volatility": (
                            volatility / 100
                            if volatility is not None
                            else benchmark_returns.get("volatility", 0)
                        ),
                        "source": "live",
                    }
        except Exception:
            pass  # Fall through to synthetic

    # Fallback to synthetic only if no real data
    if not benchmark_navs and fund_nav_history and len(fund_nav_history) >= 2:
        try:
            dates = []
            for entry in fund_nav_history:
                d = entry.get("date", "")
                if isinstance(d, str) and d:
                    dates.append(datetime.strptime(d, "%d-%m-%Y"))
            if dates:
                start = min(dates)
                end = max(dates)
                benchmark_navs = generate_synthetic_benchmark_navs(benchmark_id, start, end)
        except (ValueError, TypeError):
            pass

    return {
        "benchmark_id": benchmark_id,
        "benchmark_name": BENCHMARK_NAMES.get(benchmark_id, benchmark_id),
        "benchmark_returns": benchmark_returns,
        "benchmark_navs": benchmark_navs,
        "benchmark_navs_source": navs_source,
        "data_source": "live" if benchmark_returns.get("source") == "live" else "synthetic",
    }


def get_benchmark_data_for_fund(
    fund_category: str,
    fund_nav_history: list[dict],
) -> dict:
    """Synchronous fallback — uses synthetic data. Prefer async version."""
    benchmark_id = get_benchmark_for_category(fund_category)
    benchmark_returns = get_benchmark_returns(benchmark_id)

    benchmark_navs = []
    if fund_nav_history and len(fund_nav_history) >= 2:
        try:
            dates = []
            for entry in fund_nav_history:
                d = entry.get("date", "")
                if isinstance(d, str) and d:
                    dates.append(datetime.strptime(d, "%d-%m-%Y"))
            if dates:
                start = min(dates)
                end = max(dates)
                benchmark_navs = generate_synthetic_benchmark_navs(benchmark_id, start, end)
        except (ValueError, TypeError):
            pass

    return {
        "benchmark_id": benchmark_id,
        "benchmark_name": BENCHMARK_NAMES.get(benchmark_id, benchmark_id),
        "benchmark_returns": benchmark_returns,
        "benchmark_navs": benchmark_navs,
        "data_source": "synthetic",
    }
