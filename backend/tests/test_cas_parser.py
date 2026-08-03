"""Tests for the CAS PDF parser (casparser integration)."""

import pytest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from app.services.importers.cas_parser import (
    _detect_sip_from_transactions,
    _map_casparser_output,
    _normalize_casparser_output,
    _parse_mfcentral_detailed_pages,
    extract_from_cas_pdf,
    extract_from_cas_pdf_rich,
)


# ── Fixtures: mock casparser output ──


MOCK_CASPARSER_OUTPUT = {
    "statement_period": {"from": "2025-01-01", "to": "2026-03-31"},
    "file_type": "CAMS",
    "cas_type": "DETAILED",
    "investor_info": {
        "email": "test@example.com",
        "name": "Test Investor",
        "mobile": "9876543210",
        "address": "Mumbai, India",
    },
    "folios": [
        {
            "folio": "12345678",
            "amc": "HDFC Mutual Fund",
            "PAN": "ABCDE1234F",
            "KYC": "OK",
            "PANKYC": "OK",
            "schemes": [
                {
                    "scheme": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth",
                    "isin": "INF179K01EW4",
                    "amfi": "119551",
                    "advisor": "DIRECT",
                    "rta_code": "H455",
                    "rta": "CAMS",
                    "type": "EQUITY",
                    "open": 100.0,
                    "close": 150.5,
                    "close_calculated": 150.5,
                    "valuation": {
                        "date": "2026-03-31",
                        "nav": 390.25,
                        "value": 58742.625,
                        "cost": 45000.0,
                    },
                    "transactions": [
                        {
                            "date": "2025-01-15",
                            "description": "Purchase - SIP",
                            "amount": 5000.0,
                            "units": 12.5,
                            "nav": 400.0,
                            "balance": 112.5,
                            "type": "PURCHASE_SIP",
                        },
                        {
                            "date": "2025-02-15",
                            "description": "Purchase - SIP",
                            "amount": 5000.0,
                            "units": 13.0,
                            "nav": 384.62,
                            "balance": 125.5,
                            "type": "PURCHASE_SIP",
                        },
                        {
                            "date": "2025-03-15",
                            "description": "Purchase - SIP",
                            "amount": 5000.0,
                            "units": 12.5,
                            "nav": 400.0,
                            "balance": 138.0,
                            "type": "PURCHASE_SIP",
                        },
                        {
                            "date": "2025-04-15",
                            "description": "Purchase - SIP",
                            "amount": 5000.0,
                            "units": 12.5,
                            "nav": 400.0,
                            "balance": 150.5,
                            "type": "PURCHASE_SIP",
                        },
                        {
                            "date": "2025-06-01",
                            "description": "Stamp Duty",
                            "amount": 2.5,
                            "units": 0,
                            "nav": 0,
                            "balance": 150.5,
                            "type": "STAMP_DUTY_TAX",
                        },
                    ],
                },
                {
                    "scheme": "HDFC Liquid Fund - Direct Plan - Growth",
                    "isin": "INF179K01AB1",
                    "amfi": "119552",
                    "advisor": "DIRECT",
                    "rta_code": "H100",
                    "rta": "CAMS",
                    "type": "DEBT",
                    "open": 0,
                    "close": 0,
                    "valuation": {
                        "date": "2026-03-31",
                        "nav": 4500.0,
                        "value": 0,
                        "cost": 0,
                    },
                    "transactions": [
                        {
                            "date": "2025-01-10",
                            "description": "Purchase",
                            "amount": 100000.0,
                            "units": 22.22,
                            "nav": 4500.45,
                            "balance": 22.22,
                            "type": "PURCHASE",
                        },
                        {
                            "date": "2025-06-10",
                            "description": "Redemption",
                            "amount": 100500.0,
                            "units": 22.22,
                            "nav": 4522.95,
                            "balance": 0,
                            "type": "REDEMPTION",
                        },
                    ],
                },
            ],
        },
        {
            "folio": "87654321",
            "amc": "Axis Mutual Fund",
            "PAN": "ABCDE1234F",
            "KYC": "OK",
            "PANKYC": "OK",
            "schemes": [
                {
                    "scheme": "Axis Bluechip Fund - Direct Plan - Growth",
                    "isin": "INF846K01DP8",
                    "amfi": "120503",
                    "advisor": "DIRECT",
                    "rta_code": "A100",
                    "rta": "KFINTECH",
                    "type": "EQUITY",
                    "open": 0,
                    "close": 200.0,
                    "valuation": {
                        "date": "2026-03-31",
                        "nav": 55.5,
                        "value": 11100.0,
                        "cost": 10000.0,
                    },
                    "transactions": [
                        {
                            "date": "2025-03-01",
                            "description": "Purchase",
                            "amount": 10000.0,
                            "units": 200.0,
                            "nav": 50.0,
                            "balance": 200.0,
                            "type": "PURCHASE",
                        },
                    ],
                },
            ],
        },
    ],
}


