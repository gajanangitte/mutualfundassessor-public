"""Tests for the smart CSV portfolio importer — robust to messy/abbreviated headers."""

import pytest

from app.services.importers.csv_parser import (
    parse_csv, _classify_transaction, _map_columns, _norm, _parse_float,
    match_scheme_codes, merge_holdings_by_scheme_code, _combine_snapshot_sheets,
    _merge_snapshot_rows,
    _name_tokens, _option_variant, _plan_quality,
)


class TestNorm:
    def test_strips_non_alphanumeric_and_lowercases(self):
        assert _norm("Avg. NAV") == "avgnav"
        assert _norm("Inv Amt") == "invamt"
        assert _norm("Invested_Amount") == "investedamount"
        assert _norm("  Units  ") == "units"
        assert _norm("SCHEME NAME") == "schemename"


class TestParseFloat:
    @pytest.mark.parametrize("raw,expected", [
        ("1,23,456.78", 123456.78),
        ("₹5000", 5000.0),
        ("Rs. 2,000", 2000.0),
        ("INR 100", 100.0),
        ("-926.41", -926.41),
        ("12.5 units", 12.5),
        ("", None),
        ("N/A", None),
    ])
    def test_parses_messy_numbers(self, raw, expected):
        assert _parse_float(raw) == expected


def test_transaction_reversal_is_not_imported_as_purchase():
    assert _classify_transaction(
        "Sys. Investment Reversal",
        -3000,
        -20,
    ) is None


def test_same_scheme_folios_are_combined_before_confirm():
    merged = merge_holdings_by_scheme_code([
        {
            "scheme_code": "123",
            "scheme_name": "Test Fund",
            "units": 50,
            "invested_amount": 5000,
            "current_value": 6000,
            "purchase_nav": 100,
            "folio": "111",
            "transactions": [{"type": "buy", "units": 50}],
            "_transaction_count": 1,
        },
        {
            "scheme_code": "123",
            "scheme_name": "Test Fund",
            "units": 25,
            "invested_amount": 3000,
            "current_value": 3500,
            "purchase_nav": 120,
            "folio": "222",
            "transactions": [{"type": "buy", "units": 25}],
            "_transaction_count": 1,
        },
    ])

    assert len(merged) == 1
    assert merged[0]["units"] == 75
    assert merged[0]["invested_amount"] == 8000
    assert merged[0]["current_value"] == 9500
    assert merged[0]["purchase_nav"] == pytest.approx(8000 / 75)
    assert merged[0]["folio"] == "111, 222"
    assert merged[0]["_transaction_count"] == 2


def test_same_scheme_merge_is_not_saveable_when_any_row_lacks_units():
    merged = merge_holdings_by_scheme_code([
        {
            "scheme_code": "123",
            "scheme_name": "Test Fund",
            "units": None,
            "invested_amount": 5000,
            "current_value": 6000,
            "folio": "111",
        },
        {
            "scheme_code": "123",
            "scheme_name": "Test Fund",
            "units": 25,
            "invested_amount": 3000,
            "current_value": 3500,
            "folio": "222",
        },
    ])

    assert merged[0]["units"] is None
    assert merged[0]["invested_amount"] == 8000
    assert merged[0]["purchase_nav"] is None
    assert merged[0]["_cost_basis_unavailable"] is True


