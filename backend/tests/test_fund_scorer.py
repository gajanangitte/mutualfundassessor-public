"""Tests for fund_scorer.py — risk-aware scoring engine."""
import pytest
from app.services.analysis.fund_scorer import (
    score_fund,
    rank_funds_by_category,
    compute_momentum_signal,
    suggest_tax_loss_harvest,
    detect_rebalance_drift,
    check_manager_change,
    compute_peer_percentile,
    detect_er_trend,
    _normalize_category,
)


class TestScoreFund:
    """Tests for the core fund scoring function."""

    def _make_fund(self, **overrides):
        base = {
            "scheme_code": "100001", "scheme_name": "Test Fund",
            "category": "Equity Scheme - Large Cap Fund",
            "return_1y": 12.0, "return_3y": 15.0,
            "expense_ratio": 0.8, "sharpe_ratio": 1.0,
            "alpha": 1.0, "beta": 0.95, "max_drawdown": -15,
            "aum_cr": 10000, "sortino_ratio": 1.5,
            "top_holdings": [{"name": f"Stock{i}", "percentage": 3} for i in range(10)],
            "consistency_metrics": {},
        }
        base.update(overrides)
        return base

    def test_good_fund_scores_high(self):
        fund = self._make_fund(return_1y=20, sharpe_ratio=1.5, alpha=2.0, expense_ratio=0.4)
        s = score_fund(fund)
        assert s.composite >= 70
        assert s.recommendation in ("Buy", "Strong Buy")

    def test_bad_fund_scores_low(self):
        fund = self._make_fund(return_1y=-10, return_3y=-8, sharpe_ratio=0.1,
                               sortino_ratio=0.2, alpha=-3, max_drawdown=-45,
                               expense_ratio=2.5, beta=1.4, aum_cr=80)
        s = score_fund(fund)
        assert s.composite < 40
        assert s.recommendation in ("Underweight", "Avoid")
        assert len(s.flags) >= 2

    def test_negative_alpha_blocks_buy(self):
        fund = self._make_fund(return_1y=-5, alpha=-1.0)
        s = score_fund(fund)
        assert s.recommendation != "Strong Buy"
        assert any("alpha" in f.lower() for f in s.flags)

    def test_high_concentration_flagged(self):
        holdings = [{"name": "Big Stock", "percentage": 12}] + [{"name": f"S{i}", "percentage": 2} for i in range(9)]
        fund = self._make_fund(top_holdings=holdings)
        s = score_fund(fund)
        assert s.concentration_score < 5
        assert any("concentrated" in f.lower() or "holding" in f.lower() for f in s.flags)

    def test_low_expense_scores_high(self):
        fund = self._make_fund(expense_ratio=0.1)
        s = score_fund(fund)
        assert s.cost_score >= 9

    def test_high_expense_scores_low(self):
        fund = self._make_fund(expense_ratio=2.5)
        s = score_fund(fund)
        assert s.cost_score <= 3

    def test_peer_relative_scoring(self):
        good = self._make_fund(scheme_code="1", return_1y=20)
        bad = self._make_fund(scheme_code="2", return_1y=-5)
        peers = [good, bad]
        sg = score_fund(good, peers)
        sb = score_fund(bad, peers)
        assert sg.composite > sb.composite


class TestRankFunds:
    def test_ranks_by_category(self):
        # rank_funds_by_category only recommends Direct Plan Growth schemes
        # (Regular/IDCW/closed-end are filtered out), so names must reflect that.
        funds = [
            {"scheme_code": "1", "scheme_name": "A Fund - Direct Plan - Growth", "category": "Large Cap", "return_1y": 15, "sharpe_ratio": 1.2, "expense_ratio": 0.5},
            {"scheme_code": "2", "scheme_name": "B Fund - Direct Plan - Growth", "category": "Large Cap", "return_1y": 8, "sharpe_ratio": 0.7, "expense_ratio": 1.5},
            {"scheme_code": "3", "scheme_name": "C Fund - Direct Plan - Growth", "category": "Mid Cap", "return_1y": 20, "sharpe_ratio": 1.0, "expense_ratio": 0.6},
        ]
        ranked = rank_funds_by_category(funds)
        assert "large_cap" in ranked
        assert "mid_cap" in ranked
        assert ranked["large_cap"][0].scheme_code == "1"  # A should rank first


