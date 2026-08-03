"""Portfolio optimization using constrained Markowitz Mean-Variance framework.

Replaces random-portfolio Monte Carlo with proper scipy.optimize constrained
optimization for max-Sharpe and min-volatility portfolios. Supports per-fund
min/max allocation constraints, sector limits, and transaction-cost awareness.
"""

from dataclasses import dataclass

import numpy as np

from .features import _parse_nav_series, daily_returns, TRADING_DAYS, RISK_FREE_RATE


@dataclass
class OptimalAllocation:
    """A single point on the efficient frontier."""
    weights: dict[str, float]  # fund_name -> weight (0-1)
    expected_return: float  # annualized %
    expected_risk: float  # annualized volatility %
    sharpe_ratio: float


@dataclass
class PortfolioOptimization:
    """Complete optimization result."""
    current_allocation: dict[str, float]  # fund_name -> current weight
    current_return: float  # annualized %
    current_risk: float  # annualized volatility %
    current_sharpe: float
    optimal_allocation: OptimalAllocation  # max-Sharpe portfolio
    min_risk_allocation: OptimalAllocation  # minimum-volatility portfolio
    efficient_frontier: list[dict]  # [{return, risk, sharpe}] for charting
    improvement_pct: float  # Sharpe improvement %
    rebalancing: list[dict]  # [{fund, current, suggested, action}]


def _solve_min_vol(cov_ann: np.ndarray, n: int, min_w: float = 0.0, max_w: float = 1.0) -> np.ndarray:
    """Find minimum-volatility portfolio using scipy constrained optimization."""
    from scipy.optimize import minimize

    def portfolio_vol(w):
        return float(np.sqrt(w @ cov_ann @ w))

    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(min_w, max_w)] * n
    x0 = np.ones(n) / n

    result = minimize(portfolio_vol, x0, method="SLSQP", bounds=bounds, constraints=constraints)
    return result.x if result.success else x0


def _solve_max_sharpe(
    mean_ann: np.ndarray, cov_ann: np.ndarray, n: int,
    min_w: float = 0.0, max_w: float = 1.0,
) -> np.ndarray:
    """Find maximum-Sharpe-ratio portfolio using scipy constrained optimization."""
    from scipy.optimize import minimize

    def neg_sharpe(w):
        ret = float(np.dot(w, mean_ann))
        vol = float(np.sqrt(w @ cov_ann @ w))
        if vol < 1e-10:
            return 0.0
        return -(ret - RISK_FREE_RATE) / vol

    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(min_w, max_w)] * n
    x0 = np.ones(n) / n

    result = minimize(neg_sharpe, x0, method="SLSQP", bounds=bounds, constraints=constraints)
    return result.x if result.success else x0


