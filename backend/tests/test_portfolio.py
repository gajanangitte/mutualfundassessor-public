import io
import uuid
from pathlib import Path

import pytest

from app.core.auth import _sign_guest_id

pytestmark = pytest.mark.asyncio(loop_scope="session")

PROFILE_URL = "/api/user/profile"
HOLDINGS_URL = "/api/portfolio/holdings"

VALID_PROFILE = {
    "monthly_salary": 100000,
    "monthly_commitment": 20000,
    "risk_tolerance": "moderate",
}

VALID_HOLDING = {
    "scheme_code": "119551",
    "scheme_name": "Axis Bluechip Fund",
    "units": 100.5,
    "invested_amount": 50000,
}


def _guest_headers():
    """A fresh, HMAC-signed guest ID header (the only kind the API accepts)."""
    return {"X-Guest-ID": _sign_guest_id(str(uuid.uuid4()))}


async def _create_profile(client, headers):
    await client.post(PROFILE_URL, json=VALID_PROFILE, headers=headers)


class TestImportConfirmationSafety:
    async def test_merges_multiple_reviewed_rows_for_the_same_scheme(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        response = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[
                {
                    "scheme_code": "119551",
                    "scheme_name": "Test Fund",
                    "units": 10,
                    "invested_amount": 1000,
                    "current_value": 1200,
                    "match_type": "fuzzy",
                },
                {
                    "scheme_code": "119551",
                    "scheme_name": "Test Fund",
                    "units": 20,
                    "invested_amount": 2000,
                    "current_value": 2400,
                    "match_type": "fuzzy",
                },
            ],
        )

        assert response.status_code == 200
        assert response.json()["saved"] == 1
        holdings = await async_client.get(HOLDINGS_URL, headers=headers)
        assert holdings.status_code == 200
        assert holdings.json()[0]["units"] == 30
        assert holdings.json()[0]["invested_amount"] == 3000

    async def test_reimport_updates_existing_scheme_instead_of_failing(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        first = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": 10,
                "invested_amount": 1000,
                "current_value": 1200,
            }],
        )
        second = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": 12,
                "invested_amount": 1200,
                "current_value": 1500,
            }],
        )

        assert first.status_code == 200
        assert second.status_code == 200
        assert second.json()["saved"] == 1
        holdings = await async_client.get(HOLDINGS_URL, headers=headers)
        assert holdings.status_code == 200
        assert len(holdings.json()) == 1
        assert holdings.json()[0]["units"] == 12
        assert holdings.json()[0]["invested_amount"] == 1200

    async def test_skips_holding_when_cost_basis_is_unavailable(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        response = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": 10,
                "invested_amount": None,
                "current_value": 1200,
                "cost_basis_unavailable": True,
            }],
        )

        assert response.status_code == 200
        assert response.json()["saved"] == 0
        assert response.json()["skipped"] == 1
        assert "Cost basis unavailable" in response.json()["skipped_details"][0]["reason"]

    async def test_missing_units_are_not_defaulted_during_confirmation(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        response = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": None,
                "invested_amount": 8000,
                "current_value": 9500,
            }],
        )

        assert response.status_code == 200
        assert response.json()["saved"] == 0
        assert response.json()["skipped"] == 1

    async def test_zero_invested_amount_is_not_saved(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        response = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": 10,
                "invested_amount": 0,
                "current_value": 1200,
            }],
        )

        assert response.status_code == 200
        assert response.json()["saved"] == 0
        assert response.json()["skipped"] == 1

    async def test_partial_transaction_history_is_not_persisted(self, async_client):
        headers = _guest_headers()
        await _create_profile(async_client, headers)
        response = await async_client.post(
            "/api/portfolio/import/confirm",
            headers=headers,
            json=[{
                "scheme_code": "119551",
                "scheme_name": "Test Fund",
                "units": 90,
                "invested_amount": 9000,
                "current_value": 9900,
                "transaction_history_complete": False,
                "transactions": [{
                    "date": "2025-04-25",
                    "type": "sell",
                    "amount": 1000,
                    "units": 10,
                    "nav": 100,
                }],
            }],
        )

        assert response.status_code == 200
        assert response.json()["saved"] == 1
        assert response.json()["transactions_saved"] == 0