class TestColumnMapping:
    def test_maps_full_length_headers(self):
        cm = _map_columns(["Scheme Name", "Units", "Invested Amount", "Current Value", "Average NAV"])
        assert cm["scheme_name"] == "Scheme Name"
        assert cm["units"] == "Units"
        assert cm["invested_amount"] == "Invested Amount"
        assert cm["current_value"] == "Current Value"
        assert cm["purchase_nav"] == "Average NAV"

    def test_maps_abbreviated_headers(self):
        cm = _map_columns(["Fund", "Qty", "Inv Amt", "Cur Val", "NAV"])
        assert cm["scheme_name"] == "Fund"
        assert cm["units"] == "Qty"
        assert cm["invested_amount"] == "Inv Amt"
        assert cm["current_value"] == "Cur Val"
        assert cm["purchase_nav"] == "NAV"

    def test_avg_cost_maps_to_nav_not_invested(self):
        # "Avg. cost" is the per-unit cost (NAV), "Invested" is the amount
        cm = _map_columns(["Fund", "Units", "Avg. cost", "Invested"])
        assert cm["purchase_nav"] == "Avg. cost"
        assert cm["invested_amount"] == "Invested"

    def test_no_header_claimed_twice(self):
        cm = _map_columns(["Scheme Name", "Units", "Invested Value", "Current Value"])
        assert len(set(cm.values())) == len(cm)

    def test_weird_spacing_and_case(self):
        cm = _map_columns(["  SCHEME  NAME ", " units ", "Invested   Amount"])
        assert "scheme_name" in cm and "units" in cm and "invested_amount" in cm


class TestParseCSV:
    def _first(self, csv):
        rows = parse_csv(csv)
        assert rows, "expected at least one row"
        return rows[0]

    def test_groww_format(self):
        r = self._first("Scheme Name,Folio Number,Units,Avg. NAV,Invested Value,Current Value\n"
                         "Axis Bluechip Direct,123,100,60,6000,7000")
        assert r["scheme_name"] == "Axis Bluechip Direct"
        assert r["units"] == 100.0
        assert r["invested_amount"] == 6000.0
        assert r["current_value"] == 7000.0

    def test_minimal_fund_and_units_file(self):
        row = self._first("Fund,Units\nTest Fund,25")
        assert row["scheme_name"] == "Test Fund"
        assert row["units"] == 25

    def test_minimal_scheme_and_invested_amount_file(self):
        row = self._first("Scheme Name,Invested Amount\nTest Fund,5000")
        assert row["scheme_name"] == "Test Fund"
        assert row["invested_amount"] == 5000

    def test_zerodha_format(self):
        r = self._first("Tradingsymbol,Fund,Units,Avg. cost,Invested,Cur. val\n"
                         "INF204,SBI Bluechip Direct,50,80,4000,4500")
        assert "SBI Bluechip" in r["scheme_name"]
        assert r["units"] == 50.0
        assert r["invested_amount"] == 4000.0
        assert r["current_value"] == 4500.0

    def test_kuvera_with_sip(self):
        r = self._first("Fund Name,Folio,Units,Average NAV,Invested Amount,Current Value,SIP Amount\n"
                         "Mirae Large Cap Direct,999,30,100,3000,3600,1000")
        assert r["is_sip"] is True
        assert r["sip_amount"] == 1000.0

    def test_abbreviated_headers(self):
        r = self._first("Fund,Qty,Inv Amt,Cur Val,NAV\nHDFC Mid Cap Direct,50,40000,55000,120")
        assert r["scheme_name"] == "HDFC Mid Cap Direct"
        assert r["units"] == 50.0
        assert r["invested_amount"] == 40000.0
        assert r["current_value"] == 55000.0
        assert r["purchase_nav"] == 120.0
        assert r["current_nav"] is None

    def test_alternate_abbreviations(self):
        r = self._first("MF Name,Units Held,Amount Invested,Mkt Value\nSBI Small Cap Direct,10,1000,1200")
        assert r["scheme_name"] == "SBI Small Cap Direct"
        assert r["units"] == 10.0
        assert r["invested_amount"] == 1000.0
        assert r["current_value"] == 1200.0

    def test_rupee_prefixed_values(self):
        r = self._first('Fund Name,Units,Invested (Rs.),Current (Rs.)\n'
                        'Nippon Small Direct,20,"Rs. 2,000","Rs. 2,500"')
        assert r["invested_amount"] == 2000.0
        assert r["current_value"] == 2500.0

    def test_type_column_marks_sip(self):
        r = self._first("Scheme Name,Units,Invested Amount,Type\nAxis Direct,10,1000,SIP")
        assert r["is_sip"] is True

    def test_skips_totals_row(self):
        rows = parse_csv("Scheme Name,Units,Invested Amount\nAxis Direct,10,1000\nTotal,,5000")
        assert len(rows) == 1
        assert rows[0]["scheme_name"] == "Axis Direct"

    def test_tab_delimited(self):
        r = self._first("Scheme Name\tUnits\tInvested Amount\nAxis Direct\t10\t1000")
        assert r["scheme_name"] == "Axis Direct"
        assert r["units"] == 10.0

    def test_semicolon_delimited(self):
        r = self._first("Scheme Name;Units;Invested Amount\nAxis Direct;10;1000")
        assert r["units"] == 10.0

    def test_raises_on_missing_columns(self):
        with pytest.raises(ValueError):
            parse_csv("Random,Columns,Here\na,b,c")

    def test_bytes_input_with_bom(self):
        content = "\ufeffScheme Name,Units,Invested Amount\nAxis Direct,10,1000".encode("utf-8")
        rows = parse_csv(content)
        assert rows[0]["scheme_name"] == "Axis Direct"