class TestMomentumSignal:
    def test_declining_fund(self):
        # Newest-first: NAV goes from 80 (now) up to 100 (6 months ago) = declining
        nav = [{"nav": 80 + i * 0.15} for i in range(200)]
        m = compute_momentum_signal(nav)
        assert m["momentum_pct"] is not None
        assert m["momentum_pct"] < 0

    def test_rising_fund(self):
        # Newest-first: NAV goes from 120 (now) down to 100 (6 months ago) = rising
        nav = [{"nav": 120 - i * 0.15} for i in range(200)]
        m = compute_momentum_signal(nav)
        assert m["momentum_pct"] is not None
        assert m["momentum_pct"] > 0
        assert m["alert"] is None

    def test_insufficient_data(self):
        nav = [{"nav": 100}] * 10
        m = compute_momentum_signal(nav)
        assert m["signal"] == "insufficient_data"


class TestTaxLossHarvest:
    def test_identifies_harvest_opportunity(self):
        holdings = [
            {"scheme_name": "Winner", "scheme_code": "1", "gain_loss": 20000},
            {"scheme_name": "Loser", "scheme_code": "2", "gain_loss": -8000},
        ]
        result = suggest_tax_loss_harvest(holdings)
        assert len(result) == 1
        assert result[0]["scheme_name"] == "Loser"
        assert result[0]["potential_tax_saved"] > 0

    def test_no_losers_returns_empty(self):
        holdings = [{"scheme_name": "A", "scheme_code": "1", "gain_loss": 5000}]
        assert suggest_tax_loss_harvest(holdings) == []


class TestRebalanceDrift:
    def test_detects_high_drift(self):
        holdings = [
            {"scheme_name": "Equity", "category": "Large Cap", "current_value": 90000},
            {"scheme_name": "Debt", "category": "Debt Fund", "current_value": 10000},
        ]
        result = detect_rebalance_drift(holdings, target_equity_pct=60)
        assert result["drift_detected"] is True
        assert result["severity"] == "high"

    def test_no_drift_when_balanced(self):
        holdings = [
            {"scheme_name": "Equity", "category": "Large Cap", "current_value": 60000},
            {"scheme_name": "Debt", "category": "Debt Fund", "current_value": 40000},
        ]
        result = detect_rebalance_drift(holdings, target_equity_pct=60)
        assert result["drift_detected"] is False


class TestManagerChange:
    def test_flags_new_manager(self):
        fund = {"scheme_code": "1", "scheme_name": "F", "fund_manager": "New", "fund_manager_tenure_years": 0.2}
        result = check_manager_change(fund)
        assert result is not None
        assert "New" in result["alert"]

    def test_no_flag_for_veteran(self):
        fund = {"scheme_code": "1", "scheme_name": "F", "fund_manager": "Old", "fund_manager_tenure_years": 5.0}
        assert check_manager_change(fund) is None


class TestPeerPercentile:
    def test_calculates_percentile(self):
        fund = {"return_1y": 15}
        peers = [{"return_1y": v} for v in [5, 10, 15, 20, 25]]
        result = compute_peer_percentile(fund, peers)
        assert result["percentile"] == 60
        assert result["rank"] == 3


class TestERTrend:
    def test_flags_expensive_fund(self):
        fund = {"scheme_code": "1", "scheme_name": "F", "category": "Equity Scheme - Large Cap Fund", "expense_ratio": 2.0}
        result = detect_er_trend(fund)
        assert result is not None
        assert result["premium_pct"] > 100

    def test_no_flag_for_cheap_fund(self):
        fund = {"scheme_code": "1", "scheme_name": "F", "category": "Equity Scheme - Large Cap Fund", "expense_ratio": 0.5}
        assert detect_er_trend(fund) is None


class TestNormalizeCategory:
    def test_large_cap(self):
        assert _normalize_category("Equity Scheme - Large Cap Fund") == "large_cap"

    def test_mid_cap(self):
        assert _normalize_category("Equity Scheme - Mid Cap Fund") == "mid_cap"

    def test_flexi_cap(self):
        assert _normalize_category("Equity Scheme - Flexi Cap Fund") == "flexi_cap"

    def test_unknown(self):
        assert _normalize_category("Something Completely Random") == "unknown"