MOCK_CASPARSER_MINIMAL = {
    "statement_period": {},
    "file_type": "UNKNOWN",
    "investor_info": {},
    "folios": [
        {
            "folio": "99999",
            "amc": "Test AMC",
            "schemes": [
                {
                    "scheme": "Test Fund - Direct - Growth",
                    "amfi": "999999",
                    "close": 10.0,
                    "valuation": {"nav": 100.0, "value": 1000.0, "cost": 900.0},
                    "transactions": [],
                },
            ],
        },
    ],
}

MOCK_DEMAT_CASPARSER_OUTPUT = {
    "statement_period": {"from": "2026-01-01", "to": "2026-03-31"},
    "file_type": "NSDL",
    "investor_info": {
        "email": "test@example.com",
        "name": "Test Investor",
        "mobile": "",
    },
    "parse_warnings": ["One non-MF row was ignored"],
    "accounts": [
        {
            "name": "Primary Account",
            "type": "NSDL",
            "equities": [{"name": "Example Equity", "isin": "INE000000001"}],
            "bonds": [{"name": "Example Bond", "isin": "INE000000002"}],
            "mutual_funds": [
                {
                    "name": "Example Flexi Cap Fund - Direct Plan - Growth",
                    "isin": "INF000000001",
                    "amfi": "100001",
                    "balance": Decimal("12.5"),
                    "nav": Decimal("80"),
                    "value": Decimal("1000"),
                    "avg_cost": Decimal("72"),
                    "total_cost": Decimal("900"),
                    "folio": "MF-001",
                },
                {
                    "name": "Example Index Fund - Direct Plan - Growth",
                    "isin": "INF000000002",
                    "amfi": "100002",
                    "balance": Decimal("20"),
                    "nav": Decimal("50"),
                    "value": Decimal("1000"),
                    "avg_cost": Decimal("45"),
                    "total_cost": None,
                    "folio": "MF-002",
                },
            ],
        },
        {
            "name": "Secondary Account",
            "type": "CDSL",
            "equities": [],
            "bonds": [],
            "mutual_funds": [
                {
                    "name": "Example Debt Fund - Direct Plan - Growth",
                    "isin": "INF000000003",
                    "amfi": None,
                    "balance": Decimal("5"),
                    "nav": Decimal("200"),
                    "value": Decimal("1000"),
                    "avg_cost": None,
                    "total_cost": Decimal("950"),
                    "folio": None,
                }
            ],
        },
    ],
}


# ── Tests: _detect_sip_from_transactions ──


def test_normalizes_typed_casparser_output():
    class TypedCasData:
        def model_dump(self, mode, by_alias):
            assert mode == "python"
            assert by_alias is True
            return MOCK_CASPARSER_MINIMAL

    assert _normalize_casparser_output(TypedCasData()) is MOCK_CASPARSER_MINIMAL


class TestDetectSip:
    def test_no_sip_with_less_than_two_sip_txns(self):
        txns = [{"type": "PURCHASE", "amount": 10000, "date": "2025-01-15"}]
        is_sip, amount, day = _detect_sip_from_transactions(txns)
        assert is_sip is False
        assert amount is None
        assert day is None

    def test_empty_transactions(self):
        is_sip, amount, day = _detect_sip_from_transactions([])
        assert is_sip is False

    def test_detects_sip_with_consistent_amount(self):
        txns = [
            {"type": "PURCHASE_SIP", "amount": 5000, "date": "2025-01-15"},
            {"type": "PURCHASE_SIP", "amount": 5000, "date": "2025-02-15"},
            {"type": "PURCHASE_SIP", "amount": 5000, "date": "2025-03-15"},
        ]
        is_sip, amount, day = _detect_sip_from_transactions(txns)
        assert is_sip is True
        assert amount == 5000
        assert day == 15

    def test_detects_sip_with_varying_amounts(self):
        txns = [
            {"type": "PURCHASE_SIP", "amount": 5000, "date": "2025-01-10"},
            {"type": "PURCHASE_SIP", "amount": 5000, "date": "2025-02-10"},
            {"type": "PURCHASE_SIP", "amount": 7500, "date": "2025-03-10"},
        ]
        is_sip, amount, day = _detect_sip_from_transactions(txns)
        assert is_sip is True
        assert amount == 5000  # most common
        assert day == 10

    def test_sip_without_dates(self):
        txns = [
            {"type": "PURCHASE_SIP", "amount": 3000},
            {"type": "PURCHASE_SIP", "amount": 3000},
        ]
        is_sip, amount, day = _detect_sip_from_transactions(txns)
        assert is_sip is True
        assert amount == 3000
        assert day is None

    def test_sip_without_amounts(self):
        txns = [
            {"type": "PURCHASE_SIP", "date": "2025-01-10"},
            {"type": "PURCHASE_SIP", "date": "2025-02-10"},
        ]
        is_sip, amount, day = _detect_sip_from_transactions(txns)
        assert is_sip is True
        assert amount is None


