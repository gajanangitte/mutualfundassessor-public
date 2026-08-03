"""Regression tests for provider exports and synthetic header compatibility.

Only fixtures with explicit source attribution represent verified provider
contracts. The remaining synthetic tables prove generic CSV/Excel mapping,
not official Dhan, Kuvera, CAMS, KFintech, or AMC schemas.
"""

import io
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.importers.csv_parser import parse_csv, parse_excel


PROVIDER_FIXTURES = Path(__file__).parent / "fixtures" / "provider_exports"


# ── CSV / TSV platform formats ────────────────────────────────────────────────

GROWW_HOLDINGS = (
    "Scheme Name,Units,Invested Value (₹),Current Value (₹),Folio Number,Type,Purchase NAV,Current NAV,Gain/Loss (₹),Gain/Loss (%),SIP/Lumpsum,Transaction Date,Status\n"
    "Axis Bluechip Fund - Direct Growth,250.5,10000.00,12250.75,911234567,Equity,42.10,48.90,2250.75,22.51,SIP,2023-01-15,Active\n"
    "Parag Parikh Flexi Cap Fund - Direct Growth,100.25,5500.00,8200.50,922334455,Equity,54.80,81.80,2700.50,49.10,Lumpsum,2022-06-01,Active\n"
)

ZERODHA_COIN = (
    "ISIN,Symbol,Name,Folio,Quantity,Average Price,Current Price,P&L,% P&L,Current Value,Investment Value,Type\n"
    "INF209K01UN8,INF209K01UN8,Aditya Birla Sun Life Frontline Equity Fund Direct Growth,10012345,180.5,300.20,340.75,7318.5,13.5,61505.4,54186.9,MF\n"
)

# Synthetic compatibility only; Dhan's public docs do not publish MF headers.
DHAN = (
    "Fund Name,Category,Folio No,Units,Avg NAV,Invested Amount,Current NAV,Current Value,Returns %\n"
    "Nippon India Small Cap Fund Direct Growth,Small Cap,4455667788,220.55,95.20,20996.36,175.40,38684.47,84.2\n"
)

# Synthetic compatibility only; Kuvera does not publish snapshot headers.
KUVERA = (
    "Fund Name,Folio Number,Units,Average NAV,Invested,Current Value,SIP Amount\n"
    "Motilal Oswal Midcap Fund Direct Growth,K123456,500.0,45.20,22600.0,41000.0,5000\n"
)

ETMONEY = (
    "Scheme,Folio,Invested Amount,Current Value,Units,NAV,Returns,XIRR\n"
    "Canara Robeco Bluechip Equity Fund Direct Growth,ETM99001,15000,19850,320.5,46.80,4850,18.2\n"
)

PAYTM = (
    "Scheme Name,Investment Type,Units,Buy Value,Current Value,Folio No.\n"
    "Tata Digital India Fund Direct Growth,SIP,410.25,12000.00,17600.50,PTM0099887\n"
)

INDMONEY = (
    "Mutual Fund Name,Total Units,Total Invested,Current Value,Avg. Cost,Current NAV\n"
    "Edelweiss Balanced Advantage Fund Direct Growth,900.10,45000.00,52300.75,50.00,58.10\n"
)

MFCENTRAL = (
    "AMC Name,Scheme Name,Folio Number,Closing Units,Cost Value,Valuation,NAV\n"
    "HDFC Mutual Fund,HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth,99887766/00,300.250,Rs. 27172.63,Rs. 41000.00,136.55\n"
    "Total,,,,Rs. 27172.63,Rs. 41000.00,\n"
)

ANGELONE = (
    "Scheme Name,ISIN,Folio,Units Held,Avg. Cost,Amount Invested,Market Value\n"
    "Kotak Emerging Equity Fund Direct Growth,INF174K01LS2,AO556677,275.5,72.30,19919.65,31200.40\n"
)

AMC_SEMICOLON = (
    "Scheme;Units;Purchase Value;Market Value;NAV\n"
    "DSP Tax Saver Fund Direct Growth;480.75;24000;33600;69.90\n"
)

TSV = (
    "Scheme Name\tUnits\tInvested Amount\tCurrent Value\tType\n"
    "Bandhan Sterling Value Fund Direct Growth\t610.20\t30000\t44100\tSIP\n"
)

AMC_PREAMBLE = (
    "Consolidated Account Statement\n"
    "Investor: John Doe   PAN: ABCDE1234F\n"
    "Statement Period: 01-Apr-2023 to 31-Mar-2024\n"
    "\n"
    "Scheme Name,Folio Number,Closing Balance Units,Cost Value,Market Value,NAV\n"
    "Axis Long Term Equity Fund - Direct Plan - Growth,910000123,412.500,30000.00,41250.75,100.00\n"
)


