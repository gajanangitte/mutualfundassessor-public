"""Unit tests for the fund scoring engine (pure functions — no DB/HTTP)."""

from datetime import datetime, timedelta

import pytest

from app.services.analysis.fund_scorer import (
    SCORING_DIMENSIONS, WEIGHT_PROFILES, VERDICT_THRESHOLDS, _WEIGHT_KEYS,
    normalize_weights, _normalize_category, _profile_name_for_category,
    _verdict_for_composite, compute_category_percentiles, enrich_fund_from_nav,
    score_fund, rank_funds_by_category,
)
from app.services.ml.category_inference import (
    infer_market_cap,
    infer_portfolio_market_cap,
    infer_portfolio_sectors,
    infer_sectors,
)


# --------------------------------------------------------------------------
# Weight profiles & dimensions
# --------------------------------------------------------------------------
class TestWeightProfiles:
    def test_all_profiles_sum_to_one(self):
        for name, w in WEIGHT_PROFILES.items():
            assert abs(sum(w.values()) - 1.0) < 1e-9, f"{name} sums to {sum(w.values())}"

    def test_all_profiles_have_all_six_dimensions(self):
        for name, w in WEIGHT_PROFILES.items():
            assert set(w.keys()) == set(_WEIGHT_KEYS), name

    def test_dimensions_match_weight_keys(self):
        assert set(SCORING_DIMENSIONS.keys()) == set(_WEIGHT_KEYS)
        assert len(_WEIGHT_KEYS) == 6

    def test_equity_default_is_returns_and_consistency_heavy(self):
        eq = WEIGHT_PROFILES["equity"]
        assert eq["returns"] == 0.30
        assert eq["consistency"] == 0.35

    def test_index_profile_is_cost_dominant(self):
        assert WEIGHT_PROFILES["index"]["cost"] == 0.40


# --------------------------------------------------------------------------
# Category → profile mapping
# --------------------------------------------------------------------------
class TestProfileForCategory:
    @pytest.mark.parametrize("cat,profile", [
        ("large_cap", "equity"),
        ("flexi_cap", "equity"),
        ("elss", "equity"),
        ("value", "value_focused"),
        ("focused", "value_focused"),
        ("sectoral", "sectoral"),
        ("index", "index"),
        ("index_broad", "index"),
        ("debt_short", "debt"),
        ("debt_gilt", "debt"),
        ("arbitrage", "low_risk_hybrid"),
        ("equity_savings", "low_risk_hybrid"),
        ("conservative_hybrid", "low_risk_hybrid"),
        ("gold", "commodity"),
        ("silver", "commodity"),
        ("multi_asset", "multi_asset"),
        ("balanced_advantage", "multi_asset"),
        ("something_unknown", "equity"),   # default fallback
    ])
    def test_mapping(self, cat, profile):
        assert _profile_name_for_category(cat) == profile


# --------------------------------------------------------------------------
# normalize_weights
# --------------------------------------------------------------------------
class TestNormalizeWeights:
    def test_normalizes_to_one(self):
        w = normalize_weights({k: 1 for k in _WEIGHT_KEYS})
        assert abs(sum(w.values()) - 1.0) < 1e-9
        for v in w.values():
            assert abs(v - 1 / 6) < 1e-9

    def test_missing_keys_treated_as_zero(self):
        w = normalize_weights({"returns": 3, "cost": 1})
        assert abs(sum(w.values()) - 1.0) < 1e-9
        assert w["returns"] == 0.75
        assert w["cost"] == 0.25
        assert w["downside"] == 0.0

    def test_negative_values_clamped_to_zero(self):
        w = normalize_weights({"returns": 1, "cost": -5})
        assert w["cost"] == 0.0
        assert w["returns"] == 1.0

    def test_empty_falls_back_to_equity(self):
        assert normalize_weights({}) == WEIGHT_PROFILES["equity"]

    def test_all_zero_falls_back_to_equity(self):
        assert normalize_weights({k: 0 for k in _WEIGHT_KEYS}) == WEIGHT_PROFILES["equity"]

    def test_non_numeric_falls_back(self):
        # Non-numeric values raise inside float(); normalize guards via `or 0`
        assert normalize_weights({"returns": None}) == WEIGHT_PROFILES["equity"]


