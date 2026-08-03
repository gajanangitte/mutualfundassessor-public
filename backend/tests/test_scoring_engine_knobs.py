"""Unit tests for the extra Scoring-Engine knobs: filters, verdict strictness,
and the returns-horizon blend."""

import pytest

from app.services.analysis.fund_scorer import (
    normalize_settings, blend_from_horizon, score_fund, rank_funds_by_category,
)


def _mk(code, name, cat="Large Cap", **kw):
    d = {
        "scheme_code": code, "scheme_name": name, "category": cat,
        "return_1y": 12, "return_3y": 14, "return_5y": 15, "expense_ratio": 0.8,
        "sharpe_ratio": 1.1, "alpha": 1.0, "beta": 0.95, "max_drawdown": -15,
        "aum_cr": 5000, "sortino_ratio": 1.4, "top_holdings": [], "consistency_metrics": {},
    }
    d.update(kw)
    return d


class TestNormalizeSettings:
    def test_defaults_are_neutral(self):
        s = normalize_settings(None)
        assert s == {
            "min_aum": None, "max_expense_ratio": None,
            "min_track_record_years": None, "verdict_strictness": 0.0,
            "returns_horizon": 0.0,
        }

    def test_clamps_out_of_range(self):
        s = normalize_settings({
            "min_aum": -50, "max_expense_ratio": 99, "min_track_record_years": 42,
            "verdict_strictness": 999, "returns_horizon": 999,
        })
        assert s["min_aum"] == 0.0
        assert s["max_expense_ratio"] == 5.0
        assert s["min_track_record_years"] == 10
        assert s["verdict_strictness"] == 15.0
        assert s["returns_horizon"] == 100.0

    def test_garbage_falls_back(self):
        s = normalize_settings({"min_aum": "abc", "verdict_strictness": "x", "returns_horizon": None})
        assert s["min_aum"] is None
        assert s["verdict_strictness"] == 0.0
        assert s["returns_horizon"] == 0.0

    def test_empty_strings_treated_as_unset(self):
        s = normalize_settings({"min_aum": "", "max_expense_ratio": "", "min_track_record_years": ""})
        assert s["min_aum"] is None
        assert s["max_expense_ratio"] is None
        assert s["min_track_record_years"] is None


class TestBlendFromHorizon:
    def test_endpoints_and_middle(self):
        assert blend_from_horizon(0) == {"short": 0.10, "mid": 0.40, "long": 0.50}
        assert blend_from_horizon(100) == {"short": 0.60, "mid": 0.30, "long": 0.10}
        mid = blend_from_horizon(50)
        assert abs(sum(mid.values()) - 1.0) < 1e-6
        assert mid["short"] > 0.10 and mid["long"] < 0.50

    def test_clamps_and_bad_input(self):
        assert blend_from_horizon(-10) == blend_from_horizon(0)
        assert blend_from_horizon(500) == blend_from_horizon(100)
        assert blend_from_horizon("junk") == blend_from_horizon(0)


class TestScoreFundKnobs:
    def test_verdict_offset_makes_stricter(self):
        f = _mk("1", "Alpha Fund - Direct Growth", return_1y=18, return_3y=17, return_5y=16)
        base = score_fund(f)
        strict = score_fund(f, verdict_offset=15)
        order = ["Avoid", "Underweight", "Hold", "Buy", "Strong Buy"]
        # Stricter grading can only keep or lower the verdict, never raise it.
        assert order.index(strict.recommendation) <= order.index(base.recommendation)

    def test_verdict_offset_negative_is_more_lenient(self):
        f = _mk("1", "Alpha Fund - Direct Growth", return_1y=8, return_3y=9, return_5y=9)
        base = score_fund(f)
        lenient = score_fund(f, verdict_offset=-15)
        order = ["Avoid", "Underweight", "Hold", "Buy", "Strong Buy"]
        assert order.index(lenient.recommendation) >= order.index(base.recommendation)

    def test_default_blend_unchanged_when_no_override(self):
        # A 3Y-only fund must still use the original 0.30/0.70 blend.
        f = _mk("1", "X Fund - Direct Growth", return_1y=0, return_3y=20, return_5y=None)
        s = score_fund(f)
        # blended = 0*0.30 + 20*0.70 = 14 → returns_score = min(10, 2.5 + 14/3.5) = 6.5
        assert round(s.returns_score, 1) == 6.5

    def test_returns_horizon_favours_momentum(self):
        mo = _mk("9", "Momo Fund - Direct Growth", return_1y=40, return_3y=8, return_5y=6)
        long_s = score_fund(mo, returns_blend=blend_from_horizon(0))
        recent_s = score_fund(mo, returns_blend=blend_from_horizon(100))
        assert recent_s.returns_score > long_s.returns_score

    def test_five_year_only_data_is_used(self):
        f = _mk(
            "1", "Long History Fund - Direct Growth",
            return_1y=None, return_3y=None, return_5y=20,
        )
        score = score_fund(f)
        assert round(score.returns_score, 1) == 8.2


class TestRankFilters:
    def _universe(self):
        return [
            _mk("1", "Alpha Fund - Direct Growth", aum_cr=15000, expense_ratio=0.5),
            _mk("2", "Beta Fund - Direct Growth", aum_cr=200, expense_ratio=1.8),
            _mk("3", "Gamma Fund - Direct Growth", aum_cr=8000, expense_ratio=0.9,
                return_5y=None, return_3y=None),  # only 1Y history
        ]

    def test_min_aum_filters(self):
        r = rank_funds_by_category(self._universe(), min_aum=1000)
        codes = {s.scheme_code for s in r.get("large_cap", [])}
        assert "2" not in codes and "1" in codes

    def test_max_expense_ratio_filters(self):
        r = rank_funds_by_category(self._universe(), max_expense_ratio=1.0)
        codes = {s.scheme_code for s in r.get("large_cap", [])}
        assert "2" not in codes  # ER 1.8 excluded

    def test_zero_expense_ratio_cap_is_not_treated_as_unset(self):
        r = rank_funds_by_category(self._universe(), max_expense_ratio=0)
        assert not r.get("large_cap")

    def test_min_track_record_filters(self):
        r = rank_funds_by_category(self._universe(), min_track_record_years=5)
        codes = {s.scheme_code for s in r.get("large_cap", [])}
        assert "3" not in codes  # no 5Y history

    def test_five_year_only_fund_meets_five_year_filter(self):
        fund = _mk(
            "4", "Long History Fund - Direct Growth",
            return_1y=None, return_3y=None, return_5y=15,
        )
        r = rank_funds_by_category([fund], min_track_record_years=5)
        assert {s.scheme_code for s in r.get("large_cap", [])} == {"4"}

    def test_filters_combine(self):
        r = rank_funds_by_category(self._universe(), min_aum=1000,
                                   max_expense_ratio=1.0, min_track_record_years=5)
        codes = {s.scheme_code for s in r.get("large_cap", [])}
        assert codes == {"1"}

    def test_no_filters_keeps_all(self):
        r = rank_funds_by_category(self._universe())
        assert len(r.get("large_cap", [])) == 3