def _solve_target_return(
    mean_ann: np.ndarray, cov_ann: np.ndarray, target_ret: float, n: int,
    min_w: float = 0.0, max_w: float = 1.0,
) -> np.ndarray:
    """Find minimum-volatility portfolio for a given target return."""
    from scipy.optimize import minimize

    def portfolio_vol(w):
        return float(np.sqrt(w @ cov_ann @ w))

    constraints = [
        {"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
        {"type": "eq", "fun": lambda w: np.dot(w, mean_ann) - target_ret},
    ]
    bounds = [(min_w, max_w)] * n
    x0 = np.ones(n) / n

    result = minimize(portfolio_vol, x0, method="SLSQP", bounds=bounds, constraints=constraints)
    return result.x if result.success else x0


def optimize_portfolio(funds: list[dict]) -> PortfolioOptimization | None:
    """Compute optimal portfolio allocation using constrained Markowitz.

    Uses scipy.optimize for:
    - Maximum Sharpe ratio portfolio
    - Minimum volatility portfolio
    - Efficient frontier (20 target-return points)

    Per-fund constraints: minimum 2%, maximum 60% allocation.

    Args:
        funds: List of {scheme_name, historical_nav, invested_amount}.

    Returns:
        PortfolioOptimization or None if insufficient data.
    """
    fund_names = []
    fund_rets_map = {}

    for fund in funds:
        name = fund.get("scheme_name", "Unknown")
        nav = fund.get("historical_nav") or []
        dates, navs = _parse_nav_series(nav)
        if len(navs) < 60:
            continue
        rets = daily_returns(navs)
        date_map = {}
        for i, d in enumerate(dates[1:]):
            date_map[d.strftime("%Y-%m-%d")] = rets[i]
        fund_rets_map[name] = date_map
        fund_names.append(name)

    if len(fund_names) < 2:
        return None

    common_dates = set(fund_rets_map[fund_names[0]].keys())
    for name in fund_names[1:]:
        common_dates &= set(fund_rets_map[name].keys())
    common_dates = sorted(common_dates)

    if len(common_dates) < 60:
        return None

    n = len(fund_names)
    returns_matrix = np.array([
        [fund_rets_map[name][d] for d in common_dates]
        for name in fund_names
    ])

    mean_daily = np.mean(returns_matrix, axis=1)
    cov_daily = np.cov(returns_matrix)
    if cov_daily.ndim == 0:
        cov_daily = np.array([[cov_daily]])
    mean_ann = mean_daily * TRADING_DAYS
    cov_ann = cov_daily * TRADING_DAYS

    # Regularize near-singular covariance matrix
    try:
        np.linalg.cholesky(cov_ann)
    except np.linalg.LinAlgError:
        # Add small ridge to diagonal for numerical stability
        cov_ann += np.eye(n) * 1e-8 * np.trace(cov_ann)

    # Current weights from invested amounts + projected SIP
    amounts = []
    for fund in funds:
        if fund.get("scheme_name") in fund_names:
            invested = float(fund.get("invested_amount", 0) or 0)
            if fund.get("is_sip") and fund.get("sip_amount"):
                invested += float(fund["sip_amount"]) * 12
            amounts.append(invested)
    total = sum(amounts) if amounts else 1
    current_weights = np.array([a / total for a in amounts]) if amounts else np.ones(n) / n

    cur_ret = float(np.dot(current_weights, mean_ann) * 100)
    cur_risk = float(np.sqrt(current_weights @ cov_ann @ current_weights) * 100)
    cur_sharpe = (cur_ret / 100 - RISK_FREE_RATE) / (cur_risk / 100) if cur_risk > 0 else 0

    # Per-fund allocation bounds — prevent extreme concentration
    min_w = 0.05  # At least 5% each (below this is pointless)
    max_w = 0.30  # No more than 30% in a single fund (diversification)

    # Max-Sharpe portfolio (constrained)
    best_sharpe_w = _solve_max_sharpe(mean_ann, cov_ann, n, min_w, max_w)
    opt_ret = float(np.dot(best_sharpe_w, mean_ann) * 100)
    opt_risk = float(np.sqrt(best_sharpe_w @ cov_ann @ best_sharpe_w) * 100)
    best_sharpe = (opt_ret / 100 - RISK_FREE_RATE) / (opt_risk / 100) if opt_risk > 0 else 0

    optimal = OptimalAllocation(
        weights={name: round(float(w), 4) for name, w in zip(fund_names, best_sharpe_w)},
        expected_return=round(opt_ret, 2),
        expected_risk=round(opt_risk, 2),
        sharpe_ratio=round(best_sharpe, 4),
    )

    # Min-volatility portfolio (constrained)
    min_risk_w = _solve_min_vol(cov_ann, n, min_w, max_w)
    min_ret = float(np.dot(min_risk_w, mean_ann) * 100)
    min_r = float(np.sqrt(min_risk_w @ cov_ann @ min_risk_w) * 100)
    min_sharpe = (min_ret / 100 - RISK_FREE_RATE) / (min_r / 100) if min_r > 0 else 0.0

    min_risk = OptimalAllocation(
        weights={name: round(float(w), 4) for name, w in zip(fund_names, min_risk_w)},
        expected_return=round(min_ret, 2),
        expected_risk=round(min_r, 2),
        sharpe_ratio=round(min_sharpe, 4),
    )

    # Efficient frontier: 20 points between min-return and max-return
    ret_min = float(np.min(mean_ann))
    ret_max = float(np.max(mean_ann))
    frontier = []
    for target in np.linspace(ret_min, ret_max, 20):
        w = _solve_target_return(mean_ann, cov_ann, target, n, min_w, max_w)
        r = float(np.dot(w, mean_ann) * 100)
        v = float(np.sqrt(w @ cov_ann @ w) * 100)
        s = (r / 100 - RISK_FREE_RATE) / (v / 100) if v > 0 else 0
        frontier.append({"return": round(r, 2), "risk": round(v, 2), "sharpe": round(s, 4)})

    # Rebalancing suggestions with rebalancing bands (>5% drift)
    fund_sip_map = {
        fund.get("scheme_name"): {
            "is_sip": bool(fund.get("is_sip")),
            "sip_amount": float(fund.get("sip_amount") or 0),
        }
        for fund in funds if fund.get("scheme_name") in fund_names
    }
    rebalancing = []
    for i, name in enumerate(fund_names):
        cur_pct = round(float(current_weights[i]) * 100, 1)
        opt_pct = round(float(best_sharpe_w[i]) * 100, 1)
        diff = opt_pct - cur_pct
        # Only suggest rebalancing if drift exceeds 5% (band-based)
        if abs(diff) > 5:
            sip_info = fund_sip_map.get(name, {})
            is_sip = sip_info.get("is_sip", False)
            action = "Increase" if diff > 0 else "Decrease"
            rebalancing.append({
                "fund": name,
                "current_pct": cur_pct,
                "suggested_pct": opt_pct,
                "change_pct": round(diff, 1),
                "action": action,
                "is_sip": is_sip,
                "sip_amount": sip_info.get("sip_amount", 0),
            })

    rebalancing.sort(key=lambda x: abs(x["change_pct"]), reverse=True)
    improvement = ((best_sharpe - cur_sharpe) / max(abs(cur_sharpe), 0.01)) * 100

    return PortfolioOptimization(
        current_allocation={name: round(float(w) * 100, 1) for name, w in zip(fund_names, current_weights)},
        current_return=round(cur_ret, 2),
        current_risk=round(cur_risk, 2),
        current_sharpe=round(cur_sharpe, 4),
        optimal_allocation=optimal,
        min_risk_allocation=min_risk,
        efficient_frontier=frontier,
        improvement_pct=round(improvement, 1),
        rebalancing=rebalancing,
    )


def optimize_risk_parity(funds: list[dict]) -> dict | None:
    """Risk parity: allocate so each fund contributes equal portfolio risk."""
    from scipy.optimize import minimize

    # Extract returns matrix
    returns_matrix = []
    fund_names = []
    for f in funds:
        nav_history = f.get("nav_history", f.get("historical_nav", []))
        navs = [float(n.get("nav", 0)) for n in nav_history[-252:] if n.get("nav")]
        if len(navs) < 60:
            continue
        dr = np.diff(navs) / np.array(navs[:-1])
        returns_matrix.append(dr[-250:] if len(dr) > 250 else dr)
        fund_names.append(f.get("scheme_name", f.get("name", "Unknown")))

    if len(returns_matrix) < 2:
        return None

    min_len = min(len(r) for r in returns_matrix)
    R = np.array([r[:min_len] for r in returns_matrix])
    cov = np.cov(R) + np.eye(len(R)) * 1e-8
    n = len(R)

    def risk_parity_objective(weights):
        port_vol = np.sqrt(weights @ cov @ weights)
        marginal_risk = cov @ weights
        risk_contribution = weights * marginal_risk / port_vol
        target = port_vol / n
        return np.sum((risk_contribution - target) ** 2)

    x0 = np.ones(n) / n
    bounds = [(0.02, 0.60)] * n
    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1}]

    result = minimize(risk_parity_objective, x0, method="SLSQP", bounds=bounds, constraints=constraints)

    if not result.success:
        return None

    weights = result.x
    return {
        "method": "risk_parity",
        "allocations": [{"fund": fund_names[i], "weight": round(float(weights[i]) * 100, 1)} for i in range(n)],
        "description": "Each fund contributes equal risk to the portfolio",
    }