class TestPlatformCsvFormats:
    @pytest.mark.parametrize("csv_text,count", [
        (GROWW_HOLDINGS, 2), (ZERODHA_COIN, 1), (DHAN, 1), (KUVERA, 1),
        (ETMONEY, 1), (PAYTM, 1), (INDMONEY, 1), (MFCENTRAL, 1),
        (ANGELONE, 1), (AMC_SEMICOLON, 1), (TSV, 1), (AMC_PREAMBLE, 1),
    ])
    def test_parses_expected_rows(self, csv_text, count):
        assert len(parse_csv(csv_text)) == count

    def test_groww_fields_and_sip(self):
        r = parse_csv(GROWW_HOLDINGS)[0]
        assert r["scheme_name"] == "Axis Bluechip Fund - Direct Growth"
        assert r["units"] == 250.5
        assert r["invested_amount"] == 10000.0
        assert r["current_value"] == 12250.75
        assert r["purchase_nav"] == 42.10
        assert r["is_sip"] is True  # from the SIP/Lumpsum column

    def test_zerodha_picks_name_not_symbol_or_isin(self):
        r = parse_csv(ZERODHA_COIN)[0]
        assert r["scheme_name"].startswith("Aditya Birla Sun Life Frontline")
        assert r["units"] == 180.5
        assert r["invested_amount"] == 54186.9      # Investment Value
        assert r["current_value"] == 61505.4        # Current Value
        assert r["purchase_nav"] == 300.20          # Average Price (not Current Price)

    def test_dhan_avg_nav_not_confused_with_current_nav(self):
        r = parse_csv(DHAN)[0]
        assert r["purchase_nav"] == 95.20           # Avg NAV
        assert r["current_value"] == 38684.47       # Current Value column, not units×NAV

    def test_kuvera_sip_amount(self):
        r = parse_csv(KUVERA)[0]
        assert r["is_sip"] is True
        assert r["sip_amount"] == 5000.0

    def test_paytm_sip_from_investment_type(self):
        assert parse_csv(PAYTM)[0]["is_sip"] is True

    def test_etmoney_bare_nav_reconciles_to_invested_amount(self):
        row = parse_csv(ETMONEY)[0]
        assert row["purchase_nav"] == 46.80
        assert row["current_nav"] is None

    def test_mfcentral_strips_rs_and_skips_total(self):
        rows = parse_csv(MFCENTRAL)
        assert len(rows) == 1  # Total row skipped
        assert rows[0]["invested_amount"] == 27172.63
        assert rows[0]["current_value"] == 41000.0
        assert rows[0]["purchase_nav"] == pytest.approx(90.500017)
        assert rows[0]["current_nav"] == 136.55

    def test_semicolon_delimiter(self):
        r = parse_csv(AMC_SEMICOLON)[0]
        assert r["units"] == 480.75
        assert r["current_value"] == 33600.0

    def test_tsv_delimiter_and_sip(self):
        r = parse_csv(TSV)[0]
        assert r["units"] == 610.20
        assert r["is_sip"] is True

    def test_preamble_rows_skipped(self):
        r = parse_csv(AMC_PREAMBLE)[0]
        assert r["scheme_name"].startswith("Axis Long Term Equity")
        assert r["units"] == 412.5


class TestNavHandling:
    def test_current_nav_alone_computes_value_not_purchase_nav(self):
        csv_text = ("Fund,Units,Current NAV\n"
                    "PGIM India Midcap Opportunities Fund Direct Growth,350.5,62.40\n")
        r = parse_csv(csv_text)[0]
        assert r["purchase_nav"] is None
        assert r["current_nav"] == 62.40
        assert r["current_value"] == round(350.5 * 62.40, 2)

    def test_average_buy_price_maps_to_purchase_nav(self):
        csv_text = ("Scheme Name,Units,Average Buy Price\n"
                    "SBI Small Cap Fund Direct Growth,150.0,120.50\n")
        assert parse_csv(csv_text)[0]["purchase_nav"] == 120.50

    def test_lakh_formatted_numbers(self):
        csv_text = ('Scheme Name,Units,Invested Amount,Current Value\n'
                    'Quant Small Cap Fund Direct Growth,"12,345.678","12,50,000.00","21,75,432.10"\n')
        r = parse_csv(csv_text)[0]
        assert r["units"] == 12345.678
        assert r["invested_amount"] == 1250000.0
        assert r["current_value"] == 2175432.10

    def test_indmoney_investment_column_is_the_fund_name(self):
        csv_text = (
            "Investment,Total Units,Invested Amount,Market Value\n"
            "Edelweiss Balanced Advantage Fund Direct Growth,900.10,45000,52300.75\n"
        )
        row = parse_csv(csv_text)[0]
        assert row["scheme_name"] == "Edelweiss Balanced Advantage Fund Direct Growth"
        assert row["invested_amount"] == 45000.0