class TestRecommendationFixes:
    """Smoke tests locking in the Phase 1-4 fixes for bad recommendations.

    These guard against regressions of:
      - score scale compression (cap raised 7.5 -> 9.0 in ML scorer)
      - bubble guards (penalize hot 1Y returns with weak 5Y)
      - debt-fund yield-based scoring (don't punish near-zero Sharpe)
      - index-fund cost-weighted scoring (low-ER index funds win)
      - Sharpe data-quality guards (negative Sharpe with strong CAGR is bad data)
    """

    def _make_fund(self, **overrides):
        base = {
            "scheme_code": "100001", "scheme_name": "Test Fund",
            "category": "Equity Scheme - Large Cap Fund",
            "return_1y": 12.0, "return_3y": 15.0, "return_5y": 14.0,
            "expense_ratio": 0.8, "sharpe_ratio": 1.0,
            "alpha": 1.0, "beta": 0.95, "max_drawdown": -15,
            "aum_cr": 10000, "sortino_ratio": 1.5,
            "top_holdings": [{"name": f"S{i}", "percentage": 3} for i in range(10)],
            "consistency_metrics": {},
        }
        base.update(overrides)
        return base

    def test_quality_fund_with_bad_scraped_sharpe_is_not_penalized(self):
        # Parag Parikh-like: 16% 5Y CAGR with corrupt scraped Sharpe of -0.25
        fund = self._make_fund(
            scheme_code="122639",
            scheme_name="Parag Parikh Flexi Cap Fund - Direct Growth",
            category="Equity Scheme - Flexi Cap Fund",
            return_1y=18, return_3y=18, return_5y=16.5,
            sharpe_ratio=-0.25,  # Corrupt scraped value (computed on 1Y window)
            alpha=2.0, expense_ratio=0.55,
        )
        s = score_fund(fund)
        # Should NOT be Avoid — the bad Sharpe should be discarded
        assert s.recommendation in ("Hold", "Buy", "Strong Buy"), (
            f"Quality fund downgraded to {s.recommendation!r} due to bad Sharpe"
        )
        assert s.composite >= 50

    def test_bubble_fund_is_penalized(self):
        # International/Sectoral with 115% 1Y but only 14% 5Y (bubble pattern)
        fund = self._make_fund(
            category="Equity Scheme - Sectoral/Thematic Fund",
            return_1y=115, return_3y=25, return_5y=14,
            sharpe_ratio=1.5, alpha=0.5, expense_ratio=1.5,
        )
        s = score_fund(fund)
        # Returns score should reflect the bubble penalty applied
        assert s.returns_score < 9, (
            f"Bubble fund got returns_score {s.returns_score:.1f} - guard not working"
        )
        assert s.recommendation == "Hold", (
            f"115% 1Y bubble fund must be capped at Hold, got {s.recommendation!r}"
        )

    def test_extreme_runup_cannot_receive_strong_buy(self):
        fund = self._make_fund(
            category="Other Scheme - FoF Overseas",
            return_1y=187.15, return_3y=30, return_5y=18,
            sharpe_ratio=2.0, alpha=5.0, expense_ratio=0.2,
            aum_cr=50000, max_drawdown=-8,
        )
        s = score_fund(fund)

        assert s.recommendation == "Hold"
        assert s.composite <= 54
        assert any("capped at Hold" in flag for flag in s.flags)

    def test_large_runup_is_capped_at_buy(self):
        fund = self._make_fund(
            return_1y=75, return_3y=28, return_5y=20,
            sharpe_ratio=2.0, alpha=5.0, expense_ratio=0.2,
            aum_cr=50000, max_drawdown=-8,
        )
        s = score_fund(fund)

        assert s.recommendation != "Strong Buy"
        assert s.recommendation in ("Buy", "Hold")
        assert s.composite <= 69

    def test_index_fund_with_low_er_scores_well(self):
        # UTI Nifty 50 Index-like: low return alpha but rock-bottom ER
        fund = self._make_fund(
            category="Other Scheme - Index Funds",
            return_1y=14, return_3y=13, return_5y=14,
            sharpe_ratio=0.85, alpha=-0.5, expense_ratio=0.10,
            aum_cr=15000, beta=1.0,
        )
        s = score_fund(fund)
        # Cost-weighted scoring: low-ER index funds should be at least Hold
        assert s.recommendation in ("Hold", "Buy", "Strong Buy"), (
            f"Low-ER index fund recommendation: {s.recommendation!r}"
        )
        assert s.cost_score >= 8, (
            f"Index fund cost_score only {s.cost_score:.1f} for ER 0.10%"
        )

    def test_debt_fund_with_zero_sharpe_not_punished(self):
        # Liquid fund: 7% return, near-zero Sharpe (structural)
        fund = self._make_fund(
            category="Debt Scheme - Liquid Fund",
            return_1y=7.2, return_3y=7.0, return_5y=6.8,
            sharpe_ratio=0.05, alpha=0, beta=0.05, max_drawdown=-0.5,
            expense_ratio=0.2, aum_cr=20000, std_deviation=0.8,
        )
        s = score_fund(fund)
        # Debt scoring: yield-based, not Sharpe-based - should be at least Hold
        assert s.risk_adjusted_score >= 5, (
            f"Debt fund risk_adj score {s.risk_adjusted_score:.1f} - yield fallback failed"
        )

    def test_closed_end_and_segregated_funds_excluded_from_ranking(self):
        """FMPs, FHFs, segregated portfolios, and series-numbered closed-end
        schemes must not appear in top picks — they aren't investable today."""
        funds = [
            # Real, investable funds — should appear in ranking
            {"scheme_code": "g1", "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
             "category": "Equity Scheme - Flexi Cap Fund", "return_1y": 25, "return_3y": 22,
             "sharpe_ratio": 1.4, "expense_ratio": 0.6, "aum_cr": 100000},
            {"scheme_code": "g2", "scheme_name": "HDFC Mid-Cap Opportunities Fund - Direct Plan",
             "category": "Equity Scheme - Mid Cap Fund", "return_1y": 30, "return_3y": 28,
             "sharpe_ratio": 1.5, "expense_ratio": 0.7, "aum_cr": 80000},
            # Closed-end / dead funds — must be filtered out
            {"scheme_code": "b1", "scheme_name": "HDFC Equity Opp Fund - II 1126D May 2017 SR.32 - Direct Plan",
             "category": "Growth", "return_1y": 62, "expense_ratio": 0.5, "aum_cr": 100},
            {"scheme_code": "b2", "scheme_name": "Reliance Fixed Horizon Fund - XXIV - Series 15 - Direct Growth",
             "category": "1099 Days", "return_1y": 8, "expense_ratio": 0.5, "aum_cr": 50},
            {"scheme_code": "b3", "scheme_name": "UTI Regular Saving Fund (Segregated - 17022020) - Direct - Growth",
             "category": "Conservative Hybrid", "return_1y": 247, "expense_ratio": 1.0, "aum_cr": 17},
            {"scheme_code": "b4", "scheme_name": "Nippon Credit Risk Segregated Portfolio 1 - Direct Growth",
             "category": "Credit Risk", "return_1y": 231, "expense_ratio": 1.0, "aum_cr": 10},
            {"scheme_code": "b5", "scheme_name": "Bharat Consumption Series 4 - Direct Growth",
             "category": "Equity Scheme - Sectoral", "return_1y": 15, "expense_ratio": 1.5, "aum_cr": 50},
            {"scheme_code": "b6", "scheme_name": "ICICI Prudential Blended Plan A - Direct Plan",
             "category": "FV Rs 32.161", "return_1y": 6, "expense_ratio": 0.5, "aum_cr": 5},
            {"scheme_code": "b7", "scheme_name": "ICICI Prudential Interval Fund IV - Direct Growth",
             "category": "Debt Scheme - Interval Fund", "return_1y": 7, "expense_ratio": 0.3, "aum_cr": 20},
            {"scheme_code": "b8", "scheme_name": "SBI Capital Protection Oriented Fund Series A - Direct Plan",
             "category": "Other", "return_1y": 7, "expense_ratio": 1.0, "aum_cr": 30},
        ]
        ranked = rank_funds_by_category(funds)
        all_codes = {s.scheme_code for picks in ranked.values() for s in picks}
        # Good funds present
        assert "g1" in all_codes, "Real flexi cap fund must be ranked"
        assert "g2" in all_codes, "Real mid cap fund must be ranked"
        # Closed-end/segregated MUST be excluded
        for bad_code in ("b1", "b2", "b3", "b4", "b5", "b6", "b7", "b8"):
            assert bad_code not in all_codes, (
                f"Dead/closed-end fund {bad_code} must NOT appear in top picks"
            )