class TestAddHolding:
    async def test_add_holding_success(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        resp = await async_client.post(HOLDINGS_URL, json=VALID_HOLDING, headers=h)
        assert resp.status_code == 200
        data = resp.json()
        assert data["scheme_code"] == "119551"
        assert data["units"] == 100.5
        assert data["invested_amount"] == 50000
        assert "id" in data

    async def test_add_holding_with_purchase_date(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        holding = {**VALID_HOLDING, "purchase_date": "2023-06-15T00:00:00"}
        resp = await async_client.post(HOLDINGS_URL, json=holding, headers=h)
        assert resp.status_code == 200
        assert resp.json()["purchase_date"] is not None

    async def test_add_holding_without_purchase_date(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        resp = await async_client.post(HOLDINGS_URL, json=VALID_HOLDING, headers=h)
        assert resp.status_code == 200
        # purchase_date defaults to current time when not provided
        assert resp.json()["purchase_date"] is not None

    async def test_add_holding_negative_units_rejected(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        bad = {**VALID_HOLDING, "units": -10}
        resp = await async_client.post(HOLDINGS_URL, json=bad, headers=h)
        assert resp.status_code == 422

    async def test_add_holding_zero_invested_rejected(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        bad = {**VALID_HOLDING, "invested_amount": 0}
        resp = await async_client.post(HOLDINGS_URL, json=bad, headers=h)
        assert resp.status_code == 422


class TestListHoldings:
    async def test_list_empty(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        resp = await async_client.get(HOLDINGS_URL, headers=h)
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_after_add(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        await async_client.post(HOLDINGS_URL, json=VALID_HOLDING, headers=h)
        resp = await async_client.get(HOLDINGS_URL, headers=h)
        assert resp.status_code == 200
        assert len(resp.json()) == 1


class TestUpdateHolding:
    async def test_update_holding(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        create_resp = await async_client.post(HOLDINGS_URL, json=VALID_HOLDING, headers=h)
        hid = create_resp.json()["id"]
        resp = await async_client.put(f"{HOLDINGS_URL}/{hid}", json={"units": 200}, headers=h)
        assert resp.status_code == 200
        assert resp.json()["units"] == 200
        # invested_amount unchanged
        assert resp.json()["invested_amount"] == 50000

    async def test_update_nonexistent(self, async_client):
        h = _guest_headers()
        resp = await async_client.put(f"{HOLDINGS_URL}/9999", json={"units": 1}, headers=h)
        assert resp.status_code == 404


class TestDeleteHolding:
    async def test_delete_holding(self, async_client):
        h = _guest_headers()
        await _create_profile(async_client, h)
        create_resp = await async_client.post(HOLDINGS_URL, json=VALID_HOLDING, headers=h)
        hid = create_resp.json()["id"]
        resp = await async_client.delete(f"{HOLDINGS_URL}/{hid}", headers=h)
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True
        # Verify gone
        list_resp = await async_client.get(HOLDINGS_URL, headers=h)
        assert len(list_resp.json()) == 0

    async def test_delete_nonexistent(self, async_client):
        h = _guest_headers()
        resp = await async_client.delete(f"{HOLDINGS_URL}/9999", headers=h)
        assert resp.status_code == 404


IMPORT_URL = "/api/portfolio/import"
PROVIDER_FIXTURES = Path(__file__).parent / "fixtures" / "provider_exports"


class TestImportErrorHandling:
    """Bad user uploads must return an actionable 4xx — never a 500 (which both
    alarms ops and makes the importer look broken to the user)."""

    async def test_valid_csv_imports(self, async_client):
        h = _guest_headers()
        csv = (
            b"Scheme Name,Units,Avg NAV,Invested Amount,Type\n"
            b"Parag Parikh Flexi Cap Fund,100.5,55.2,5547.60,SIP\n"
        )
        resp = await async_client.post(
            IMPORT_URL, headers=h,
            files={"file": ("p.csv", csv, "text/csv")},
            data={"import_type": "csv"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total_found"] == 1
        holding = body["holdings"][0]
        assert holding["units"] == 100.5
        assert holding["invested_amount"] == 5547.60
        assert holding["is_sip"] is True

    @pytest.mark.parametrize("import_type", ["auto", "csv"])
    async def test_mfcentral_xlsx_auto_detects_and_imports(self, async_client, import_type):
        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["MFCentral Consolidated Portfolio"])
        sheet.append([])
        sheet.append([
            "AMC Name", "Scheme Name", "Folio Number", "Closing Units",
            "Cost Value", "Market Value",
        ])
        sheet.append([
            "HDFC MF", "HDFC Mid-Cap Opportunities Fund - Direct Growth",
            "998/00", 300.25, 27172.63, 41000,
        ])
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()

        resp = await async_client.post(
            IMPORT_URL,
            headers=_guest_headers(),
            files={
                "file": (
                    "mfcentral.xlsx",
                    output.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            data={"import_type": import_type},
        )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total_found"] == 1
        assert body["holdings"][0]["units"] == 300.25
        assert body["holdings"][0]["invested_amount"] == 27172.63

    async def test_groww_order_history_returns_actionable_error(self, async_client):
        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Transactions"
        for _ in range(11):
            sheet.append(["Sanitized report row"])
        sheet.append([
            "Scheme Name", "Transaction Type", "Units", "NAV", "Amount", "Date", "",
        ])
        sheet.append([
            "Test Flexi Cap Fund Direct Growth", "Purchase", 10, 100, 1000,
            "01-01-2026", "",
        ])
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()

        response = await async_client.post(
            IMPORT_URL,
            headers=_guest_headers(),
            files={
                "file": (
                    "groww-order-history.xlsx",
                    output.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            data={"import_type": "auto"},
        )

        assert response.status_code == 422
        assert "Mutual Funds - Holdings statement" in response.json()["detail"]

    @pytest.mark.parametrize(
        "filename,mime_type,expected_count,source_format",
        [
            ("zerodha_coin_tradebook.csv", "text/csv", 4, "zerodha_coin_transactions"),
            ("cams_derived_transactions.csv", "text/csv", 1, "cams_derived_transactions"),
            (
                "mfcentral_cas.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                2,
                "mfcentral_transactions",
            ),
        ],
    )
    async def test_sanitized_provider_exports_import(
        self,
        async_client,
        filename,
        mime_type,
        expected_count,
        source_format,
    ):
        response = await async_client.post(
            IMPORT_URL,
            headers=_guest_headers(),
            files={"file": (filename, (PROVIDER_FIXTURES / filename).read_bytes(), mime_type)},
            data={"import_type": "auto"},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["total_found"] == expected_count
        assert {holding["source_format"] for holding in body["holdings"]} == {source_format}
        assert all(holding["transaction_count"] >= 1 for holding in body["holdings"])
        assert all(
            holding["cost_basis_method"] == "weighted_average_from_transactions"
            for holding in body["holdings"]
        )

    async def test_empty_file_rejected(self, async_client):
        h = _guest_headers()
        resp = await async_client.post(
            IMPORT_URL, headers=h,
            files={"file": ("empty.csv", b"", "text/csv")},
            data={"import_type": "csv"},
        )
        assert resp.status_code == 400

    async def test_unparseable_pdf_is_422_not_500(self, async_client):
        h = _guest_headers()
        fake_pdf = b"%PDF-1.4\nnot a real CAS statement, just some bytes\n%%EOF"
        resp = await async_client.post(
            IMPORT_URL, headers=h,
            files={"file": ("statement.pdf", fake_pdf, "application/pdf")},
            data={"import_type": "cas_pdf"},
        )
        assert resp.status_code != 500, resp.text
        assert resp.status_code in (400, 422)

    async def test_unreadable_image_is_not_500(self, async_client):
        h = _guest_headers()
        fake_png = b"\x89PNG\r\n\x1a\n" + b"not actually a decodable image"
        resp = await async_client.post(
            IMPORT_URL, headers=h,
            files={"file": ("shot.png", fake_png, "image/png")},
            data={"import_type": "screenshot"},
        )
        # Bad image (422), no Gemini key (422), or vision service down (503) —
        # all acceptable; the invariant is that it is NEVER a 500.
        assert resp.status_code != 500, resp.text
        assert resp.status_code in (400, 422, 503)

    async def test_csv_with_no_usable_columns_is_4xx(self, async_client):
        h = _guest_headers()
        junk = b"foo,bar,baz\n1,2,3\n4,5,6\n"
        resp = await async_client.post(
            IMPORT_URL, headers=h,
            files={"file": ("junk.csv", junk, "text/csv")},
            data={"import_type": "csv"},
        )
        assert resp.status_code != 500, resp.text
        assert resp.status_code in (400, 422)