# --------------------------------------------------------------------------
# Verdict thresholds
# --------------------------------------------------------------------------
class TestVerdict:
    @pytest.mark.parametrize("composite,verdict", [
        (100, "Strong Buy"), (70, "Strong Buy"), (69.9, "Buy"),
        (55, "Buy"), (54.9, "Hold"), (40, "Hold"), (39.9, "Underweight"),
        (25, "Underweight"), (24.9, "Avoid"), (0, "Avoid"),
    ])
    def test_thresholds(self, composite, verdict):
        assert _verdict_for_composite(composite) == verdict

    def test_thresholds_are_descending(self):
        mins = [t for t, _ in VERDICT_THRESHOLDS]
        assert mins == sorted(mins, reverse=True)


# --------------------------------------------------------------------------
# score_fund with weight_override
# --------------------------------------------------------------------------
def _fund(code, name, cat, **kw):
    base = {"scheme_code": code, "scheme_name": name, "category": cat}
    base.update(kw)
    return base


class TestScoreFundOverride:
    EQUITY = _fund(
        "E1", "Test Flexi Cap Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
        return_1y=12, return_3y=16, return_5y=15, expense_ratio=0.6,
        sharpe_ratio=0.9, sortino_ratio=1.1, alpha=2, beta=0.9,
        max_drawdown=-30, aum_cr=50000,
    )

    def test_default_matches_explicit_equity_override(self):
        a = score_fund(self.EQUITY)
        b = score_fund(self.EQUITY, weight_override=WEIGHT_PROFILES["equity"])
        assert round(a.composite, 6) == round(b.composite, 6)

    def test_returns_only_override_equals_returns_subscore(self):
        s = score_fund(self.EQUITY, weight_override={"returns": 1})
        assert abs(s.composite - s.returns_score * 10) < 0.5

    def test_cost_only_override_equals_cost_subscore(self):
        s = score_fund(self.EQUITY, weight_override={"cost": 1})
        assert abs(s.composite - s.cost_score * 10) < 0.5

    def test_override_is_normalized(self):
        # Passing unnormalized weights gives the same result as normalized ones
        a = score_fund(self.EQUITY, weight_override={"returns": 2, "cost": 2})
        b = score_fund(self.EQUITY, weight_override={"returns": 0.5, "cost": 0.5})
        assert round(a.composite, 6) == round(b.composite, 6)


# --------------------------------------------------------------------------
# rank_funds_by_category with weight_override
# --------------------------------------------------------------------------
class TestRankOverride:
    FUNDS = [
        _fund("R1", "Cheap Flexi Cap Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
              return_1y=9, return_3y=12, return_5y=11, expense_ratio=0.3, sharpe_ratio=1.0, aum_cr=15000),
        _fund("R2", "Hot Flexi Cap Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
              return_1y=28, return_3y=22, return_5y=13, expense_ratio=1.9, sharpe_ratio=0.6, aum_cr=600),
    ]

    def test_cost_weight_favours_cheap_fund(self):
        ranked = rank_funds_by_category(self.FUNDS, weight_override={"cost": 1})
        top = ranked["flexi_cap"][0]
        assert top.scheme_code == "R1"

    def test_returns_weight_favours_hot_fund(self):
        ranked = rank_funds_by_category(self.FUNDS, weight_override={"returns": 1})
        top = ranked["flexi_cap"][0]
        assert top.scheme_code == "R2"

    def test_default_no_override_still_ranks(self):
        ranked = rank_funds_by_category(self.FUNDS)
        assert "flexi_cap" in ranked
        assert len(ranked["flexi_cap"]) == 2