class TestExportRoundTrip:
    """The app's OWN CSV export must re-import cleanly (the reported concern)."""

    # Mirrors frontend/src/lib/exporters.js holdingsToCSV header + row shape.
    EXPORT_CSV = (
        "Scheme Code,Scheme Name,Category,Units,Purchase NAV,Current NAV,"
        "Invested Amount,Current Value,Gain,Gain %,Type,SIP Amount,Purchase Date\r\n"
        "122639,Parag Parikh Flexi Cap Fund - Direct Growth,Flexi Cap,543.21,62.1,90.34,"
        "50000,49073.59,-926.41,-1.85,SIP,5000,2023-04-01\r\n"
        '120503,"HDFC Mid-Cap, Direct",Mid Cap,210.5,155.2,,40000,58000,18000,45,Lumpsum,,'
    )

    def test_roundtrip_parses_all_rows(self):
        rows = parse_csv(self.EXPORT_CSV)
        assert len(rows) == 2

    def test_roundtrip_preserves_values(self):
        rows = parse_csv(self.EXPORT_CSV)
        r0 = rows[0]
        assert r0["scheme_name"] == "Parag Parikh Flexi Cap Fund - Direct Growth"
        assert r0["units"] == 543.21
        assert r0["invested_amount"] == 50000.0
        assert r0["current_value"] == 49073.59
        assert r0["purchase_nav"] == 62.1
        assert r0["is_sip"] is True

    def test_roundtrip_handles_quoted_comma_name(self):
        rows = parse_csv(self.EXPORT_CSV)
        assert rows[1]["scheme_name"] == "HDFC Mid-Cap, Direct"
        assert rows[1]["is_sip"] is False


# ── Scheme-code matching ──────────────────────────────────────────────────────

class _FakeAMFI:
    """Minimal stand-in for AMFIClient exposing fetch_all_funds()."""

    def __init__(self, funds):
        self._funds = funds

    async def fetch_all_funds(self):
        return self._funds


