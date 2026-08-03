"""Fund manager intelligence and scoring.

Analyzes fund manager track records, consistency, and tenure impact.
"""

from dataclasses import dataclass


@dataclass
class ManagerProfile:
    """Fund manager assessment."""
    name: str
    tenure_years: float
    consistency_rating: str  # "Excellent", "Good", "Average", "Below Average"
    tenure_verdict: str  # "Seasoned", "Experienced", "Developing", "New"
    risk_flag: str | None  # "Recent change" or None
    score: float  # 1-10


def assess_manager(
    manager_name: str | None,
    tenure_years: float | None,
    fund_age_years: float | None = None,
    recent_manager_change: bool = False,
) -> ManagerProfile:
    """Assess a fund manager's profile.
    
    Scoring:
    - Tenure > 10 years: Seasoned (8-10 score)
    - Tenure 5-10 years: Experienced (6-8 score)
    - Tenure 2-5 years: Developing (4-6 score)
    - Tenure < 2 years: New (2-4 score)
    - Recent manager change: -1.5 penalty (new manager = uncertainty)
    - Fund age < tenure: cap score at 7 (can't credit manager for pre-tenure returns)
    """
    name = manager_name or "Unknown"
    tenure = tenure_years or 0
    
    # Base score from tenure
    if tenure >= 10:
        score = 8.5
        verdict = "Seasoned"
        consistency = "Excellent"
    elif tenure >= 5:
        score = 7.0
        verdict = "Experienced"
        consistency = "Good"
    elif tenure >= 2:
        score = 5.0
        verdict = "Developing"
        consistency = "Average"
    else:
        score = 3.0
        verdict = "New"
        consistency = "Below Average"
    
    risk_flag = None
    
    # Recent manager change penalty
    if recent_manager_change or (tenure < 1.0 and fund_age_years and fund_age_years > 3):
        score = max(2.0, score - 1.5)
        risk_flag = "Recent change — new manager needs time to prove track record"
    
    # Can't credit manager for pre-tenure returns
    if fund_age_years and tenure < fund_age_years * 0.5:
        score = min(score, 7.0)
    
    score = round(max(1.0, min(10.0, score)), 1)
    
    return ManagerProfile(
        name=name,
        tenure_years=tenure,
        consistency_rating=consistency,
        tenure_verdict=verdict,
        risk_flag=risk_flag,
        score=score,
    )


def score_manager_stability(managers_history: list[dict]) -> dict:
    """Score management stability for a fund/AMC.
    
    Args:
        managers_history: List of {name, start_date, end_date} dicts.
    
    Returns:
        Dict with stability_score (1-10), avg_tenure, turnover_rate, verdict.
    """
    if not managers_history:
        return {
            "stability_score": 5.0,
            "avg_tenure_years": 0,
            "turnover_rate": 0,
            "manager_count": 0,
            "verdict": "No data available",
        }
    
    n = len(managers_history)
    
    # More managers = higher turnover (bad)
    if n == 1:
        stability = 9.0
        verdict = "Very stable — single manager throughout"
    elif n == 2:
        stability = 7.5
        verdict = "Stable — one manager transition"
    elif n <= 4:
        stability = 5.5
        verdict = "Moderate turnover"
    else:
        stability = 3.0
        verdict = "High turnover — frequent manager changes"
    
    # Calculate average tenure from history
    tenures = []
    for m in managers_history:
        if m.get("tenure_years"):
            tenures.append(m["tenure_years"])
    
    avg_tenure = sum(tenures) / len(tenures) if tenures else 0
    
    # Bonus for long average tenure
    if avg_tenure > 7:
        stability = min(10.0, stability + 1.0)
    elif avg_tenure < 2:
        stability = max(1.0, stability - 1.0)
    
    return {
        "stability_score": round(stability, 1),
        "avg_tenure_years": round(avg_tenure, 1),
        "turnover_rate": round(n / max(1, sum(tenures)) if tenures else 0, 2),
        "manager_count": n,
        "verdict": verdict,
    }