class TestSanitizedProviderOriginFixtures:
    """Provider-shaped exports copied from the MIT-licensed ArthSaarthi suite."""

    def test_real_zerodha_coin_tradebook_aggregates_repeated_buys(self):
        rows = parse_csv((PROVIDER_FIXTURES / "zerodha_coin_tradebook.csv").read_bytes())
        assert len(rows) == 4

        parag = next(row for row in rows if "PARAG PARIKH FLEXI CAP" in row["scheme_name"])
        assert parag["units"] == 2390.904
        assert parag["invested_amount"] == 204989.74
        assert parag["_source_format"] == "zerodha_coin_transactions"
        assert parag["_transaction_count"] == 2
        assert parag["_cost_basis_method"] == "weighted_average_from_transactions"
        assert len(parag["transactions"]) == 2

    def test_real_cams_workbook_aggregates_and_skips_admin_rows(self):
        rows = parse_excel((PROVIDER_FIXTURES / "cams_transaction_statement.xlsx").read_bytes())
        assert len(rows) == 3
        assert {row["_source_format"] for row in rows} == {"cams_transactions"}

        sip_holding = next(row for row in rows if "N R N E Fund" in row["scheme_name"])
        assert sip_holding["units"] == 249.648
        assert sip_holding["invested_amount"] == 4666.51
        assert sip_holding["is_sip"] is True
        assert sip_holding["sip_amount"] == 2000.0
        assert sip_holding["_transaction_count"] == 2

    def test_real_mfcentral_workbook_nets_redemptions_and_keeps_transactions(self):
        rows = parse_excel((PROVIDER_FIXTURES / "mfcentral_cas.xlsx").read_bytes())
        assert len(rows) == 2
        assert {row["_source_format"] for row in rows} == {"mfcentral_transactions"}

        redeemed = next(row for row in rows if row["scheme_name"] == "Test Fund - Direct Plan Growth")
        assert redeemed["units"] == 50.0
        assert redeemed["invested_amount"] == 5000.0
        assert [txn["type"] for txn in redeemed["transactions"]] == ["buy", "sell"]

        sip_holding = next(row for row in rows if row["scheme_name"].startswith("Test Fund 2"))
        assert sip_holding["units"] == 250.0
        assert sip_holding["invested_amount"] == 10262.5
        assert sip_holding["is_sip"] is True

    def test_licensed_cams_derived_transactions_preserve_exact_cost_and_units(self):
        rows = parse_csv((PROVIDER_FIXTURES / "cams_derived_transactions.csv").read_bytes())
        assert len(rows) == 1
        holding = rows[0]
        assert holding["scheme_name"] == "DSP Small Cap Fund - Direct Plan - Growth"
        assert holding["units"] == 13196.649
        assert holding["invested_amount"] == 759990.0
        assert holding["folio"] == "1234"
        assert holding["_source_format"] == "cams_derived_transactions"
        assert holding["_transaction_count"] == 7

    def test_redemption_before_export_period_does_not_create_orphan_transaction(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Redemption,01-01-2022,100,-50,-5000\n"
            "Test Fund,Purchase,01-01-2023,100,100,10000\n"
        )
        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 100.0
        assert [txn["type"] for txn in holding["transactions"]] == ["buy"]
        assert holding["_transaction_history_complete"] is False

    def test_blank_description_uses_negative_sign_to_classify_redemption(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,100,10000\n"
            "Test Fund,,01-02-2023,100,-25,-2500\n"
        )
        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 75.0
        assert holding["invested_amount"] == 7500.0
        assert [txn["type"] for txn in holding["transactions"]] == ["buy", "sell"]

    def test_partial_orphan_redemption_is_scaled_to_known_purchase_history(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2022,100,50,5000\n"
            "Test Fund,Redemption,01-02-2022,100,-100,-10000\n"
            "Test Fund,Purchase,01-01-2023,100,80,8000\n"
        )
        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 80.0
        assert sum(
            txn["units"] if txn["type"] == "buy" else -txn["units"]
            for txn in holding["transactions"]
        ) == 80.0
        assert holding["transactions"][1]["units"] == 50.0
        assert holding["transactions"][1]["amount"] == 5000.0
        assert holding["_transaction_history_complete"] is False

    def test_dividend_payout_marks_transaction_ledger_incomplete(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,10,1000\n"
            "Test Fund,IDCW,01-02-2023,100,0,100\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 10
        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True

    def test_tax_row_does_not_create_phantom_redemption(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,100,10000\n"
            "Test Fund,TDS Tax,01-02-2023,100,0,-100\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 100
        assert holding["invested_amount"] == 10000
        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True

    def test_unsupported_unit_changing_row_marks_ledger_incomplete(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,10,1000\n"
            "Test Fund,Merger Allotment,01-02-2023,100,5,0\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 10
        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True

    def test_malformed_recognized_transaction_marks_ledger_incomplete(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,10,1000\n"
            "Test Fund,Purchase,01-02-2023,,5,\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 10
        assert holding["invested_amount"] == 1000
        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True

    def test_purchase_reversal_removes_the_original_transaction(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Systematic Investment,01-01-2023,100,10,1000\n"
            "Test Fund,Systematic Investment Reversal,02-01-2023,100,-10,-1000\n"
        )

        assert parse_csv(csv_text) == []

    def test_csv_preserves_covered_same_day_redemption_before_repurchase(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Equity Fund - Direct Growth,Purchase,31-12-2024,100,10,1000\n"
            "Test Equity Fund - Direct Growth,Redemption,01-01-2025,100,-10,-1000\n"
            "Test Equity Fund - Direct Growth,Purchase,01-01-2025,150,10,1500\n"
        )

        rows = parse_csv(csv_text)

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["invested_amount"] == 1500
        assert rows[0]["_transaction_history_complete"] is True

    def test_purchase_cancellation_removes_the_original_transaction(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Purchase,01-01-2023,100,10,1000\n"
            "Test Fund,Purchase Cancelled,02-01-2023,100,-10,-1000\n"
        )

        assert parse_csv(csv_text) == []

    def test_unmatched_reversal_does_not_remove_an_unrelated_purchase(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Systematic Investment,01-01-2023,100,20,2000\n"
            "Test Fund,Systematic Investment Reversal,02-01-2023,100,-10,-1000\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 20
        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False
        assert holding["_cost_basis_unavailable"] is True

    def test_reversal_requires_both_amount_and_units_to_match(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Systematic Investment,01-01-2023,100,10,1000\n"
            "Test Fund,Systematic Investment,01-02-2023,111.111111,9,1000\n"
            "Test Fund,Systematic Investment Reversal,02-02-2023,100,-10,-1000\n"
        )

        holding = parse_csv(csv_text)[0]
        assert holding["units"] == 9
        assert holding["_transaction_count"] == 1
        assert holding["transactions"][0]["date"] == "2023-02-01"

    def test_descending_reversal_rows_cancel_the_original_purchase(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Fund,Systematic Investment Reversal,02-01-2023,100,-10,-1000\n"
            "Test Fund,Systematic Investment,01-01-2023,100,10,1000\n"
        )

        assert parse_csv(csv_text) == []


# ── Excel (.xlsx) ─────────────────────────────────────────────────────────────

def _xlsx(sheets):
    """sheets = list of (title, rows). Returns .xlsx bytes."""
    import openpyxl
    wb = openpyxl.Workbook()
    first = True
    for title, rows in sheets:
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        first = False
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestExcelImport:
    def test_simple_amc_xlsx(self):
        data = _xlsx([("Holdings", [
            ["Scheme Name", "Folio", "Units", "Purchase NAV", "Invested Amount", "Current Value"],
            ["Axis Bluechip Fund - Direct Growth", "911/22", 250.5, 42.10, 10000, 12250.75],
            ["SBI Small Cap Fund - Direct Growth", "113/44", 150, 120.50, 18000, 25500],
        ])])
        rows = parse_excel(data)
        assert len(rows) == 2
        assert rows[0]["units"] == 250.5
        assert rows[1]["invested_amount"] == 18000.0

    def test_cams_shaped_xlsx_with_preamble_rs_and_total(self):
        data = _xlsx([("Statement", [
            ["Consolidated Account Statement"],
            ["Investor: Jane Doe", "PAN: ABCDE1234F"],
            [],
            ["AMC Name", "Scheme Name", "Folio Number", "Closing Units", "Cost Value", "Valuation", "NAV"],
            ["HDFC MF", "HDFC Mid-Cap Opportunities Fund - Direct Growth", "998/00", 300.25, "Rs. 27172.63", "Rs. 41000.00", 136.55],
            ["Total", "", "", "", "Rs. 27172.63", "Rs. 41000.00", ""],
        ])])
        rows = parse_excel(data)
        assert len(rows) == 1  # preamble + total skipped
        assert rows[0]["invested_amount"] == 27172.63
        assert rows[0]["current_value"] == 41000.0
        assert rows[0]["purchase_nav"] == pytest.approx(90.500017)
        assert rows[0]["current_nav"] == 136.55

    def test_kfintech_shaped_transaction_xlsx_aggregates_safely(self):
        data = _xlsx([("Transaction Details", [
            [
                "FundName", "Scheme Description", "Transaction Date",
                "Transaction Description", "Amount", "Units", "NAV", "SchemeISIN",
            ],
            [
                "HDFC Mutual Fund",
                "HDFC Mid-Cap Opportunities Fund - Regular Plan - Growth",
                "01-Apr-2026", "Purchase", 10000, 100, 100, "INF179K01FA4",
            ],
            [
                "HDFC Mutual Fund",
                "HDFC Mid-Cap Opportunities Fund - Regular Plan - Growth",
                "01-May-2026", "Redemption", -2200, -20, 110, "INF179K01FA4",
            ],
            [
                "SBI Mutual Fund", "SBI Small Cap Fund - Direct Plan - Growth",
                "15-Apr-2026", "Purchase - SIP", 5000, 40, 125, "INF200K01T51",
            ],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert {row["_source_format"] for row in rows} == {"kfintech_transactions"}
        hdfc = next(row for row in rows if row["units"] == 80.0)
        assert hdfc["invested_amount"] == 8000.0
        assert [txn["type"] for txn in hdfc["transactions"]] == ["buy", "sell"]
        sbi = next(row for row in rows if row["units"] == 40.0)
        assert sbi["is_sip"] is True
        assert sbi["sip_amount"] == 5000.0

    def test_mfcentral_detailed_xlsx_enriches_snapshot_with_transactions(self):
        data = _xlsx([
            ("Portfolio Details", [
                ["Name", "Test Investor", "", "", "", "", "", ""],
                [],
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "123456", 10000, 12000, 2000, 140,
                ],
            ]),
            ("Transaction Details", [
                ["Name", "Test Investor", "", "", "", ""],
                [],
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Systematic Investment (1)", "25-APR-2025", 149.99, 20, 2999.85,
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Sys. Investment (1/1)", "26-MAY-2025", 149.99, 20, 2999.85,
                ],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        holding = rows[0]
        assert holding["units"] == 140.0
        assert holding["invested_amount"] == 10000.0
        assert holding["current_value"] == 12000.0
        assert holding["_transaction_count"] == 2
        assert holding["_transaction_source_format"] == "mfcentral_transactions"
        assert holding["is_sip"] is True
        assert holding["sip_amount"] == 2999.85

    def test_mfcentral_snapshot_keeps_opening_balance_redemption(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "123456", 10000, 12000, 2000, 90,
                ],
            ]),
            ("Transaction Details", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Redemption", "25-APR-2025", 100, -10, -1000,
                ],
            ]),
        ])

        holding = parse_excel(data)[0]

        assert holding["units"] == 90
        assert holding["_transaction_count"] == 1
        assert holding["transactions"][0]["type"] == "sell"
        assert holding["_transaction_history_complete"] is False

    def test_mfcentral_snapshot_marks_omitted_idcw_payout_as_partial(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "123456", 10000, 12000, 2000, 10,
                ],
            ]),
            ("Transaction Details", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Purchase", "25-APR-2025", 100, 10, 1000,
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "IDCW Payout", "25-MAY-2025", 100, 0, 100,
                ],
            ]),
        ])

        holding = parse_excel(data)[0]

        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False

    def test_multiple_transaction_sheets_preserve_partial_status(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "123456", 1000, 1200, 200, 10,
                ],
            ]),
            ("Transaction Details", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Purchase", "25-APR-2025", 100, 10, 1000,
                ],
            ]),
            ("Additional Transactions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "IDCW Payout", "25-MAY-2025", 100, 0, 100,
                ],
            ]),
        ])

        holding = parse_excel(data)[0]

        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False

    def test_exact_folio_and_scheme_level_sheets_share_partial_status(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "123456", 1000, 1200, 200, 10,
                ],
            ]),
            ("Folio Transactions", [
                [
                    "Scheme Name", "Folio No.", "Transaction Description",
                    "Date", "NAV", "Units", "Amount",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth", "123456",
                    "Purchase", "25-APR-2025", 100, 10, 1000,
                ],
            ]),
            ("Scheme Transactions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "IDCW", "25-MAY-2025", 100, 0, 100,
                ],
            ]),
        ])

        holding = parse_excel(data)[0]

        assert holding["_transaction_count"] == 1
        assert holding["_transaction_history_complete"] is False

    def test_ambiguous_scheme_level_partial_status_reaches_all_folios(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "111", 1000, 1200, 200, 10,
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "222", 2000, 2400, 400, 20,
                ],
            ]),
            ("Folio Transactions", [
                [
                    "Scheme Name", "Folio No.", "Transaction Description",
                    "Date", "NAV", "Units", "Amount",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth", "111",
                    "Purchase", "25-APR-2025", 100, 10, 1000,
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth", "222",
                    "Purchase", "25-APR-2025", 100, 20, 2000,
                ],
            ]),
            ("Scheme Transactions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "IDCW", "25-MAY-2025", 100, 0, 100,
                ],
            ]),
        ])

        holdings = parse_excel(data)

        assert len(holdings) == 2
        assert all(
            holding["_transaction_history_complete"] is False
            for holding in holdings
        )

    def test_scheme_level_transactions_are_not_duplicated_across_folios(self):
        data = _xlsx([
            ("Portfolio Details", [
                [
                    "Scheme Name", "AMC Name", "Category", "Folio No.",
                    "Invested Value", "Current Value", "Returns", "Units",
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "111", 5000, 6000, 1000, 50,
                ],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Test Mutual Fund", "EQUITY", "222", 5000, 6000, 1000, 50,
                ],
            ]),
            ("Transaction Details", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Flexi Cap Fund - Regular Plan - Growth",
                    "Purchase", "25-APR-2025", 100, 10, 1000,
                ],
            ]),
        ])

        holdings = parse_excel(data)

        assert len(holdings) == 2
        assert all(holding.get("_transaction_count", 0) == 0 for holding in holdings)
        assert all(
            holding["_transaction_history_complete"] is False
            for holding in holdings
        )

    def test_multi_sheet_finds_the_holdings_sheet(self):
        data = _xlsx([
            ("Summary", [["Report generated", "2024-04-01"]]),
            ("Holdings", [
                ["Fund Name", "Qty", "Inv Amt", "Cur Val", "Mode"],
                ["Kotak Emerging Equity Fund - Direct Growth", 275.5, 19919.65, 31200.40, "SIP"],
            ]),
        ])
        rows = parse_excel(data)
        assert len(rows) == 1
        assert rows[0]["is_sip"] is True
        assert rows[0]["units"] == 275.5

    def test_xlsx_combines_holdings_from_multiple_sheets(self):
        data = _xlsx([
            ("Equity Holdings", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount", "Current Value"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 10000, 12000],
            ]),
            ("Debt Holdings", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount", "Current Value"],
                ["Test Debt Fund - Direct Growth", "DEBT/1", 200, 20000, 21000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert {row["folio"] for row in rows} == {"EQ/1", "DEBT/1"}

    def test_xlsx_prefers_folio_details_over_duplicate_summary(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 100, 10000],
            ]),
            ("Detailed Holdings", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount", "Current Value"],
                ["Test Equity Fund - Direct Plan - Growth", "EQ/1", 100, 10000, 12000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["folio"] == "EQ/1"
        assert rows[0]["current_value"] == 12000

    def test_xlsx_merges_complementary_duplicate_snapshot_fields(self):
        data = _xlsx([
            ("Cost", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 10000],
            ]),
            ("Valuation", [
                ["Scheme Name", "Folio No.", "Units", "Current Value", "Current NAV"],
                ["Test Equity Fund - Direct Plan - Growth", "EQ/1", 100, 12000, 120],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["invested_amount"] == 10000
        assert rows[0]["current_value"] == 12000
        assert rows[0]["current_nav"] == 120

    def test_xlsx_blocks_conflicting_duplicate_snapshot_costs(self):
        data = _xlsx([
            ("First", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 10000],
            ]),
            ("Second", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 15000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["invested_amount"] is None
        assert rows[0]["_cost_basis_unavailable"] is True
        assert rows[0]["_transaction_history_complete"] is False

    def test_xlsx_keeps_larger_summary_when_detail_sheet_is_partial(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 300, 30000],
            ]),
            ("Partial Details", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Plan - Growth", "EQ/1", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 300
        assert rows[0]["invested_amount"] == 30000
        assert rows[0]["folio"] in (None, "")

    def test_xlsx_blocks_larger_summary_with_impossible_subset_cost(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 300, 5000],
            ]),
            ("Partial Details", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Plan - Growth", "EQ/1", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 300
        assert rows[0]["invested_amount"] is None
        assert rows[0]["_cost_basis_unavailable"] is True
        assert rows[0]["_transaction_history_complete"] is False

    def test_xlsx_keeps_summary_when_partial_detail_has_no_units(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 300, 30000],
            ]),
            ("Partial Details", [
                ["Scheme Name", "Folio No.", "Invested Amount"],
                ["Test Equity Fund - Direct Plan - Growth", "EQ/1", 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 300
        assert rows[0]["invested_amount"] == 30000

    def test_xlsx_planless_summary_does_not_replace_direct_and_regular_details(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Growth", 300, 30000],
            ]),
            ("Details", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "D/1", 100, 10000],
                ["Test Equity Fund - Regular Growth", "R/1", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sorted(row["units"] for row in rows) == [100, 100]
        assert {
            _plan
            for row in rows
            for _plan in (
                "direct" if "Direct" in row["scheme_name"] else "regular",
            )
        } == {"direct", "regular"}
        assert all(row["_cost_basis_unavailable"] is True for row in rows)
        assert all(row["_transaction_history_complete"] is False for row in rows)

    def test_xlsx_planless_row_does_not_collapse_explicit_plan_variants(self):
        data = _xlsx([
            ("Planless", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Growth", 100, 10000],
            ]),
            ("Direct", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 100, 10000],
            ]),
            ("Regular", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Regular Growth", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sum(row["units"] for row in rows) == 200
        assert all(row["_cost_basis_unavailable"] is True for row in rows)
        assert all(row["_transaction_history_complete"] is False for row in rows)

    def test_xlsx_blocks_reconciling_units_with_conflicting_aggregate_cost(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 300, 50000],
            ]),
            ("Details", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 10000],
                ["Test Equity Fund - Direct Growth", "EQ/2", 200, 20000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sum(row["units"] for row in rows) == 300
        assert all(row["_cost_basis_unavailable"] is True for row in rows)
        assert all(row["_transaction_history_complete"] is False for row in rows)

    def test_xlsx_blocks_summary_smaller_than_detailed_total(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 100, 10000],
            ]),
            ("Details", [
                ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", "EQ/1", 100, 10000],
                ["Test Equity Fund - Direct Growth", "EQ/2", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sum(row["units"] for row in rows) == 200
        assert all(row["_cost_basis_unavailable"] is True for row in rows)
        assert all(row["_transaction_history_complete"] is False for row in rows)

    def test_xlsx_folioless_plan_summary_conflict_is_not_double_counted(self):
        data = _xlsx([
            ("Summary", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Growth", 300, 30000],
            ]),
            ("Plan Details", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 100, 10000],
                ["Test Equity Fund - Regular Growth", 100, 10000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sum(row["units"] for row in rows) == 200
        assert all(row["_cost_basis_unavailable"] is True for row in rows)
        assert all(row["_transaction_history_complete"] is False for row in rows)

    def test_xlsx_preserves_distinct_folioless_rows_from_same_sheet(self):
        data = _xlsx([("Holdings", [
            ["Scheme Name", "Units", "Invested Amount"],
            ["Test Equity Fund - Direct Growth", 10, 1000],
            ["Test Equity Fund - Direct Growth", 20, 2000],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sorted(row["units"] for row in rows) == [10, 20]

    def test_xlsx_preserves_nonreconciling_same_folio_rows(self):
        data = _xlsx([("Holdings", [
            ["Scheme Name", "Folio No.", "Units", "Invested Amount"],
            ["Test Equity Fund - Direct Growth", "EQ/1", 10, 1000],
            ["Test Equity Fund - Direct Growth", "EQ/1", 20, 2000],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sorted(row["units"] for row in rows) == [10, 20]

    def test_xlsx_preserves_nonreconciling_folioless_rows_across_sheets(self):
        data = _xlsx([
            ("First", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 10, 1000],
            ]),
            ("Second", [
                ["Scheme Name", "Units", "Invested Amount"],
                ["Test Equity Fund - Direct Growth", 20, 2000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert sorted(row["units"] for row in rows) == [10, 20]

    def test_xlsx_rebuilds_one_ledger_split_across_sheets(self):
        data = _xlsx([
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 100, 10000],
            ]),
            ("Later Transactions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Redemption", "01-02-2025", 110, -20, -2200],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-03-2025", 110, 10, 1100],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 90
        assert rows[0]["invested_amount"] == 9100
        assert rows[0]["_transaction_count"] == 3
        assert rows[0]["_transaction_history_complete"] is True

    def test_xlsx_split_ledger_does_not_resurrect_redeemed_holding(self):
        data = _xlsx([
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
            ("Redemptions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Redemption", "01-02-2025", 110, -10, -1100],
            ]),
        ])

        assert parse_excel(data) == []

    def test_xlsx_preserves_identical_transactions_within_one_sheet(self):
        data = _xlsx([("Transactions", [
            ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
            ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 20
        assert rows[0]["invested_amount"] == 2000
        assert rows[0]["_transaction_count"] == 2

    def test_xlsx_combines_plan_name_variants_in_split_ledger(self):
        data = _xlsx([
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 100, 10000],
            ]),
            ("Redemptions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Equity Fund - Direct Plan - Growth",
                    "Redemption", "01-02-2025", 110, -20, -2200,
                ],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 80

    def test_xlsx_deduplicates_overlapping_ledgers_attached_to_snapshot(self):
        data = _xlsx([
            ("Holdings", [
                ["Scheme Name", "Units", "Invested Amount", "Current Value"],
                ["Test Equity Fund - Direct Growth", 10, 1000, 1100],
            ]),
            ("Ledger A", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
            ("Ledger B", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["_transaction_count"] == 1
        assert rows[0]["_transaction_history_complete"] is False

    def test_xlsx_merges_optional_nav_in_overlapping_transactions(self):
        data = _xlsx([
            ("Ledger Without NAV", [
                ["Scheme Name", "Transaction Description", "Date", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 10, 1000],
            ]),
            ("Ledger With NAV", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["invested_amount"] == 1000
        assert rows[0]["transactions"][0]["nav"] == 100
        assert rows[0]["_transaction_history_complete"] is False

    def test_xlsx_deduplicates_planless_and_unique_direct_ledgers(self):
        data = _xlsx([
            ("Planless", [
                ["Scheme Name", "Transaction Description", "Date", "Units", "Amount"],
                ["Test Equity Fund - Growth", "Purchase", "01-01-2025", 10, 1000],
            ]),
            ("Direct", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["_transaction_history_complete"] is False
        assert rows[0]["_cost_basis_unavailable"] is True

    def test_xlsx_cancels_reversal_from_another_sheet(self):
        data = _xlsx([
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
            ("Reversals", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Equity Fund - Direct Growth",
                    "Purchase Reversal", "02-01-2025", 100, -10, -1000,
                ],
            ]),
        ])

        assert parse_excel(data) == []

    def test_xlsx_reversal_does_not_cancel_future_transaction(self):
        data = _xlsx([
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
                ["Test Equity Fund - Direct Growth", "Purchase", "03-01-2025", 100, 10, 1000],
            ]),
            ("Reversals", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                [
                    "Test Equity Fund - Direct Growth",
                    "Purchase Reversal", "02-01-2025", 100, -10, -1000,
                ],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["transactions"][0]["date"] == "2025-01-03"

    def test_xlsx_same_day_purchase_and_redemption_ignore_sheet_order(self):
        data = _xlsx([
            ("Redemptions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Redemption", "01-01-2025", 100, -10, -1000],
            ]),
            ("Purchases", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 100, 10, 1000],
            ]),
        ])

        assert parse_excel(data) == []

    def test_csv_same_day_purchase_and_redemption_ignore_row_order(self):
        csv_text = (
            "Scheme Name,Transaction Description,Date,NAV,Units,Amount\n"
            "Test Equity Fund - Direct Growth,Redemption,01-01-2025,100,-10,-1000\n"
            "Test Equity Fund - Direct Growth,Purchase,01-01-2025,100,10,1000\n"
        )

        assert parse_csv(csv_text) == []

    def test_xlsx_preserves_known_folio_when_scheme_rows_are_combined(self):
        data = _xlsx([
            ("Folio Ledger", [
                [
                    "Scheme Name", "Folio No.", "Transaction Description",
                    "Date", "NAV", "Units", "Amount",
                ],
                [
                    "Test Equity Fund - Direct Growth", "EQ/1",
                    "Purchase", "01-01-2025", 100, 10, 1000,
                ],
            ]),
            ("Later Ledger", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-02-2025", 100, 10, 1000],
                ["Test Equity Fund - Direct Growth", "Purchase", "01-03-2025", 100, 10, 1000],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["folio"] == "EQ/1"
        assert rows[0]["units"] == 30
        assert rows[0]["invested_amount"] is None
        assert rows[0]["_transaction_history_complete"] is False
        assert rows[0]["_cost_basis_unavailable"] is True

    def test_xlsx_preserves_covered_same_day_transaction_chronology(self):
        data = _xlsx([("Transactions", [
            ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
            ["Test Equity Fund - Direct Growth", "Purchase", "31-12-2024", 100, 10, 1000],
            ["Test Equity Fund - Direct Growth", "Redemption", "01-01-2025", 100, -10, -1000],
            ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 150, 10, 1500],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["invested_amount"] == 1500
        assert rows[0]["_transaction_history_complete"] is True

    def test_xlsx_resets_sip_amount_after_full_exit_and_restart(self):
        data = _xlsx([("Transactions", [
            ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
            ["Test Equity Fund - Direct Growth", "SIP Purchase", "01-01-2024", 100, 10, 1000],
            ["Test Equity Fund - Direct Growth", "Redemption", "01-02-2024", 100, -10, -1000],
            ["Test Equity Fund - Direct Growth", "SIP Purchase", "01-03-2024", 100, 50, 5000],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 50
        assert rows[0]["sip_amount"] == 5000
        assert rows[0]["_transaction_history_complete"] is True

    def test_xlsx_blocks_cross_sheet_same_day_order_ambiguity(self):
        history_rows = [
            ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
            ["Test Equity Fund - Direct Growth", "Purchase", "31-12-2024", 100, 10, 1000],
            ["Test Equity Fund - Direct Growth", "Redemption", "01-01-2025", 100, -10, -1000],
        ]
        repurchase_rows = [
            ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
            ["Test Equity Fund - Direct Growth", "Purchase", "01-01-2025", 150, 10, 1500],
        ]

        first_order = parse_excel(_xlsx([
            ("History", history_rows),
            ("Repurchase", repurchase_rows),
        ]))
        second_order = parse_excel(_xlsx([
            ("Repurchase", repurchase_rows),
            ("History", history_rows),
        ]))

        assert len(first_order) == len(second_order) == 1
        assert first_order[0]["units"] == second_order[0]["units"] == 10
        assert first_order[0]["_cost_basis_unavailable"] is True
        assert second_order[0]["_cost_basis_unavailable"] is True
        assert first_order[0]["_transaction_history_complete"] is False
        assert second_order[0]["_transaction_history_complete"] is False

    def test_xlsx_ambiguous_scheme_transactions_mark_folios_incomplete(self):
        data = _xlsx([
            ("Folio Transactions", [
                [
                    "Scheme Name", "Folio No.", "Transaction Description",
                    "Date", "NAV", "Units", "Amount",
                ],
                [
                    "Test Equity Fund - Direct Growth", "EQ/1",
                    "Purchase", "01-01-2025", 100, 10, 1000,
                ],
                [
                    "Test Equity Fund - Direct Growth", "EQ/2",
                    "Purchase", "01-01-2025", 100, 20, 2000,
                ],
            ]),
            ("Scheme Transactions", [
                ["Scheme Name", "Transaction Description", "Date", "NAV", "Units", "Amount"],
                ["Test Equity Fund - Direct Growth", "Redemption", "01-02-2025", 100, -5, -500],
            ]),
        ])

        rows = parse_excel(data)

        assert len(rows) == 1
        assert rows[0]["units"] == 25
        assert rows[0]["folio"] in (None, "")
        assert all(row["_transaction_history_complete"] is False for row in rows)
        assert all(row["_cost_basis_unavailable"] is True for row in rows)

    def test_official_groww_holdings_layout_with_preamble(self):
        preamble = [[f"Sanitized report row {index}"] for index in range(1, 18)]
        preamble.extend([["HOLDINGS AS ON 2026-07-14"], [], []])
        data = _xlsx([("Holdings", [
            *preamble,
            [
                "Scheme Name", "AMC", "Category", "Sub-category", "Folio No.",
                "Source", "Units", "Invested Value", "Current Value", "Returns",
                "XIRR", "",
            ],
            [
                "Test Flexi Cap Fund Direct Growth", "Test Mutual Fund", "Equity",
                "Flexi Cap", "TEST/001", "Groww", 125.5, 15000, 18250, 3250,
                14.2, "",
            ],
            [
                "Test Short Duration Fund Direct Growth", "Test Mutual Fund", "Debt",
                "Short Duration", "TEST/002", "Groww", 200, 20000, 20750, 750,
                6.1, "",
            ],
        ])])

        rows = parse_excel(data)

        assert len(rows) == 2
        assert {row["_source_format"] for row in rows} == {"groww"}
        assert rows[0]["units"] == 125.5
        assert rows[0]["invested_amount"] == 15000.0
        assert rows[0]["current_value"] == 18250.0
        assert rows[0]["folio"] == "TEST/001"

    def test_groww_order_history_is_rejected_as_incomplete_snapshot(self):
        data = _xlsx([("Transactions", [
            *[["Sanitized report row"]] * 11,
            ["Scheme Name", "Transaction Type", "Units", "NAV", "Amount", "Date", ""],
            [
                "Test Flexi Cap Fund Direct Growth", "Purchase", 10, 100,
                1000, "01-01-2026", "",
            ],
        ])])

        with pytest.raises(ValueError, match="Mutual Funds - Holdings statement"):
            parse_excel(data)

    def test_empty_workbook_raises_valueerror(self):
        data = _xlsx([("Sheet1", [["just", "some", "notes"], ["no", "holdings", "here"]])])
        with pytest.raises(ValueError):
            parse_excel(data)

    def test_mfcentral_html_table_saved_as_xls(self):
        data = b"""
        <html><body><table>
          <tr><td>MFCentral Consolidated Portfolio</td></tr>
          <tr><th>AMC Name</th><th>Scheme Name</th><th>Folio Number</th><th>Closing Units</th><th>Cost Value</th><th>Market Value</th></tr>
          <tr><td>HDFC MF</td><td>HDFC Mid-Cap Opportunities Fund - Direct Growth</td><td>998/00</td><td>300.25</td><td>27172.63</td><td>41000.00</td></tr>
        </table></body></html>
        """
        rows = parse_excel(data)
        assert len(rows) == 1
        assert rows[0]["scheme_name"].startswith("HDFC Mid-Cap Opportunities")
        assert rows[0]["units"] == 300.25
        assert rows[0]["invested_amount"] == 27172.63
        assert rows[0]["current_value"] == 41000.0

    def test_even_length_cp1252_html_xls_is_not_misread_as_utf16(self):
        data = """
        <table>
          <tr><th>Scheme Name</th><th>Closing Units</th><th>Cost Value</th></tr>
          <tr><td>Mirae Asset Equity Fund \u2013 Direct Growth</td><td>125.5</td><td>25000</td></tr>
        </table>
        """.encode("cp1252")
        if len(data) % 2:
            data += b" "

        rows = parse_excel(data)
        assert len(data) % 2 == 0
        assert len(rows) == 1
        assert rows[0]["scheme_name"] == "Mirae Asset Equity Fund \u2013 Direct Growth"
        assert rows[0]["units"] == 125.5

    def test_spreadsheetml_saved_as_xls(self):
        data = """<?xml version="1.0"?>
        <Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
                  xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
          <Worksheet ss:Name="Portfolio"><Table>
            <Row><Cell><Data ss:Type="String">MFCentral Portfolio</Data></Cell></Row>
            <Row>
              <Cell><Data ss:Type="String">Scheme Name</Data></Cell>
              <Cell><Data ss:Type="String">Closing Units</Data></Cell>
              <Cell><Data ss:Type="String">Cost Value</Data></Cell>
              <Cell><Data ss:Type="String">Market Value</Data></Cell>
            </Row>
            <Row>
              <Cell><Data ss:Type="String">Parag Parikh Flexi Cap Fund - Direct Growth</Data></Cell>
              <Cell><Data ss:Type="Number">100.5</Data></Cell>
              <Cell><Data ss:Type="Number">5500</Data></Cell>
              <Cell><Data ss:Type="Number">8200.5</Data></Cell>
            </Row>
          </Table></Worksheet>
        </Workbook>""".encode("utf-16")
        rows = parse_excel(data)
        assert len(rows) == 1
        assert rows[0]["units"] == 100.5
        assert rows[0]["invested_amount"] == 5500.0
        assert rows[0]["current_value"] == 8200.5

    def test_legacy_binary_xls_reads_holdings_from_all_sheets(self, monkeypatch):
        equity_rows = [
            ["AMC Name", "Scheme Name", "Folio Number", "Closing Units", "Cost Value", "Valuation"],
            ["SBI MF", "SBI Small Cap Fund - Direct Growth", "113/44", 150, 18000, 25500],
        ]
        debt_rows = [
            ["AMC Name", "Scheme Name", "Folio Number", "Closing Units", "Cost Value", "Valuation"],
            ["HDFC MF", "HDFC Short Term Debt Fund - Direct Growth", "114/55", 200, 20000, 21000],
        ]

        class FakeSheet:
            def __init__(self, rows):
                self.rows = rows
                self.nrows = len(rows)

            def row_values(self, index):
                return self.rows[index]

        class FakeWorkbook:
            @staticmethod
            def sheets():
                return [
                    FakeSheet([["Report generated", "2026-07-15"]]),
                    FakeSheet(equity_rows),
                    FakeSheet(debt_rows),
                ]

            @staticmethod
            def release_resources():
                return None

        fake_xlrd = SimpleNamespace(
            open_workbook=lambda file_contents, on_demand: FakeWorkbook(),
        )
        monkeypatch.setitem(sys.modules, "xlrd", fake_xlrd)

        rows = parse_excel(b"\xd0\xcf\x11\xe0legacy-xls")
        assert len(rows) == 2
        assert {row["units"] for row in rows} == {150.0, 200.0}
        assert {row["folio"] for row in rows} == {"113/44", "114/55"}

    def test_legacy_binary_xls_decodes_transaction_date_cells(self, monkeypatch):
        raw_rows = [
            [
                "Scheme Name", "Transaction Description",
                "Date", "NAV", "Units", "Amount",
            ],
            [
                "Test Equity Fund - Direct Growth",
                "Purchase", 45658.0, 100, 10, 1000,
            ],
        ]

        class FakeCell:
            def __init__(self, value, ctype=1):
                self.value = value
                self.ctype = ctype

        class FakeSheet:
            nrows = 2
            ncols = 6

            @staticmethod
            def cell(row_index, column_index):
                ctype = 3 if (row_index, column_index) == (1, 2) else 1
                return FakeCell(raw_rows[row_index][column_index], ctype)

        class FakeWorkbook:
            datemode = 0

            @staticmethod
            def sheets():
                return [FakeSheet()]

            @staticmethod
            def release_resources():
                return None

        fake_xlrd = SimpleNamespace(
            XL_CELL_DATE=3,
            open_workbook=lambda file_contents, on_demand: FakeWorkbook(),
            xldate_as_datetime=lambda value, datemode: datetime(2025, 1, 1),
        )
        monkeypatch.setitem(sys.modules, "xlrd", fake_xlrd)

        rows = parse_excel(b"\xd0\xcf\x11\xe0legacy-xls")

        assert len(rows) == 1
        assert rows[0]["units"] == 10
        assert rows[0]["transactions"][0]["date"] == "2025-01-01"


# ── Non-AI tabular PDF (AMC / broker statements that aren't CAS) ───────────────

def _tabular_pdf(password=None):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, encrypt=password)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("HDFC Mutual Fund - Portfolio Statement", styles["Title"]),
        Paragraph("Investor: John Doe | PAN: ABCDE1234F", styles["Normal"]),
        Spacer(1, 12),
    ]
    data = [
        ["Scheme Name", "Folio", "Units", "Avg NAV", "Invested Amount", "Current Value"],
        ["HDFC Mid-Cap Opportunities Fund - Direct Growth", "998/00", "300.25", "90.50", "27172.63", "41000.00"],
        ["SBI Small Cap Fund - Direct Growth", "113/44", "150.00", "120.50", "18000.00", "25500.00"],
        ["Total", "", "", "", "45172.63", "66500.00"],
    ]
    t = Table(data)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
    ]))
    story.append(t)
    doc.build(story)
    return buf.getvalue()


class TestPdfTableImport:
    """Digital AMC/broker PDF statements (non-CAS) parse without the AI backend."""

    def setup_method(self):
        pytest.importorskip("fitz")
        pytest.importorskip("reportlab")

    def test_tabular_pdf_extracted(self):
        from app.services.importers.cas_parser import _extract_pdf_tables
        rows = _extract_pdf_tables(_tabular_pdf())
        assert rows is not None and len(rows) == 2  # title/preamble + Total skipped
        assert rows[0]["scheme_name"].startswith("HDFC Mid-Cap Opportunities")
        assert rows[0]["units"] == 300.25
        assert rows[0]["invested_amount"] == 27172.63
        assert rows[0]["current_value"] == 41000.0
        assert rows[0]["purchase_nav"] == 90.50

    def test_password_protected_pdf(self):
        from app.services.importers.cas_parser import _extract_pdf_tables
        rows = _extract_pdf_tables(_tabular_pdf(password="ABCDE1234F"), password="ABCDE1234F")
        assert rows is not None and len(rows) == 2

    def test_mixed_case_password_with_spaces_and_symbols(self):
        from app.services.importers.cas_parser import _extract_pdf_tables
        password = "Mf pass@2026!"
        rows = _extract_pdf_tables(_tabular_pdf(password), password)
        assert rows is not None and len(rows) == 2

    def test_wrong_password_raises(self):
        from app.services.importers.cas_parser import _extract_pdf_tables
        with pytest.raises(ValueError, match="password"):
            _extract_pdf_tables(_tabular_pdf(password="ABCDE1234F"), password="WRONG")

    def test_non_table_pdf_returns_none(self):
        from app.services.importers.cas_parser import _extract_pdf_tables
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A4
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A4)
        c.drawString(50, 780, "This is a letter with no holdings table whatsoever.")
        c.save()
        assert _extract_pdf_tables(buf.getvalue()) is None