class TestRankingContext:
    def test_peer_context_limits_strongest_band_to_top_twenty_percent(self):
        funds = [
            _fund(
                f"I{i}",
                f"Example Nifty 50 Index Fund {i} - Direct Growth",
                "Other Scheme - Index Funds",
                return_1y=18 - i * 0.2,
                return_3y=16 - i * 0.1,
                return_5y=14 - i * 0.1,
                expense_ratio=0.1 + i * 0.01,
                sharpe_ratio=1.1,
                sortino_ratio=1.4,
                alpha=0,
                beta=1,
                max_drawdown=-18,
                aum_cr=10000,
                top_holdings=[{"percentage": 5}, {"percentage": 4}],
            )
            for i in range(10)
        ]

        scores = rank_funds_by_category(funds)["index_broad"]

        assert sum(score.recommendation == "Strong Buy" for score in scores) <= 2
        assert scores[0].peer_rank == 1
        assert scores[0].peer_count == 10
        assert scores[0].peer_percentile == 100
        assert scores[0].peer_tier == "Top Tier"
        assert scores[-1].peer_tier == "Lower Tier"

    def test_unknown_categories_are_not_ranked(self):
        ranked = rank_funds_by_category([
            _fund(
                "U1",
                "Unclassifiable Fund - Direct Growth",
                "Direct",
                return_1y=10,
                return_3y=10,
            )
        ])
        assert ranked == {}

    def test_equal_scores_share_rank_and_are_input_order_stable(self):
        tied = [
            _fund(
                code,
                f"Tied Flexi Cap Fund {code} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_1y=18,
                return_3y=16,
                return_5y=15,
                expense_ratio=0.5,
                sharpe_ratio=1.1,
                aum_cr=10000,
            )
            for code in ("A", "B")
        ]
        lower = [
            _fund(
                f"L{index}",
                f"Lower Flexi Cap Fund {index} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_1y=6 - index,
                return_3y=7 - index,
                return_5y=8 - index,
                expense_ratio=1.5,
                sharpe_ratio=0.3,
                aum_cr=500,
            )
            for index in range(3)
        ]

        forward = rank_funds_by_category([*tied, *lower])["flexi_cap"]
        reversed_order = rank_funds_by_category([*reversed(lower), *reversed(tied)])["flexi_cap"]
        forward_by_code = {score.scheme_code: score for score in forward}

        assert [score.scheme_code for score in forward] == [
            score.scheme_code for score in reversed_order
        ]
        assert forward_by_code["A"].composite == forward_by_code["B"].composite
        assert forward_by_code["A"].peer_rank == forward_by_code["B"].peer_rank == 1
        assert forward_by_code["A"].peer_percentile == forward_by_code["B"].peer_percentile

    def test_critical_concentration_warning_blocks_strongest_band(self):
        funds = [
            _fund(
                f"C{i}",
                f"Concentrated Flexi Cap Fund {i} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_1y=18,
                return_3y=17,
                return_5y=16,
                expense_ratio=0.4,
                sharpe_ratio=1.3,
                alpha=3,
                beta=0.9,
                max_drawdown=-18,
                aum_cr=20000,
                top_holdings=[
                    {"percentage": 15},
                    {"percentage": 10},
                    {"percentage": 8},
                    {"percentage": 7},
                    {"percentage": 6},
                ],
            )
            for i in range(5)
        ]

        scores = rank_funds_by_category(funds)["flexi_cap"]

        assert all(score.recommendation != "Strong Buy" for score in scores)
        assert any("Highest holding is" in flag for flag in scores[0].flags)

    def test_portfolio_health_cohorts_do_not_mix_direct_and_regular_plans(self):
        funds = [
            _fund(
                f"D{i}",
                f"Direct Peer {i} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_1y=20 - i,
                return_3y=18 - i,
                return_5y=16 - i,
            )
            for i in range(5)
        ] + [
            _fund(
                f"R{i}",
                f"Regular Peer {i} - Regular Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_1y=10 - i,
                return_3y=9 - i,
                return_5y=8 - i,
            )
            for i in range(5)
        ]

        ranked = rank_funds_by_category(funds, direct_growth_only=False)
        by_code = {score.scheme_code: score for score in ranked["flexi_cap"]}

        assert by_code["D0"].peer_count == 5
        assert by_code["R0"].peer_count == 5
        assert by_code["D0"].peer_rank == 1
        assert by_code["R0"].peer_rank == 1

    def test_five_year_only_funds_receive_return_percentiles(self):
        funds = [
            _fund(
                str(index),
                f"Five Year Peer {index} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_5y=value,
            )
            for index, value in enumerate((10, 12, 14), start=1)
        ]

        result = compute_category_percentiles(funds[-1], funds)

        assert result["peer_count"] == 3
        assert result["rankings"]["return_5y"] == {
            "percentile": 100.0,
            "rank": 1,
            "total": 3,
            "label": "5Y Return",
            "badge": "🥇",
        }


