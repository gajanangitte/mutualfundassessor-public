"""Verdict/score display consistency (audit finding score-round-verdict-mismatch).

The UI shows ``round(composite / 10, 1)`` as a score out of 10 while the verdict
is decided on the raw composite. Rounding could push the displayed number across
a band boundary, so a fund read "7.0/10" yet showed "Buy". These tests lock in
that the shown verdict is reconciled with the rounded number, while deliberate
cap/override downgrades are preserved.
"""

from app.services.analysis.fund_scorer import display_consistent_verdict


def test_rounding_up_promotes_label_to_match_displayed_score():
    # 69.6 -> 6.96 -> displays "7.0/10"; plain band of 69.6 is "Buy".
    # The shown verdict should follow the rounded 7.0 (Strong Buy) so the number
    # and the label agree.
    assert round(69.6 / 10, 1) == 7.0
    assert display_consistent_verdict(69.6, "Buy") == "Strong Buy"


def test_rounding_up_across_buy_boundary():
    # 54.6 -> 5.46 -> displays "5.5/10" (Buy band) while plain band is "Hold".
    assert round(54.6 / 10, 1) == 5.5
    assert display_consistent_verdict(54.6, "Hold") == "Buy"


def test_no_rounding_artifact_keeps_band():
    assert display_consistent_verdict(65.0, "Buy") == "Buy"
    assert round(65.0 / 10, 1) == 6.5


def test_exact_threshold_stays_strong_buy():
    assert display_consistent_verdict(70.0, "Strong Buy") == "Strong Buy"


def test_rounding_down_within_band_stays_strong_buy():
    # 70.4 -> 7.04 -> displays "7.0/10", already Strong Buy.
    assert round(70.4 / 10, 1) == 7.0
    assert display_consistent_verdict(70.4, "Strong Buy") == "Strong Buy"


def test_deliberate_override_downgrade_is_preserved():
    # Negative-alpha override forces "Hold" while the plain band of 60 is "Buy".
    # The displayed number stays 6.0, but the safety verdict must not be promoted.
    assert display_consistent_verdict(60.0, "Hold") == "Hold"


def test_avoid_override_is_preserved():
    assert display_consistent_verdict(58.0, "Avoid") == "Avoid"


def test_runup_capped_hold_stays_consistent():
    # r1y >= 100 caps the stored composite to <= 54, band(54) == "Hold".
    assert display_consistent_verdict(54.0, "Hold") == "Hold"
    assert round(54.0 / 10, 1) == 5.4
