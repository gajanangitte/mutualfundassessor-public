"""Monte Carlo simulation for goal planning with inflation adjustment.

Generates probabilistic projections for investment outcomes using
historical return distributions and configurable inflation rates.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class MonteCarloResult:
    """Result of Monte Carlo simulation for a goal."""
    probability_of_success: float  # 0-100%
    percentile_10: float  # 10th percentile outcome
    percentile_25: float  # 25th percentile outcome
    percentile_50: float  # median outcome
    percentile_75: float  # 75th percentile outcome
    percentile_90: float  # 90th percentile outcome
    mean_outcome: float
    target_amount: float
    inflation_adjusted_target: float
    projection_cone: list[dict]  # yearly [{year, p10, p25, p50, p75, p90}]
    # Tail risk stats
    percentile_5: float = 0.0  # worst 5% scenario
    percentile_1: float = 0.0  # worst 1% scenario
    max_loss_probability: float = 0.0  # probability of losing principal


DEFAULT_INFLATION_RATE = 0.06  # 6% for India
N_SIMULATIONS = 10_000


def inflate_target(
    target_amount: float,
    years: float,
    inflation_rate: float = DEFAULT_INFLATION_RATE,
) -> float:
    """Adjust a target amount for inflation.

    Args:
        target_amount: Nominal target amount.
        years: Number of years until goal.
        inflation_rate: Annual inflation rate (default 6% for India).

    Returns:
        Inflation-adjusted target amount.
    """
    if years <= 0 or inflation_rate <= 0:
        return target_amount
    return target_amount * ((1 + inflation_rate) ** years)


def run_monte_carlo(
    current_investment: float,
    monthly_sip: float,
    expected_return: float,
    expected_volatility: float,
    years: float,
    target_amount: float,
    inflation_rate: float = DEFAULT_INFLATION_RATE,
    n_simulations: int = N_SIMULATIONS,
    sip_step_up_pct: float = 0.0,
) -> MonteCarloResult:
    """Run Monte Carlo simulation for investment goal planning.

    Simulates n_simulations random return paths using geometric Brownian
    motion calibrated to the portfolio's return/volatility characteristics.

    Args:
        current_investment: Current portfolio value.
        monthly_sip: Monthly SIP amount.
        expected_return: Expected annualized return (decimal, e.g., 0.12).
        expected_volatility: Expected annualized volatility (decimal, e.g., 0.15).
        years: Investment horizon in years.
        target_amount: Goal amount (nominal, before inflation).
        inflation_rate: Annual inflation rate.
        n_simulations: Number of simulation paths.
        sip_step_up_pct: Annual SIP increase percentage (e.g., 0.10 for 10%).

    Returns:
        MonteCarloResult with probability and percentile data.
    """
    if years <= 0:
        return _trivial_result(current_investment, target_amount, inflation_rate, years)

    inflation_adjusted_target = inflate_target(target_amount, years, inflation_rate)
    total_months = int(years * 12)

    # Monthly parameters
    monthly_return = expected_return / 12
    monthly_vol = expected_volatility / np.sqrt(12)

    # Run simulations — fully vectorized with numpy for ~100x speedup
    rng = np.random.default_rng()

    # Dispatch Student-t degrees of freedom by asset class
    # Equity: df=5 for heavier tails; Debt: df=15 for milder tails
    is_low_vol = expected_volatility < 0.08  # debt/liquid funds
    df_t = 15 if is_low_vol else 5
    raw_t = rng.standard_t(df_t, (n_simulations, total_months))
    random_returns = monthly_return + monthly_vol * raw_t / np.sqrt(df_t / (df_t - 2))

    # Jump-diffusion: add rare crash events (Poisson jumps)
    # ~2% monthly probability of a crash for equity, ~0.5% for debt
    if not is_low_vol:
        jump_prob = 0.02  # 2% monthly probability
        jump_mean = -0.08  # average crash = -8% per event
        jump_std = 0.04
        jump_mask = rng.random((n_simulations, total_months)) < jump_prob
        jump_returns = rng.normal(jump_mean, jump_std, (n_simulations, total_months))
        random_returns += jump_mask * jump_returns

    # Build SIP schedule (with step-up) as a 1D array
    sip_schedule = np.empty(total_months)
    current_sip_val = monthly_sip
    for month in range(total_months):
        if sip_step_up_pct > 0 and month > 0 and month % 12 == 0:
            current_sip_val *= (1 + sip_step_up_pct)
        sip_schedule[month] = current_sip_val

    # Vectorized simulation across all paths simultaneously
    # portfolio shape: (n_simulations,)
    portfolios = np.full(n_simulations, current_investment, dtype=np.float64)
    for month in range(total_months):
        portfolios += sip_schedule[month]
        portfolios *= (1 + random_returns[:, month])
        np.maximum(portfolios, 0, out=portfolios)

    final_values = portfolios

    # Calculate percentiles
    p1 = float(np.percentile(final_values, 1))
    p5 = float(np.percentile(final_values, 5))
    p10 = float(np.percentile(final_values, 10))
    p25 = float(np.percentile(final_values, 25))
    p50 = float(np.percentile(final_values, 50))
    p75 = float(np.percentile(final_values, 75))
    p90 = float(np.percentile(final_values, 90))

    # Tail risk: probability of losing principal (total invested)
    total_invested = current_investment + sum(
        sip_schedule[m] for m in range(total_months)
    )
    loss_count = np.sum(final_values < total_invested)
    max_loss_probability = float(loss_count / n_simulations * 100)

    # Probability of reaching inflation-adjusted target
    success_count = np.sum(final_values >= inflation_adjusted_target)
    probability = float(success_count / n_simulations * 100)

    # Build yearly projection cone
    projection_cone = _build_projection_cone(
        current_investment, monthly_sip, monthly_return,
        monthly_vol, total_months, sip_step_up_pct,
    )

    return MonteCarloResult(
        probability_of_success=round(probability, 1),
        percentile_10=round(p10, 2),
        percentile_25=round(p25, 2),
        percentile_50=round(p50, 2),
        percentile_75=round(p75, 2),
        percentile_90=round(p90, 2),
        mean_outcome=round(float(np.mean(final_values)), 2),
        target_amount=target_amount,
        inflation_adjusted_target=round(inflation_adjusted_target, 2),
        projection_cone=projection_cone,
        percentile_5=round(p5, 2),
        percentile_1=round(p1, 2),
        max_loss_probability=round(max_loss_probability, 1),
    )


def _build_projection_cone(
    current_investment: float,
    monthly_sip: float,
    monthly_return: float,
    monthly_vol: float,
    total_months: int,
    sip_step_up_pct: float,
    n_sims: int = 2000,
) -> list[dict]:
    """Build yearly projection cone with percentile bands.

    Uses a subset of simulations for efficiency.
    """
    rng = np.random.default_rng()
    years = total_months // 12

    if years <= 0:
        return []

    # Track yearly snapshots — vectorized
    yearly_values = np.zeros((n_sims, years))
    is_low_vol = monthly_vol * np.sqrt(12) < 0.08
    df_t = 15 if is_low_vol else 5
    raw_t = rng.standard_t(df_t, (n_sims, total_months))
    random_returns = monthly_return + monthly_vol * raw_t / np.sqrt(df_t / (df_t - 2))

    # Build SIP schedule
    sip_schedule = np.empty(total_months)
    current_sip_val = monthly_sip
    for month in range(total_months):
        if sip_step_up_pct > 0 and month > 0 and month % 12 == 0:
            current_sip_val *= (1 + sip_step_up_pct)
        sip_schedule[month] = current_sip_val

    portfolios = np.full(n_sims, current_investment, dtype=np.float64)
    for month in range(total_months):
        portfolios += sip_schedule[month]
        portfolios *= (1 + random_returns[:, month])
        np.maximum(portfolios, 0, out=portfolios)
        if (month + 1) % 12 == 0:
            year_idx = (month + 1) // 12 - 1
            if year_idx < years:
                yearly_values[:, year_idx] = portfolios

    cone = []
    for yr in range(years):
        vals = yearly_values[:, yr]
        cone.append({
            "year": yr + 1,
            "p10": round(float(np.percentile(vals, 10)), 0),
            "p25": round(float(np.percentile(vals, 25)), 0),
            "p50": round(float(np.percentile(vals, 50)), 0),
            "p75": round(float(np.percentile(vals, 75)), 0),
            "p90": round(float(np.percentile(vals, 90)), 0),
        })

    return cone


def calculate_required_sip_for_probability(
    current_investment: float,
    expected_return: float,
    expected_volatility: float,
    years: float,
    target_amount: float,
    desired_probability: float = 80.0,
    inflation_rate: float = DEFAULT_INFLATION_RATE,
) -> float:
    """Find the monthly SIP needed to reach a target with given probability.

    Uses binary search over SIP amounts with Monte Carlo validation.

    Args:
        current_investment: Current portfolio value.
        expected_return: Expected annualized return.
        expected_volatility: Expected annualized volatility.
        years: Investment horizon.
        target_amount: Goal amount (nominal).
        desired_probability: Target success probability (default 80%).
        inflation_rate: Annual inflation rate.

    Returns:
        Required monthly SIP amount.
    """
    # Quick deterministic estimate as starting point
    inflation_adjusted_target = inflate_target(target_amount, years, inflation_rate)
    lumpsum_fv = current_investment * ((1 + expected_return) ** years)
    remaining = max(inflation_adjusted_target - lumpsum_fv, 0)

    if remaining <= 0:
        return 0.0

    if expected_return == 0:
        return remaining / (12 * years)

    monthly_r = expected_return / 12
    total_months = int(years * 12)
    sip_factor = ((1 + monthly_r) ** total_months - 1) / monthly_r
    deterministic_sip = remaining / sip_factor

    # Binary search with reduced simulation count for speed
    low = 0.0
    high = deterministic_sip * 3  # generous upper bound

    for _ in range(15):
        mid = (low + high) / 2
        result = run_monte_carlo(
            current_investment, mid, expected_return,
            expected_volatility, years, target_amount,
            inflation_rate, n_simulations=1000,
        )
        if result.probability_of_success >= desired_probability:
            high = mid
        else:
            low = mid

    return round((low + high) / 2, 0)


def _trivial_result(
    current: float, target: float,
    inflation_rate: float, years: float,
) -> MonteCarloResult:
    """Return a trivial result when years <= 0."""
    adjusted = inflate_target(target, max(years, 0), inflation_rate)
    prob = 100.0 if current >= adjusted else 0.0
    return MonteCarloResult(
        probability_of_success=prob,
        percentile_10=current,
        percentile_25=current,
        percentile_50=current,
        percentile_75=current,
        percentile_90=current,
        mean_outcome=current,
        target_amount=target,
        inflation_adjusted_target=round(adjusted, 2),
        projection_cone=[],
    )