# A small but adversarial slice of the real AMFI universe: near-name decoys
# (Housing vs Mid-Cap, HSBC vs SBI, Flexicap vs Midcap) plus plan variants.
_UNIVERSE = [
    {"scheme_code": "120503", "scheme_name": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth"},
    {"scheme_code": "141922", "scheme_name": "HDFC Housing Opportunities Fund - Regular Plan - IDCW"},
    {"scheme_code": "119063", "scheme_name": "SBI Small Cap Fund - Direct Plan - Growth"},
    {"scheme_code": "151132", "scheme_name": "HSBC Small Cap Fund - Direct Growth"},
    {"scheme_code": "112090", "scheme_name": "Kotak Flexicap Fund - Growth"},
    {"scheme_code": "133023", "scheme_name": "Kotak Emerging Equity Fund - Direct Plan - Growth"},
    {"scheme_code": "148618", "scheme_name": "Kotak Midcap Fund - Direct Plan - Growth"},
    # Parag Parikh plan variants — matcher must prefer Direct-Growth.
    {"scheme_code": "122639", "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"},
    {"scheme_code": "153964", "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - IDCW"},
    {"scheme_code": "141537", "scheme_name": "Parag Parikh Flexi Cap Fund - Regular Plan - Growth"},
    {"scheme_code": "106236", "scheme_name": "Nippon India Large Cap Fund - Growth"},
]


def _match_one(name, universe=_UNIVERSE):
    import asyncio
    holdings = [{"scheme_name": name}]
    out = asyncio.run(match_scheme_codes(holdings, _FakeAMFI(universe)))
    return out[0]


class TestNameTokens:
    def test_drops_noise_and_plan_words(self):
        assert _name_tokens("HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth") == \
            ["hdfc", "mid", "cap", "opportunities"]

    def test_drops_abbreviated_plan_words(self):
        assert _name_tokens("HDFC Mid-Cap Opportunities Fund - Dir Gr") == \
            ["hdfc", "mid", "cap", "opportunities"]

    def test_first_token_is_amc(self):
        assert _name_tokens("SBI Small Cap Fund")[0] == "sbi"

    def test_plan_quality_prefers_direct_growth(self):
        assert _plan_quality("... - direct plan - growth") > _plan_quality("... - regular plan - growth")
        assert _plan_quality("... - direct plan - growth") > _plan_quality("... - direct plan - idcw")

    def test_option_variant_does_not_confuse_fund_identity_with_idcw(self):
        assert _option_variant("Tata Dividend Yield Fund - Direct Plan - Growth") == "growth"
        assert _option_variant("Tata Dividend Yield Fund - Direct Plan - IDCW Payout") == "idcw_payout"
        assert _option_variant("Example Fund - Direct Monthly Reinvestment") == "idcw_reinvestment"
        assert _option_variant("Tata Dividend Yield Fund - Direct Plan") is None
        assert _option_variant("Example Fund - Direct Plan - Dividend Option") == "idcw"
        assert _option_variant("Example Fund - Direct Plan - Bonus Option") == "idcw"
        assert _option_variant("Example Bond Fund - Direct Monthly Dividend") == "idcw"
        assert _option_variant("Example Bond Fund - Direct Plan - Dividend") == "idcw"


class TestSchemeMatching:
    """Regression tests locking in AMC-anchored, plan-aware matching."""

    def test_sbi_not_matched_to_hsbc(self):
        m = _match_one("SBI Small Cap Fund")
        assert m["scheme_code"] == "119063", m

    def test_hdfc_midcap_not_matched_to_housing(self):
        m = _match_one("HDFC Mid-Cap Opportunities Fund")
        assert m["scheme_code"] == "120503", m

    def test_kotak_midcap_not_matched_to_flexicap(self):
        m = _match_one("Kotak Midcap Fund")
        assert m["scheme_code"] == "148618", m

    def test_prefers_direct_growth_variant(self):
        m = _match_one("Parag Parikh Flexi Cap Fund")
        assert m["scheme_code"] == "122639", m  # Direct-Growth, not IDCW/Regular
        assert m["_match_type"] == "fuzzy"

    def test_uses_implied_nav_to_resolve_unspecified_plan(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Test Flexi Cap Fund - Direct Plan - Growth",
                "nav": 105,
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Test Flexi Cap Fund - Regular Plan - Growth",
                "nav": 100,
            },
        ]
        import asyncio
        holdings = [{
            "scheme_name": "Test Flexi Cap Fund - Growth",
            "units": 10,
            "current_value": 1000,
        }]
        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]
        assert matched["scheme_code"] == "100002", matched

    def test_explicit_plan_beats_implied_nav(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Test Flexi Cap Fund - Direct Plan - Growth",
                "nav": 105,
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Test Flexi Cap Fund - Regular Plan - Growth",
                "nav": 100,
            },
        ]
        import asyncio
        holdings = [{
            "scheme_name": "Test Flexi Cap Fund - Direct Growth",
            "units": 10,
            "current_value": 1000,
        }]
        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]
        assert matched["scheme_code"] == "100001", matched

    def test_honours_explicit_regular_plan(self):
        m = _match_one("Parag Parikh Flexi Cap Fund - Regular Growth")
        assert m["scheme_code"] == "141537", m

    def test_exact_match_wins(self):
        m = _match_one("Nippon India Large Cap Fund - Growth")
        assert m["scheme_code"] == "106236"
        assert m["_match_type"] == "exact"
        assert m["_match_score"] == 1.0

    def test_matches_official_isin_before_display_name(self):
        import asyncio
        universe = [{
            "scheme_code": "100001",
            "scheme_name": "Current Official Scheme Name - Direct Plan - Growth",
            "isin_payout": "INF000000001",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Older Provider Display Name",
            "isin": "inf-000000001",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100001"
        assert matched["_match_type"] == "exact_isin"
        assert matched["_match_score"] == 1.0
        assert matched["_source_scheme_name"] == "Older Provider Display Name"

    def test_duplicate_isin_does_not_override_exact_name(self):
        import asyncio
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "First Scheme - Direct Plan - Growth",
                "isin_payout": "INF000000001",
                "isin_reinvestment": None,
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Second Scheme - Direct Plan - Growth",
                "isin_payout": "INF000000001",
                "isin_reinvestment": None,
            },
        ]
        holdings = [{
            "scheme_name": "Second Scheme - Direct Plan - Growth",
            "isin": "INF000000001",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100002"
        assert matched["_match_type"] == "exact"

    def test_duplicate_isin_limits_fallback_and_requires_review(self):
        import asyncio
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Example Equity Fund - Direct Plan - Growth",
                "isin_payout": "INF000000001",
                "isin_reinvestment": None,
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Example Equity Fund - Regular Plan - Growth",
                "isin_payout": "INF000000001",
                "isin_reinvestment": None,
            },
            {
                "scheme_code": "100003",
                "scheme_name": "Unrelated Equity Fund - Regular Plan - Growth",
                "isin_payout": "INF000000003",
                "isin_reinvestment": None,
            },
        ]
        holdings = [{
            "scheme_name": "Example Equity Fund Regular Growth",
            "isin": "INF000000001",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100002"
        assert matched["_match_type"] == "fuzzy"

    def test_exact_name_and_conflicting_isin_require_review(self):
        import asyncio
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "isin_payout": "INF000000001",
                "isin_reinvestment": None,
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Example Fund - Regular Plan - IDCW",
                "isin_payout": "INF000000002",
                "isin_reinvestment": None,
            },
        ]
        holdings = [{
            "scheme_name": "Example Fund - Direct Plan - Growth",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100001"
        assert matched["_match_type"] == "fuzzy"
        assert "different AMFI schemes" in matched["_match_warning"]
        assert matched["_match_conflict"] is True

    def test_unique_isin_with_name_variant_conflict_requires_review(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Fund - Regular Plan - IDCW",
            "isin_payout": "INF000000002",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Example Fund Direct Growth",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100002"
        assert matched["_match_type"] == "fuzzy"
        assert "disagree on the plan or option" in matched["_match_warning"]
        assert matched["_match_conflict"] is True

    def test_explicit_direct_conflicts_with_implicit_regular_isin(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Fund - Growth",
            "isin_payout": "INF000000002",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Example Fund Direct Growth",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["_match_type"] == "fuzzy"
        assert matched["_match_conflict"] is True

    def test_generic_idcw_is_compatible_with_isin_subtype(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Fund - Direct Plan - IDCW",
            "isin_payout": "INF000000002",
            "isin_reinvestment": "INF000000003",
        }]
        holdings = [{
            "scheme_name": "Example Fund Direct IDCW",
            "isin": "INF000000003",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["scheme_code"] == "100002"
        assert matched["_match_type"] == "exact_isin"
        assert matched.get("_match_conflict") is not True

    def test_legacy_dividend_option_conflicts_with_growth_isin(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Fund - Direct Plan - Growth",
            "isin_payout": "INF000000002",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Example Fund - Direct Plan - Dividend Option",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["_match_type"] == "fuzzy"
        assert matched["_match_conflict"] is True

    def test_legacy_monthly_dividend_conflicts_with_growth_isin(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Bond Fund - Direct Plan - Growth",
            "isin_payout": "INF000000002",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Example Bond Fund - Direct Monthly Dividend",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["_match_type"] == "fuzzy"
        assert matched["_match_conflict"] is True

    def test_terminal_dividend_conflicts_with_growth_name(self):
        import asyncio
        universe = [{
            "scheme_code": "100002",
            "scheme_name": "Example Bond Fund - Direct Plan - Dividend",
            "isin_payout": "INF000000002",
            "isin_reinvestment": None,
        }]
        holdings = [{
            "scheme_name": "Example Bond Fund - Direct Plan - Growth",
            "isin": "INF000000002",
        }]

        matched = asyncio.run(
            match_scheme_codes(holdings, _FakeAMFI(universe))
        )[0]

        assert matched["_match_type"] == "fuzzy"
        assert matched["_match_conflict"] is True

    def test_implicit_regular_and_direct_are_ambiguous_when_plan_is_omitted(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "HDFC Banking and PSU Debt Fund - Direct Plan - Growth",
            },
            {
                "scheme_code": "100002",
                "scheme_name": "HDFC Banking and PSU Debt Fund - Growth",
            },
        ]
        matched = _match_one(
            "HDFC Banking and PSU Debt Fund Growth",
            universe,
        )

        assert matched["_match_type"] == "fuzzy"

    def test_dividend_identity_without_option_stays_ambiguous(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Tata Dividend Yield Fund - Direct Plan - Growth",
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Tata Dividend Yield Fund - Direct Plan - IDCW",
            },
        ]
        matched = _match_one(
            "Tata Dividend Yield Fund - Direct Plan",
            universe,
        )

        assert matched["_match_type"] == "fuzzy"

    def test_collapsed_identity_tokens_are_not_verified(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "DSP Savings Fund - Direct Plan - Growth",
            },
            {
                "scheme_code": "100002",
                "scheme_name": "DSP Regular Savings Fund - Direct Plan - Growth",
            },
        ]
        matched = _match_one(
            "DSP Regular Savings Fund Direct Growth",
            universe,
        )

        assert matched["_match_type"] == "fuzzy"

    def test_parsed_holdings_isin_drives_exact_match(self):
        import asyncio
        rows = parse_csv(
            "Scheme Name,ISIN,Units,Invested Amount\n"
            "Provider Display Name,INF000000001,10,1000\n"
        )
        universe = [{
            "scheme_code": "100001",
            "scheme_name": "Current Official Scheme Name - Direct Plan - Growth",
            "isin_payout": "INF000000001",
            "isin_reinvestment": None,
        }]

        matched = asyncio.run(
            match_scheme_codes(rows, _FakeAMFI(universe))
        )[0]

        assert rows[0]["isin"] == "INF000000001"
        assert matched["scheme_code"] == "100001"
        assert matched["_match_type"] == "exact_isin"

    def test_marks_formatting_only_name_difference_as_normalized(self):
        m = _match_one("HDFC Mid Cap Opportunities Fund - Direct Growth")
        assert m["scheme_code"] == "120503"
        assert m["_match_type"] == "normalized"
        assert m["_match_score"] == 1.0

    def test_plan_or_option_mismatch_is_not_formatting_only(self):
        universe = [{
            "scheme_code": "100001",
            "scheme_name": "Example Equity Fund - Direct Plan - Growth",
        }]
        m = _match_one(
            "Example Equity Fund - Regular Plan - IDCW",
            universe,
        )
        assert m["scheme_code"] is None
        assert m["_match_type"] == "unmatched"

    def test_idcw_payout_and_reinvestment_are_distinct(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "Tata Dividend Yield Fund - Direct Plan - Growth",
            },
            {
                "scheme_code": "100002",
                "scheme_name": "Tata Dividend Yield Fund - Direct Plan - IDCW Payout",
            },
            {
                "scheme_code": "100003",
                "scheme_name": "Tata Dividend Yield Fund - Direct Plan - IDCW Reinvestment",
            },
        ]
        payout = _match_one(
            "Tata Dividend Yield Fund Direct IDCW Payout",
            universe,
        )
        reinvestment = _match_one(
            "Tata Dividend Yield Fund Direct IDCW Reinvestment",
            universe,
        )

        assert payout["scheme_code"] == "100002"
        assert payout["_match_type"] == "normalized"
        assert reinvestment["scheme_code"] == "100003"
        assert reinvestment["_match_type"] == "normalized"

    def test_explicit_idcw_cannot_fall_back_to_growth(self):
        universe = [
            {
                "scheme_code": "100001",
                "scheme_name": "TATA Flexi Cap Fund - Direct Plan - Growth",
            },
            {
                "scheme_code": "100002",
                "scheme_name": "TATA Flexi Cap Fund - Direct Plan - IDCW Reinvestment",
            },
        ]
        matched = _match_one(
            "TATA Flexi Cap Fund Direct IDCW Reinvestment option",
            universe,
        )

        assert matched["scheme_code"] == "100002"
        assert matched["_match_type"] == "normalized"

    def test_preserves_statement_name_for_fuzzy_review(self):
        source_name = "Kotak Emerging Equity Opportunities"
        m = _match_one(source_name)
        assert m["scheme_code"] == "133023"
        assert m["_match_type"] == "fuzzy"
        assert m["_source_scheme_name"] == source_name

    def test_unrelated_name_is_unmatched(self):
        m = _match_one("Totally Made Up Nonexistent Vehicle XYZ")
        assert m["scheme_code"] is None
        assert m["_match_type"] == "unmatched"

    def test_amc_only_coincidence_is_unmatched(self):
        # 'Axis Bluechip' (renamed to Large Cap) shares only 'axis' with any fund
        # here — importing 'Axis Value' would be wrong, so it must stay unmatched.
        universe = [
            {"scheme_code": "149166", "scheme_name": "Axis Value Fund - Direct Plan - Growth"},
            {"scheme_code": "120465", "scheme_name": "Axis Long Term Equity Fund - Growth"},
        ]
        m = _match_one("Axis Bluechip Fund", universe)
        assert m["scheme_code"] is None, m
        assert m["_match_type"] == "unmatched"


class TestSnapshotIsinReconciliation:
    def test_same_isin_with_different_names_is_kept_for_review(self):
        combined = _combine_snapshot_sheets([
            [{
                "scheme_name": "Legacy Scheme Name - Direct Plan - Growth",
                "folio": "12345",
                "units": 10,
                "invested_amount": 1000,
                "isin": "INF000000001",
            }],
            [{
                "scheme_name": "Current Scheme Name - Direct Plan - Growth",
                "folio": "12345",
                "units": 10,
                "current_value": 1100,
                "isin": "INF000000001",
            }],
        ])

        assert len(combined) == 2
        assert all(row["_multi_sheet_snapshot_conflict"] for row in combined)
        assert all(row["_cost_basis_unavailable"] for row in combined)

    def test_same_isin_and_compatible_name_still_merge(self):
        combined = _combine_snapshot_sheets([
            [{
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "folio": "12345",
                "units": 10,
                "invested_amount": 1000,
                "isin": "INF000000001",
            }],
            [{
                "scheme_name": "Example Fund Direct Growth",
                "folio": "12345",
                "units": 10,
                "current_value": 1100,
                "isin": "INF000000001",
            }],
        ])

        assert len(combined) == 1
        assert combined[0]["units"] == 10
        assert combined[0]["invested_amount"] == 1000
        assert combined[0]["current_value"] == 1100

    def test_placeholder_isin_does_not_link_unrelated_rows(self):
        combined = _combine_snapshot_sheets([
            [{
                "scheme_name": "First Fund - Direct Plan - Growth",
                "folio": "12345",
                "units": 10,
                "isin": "Not Available",
            }],
            [{
                "scheme_name": "Second Fund - Direct Plan - Growth",
                "folio": "12345",
                "units": 20,
                "isin": "Not Available",
            }],
        ])

        assert len(combined) == 2
        assert not any(row.get("_multi_sheet_snapshot_conflict") for row in combined)

    def test_generic_idcw_and_payout_names_reconcile(self):
        combined = _combine_snapshot_sheets([
            [{
                "scheme_name": "Example Fund - Direct Plan - IDCW",
                "folio": "12345",
                "units": 10,
                "invested_amount": 1000,
                "isin": "INF000000001",
            }],
            [{
                "scheme_name": "Example Fund - Direct Plan - IDCW Payout",
                "folio": "12345",
                "units": 10,
                "current_value": 1100,
                "isin": "INF000000001",
            }],
        ])

        assert len(combined) == 1
        assert combined[0]["invested_amount"] == 1000
        assert combined[0]["current_value"] == 1100

    def test_preserves_isin_from_less_rich_duplicate_row(self):
        merged = _merge_snapshot_rows(
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "units": 10,
                "isin": "INF000000001",
            },
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "units": 10,
                "invested_amount": 1000,
                "current_value": 1100,
                "isin": None,
            },
        )

        assert merged["isin"] == "INF000000001"

    def test_conflicting_isins_disable_safe_snapshot_import(self):
        merged = _merge_snapshot_rows(
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "units": 10,
                "invested_amount": 1000,
                "isin": "INF000000001",
            },
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "units": 10,
                "current_value": 1100,
                "isin": "INF000000002",
            },
        )

        assert merged["isin"] is None
        assert merged["_multi_sheet_snapshot_conflict"] is True
        assert merged["_cost_basis_unavailable"] is True

    def test_scheme_merge_preserves_fuzzy_identifier_conflict(self):
        merged = merge_holdings_by_scheme_code([
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "scheme_code": "100001",
                "units": 5,
                "invested_amount": 500,
                "_match_type": "exact",
                "_match_score": 1.0,
            },
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "scheme_code": "100001",
                "units": 5,
                "invested_amount": 500,
                "_match_type": "fuzzy",
                "_match_score": 1.0,
                "_match_warning": "The statement name and ISIN point to different AMFI schemes.",
                "_match_conflict": True,
            },
        ])

        assert len(merged) == 2
        assert merged[0]["_match_type"] == "exact"
        assert merged[1]["_match_type"] == "fuzzy"
        assert merged[1]["_match_conflict"] is True
        assert "different AMFI schemes" in merged[1]["_match_warning"]

    def test_snapshot_conflicts_are_not_summed_after_scheme_matching(self):
        merged = merge_holdings_by_scheme_code([
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "scheme_code": "100001",
                "units": 10,
                "invested_amount": 1000,
                "_multi_sheet_snapshot_conflict": True,
                "_cost_basis_unavailable": True,
            },
            {
                "scheme_name": "Example Fund - Direct Plan - Growth",
                "scheme_code": "100001",
                "units": 10,
                "invested_amount": 1000,
                "_multi_sheet_snapshot_conflict": True,
                "_cost_basis_unavailable": True,
            },
        ])

        assert len(merged) == 2
        assert [row["units"] for row in merged] == [10, 10]

    def test_fuzzy_row_is_not_hidden_inside_exact_scheme_merge(self):
        merged = merge_holdings_by_scheme_code([
            {
                "scheme_name": "Official Scheme Name - Direct Plan - Growth",
                "_source_scheme_name": "Official Scheme Name - Direct Plan - Growth",
                "scheme_code": "100001",
                "units": 10,
                "invested_amount": 1000,
                "_match_type": "exact",
            },
            {
                "scheme_name": "Official Scheme Name - Direct Plan - Growth",
                "_source_scheme_name": "Different Provider Scheme Name",
                "scheme_code": "100001",
                "units": 20,
                "invested_amount": 2000,
                "_match_type": "fuzzy",
                "_match_score": 0.7,
            },
        ])

        assert len(merged) == 2
        assert merged[0]["units"] == 10
        assert merged[1]["units"] == 20
        assert merged[1]["_source_scheme_name"] == "Different Provider Scheme Name"