class TestScoreFundSanity:
    def test_good_fund_outscores_bad_fund(self):
        good = score_fund(_fund("G", "Good Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
                                return_1y=18, return_3y=20, return_5y=17, expense_ratio=0.4,
                                sharpe_ratio=1.4, alpha=4, beta=0.85, max_drawdown=-20, aum_cr=40000))
        bad = score_fund(_fund("B", "Bad Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
                               return_1y=-8, return_3y=2, return_5y=3, expense_ratio=2.4,
                               sharpe_ratio=-0.3, alpha=-5, beta=1.3, max_drawdown=-55, aum_cr=80))
        assert good.composite > bad.composite

    def test_zero_values_are_not_treated_as_missing(self):
        scored = score_fund(_fund(
            "ZERO",
            "Zero Value Flexi Cap Fund - Direct Growth",
            "Equity Scheme - Flexi Cap Fund",
            return_1y=0,
            return_3y=0,
            return_5y=0,
            expense_ratio=0,
            sharpe_ratio=0,
            alpha=0,
            max_drawdown=0,
            aum_cr=1000,
        ))

        assert scored.cost_score == 10
        assert scored.concentration_score == 5
        assert "cost" not in scored.missing_factors
        assert "concentration" in scored.missing_factors
        assert not any("Less than 3 years" in flag for flag in scored.flags)
        assert not any("Expense ratio not available" in flag for flag in scored.flags)

    def test_nav_enrichment_preserves_explicit_zero_metrics(self):
        fund = {
            "return_3y": 0,
            "return_5y": 0,
            "max_drawdown": 0,
            "historical_nav": [{"date": "01-01-2026", "nav": "100"}] * 30,
        }

        assert enrich_fund_from_nav(fund) == fund

    def test_nav_enrichment_accepts_unsorted_iso_dates(self):
        latest = datetime(2026, 1, 1)
        nav_entries = [
            {
                "date": (latest - timedelta(days=days)).strftime("%Y-%m-%d"),
                "nav": str(200 - days / 365 * 10),
            }
            for days in range(0, 1826, 30)
        ]
        nav_entries.extend([
            {"date": (latest - timedelta(days=3 * 365)).strftime("%Y-%m-%d"), "nav": "150"},
            {"date": (latest - timedelta(days=5 * 365)).strftime("%Y-%m-%d"), "nav": "120"},
        ])

        enriched = enrich_fund_from_nav({"historical_nav": list(reversed(nav_entries))})

        assert enriched["return_3y"] > 0
        assert enriched["return_5y"] > 0
        assert enriched["max_drawdown_3y"] == 0

    def test_zero_three_year_return_is_used_when_sharpe_is_missing(self):
        scored = score_fund(_fund(
            "ZERO3",
            "Zero Three Year Flexi Cap Fund - Direct Growth",
            "Equity Scheme - Flexi Cap Fund",
            return_1y=30,
            return_3y=0,
            return_5y=5,
            expense_ratio=0.5,
            sharpe_ratio=None,
            alpha=None,
            max_drawdown=-20,
            aum_cr=1000,
        ))

        assert scored.risk_adjusted_score == 4

    def test_missing_downside_data_uses_neutral_midpoint(self):
        scored = score_fund(_fund(
            "NODD",
            "No Drawdown Flexi Cap Fund - Direct Growth",
            "Equity Scheme - Flexi Cap Fund",
            return_1y=12,
            return_3y=14,
            return_5y=13,
            expense_ratio=0.5,
            aum_cr=1000,
        ))

        assert scored.downside_score == 5
        assert "downside" in scored.missing_factors

    def test_five_year_only_funds_use_five_year_peer_returns(self):
        peers = [
            _fund(
                str(value),
                f"Five Year Peer {value} - Direct Growth",
                "Equity Scheme - Flexi Cap Fund",
                return_5y=value,
            )
            for value in (5, 10, 15, 20, 25)
        ]

        scored = score_fund(peers[3], category_peers=peers)

        assert 8.3 <= scored.returns_score <= 8.5
        assert not any("Less than 3 years" in flag for flag in scored.flags)

    def test_missing_one_year_return_is_not_scored_as_zero(self):
        target = _fund(
            "NO1Y",
            "No One Year Flexi Cap Fund - Direct Growth",
            "Equity Scheme - Flexi Cap Fund",
            return_3y=15,
            return_5y=20,
        )
        peers = [
            target,
            *[
                _fund(
                    str(index),
                    f"Peer {index} - Direct Growth",
                    "Equity Scheme - Flexi Cap Fund",
                    return_1y=15,
                    return_3y=14,
                    return_5y=13,
                )
                for index in range(4)
            ],
        ]

        scored = score_fund(target, category_peers=peers)

        assert scored.returns_score >= 7
        assert not any("1Y return" in flag for flag in scored.flags)

    def test_malformed_legacy_turnover_is_treated_as_unavailable(self):
        base = _fund(
            "TURN",
            "Turnover Flexi Cap Fund - Direct Growth",
            "Equity Scheme - Flexi Cap Fund",
            return_1y=12,
            return_3y=14,
            return_5y=13,
            expense_ratio=0.5,
            sharpe_ratio=1,
            aum_cr=1000,
        )

        without_turnover = score_fund(base)
        malformed_turnover = score_fund({**base, "portfolio_turnover": "211.78 / 362.85"})

        assert malformed_turnover.composite == without_turnover.composite
        assert not any("turnover" in flag.lower() for flag in malformed_turnover.flags)