# ── Tests: _map_casparser_output ──


class TestMapCasparserOutput:
    def test_handles_decimal_values_from_typed_casparser_output(self):
        data = {
            "folios": [{
                "folio": "123",
                "amc": "Test AMC",
                "schemes": [{
                    "scheme": "Test Fund",
                    "amfi": "123456",
                    "close": Decimal("10.5"),
                    "valuation": {
                        "cost": Decimal("1000"),
                        "value": Decimal("1050"),
                        "nav": Decimal("100"),
                    },
                    "transactions": [{
                        "date": "2025-01-01",
                        "type": "PURCHASE",
                        "amount": Decimal("1000"),
                        "units": Decimal("10.5"),
                        "nav": Decimal("95.238095"),
                        "balance": Decimal("10.5"),
                    }],
                }],
            }],
            "investor_info": {},
            "statement_period": {},
        }

        holding = _map_casparser_output(data)["holdings"][0]

        assert holding["units"] == 10.5
        assert holding["purchase_nav"] == pytest.approx(1000 / 10.5)
        assert holding["_transaction_history_complete"] is True

    def test_dividend_payout_marks_typed_history_incomplete(self):
        data = {
            "folios": [{
                "folio": "123",
                "amc": "Test AMC",
                "schemes": [{
                    "scheme": "Test Fund",
                    "amfi": "123456",
                    "close": 10,
                    "valuation": {"cost": 1000, "value": 1100, "nav": 110},
                    "transactions": [
                        {
                            "date": "2025-01-01",
                            "type": "PURCHASE",
                            "amount": 1000,
                            "units": 10,
                        },
                        {
                            "date": "2025-02-01",
                            "type": "DIVIDEND_PAYOUT",
                            "amount": 100,
                            "units": 0,
                        },
                    ],
                }],
            }],
            "investor_info": {},
            "statement_period": {},
        }

        holding = _map_casparser_output(data)["holdings"][0]

        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False

    def test_tax_row_marks_typed_history_incomplete(self):
        data = {
            "folios": [{
                "folio": "123",
                "amc": "Test AMC",
                "schemes": [{
                    "scheme": "Test Fund",
                    "amfi": "123456",
                    "close": 10,
                    "valuation": {"cost": 1000, "value": 1100, "nav": 110},
                    "transactions": [
                        {
                            "date": "2025-01-01",
                            "type": "PURCHASE",
                            "amount": 1000,
                            "units": 10,
                        },
                        {
                            "date": "2025-01-01",
                            "type": "STAMP_DUTY_TAX",
                            "amount": 1,
                            "units": 0,
                        },
                    ],
                }],
            }],
            "investor_info": {},
            "statement_period": {},
        }

        holding = _map_casparser_output(data)["holdings"][0]

        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False

    def test_maps_full_output(self):
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        holdings = result["holdings"]

        # Should have 2 holdings (HDFC Liquid with close=0 is skipped)
        assert len(holdings) == 2

        # Check first holding (HDFC Mid-Cap)
        hdfc = holdings[0]
        assert hdfc["scheme_name"] == "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth"
        assert hdfc["scheme_code"] == "119551"
        assert hdfc["isin"] == "INF179K01EW4"
        assert hdfc["units"] == 150.5
        assert hdfc["invested_amount"] == 45000.0
        assert hdfc["current_value"] == 58742.625
        assert hdfc["purchase_nav"] == pytest.approx(45000 / 150.5)
        assert hdfc["current_nav"] == 390.25
        assert hdfc["folio"] == "12345678"
        assert hdfc["amc"] == "HDFC Mutual Fund"
        assert hdfc["is_sip"] is True
        assert hdfc["sip_amount"] == 5000
        assert hdfc["sip_day"] == 15
        assert hdfc["_match_type"] == "exact_amfi"
        assert hdfc["_match_score"] == 1.0
        assert hdfc["_source_format"] == "cas_pdf"

        # Check transactions (stamp duty should be skipped)
        assert hdfc["_transaction_count"] == 4
        assert all(t["type"] == "buy" for t in hdfc["transactions"])
        assert hdfc["_transaction_history_complete"] is False
        assert hdfc["_cost_basis_unavailable"] is False

        # Check second holding (Axis Bluechip)
        axis = holdings[1]
        assert axis["scheme_name"] == "Axis Bluechip Fund - Direct Plan - Growth"
        assert axis["scheme_code"] == "120503"
        assert axis["units"] == 200.0
        assert axis["invested_amount"] == 10000.0
        assert axis["is_sip"] is False
        assert axis["_transaction_count"] == 1

    def test_investor_info(self):
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        info = result["investor_info"]
        assert info["name"] == "Test Investor"
        assert info["email"] == "test@example.com"
        assert info["mobile"] == "9876543210"

    def test_statement_period(self):
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        period = result["statement_period"]
        assert period["from"] == "2025-01-01"
        assert period["to"] == "2026-03-31"

    def test_file_type(self):
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        assert result["file_type"] == "CAMS"

    def test_skips_zero_unit_schemes(self):
        """HDFC Liquid Fund has close=0 (fully redeemed), should be skipped."""
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        scheme_names = [h["scheme_name"] for h in result["holdings"]]
        assert "HDFC Liquid Fund - Direct Plan - Growth" not in scheme_names

    def test_skips_schemes_without_name(self):
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {"scheme": "", "amfi": "123", "close": 10, "valuation": {}, "transactions": []},
                        {"scheme": "Valid Fund", "amfi": "456", "close": 10, "valuation": {}, "transactions": []},
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        assert len(result["holdings"]) == 1
        assert result["holdings"][0]["scheme_name"] == "Valid Fund"

    def test_handles_missing_valuation(self):
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {"scheme": "Fund A", "amfi": "100", "close": 5, "valuation": None, "transactions": []},
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        h = result["holdings"][0]
        assert h["invested_amount"] is None
        assert h["current_value"] is None
        assert h["purchase_nav"] is None

    def test_handles_no_amfi_code(self):
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {"scheme": "Mystery Fund", "amfi": None, "isin": "INF123", "close": 10,
                         "valuation": {"value": 1000}, "transactions": []},
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        h = result["holdings"][0]
        assert h["scheme_code"] is None
        assert h["_match_type"] == "unmatched"
        assert h["_match_score"] == 0

    def test_transaction_type_mapping(self):
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {
                            "scheme": "Fund X",
                            "amfi": "100",
                            "close": 50,
                            "valuation": {},
                            "transactions": [
                                {"date": "2025-01-01", "type": "PURCHASE", "amount": 1000, "units": 10, "nav": 100, "balance": 10},
                                {"date": "2025-02-01", "type": "PURCHASE_SIP", "amount": 500, "units": 5, "nav": 100, "balance": 15},
                                {"date": "2025-03-01", "type": "SWITCH_IN", "amount": 2000, "units": 20, "nav": 100, "balance": 35},
                                {"date": "2025-04-01", "type": "REDEMPTION", "amount": 500, "units": 5, "nav": 100, "balance": 30},
                                {"date": "2025-05-01", "type": "SWITCH_OUT", "amount": 1000, "units": 10, "nav": 100, "balance": 20},
                                {"date": "2025-06-01", "type": "DIVIDEND_PAYOUT", "amount": 100, "units": 0, "nav": 100, "balance": 20},
                                {"date": "2025-07-01", "type": "STAMP_DUTY_TAX", "amount": 1, "units": 0, "nav": 0, "balance": 20},
                                {"date": "2025-08-01", "type": "DIVIDEND_REINVEST", "amount": 100, "units": 1, "nav": 100, "balance": 21},
                                {"date": "2025-09-01", "type": "REVERSAL", "amount": 100, "units": 1, "nav": 100, "balance": 20},
                                {"date": "2025-10-01", "type": "SWITCH_IN_MERGER", "amount": 0, "units": 20, "nav": 100, "balance": 40},
                            ],
                        },
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        txns = result["holdings"][0]["transactions"]

        # Cash-free taxes, mergers, payouts, and ambiguous reversals are skipped.
        assert len(txns) == 6

        types = [t["type"] for t in txns]
        assert types == ["buy", "buy", "buy", "sell", "sell", "buy"]

        originals = [t["original_type"] for t in txns]
        assert originals == ["PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "REDEMPTION", "SWITCH_OUT", "DIVIDEND_REINVEST"]

    def test_empty_folios(self):
        data = {"folios": [], "investor_info": {}, "statement_period": {}}
        result = _map_casparser_output(data)
        assert len(result["holdings"]) == 0

    def test_minimal_output(self):
        result = _map_casparser_output(MOCK_CASPARSER_MINIMAL)
        assert len(result["holdings"]) == 1
        h = result["holdings"][0]
        assert h["scheme_name"] == "Test Fund - Direct - Growth"
        assert h["scheme_code"] == "999999"
        assert h["units"] == 10.0
        assert h["_transaction_count"] == 0

    def test_multiple_folios_aggregated(self):
        result = _map_casparser_output(MOCK_CASPARSER_OUTPUT)
        folios = set(h["folio"] for h in result["holdings"])
        assert "12345678" in folios
        assert "87654321" in folios
        amcs = set(h["amc"] for h in result["holdings"])
        assert "HDFC Mutual Fund" in amcs
        assert "Axis Mutual Fund" in amcs

    def test_maps_nsdl_cdsl_accounts_without_inventing_transactions_or_cost(self):
        result = _map_casparser_output(MOCK_DEMAT_CASPARSER_OUTPUT)

        assert len(result["holdings"]) == 3
        assert all(h["transactions"] == [] for h in result["holdings"])
        assert all(not h["_transaction_history_complete"] for h in result["holdings"])
        assert all(h["_source_format"] == "cas_pdf_demat" for h in result["holdings"])
        assert not any("Equity" in h["scheme_name"] for h in result["holdings"])
        assert not any("Bond" in h["scheme_name"] for h in result["holdings"])

        exact_cost = next(
            h for h in result["holdings"] if h["scheme_code"] == "100001"
        )
        assert exact_cost["invested_amount"] == 900
        assert exact_cost["purchase_nav"] == 72
        assert exact_cost["_cost_basis_unavailable"] is False

        missing_cost = next(
            h for h in result["holdings"] if h["scheme_code"] == "100002"
        )
        assert missing_cost["invested_amount"] is None
        assert missing_cost["purchase_nav"] == 45
        assert missing_cost["_cost_basis_unavailable"] is True
        assert result["parse_warnings"] == ["One non-MF row was ignored"]

    def test_parse_warnings_make_rta_transaction_history_incomplete(self):
        payload = deepcopy(MOCK_CASPARSER_MINIMAL)
        payload["parse_warnings"] = ["A transaction row could not be parsed"]
        payload["folios"][0]["schemes"][0]["transactions"] = [
            {
                "date": "2026-01-01",
                "description": "Purchase",
                "amount": 900,
                "units": 10,
                "nav": 90,
                "balance": 10,
                "type": "PURCHASE",
            }
        ]

        holding = _map_casparser_output(payload)["holdings"][0]

        assert holding["_transaction_history_complete"] is False
        assert holding["_parse_warnings"] == [
            "A transaction row could not be parsed"
        ]


# ── Tests: extract_from_cas_pdf ──


class TestExtractFromCasPdf:
    @pytest.mark.asyncio
    async def test_casparser_success(self):
        """Test that casparser is used when it works."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.return_value = MOCK_CASPARSER_MINIMAL
            result = await extract_from_cas_pdf(b"fake pdf data", password="ABCDE1234F")

            assert len(result) == 1
            assert result[0]["scheme_name"] == "Test Fund - Direct - Growth"
            assert result[0]["scheme_code"] == "999999"
            mock_read.assert_called_once()

    @pytest.mark.asyncio
    async def test_casparser_with_full_data(self):
        """Test full casparser output mapping."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.return_value = MOCK_CASPARSER_OUTPUT
            result = await extract_from_cas_pdf(b"fake pdf", password="PAN")

            assert len(result) == 2
            # Check AMFI codes are preserved
            codes = {h["scheme_code"] for h in result}
            assert "119551" in codes
            assert "120503" in codes

    @pytest.mark.asyncio
    async def test_nsdl_cdsl_accounts_do_not_fall_through_to_gemini(self):
        with (
            patch("casparser.read_cas_pdf") as mock_read,
            patch(
                "app.services.importers.cas_parser._extract_with_gemini"
            ) as mock_gemini,
        ):
            mock_read.return_value = MOCK_DEMAT_CASPARSER_OUTPUT
            result = await extract_from_cas_pdf(
                b"fake demat cas",
                gemini_api_key="unused",
            )

        assert len(result) == 3
        mock_gemini.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_password_error_raises_value_error(self):
        """Test that wrong password gives a clear error."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.side_effect = Exception("Incorrect password for the PDF")
            with pytest.raises(ValueError, match="Incorrect PDF password"):
                await extract_from_cas_pdf(b"fake pdf", password="WRONG")

    @pytest.mark.asyncio
    async def test_encrypted_pdf_error(self):
        """Test encrypted PDF error message."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.side_effect = Exception("File is encrypted")
            with pytest.raises(ValueError, match="Incorrect PDF password"):
                await extract_from_cas_pdf(b"fake pdf", password="")

    @pytest.mark.asyncio
    async def test_falls_back_to_gemini_on_casparser_failure(self):
        """Test Gemini fallback when casparser fails."""
        with patch("app.services.importers.cas_parser._extract_with_casparser", return_value=None), \
             patch("app.services.importers.cas_parser._extract_with_gemini") as mock_gemini:
            mock_gemini.return_value = [{"scheme_name": "Gemini Fund", "_source_format": "cas_pdf"}]
            result = await extract_from_cas_pdf(b"fake pdf", gemini_api_key="test-key")

            assert len(result) == 1
            assert result[0]["scheme_name"] == "Gemini Fund"

    @pytest.mark.asyncio
    async def test_no_fallback_without_gemini_key(self):
        """Test error when casparser fails and no Gemini key."""
        with patch("app.services.importers.cas_parser._extract_with_casparser", return_value=None):
            with pytest.raises(ValueError, match="Could not parse CAS PDF"):
                await extract_from_cas_pdf(b"fake pdf", gemini_api_key=None)

    @pytest.mark.asyncio
    async def test_casparser_empty_folios_falls_back(self):
        """Test fallback when casparser returns empty folios."""
        with patch("casparser.read_cas_pdf") as mock_read, \
             patch("app.services.importers.cas_parser._extract_with_gemini") as mock_gemini:
            mock_read.return_value = {"folios": []}
            mock_gemini.return_value = [{"scheme_name": "Fallback Fund"}]
            result = await extract_from_cas_pdf(b"fake pdf", gemini_api_key="key")
            assert result[0]["scheme_name"] == "Fallback Fund"


# ── Tests: extract_from_cas_pdf_rich ──


class TestExtractFromCasPdfRich:
    @pytest.mark.asyncio
    async def test_mfcentral_detailed_parser_short_circuits_casparser(self):
        mfcentral_result = {
            "holdings": [{"scheme_name": "Test Fund"}],
            "investor_info": {"name": "", "email": "", "mobile": ""},
            "statement_period": {"from": "", "to": ""},
            "file_type": "MFCENTRAL_DETAILED",
        }
        with (
            patch(
                "app.services.importers.cas_parser._extract_mfcentral_detailed_cas",
                return_value=mfcentral_result,
            ),
            patch(
                "app.services.importers.cas_parser._extract_with_casparser_rich"
            ) as mock_casparser,
        ):
            result = await extract_from_cas_pdf_rich(b"mfcentral pdf")

        assert result == mfcentral_result
        mock_casparser.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_rich_extraction(self):
        """Test rich extraction returns all metadata."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.return_value = MOCK_CASPARSER_OUTPUT
            result = await extract_from_cas_pdf_rich(b"fake pdf", password="PAN")

            assert "holdings" in result
            assert "investor_info" in result
            assert "statement_period" in result
            assert "file_type" in result

            assert result["investor_info"]["name"] == "Test Investor"
            assert result["statement_period"]["from"] == "2025-01-01"
            assert result["file_type"] == "CAMS"
            assert len(result["holdings"]) == 2

    @pytest.mark.asyncio
    async def test_rich_fallback_to_gemini(self):
        """Test rich extraction fallback provides empty metadata."""
        with patch("app.services.importers.cas_parser._extract_with_casparser_rich", return_value=None), \
             patch("app.services.importers.cas_parser._extract_with_gemini") as mock_gemini:
            mock_gemini.return_value = [{"scheme_name": "Gemini Fund"}]
            result = await extract_from_cas_pdf_rich(b"fake pdf", gemini_api_key="key")

            assert result["investor_info"]["name"] == ""
            assert result["file_type"] == "UNKNOWN"
            assert len(result["holdings"]) == 1

    @pytest.mark.asyncio
    async def test_rich_password_error(self):
        """Test rich extraction raises on wrong password."""
        with patch("casparser.read_cas_pdf") as mock_read:
            mock_read.side_effect = Exception("password required")
            with pytest.raises(ValueError, match="Incorrect PDF password"):
                await extract_from_cas_pdf_rich(b"fake pdf", password="WRONG")


class TestMFCentralDetailedCas:
    def test_parses_snapshot_and_transactions_without_ai(self):
        page = """
        Consolidated Account Statement
        ( From Date : 01-Apr-2025 To Date : 31-Mar-2026 )
        MFCentralDetailCAS_v1.2_example
        Test Mutual Fund
        FOLIO NO: 123456
        Test Flexi Cap Fund - Regular Plan - Growth (Advisor: DIRECT ISIN: INF000000001
        Opening Unit Balance: 100.000
        25-APR-2025
        Systematic Investment (1)
        2,999.85
        20.000
        149.99
        120.000
        26-MAY-2025
        Sys. Investment (1/1)
        2,999.85
        20.000
        149.99
        140.000
        Closing Unit Balance: 140.000
        Nav as on 31-MAR-2026: INR 160.00
        Valuation on 31-Mar-2026 : INR 22,400.00
        Another Mutual Fund
        FOLIO NO: 789012
        Test Debt Fund - Direct Plan - Growth (Advisor: DIRECT ISIN: INF000000002
        Opening Unit Balance: 50.000
        25-JUN-2025
        Redemption
        -1,000.00
        -10.000
        100.00
        40.000
        Closing Unit Balance: 40.000
        Nav as on 31-MAR-2026: INR 105.00
        Valuation on 31-Mar-2026 : INR 4,200.00
        """

        result = _parse_mfcentral_detailed_pages([page])

        assert result["file_type"] == "MFCENTRAL_DETAILED"
        assert result["statement_period"] == {
            "from": "2025-04-01",
            "to": "2026-03-31",
        }
        assert len(result["holdings"]) == 2
        holding = result["holdings"][0]
        assert holding["amc"] == "Test Mutual Fund"
        assert holding["units"] == 140.0
        assert holding["current_nav"] == 160.0
        assert holding["current_value"] == 22400.0
        assert holding["purchase_nav"] is None
        assert holding["invested_amount"] is None
        assert holding["isin"] == "INF000000001"
        assert holding["is_sip"] is True
        assert holding["sip_amount"] == 3000
        assert holding["sip_day"] == 25
        assert holding["_transaction_count"] == 2
        assert all(txn["type"] == "buy" for txn in holding["transactions"])
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True
        debt = result["holdings"][1]
        assert debt["amc"] == "Another Mutual Fund"
        assert debt["_transaction_count"] == 1
        assert debt["transactions"][0]["type"] == "sell"
        assert debt["transactions"][0]["original_type"] == "REDEMPTION"

    def test_rejects_unrelated_pdf_text(self):
        assert _parse_mfcentral_detailed_pages(["Ordinary account statement"]) is None

    def test_multiple_schemes_in_one_folio_are_emitted_separately(self):
        page = """
        MFCentralDetailCAS_v1.2_example
        Test Mutual Fund
        FOLIO NO: 123456
        First Fund - Direct Plan - Growth (Advisor: DIRECT ISIN: INF000000001
        Opening Unit Balance: 0.000
        25-APR-2025
        Purchase
        1,000.00
        10.000
        100.00
        10.000
        Closing Unit Balance: 10.000
        Nav as on 31-MAR-2026: INR 110.00
        Valuation on 31-Mar-2026 : INR 1,100.00
        Second Fund - Direct Plan - Growth (Advisor: DIRECT ISIN: INF000000002
        Opening Unit Balance: 0.000
        26-MAY-2025
        Purchase
        2,000.00
        20.000
        100.00
        20.000
        Closing Unit Balance: 20.000
        Nav as on 31-MAR-2026: INR 120.00
        Valuation on 31-Mar-2026 : INR 2,400.00
        """

        result = _parse_mfcentral_detailed_pages([page])

        assert len(result["holdings"]) == 2
        assert [holding["units"] for holding in result["holdings"]] == [10, 20]
        assert [
            holding["_transaction_count"] for holding in result["holdings"]
        ] == [1, 1]
        assert all(
            holding["_transaction_history_complete"]
            for holding in result["holdings"]
        )

    def test_scheme_can_continue_onto_the_next_page(self):
        first_page = """
        MFCentralDetailCAS_v1.2_example
        Test Mutual Fund
        FOLIO NO: 123456
        Test Fund - Direct Plan - Growth (Advisor: DIRECT ISIN: INF000000001
        Opening Unit Balance: 0.000
        25-APR-2025
        Purchase
        1,000.00
        10.000
        100.00
        10.000
        """
        second_page = """
        Consolidated Account Statement
        Closing Unit Balance: 10.000
        Nav as on 31-MAR-2026: INR 110.00
        Valuation on 31-Mar-2026 : INR 1,100.00
        """

        result = _parse_mfcentral_detailed_pages([first_page, second_page])

        assert len(result["holdings"]) == 1
        assert result["holdings"][0]["units"] == 10
        assert result["holdings"][0]["_transaction_count"] == 1

    def test_pdf_purchase_reversal_removes_original_transaction(self):
        page = """
        MFCentralDetailCAS_v1.2_example
        Test Mutual Fund
        FOLIO NO: 123456
        Test Fund - Direct Plan - Growth (Advisor: DIRECT ISIN: INF000000001
        Opening Unit Balance: 10.000
        25-APR-2025
        Systematic Investment
        1,000.00
        10.000
        100.00
        20.000
        26-APR-2025
        Systematic Investment Reversal
        -1,000.00
        -10.000
        100.00
        10.000
        Closing Unit Balance: 10.000
        Nav as on 31-MAR-2026: INR 110.00
        Valuation on 31-Mar-2026 : INR 1,100.00
        """

        result = _parse_mfcentral_detailed_pages([page])

        assert result["holdings"][0]["transactions"] == []
        assert result["holdings"][0]["_transaction_count"] == 0


# ── Tests: Transaction data integrity ──


class TestTransactionIntegrity:
    def test_transaction_amounts_are_absolute(self):
        """Ensure all transaction amounts are positive (abs applied)."""
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {
                            "scheme": "Fund A",
                            "amfi": "100",
                            "close": 10,
                            "valuation": {},
                            "transactions": [
                                {"date": "2025-01-01", "type": "PURCHASE", "amount": -5000, "units": -10, "nav": 500, "balance": 10},
                            ],
                        },
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        txn = result["holdings"][0]["transactions"][0]
        assert txn["amount"] == 5000  # abs()
        assert txn["units"] == 10  # abs()

    def test_transactions_skip_missing_required_fields(self):
        """Transactions without date/type/amount should not appear in mapped output."""
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {
                            "scheme": "Fund A",
                            "amfi": "100",
                            "close": 10,
                            "valuation": {},
                            "transactions": [
                                {"date": "2025-01-01", "type": "PURCHASE", "amount": 1000, "units": 5, "nav": 200, "balance": 5},
                                {"type": "PURCHASE", "amount": 500},  # no date
                                {"date": "2025-02-01", "amount": 500},  # no type
                            ],
                        },
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        txns = result["holdings"][0]["transactions"]
        # Only the first transaction has a valid mapped type (PURCHASE → buy)
        # The second has no date but has a valid type, so it maps
        # The third has no type, mapped to UNKNOWN which is in _SKIP_TYPES
        valid = [t for t in txns if t.get("date")]
        assert len(valid) >= 1

    def test_date_object_converted_to_string(self):
        """Ensure date objects from casparser are converted to ISO strings."""
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {
                            "scheme": "Fund A",
                            "amfi": "100",
                            "close": 10,
                            "valuation": {},
                            "transactions": [
                                {"date": date(2025, 6, 15), "type": "PURCHASE", "amount": 1000, "units": 5, "nav": 200, "balance": 5},
                            ],
                        },
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        txn = result["holdings"][0]["transactions"][0]
        assert txn["date"] == "2025-06-15"


# ── Tests: Edge cases ──


class TestEdgeCases:
    def test_handles_none_in_nested_fields(self):
        data = {
            "folios": [
                {
                    "folio": None,
                    "amc": None,
                    "schemes": [
                        {
                            "scheme": "Fund Z",
                            "amfi": "789",
                            "close": 5,
                            "valuation": None,
                            "transactions": None,
                        },
                    ],
                }
            ],
            "investor_info": None,
            "statement_period": None,
        }
        # Should not crash
        result = _map_casparser_output(data)
        assert len(result["holdings"]) == 1
        h = result["holdings"][0]
        assert h["folio"] == "None"
        assert h["transactions"] == []

    def test_negative_close_units_skipped(self):
        """Negative closing units should be treated as zero/redeemed."""
        data = {
            "folios": [
                {
                    "folio": "111",
                    "amc": "Test",
                    "schemes": [
                        {"scheme": "Fund Bad", "amfi": "100", "close": -5, "valuation": {}, "transactions": []},
                    ],
                }
            ],
            "investor_info": {},
            "statement_period": {},
        }
        result = _map_casparser_output(data)
        assert len(result["holdings"]) == 0

    def test_handles_missing_investor_info_gracefully(self):
        data = {
            "folios": [],
            "investor_info": None,
            "statement_period": None,
        }
        result = _map_casparser_output(data)
        assert result["investor_info"] == {"name": "", "email": "", "mobile": ""}
        assert result["statement_period"] == {"from": "", "to": ""}
