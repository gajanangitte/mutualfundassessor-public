"""Regression tests for GoalAlignmentChecker category matching and earmarking.

These lock in two fixes:
  1. Stored fund categories (e.g. "Equity Scheme - Large Cap Fund") are matched
     against the short goal labels ("Large Cap") via forgiving keyword matching.
     The old code used an exact `category in suitable_types` check that never
     matched real category strings, so every goal silently fell back to an even
     split of the whole portfolio.
  2. Each holding is earmarked to at most one goal, so the same money is never
     counted toward multiple goals.
"""

from app.services.analysis.goals import GoalAlignmentChecker

PROFILE = {
    "risk_tolerance": "moderate",
    "monthly_salary": 100000,
    "monthly_commitment": 20000,
}


def test_holding_matches_types_keyword():
    m = GoalAlignmentChecker._holding_matches_types
    assert m("Equity Scheme - Large Cap Fund", ["Large Cap", "Flexi Cap"])
    assert m("ELSS", ["ELSS"])
    assert m("Equity Linked Savings Scheme (Tax Saver)", ["ELSS"])
    assert m("Index Fund - Nifty 50", ["Index Funds"])
    assert m("Hybrid - Balanced Advantage Fund", ["Balanced Advantage"])
    assert not m("Debt Scheme - Liquid Fund", ["Large Cap"])
    assert not m("", ["Large Cap"])


def test_real_category_matches_and_no_double_count():
    """A Large Cap holding earmarks to the retirement goal only, not both goals.

    Old buggy behaviour: exact match failed for both goals, so each goal got
    total_invested / num_goals = 50000 (the same money counted twice).
    """
    checker = GoalAlignmentChecker()
    goals = [
        {"goal_type": "retirement", "target_amount": 10_000_000, "timeline_years": 20},
        {"goal_type": "tax_saving", "target_amount": 150000, "timeline_years": 3},
    ]
    holdings = [{
        "scheme_name": "HDFC Large Cap Fund",
        "category": "Equity Scheme - Large Cap Fund",
        "invested_amount": 100000,
        "is_sip": False,
    }]

    res = checker.check_alignment(goals, holdings, PROFILE)
    by_type = {r["goal_type"]: r for r in res}

    assert by_type["retirement"]["current_allocation"] == 100000
    # ELSS goal matched nothing and the holding is already assigned elsewhere.
    assert by_type["tax_saving"]["current_allocation"] == 0
    # No double counting: total across goals equals the single holding.
    assert sum(r["current_allocation"] for r in res) == 100000


def test_unmatched_money_distributed_across_unmatched_goals():
    """Money that matches no goal is split evenly across the unmatched goals."""
    checker = GoalAlignmentChecker()
    goals = [
        {"goal_type": "tax_saving", "target_amount": 150000, "timeline_years": 3},
        {"goal_type": "emergency", "target_amount": 300000, "timeline_years": 1},
    ]
    holdings = [{
        "scheme_name": "Some Mid Cap Fund",
        "category": "Equity Scheme - Mid Cap Fund",
        "invested_amount": 100000,
        "is_sip": False,
    }]

    res = checker.check_alignment(goals, holdings, PROFILE)
    for r in res:
        assert r["current_allocation"] == 50000


def test_sip_earmarked_to_matching_goal_only():
    checker = GoalAlignmentChecker()
    goals = [
        {"goal_type": "tax_saving", "target_amount": 150000, "timeline_years": 3},
        {"goal_type": "retirement", "target_amount": 5_000_000, "timeline_years": 25},
    ]
    holdings = [{
        "scheme_name": "Axis ELSS Tax Saver",
        "category": "Equity Scheme - ELSS",
        "invested_amount": 50000,
        "is_sip": True,
        "sip_amount": 5000,
    }]

    res = checker.check_alignment(goals, holdings, PROFILE)
    by_type = {r["goal_type"]: r for r in res}
    # ELSS holding belongs to the tax_saving goal, with its SIP.
    assert by_type["tax_saving"]["current_allocation"] == 50000
    assert by_type["retirement"]["current_allocation"] == 0