class TestCategoryCorrections:
    @pytest.mark.parametrize("banking_label", [
        "Debt Scheme - Banking and PSU Fund",
        "Debt Scheme - Banking & PSU Fund",
    ])
    def test_banking_and_psu_debt_is_not_inferred_as_banking_equity(self, banking_label):
        name = "Example Banking and PSU Fund - Direct Growth"

        assert infer_market_cap(name, banking_label) == {
            "large_cap": 0,
            "mid_cap": 0,
            "small_cap": 0,
        }
        assert infer_sectors(name, banking_label) == []

    def test_income_plus_arbitrage_is_not_misread_as_us_exposure(self):
        assert _normalize_category(
            "Other Scheme - FoF Domestic",
            "ICICI Prudential Income Plus Arbitrage Active FoF - Direct Growth",
        ) == "arbitrage"

    def test_global_fof_remains_international(self):
        assert _normalize_category(
            "Other Scheme - FoF Domestic",
            "Example Global Innovation FoF - Direct Growth",
        ) == "international"

    def test_precise_name_inference_recovers_invalid_provider_category(self):
        assert _normalize_category(
            "Formerly Known as IIFL Mutual Fund",
            "360 ONE Focused Equity Fund - Direct Growth",
        ) == "focused"

    def test_dividend_yield_growth_fund_is_not_filtered_as_distribution(self):
        ranked = rank_funds_by_category([
            _fund(
                "DY1",
                "Example Dividend Yield Fund - Direct Growth",
                "Equity Scheme - Dividend Yield Fund",
                return_1y=12,
                return_3y=14,
                return_5y=13,
            )
        ])

        assert ranked["dividend_yield"][0].scheme_code == "DY1"

    @pytest.mark.parametrize("category,name,expected", [
        ("Debt Scheme - Floater Fund", "Example Floater Fund - Direct Growth", "debt_floater"),
        ("Debt Scheme - Medium Duration Fund", "Example Medium Duration Fund - Direct Growth", "debt_medium"),
        ("Debt Scheme - Long Duration Fund", "Example Long Duration Fund - Direct Growth", "debt_long"),
        (
            "Other Scheme - Index Funds",
            "Example CRISIL IBX Gilt Index June 2033 Fund - Direct Growth",
            "debt_target_maturity",
        ),
    ])
    def test_debt_strategies_use_distinct_buckets(self, category, name, expected):
        assert _normalize_category(category, name) == expected

    def test_unknown_inference_does_not_invent_flexi_cap_exposure(self):
        assert infer_market_cap("Unclassifiable Fund", "Direct") == {
            "large_cap": 0,
            "mid_cap": 0,
            "small_cap": 0,
        }
        assert infer_sectors("Unclassifiable Fund", "Direct") == []

    def test_unknown_portfolio_does_not_produce_zero_allocation_advice(self):
        assert infer_portfolio_market_cap([
            {"scheme_name": "Unclassifiable Fund", "category": "Direct", "invested_amount": 1000},
        ]) == {}

    def test_sector_inference_suppresses_unrepresentative_classified_slice(self):
        assert infer_portfolio_sectors([
            {
                "scheme_name": "Example Large Cap Fund",
                "category": "Large Cap",
                "invested_amount": 1000,
            },
            {
                "scheme_name": "Unclassifiable Fund",
                "category": "Direct",
                "invested_amount": 9000,
            },
        ]) == []

    def test_sector_inference_exposes_unclassified_portfolio_share(self):
        sectors = infer_portfolio_sectors([
            {
                "scheme_name": "Example Large Cap Fund",
                "category": "Large Cap",
                "invested_amount": 6000,
            },
            {
                "scheme_name": "Unclassifiable Fund",
                "category": "Direct",
                "invested_amount": 4000,
            },
        ])

        assert sectors[-1] == {"sector": "Unclassified", "percentage": 40.0}
        assert sum(sector["percentage"] for sector in sectors) == pytest.approx(100.0)

    def test_market_cap_inference_requires_representative_coverage(self):
        mostly_unknown = [
            {"scheme_name": "Example Large Cap Fund", "category": "Large Cap", "invested_amount": 500},
            {"scheme_name": "Unclassifiable Fund", "category": "Direct", "invested_amount": 500},
        ]
        sufficiently_classified = [
            {"scheme_name": "Example Large Cap Fund", "category": "Large Cap", "invested_amount": 600},
            {"scheme_name": "Unclassifiable Fund", "category": "Direct", "invested_amount": 400},
        ]

        assert infer_portfolio_market_cap(mostly_unknown) == {}
        inferred = infer_portfolio_market_cap(sufficiently_classified)
        assert round(sum(inferred.values()), 1) == 100


class TestCategoryPercentiles:
    def test_lowest_expense_ratio_is_rank_one_and_100th_percentile(self):
        peers = [
            {
                "scheme_code": str(index),
                "scheme_name": f"Peer {index} - Direct Growth",
                "category": "Equity Scheme - Flexi Cap Fund",
                "expense_ratio": expense,
            }
            for index, expense in enumerate([0.1, 0.2, 0.3, 0.4, 0.5])
        ]

        result = compute_category_percentiles(peers[0], peers)

        assert result["rankings"]["expense_ratio"]["rank"] == 1
        assert result["rankings"]["expense_ratio"]["percentile"] == 100

    def test_direct_growth_percentiles_exclude_regular_plan_peers(self):
        target = {
            "scheme_code": "D1",
            "scheme_name": "Example Flexi Cap Fund - Direct Growth",
            "category": "Equity Scheme - Flexi Cap Fund",
            "expense_ratio": 0.3,
        }
        peers = [
            target,
            {**target, "scheme_code": "D2", "scheme_name": "Peer Two - Direct Growth", "expense_ratio": 0.4},
            {**target, "scheme_code": "D3", "scheme_name": "Peer Three - Direct Growth", "expense_ratio": 0.5},
            {**target, "scheme_code": "R1", "scheme_name": "Cheap Regular Growth", "expense_ratio": 0.1},
        ]

        result = compute_category_percentiles(target, peers)

        assert result["peer_count"] == 3
        assert result["rankings"]["expense_ratio"]["rank"] == 1

    def test_dividend_yield_growth_percentiles_exclude_idcw_options(self):
        target = {
            "scheme_code": "DY1",
            "scheme_name": "Example Dividend Yield Fund - Direct Growth",
            "category": "Equity Scheme - Dividend Yield Fund",
            "expense_ratio": 0.3,
        }
        peers = [
            target,
            {**target, "scheme_code": "DY2", "scheme_name": "Peer Dividend Yield Fund - Direct Growth", "expense_ratio": 0.4},
            {**target, "scheme_code": "DY3", "scheme_name": "Third Dividend Yield Fund - Direct Growth", "expense_ratio": 0.5},
            {**target, "scheme_code": "DY4", "scheme_name": "Example Dividend Yield Fund - Direct IDCW Payout", "expense_ratio": 0.1},
        ]

        result = compute_category_percentiles(target, peers)

        assert result["peer_count"] == 3
        assert result["rankings"]["expense_ratio"]["rank"] == 1

    def test_target_missing_from_peer_input_is_added_to_rank_totals(self):
        target = {
            "scheme_code": "T",
            "scheme_name": "Target Flexi Cap Fund - Direct Growth",
            "category": "Equity Scheme - Flexi Cap Fund",
            "return_5y": 8,
        }
        peers = [
            {
                **target,
                "scheme_code": str(index),
                "scheme_name": f"Active Peer {index} - Direct Growth",
                "return_5y": value,
            }
            for index, value in enumerate((10, 12, 14), start=1)
        ]

        result = compute_category_percentiles(target, peers)

        assert result["peer_count"] == 4
        assert result["rankings"]["return_5y"]["rank"] == 4
        assert result["rankings"]["return_5y"]["total"] == 4

    def test_target_presence_uses_scheme_code_not_whole_dict_equality(self):
        target = {
            "scheme_code": "T",
            "scheme_name": "Target Flexi Cap Fund - Direct Growth",
            "category": "Equity Scheme - Flexi Cap Fund",
            "return_5y": 12,
            "fund_status": None,
        }
        peers = [
            {
                "scheme_code": "T",
                "scheme_name": "Target Flexi Cap Fund - Direct Growth",
                "category": "Equity Scheme - Flexi Cap Fund",
                "return_5y": 12,
            },
            {
                "scheme_code": "P1",
                "scheme_name": "Peer One - Direct Growth",
                "category": "Equity Scheme - Flexi Cap Fund",
                "return_5y": 10,
            },
            {
                "scheme_code": "P2",
                "scheme_name": "Peer Two - Direct Growth",
                "category": "Equity Scheme - Flexi Cap Fund",
                "return_5y": 14,
            },
        ]

        result = compute_category_percentiles(target, peers)

        assert result["peer_count"] == 3
        assert result["rankings"]["return_5y"]["total"] == 3

    def test_inactive_target_has_no_percentile_ranking(self):
        target = {
            "scheme_code": "CLOSED",
            "scheme_name": "Closed Flexi Cap Fund - Direct Growth",
            "category": "Equity Scheme - Flexi Cap Fund",
            "return_5y": 8,
            "fund_status": "likely_closed",
        }
        peers = [
            {
                **target,
                "scheme_code": str(index),
                "scheme_name": f"Active Peer {index} - Direct Growth",
                "return_5y": value,
                "fund_status": None,
            }
            for index, value in enumerate((10, 12, 14), start=1)
        ]

        result = compute_category_percentiles(target, peers)

        assert result["peer_count"] == 0
        assert result["rankings"] == {}
        assert result["unavailable_reason"] == "Percentiles are unavailable for inactive funds."


class TestDefaultsAreImmutable:
    """User weight overrides must NEVER mutate the shared system-default profiles."""

    def test_weight_profiles_unchanged_after_override_scoring(self):
        import copy
        snapshot = copy.deepcopy(WEIGHT_PROFILES)
        f = _fund("Z", "Any Flexi Cap Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
                  return_1y=10, return_3y=12, return_5y=11, expense_ratio=0.5, sharpe_ratio=1.0, aum_cr=1000)
        # Score with a wild override, and via normalize_weights fallbacks
        score_fund(f, weight_override={"cost": 999})
        score_fund(f, weight_override={})           # empty -> equity fallback
        normalize_weights({})                        # returns a copy of equity
        normalize_weights({"returns": 5})
        assert WEIGHT_PROFILES == snapshot, "system-default weight profiles were mutated!"

    def test_normalize_returns_copy_not_the_profile(self):
        w = normalize_weights({})
        w["returns"] = 123  # mutating the result must not touch WEIGHT_PROFILES
        assert WEIGHT_PROFILES["equity"]["returns"] == 0.30

    def test_default_scoring_unaffected_by_prior_override_call(self):
        f = _fund("D", "Steady Flexi Cap Fund - Direct Growth", "Equity Scheme - Flexi Cap Fund",
                  return_1y=12, return_3y=16, return_5y=15, expense_ratio=0.6, sharpe_ratio=0.9, aum_cr=50000)
        before = score_fund(f).composite
        score_fund(f, weight_override={"cost": 100})   # user override in between
        after = score_fund(f).composite
        assert before == after
