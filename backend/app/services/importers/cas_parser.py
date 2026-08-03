"""CAS (Consolidated Account Statement) PDF parser for CAMS/Karvy/MFCentral statements.

Primary parser: casparser (open-source, deterministic, gives AMFI codes + ISINs).
Fallback: Gemini Vision API (for unsupported PDF formats).
"""

import json
import logging
import tempfile
import os
import re
from collections import Counter
from datetime import datetime

logger = logging.getLogger(__name__)

# Transaction types from casparser that map to buy/sell
_BUY_TYPES = {
    "PURCHASE", "PURCHASE_SIP", "SWITCH_IN",
    "DIVIDEND_REINVEST", "DIVIDEND_REINVESTMENT",
}
_SELL_TYPES = {
    "REDEMPTION", "SWITCH_OUT",
}
_SKIP_TYPES = {
    "DIVIDEND_PAYOUT", "STAMP_DUTY_TAX", "TDS_TAX", "STT_TAX",
    "SWITCH_IN_MERGER", "SWITCH_OUT_MERGER", "SEGREGATION",
    "GIFT_IN", "GIFT_OUT", "REVERSAL", "MISC", "UNKNOWN",
}


def _normalize_casparser_output(cas_data) -> dict:
    """Convert casparser's Pydantic result or legacy dict into plain JSON data."""
    if isinstance(cas_data, dict):
        return cas_data
    if hasattr(cas_data, "model_dump"):
        return cas_data.model_dump(mode="python", by_alias=True)
    if hasattr(cas_data, "json"):
        return json.loads(cas_data.json())
    if hasattr(cas_data, "dict"):
        return cas_data.dict()
    raise TypeError(f"Unsupported casparser result type: {type(cas_data).__name__}")


def _detect_sip_from_transactions(transactions: list[dict]) -> tuple[bool, float | None, int | None]:
    """Detect if a scheme has SIP pattern from its transaction history.

    Returns (is_sip, sip_amount, sip_day).
    """
    sip_txns = [t for t in transactions if t.get("type") == "PURCHASE_SIP"]
    if len(sip_txns) < 2:
        return False, None, None

    amounts = [abs(t.get("amount", 0)) for t in sip_txns if t.get("amount")]
    if not amounts:
        return True, None, None

    amount_counts = Counter(round(a, 0) for a in amounts)
    most_common_amount = amount_counts.most_common(1)[0][0] if amount_counts else None

    days = []
    for t in sip_txns:
        d = t.get("date")
        if d:
            try:
                from datetime import date as date_type
                if isinstance(d, str):
                    from datetime import datetime
                    d = datetime.strptime(d, "%Y-%m-%d").date()
                if isinstance(d, date_type):
                    days.append(d.day)
            except (ValueError, TypeError):
                pass

    day_counts = Counter(days)
    most_common_day = day_counts.most_common(1)[0][0] if day_counts else None

    return True, most_common_amount, most_common_day


def _map_casparser_output(cas_data: dict) -> dict:
    """Map casparser output to the app's holding format.

    Returns a dict with:
      - holdings: list of holding dicts
      - investor_info: investor details
      - statement_period: from/to dates
      - file_type: CAMS/KARVY/UNKNOWN
    """
    holdings = []
    investor_info = cas_data.get("investor_info") or {}
    statement_period = cas_data.get("statement_period") or {}
    file_type = cas_data.get("file_type", "UNKNOWN")
    parse_warnings = [
        str(warning)
        for warning in (cas_data.get("parse_warnings") or [])
        if warning
    ]

    for folio_data in cas_data.get("folios", []):
        folio_number = folio_data.get("folio", "")
        amc_name = folio_data.get("amc", "")

        for scheme in folio_data.get("schemes", []):
            scheme_name = scheme.get("scheme", "")
            if not scheme_name:
                continue

            amfi_code = scheme.get("amfi")
            isin = scheme.get("isin")
            closing_units = float(scheme.get("close", 0) or 0)

            # Skip schemes with zero units (fully redeemed)
            if closing_units <= 0:
                continue

            valuation = scheme.get("valuation", {}) or {}
            cost_value = valuation.get("cost")
            cost_value = float(cost_value) if cost_value is not None else None
            market_value = valuation.get("value")
            market_value = float(market_value) if market_value is not None else None
            nav = valuation.get("nav")
            nav = float(nav) if nav is not None else None
            purchase_nav = None
            if cost_value and closing_units:
                purchase_nav = cost_value / closing_units

            # Extract transactions for this scheme
            raw_transactions = scheme.get("transactions") or []
            transactions = []
            has_unpersisted_cash_flow = False
            for txn in raw_transactions:
                raw_txn_type = txn.get("type") or "UNKNOWN"
                txn_type = str(
                    getattr(raw_txn_type, "value", raw_txn_type)
                ).upper()
                if txn_type in _SKIP_TYPES and (
                    txn.get("amount") or txn.get("units")
                ):
                    has_unpersisted_cash_flow = True
                if txn_type in _SKIP_TYPES:
                    continue

                mapped_type = None
                if txn_type in _BUY_TYPES:
                    mapped_type = "buy"
                elif txn_type in _SELL_TYPES:
                    mapped_type = "sell"
                else:
                    continue

                txn_date = txn.get("date")
                if isinstance(txn_date, str):
                    pass  # keep as string, will be parsed by caller
                elif hasattr(txn_date, "isoformat"):
                    txn_date = txn_date.isoformat()

                transactions.append({
                    "date": txn_date,
                    "type": mapped_type,
                    "amount": abs(float(txn.get("amount", 0) or 0)),
                    "units": abs(float(txn.get("units", 0) or 0)),
                    "nav": (
                        float(txn["nav"])
                        if txn.get("nav") is not None
                        else None
                    ),
                    "balance": (
                        float(txn["balance"])
                        if txn.get("balance") is not None
                        else None
                    ),
                    "description": txn.get("description", ""),
                    "original_type": txn_type,
                })

            is_sip, sip_amount, sip_day = _detect_sip_from_transactions(raw_transactions)
            net_transaction_units = sum(
                transaction["units"]
                * (1 if transaction["type"] == "buy" else -1)
                for transaction in transactions
            )

            holding = {
                "scheme_name": scheme_name.strip(),
                "scheme_code": str(amfi_code) if amfi_code else None,
                "isin": isin,
                "units": closing_units,
                "invested_amount": cost_value,
                "current_value": market_value,
                "purchase_nav": purchase_nav,
                "current_nav": nav,
                "folio": str(folio_number),
                "amc": amc_name,
                "is_sip": is_sip,
                "sip_amount": sip_amount,
                "sip_day": sip_day,
                "transactions": transactions,
                "_source_format": "cas_pdf",
                "_match_type": "exact_amfi" if amfi_code else "unmatched",
                "_match_score": 1.0 if amfi_code else 0,
                "_transaction_count": len(transactions),
                "_transaction_history_complete": (
                    bool(transactions)
                    and not has_unpersisted_cash_flow
                    and not parse_warnings
                    and abs(net_transaction_units - closing_units)
                    <= max(0.000001, abs(closing_units) * 0.000001)
                ),
                "_cost_basis_unavailable": cost_value is None,
                "_parse_warnings": parse_warnings,
            }
            holdings.append(holding)

    for account in cas_data.get("accounts", []):
        for mutual_fund in account.get("mutual_funds", []):
            scheme_name = str(mutual_fund.get("name") or "").strip()
            if not scheme_name:
                continue
            try:
                closing_units = float(mutual_fund.get("balance") or 0)
            except (TypeError, ValueError):
                continue
            if closing_units <= 0:
                continue

            def optional_float(field: str) -> float | None:
                value = mutual_fund.get(field)
                if value is None:
                    return None
                try:
                    return float(value)
                except (TypeError, ValueError):
                    return None

            amfi_code = mutual_fund.get("amfi")
            isin = mutual_fund.get("isin")
            cost_value = optional_float("total_cost")
            holding = {
                "scheme_name": scheme_name,
                "scheme_code": str(amfi_code) if amfi_code else None,
                "isin": str(isin) if isin else None,
                "units": closing_units,
                "invested_amount": cost_value,
                "current_value": optional_float("value"),
                "purchase_nav": optional_float("avg_cost"),
                "current_nav": optional_float("nav"),
                "folio": str(mutual_fund.get("folio") or ""),
                "amc": "",
                "is_sip": False,
                "sip_amount": None,
                "sip_day": None,
                "transactions": [],
                "_source_format": "cas_pdf_demat",
                "_match_type": (
                    "exact_amfi"
                    if amfi_code
                    else "exact_isin"
                    if isin
                    else "unmatched"
                ),
                "_match_score": 1.0 if amfi_code or isin else 0,
                "_transaction_count": 0,
                "_transaction_history_complete": False,
                "_cost_basis_unavailable": cost_value is None,
                "_parse_warnings": parse_warnings,
            }
            holdings.append(holding)

    return {
        "holdings": holdings,
        "investor_info": {
            "name": investor_info.get("name", ""),
            "email": investor_info.get("email", ""),
            "mobile": investor_info.get("mobile", ""),
        },
        "statement_period": {
            "from": str(statement_period.get("from", "")),
            "to": str(statement_period.get("to", "")),
        },
        "file_type": file_type,
        "parse_warnings": parse_warnings,
    }


async def extract_from_cas_pdf(
    pdf_data: bytes,
    gemini_api_key: str | None = None,
    password: str | None = None,
) -> list[dict]:
    """Extract mutual fund holdings from a CAS PDF.

    Uses the deterministic MFCentral parser for its known Detailed CAS format,
    then casparser for CAMS/KFintech/NSDL/CDSL statements. Falls back to Gemini
    Vision only when deterministic parsers fail.

    Args:
        pdf_data: Raw PDF bytes
        gemini_api_key: Gemini API key (for fallback)
        password: PDF password (usually PAN number)

    Returns:
        List of extracted holding dicts.
    """
    mfcentral_result = _extract_mfcentral_detailed_cas(pdf_data, password)
    if mfcentral_result is not None:
        return mfcentral_result["holdings"]

    # casparser gives authoritative AMFI codes for supported CAS issuers.
    casparser_result = await _extract_with_casparser(pdf_data, password)
    if casparser_result is not None:
        return casparser_result

    # Fallback to Gemini Vision if casparser fails
    logger.warning("casparser failed, falling back to Gemini Vision API")
    return await _extract_with_gemini(pdf_data, gemini_api_key)


async def extract_from_cas_pdf_rich(
    pdf_data: bytes,
    gemini_api_key: str | None = None,
    password: str | None = None,
) -> dict:
    """Extract holdings with rich metadata (investor info, statement period, transactions).

    Returns a dict with holdings, investor_info, statement_period, file_type.
    Falls back to basic extraction if casparser fails.
    """
    mfcentral_result = _extract_mfcentral_detailed_cas(pdf_data, password)
    if mfcentral_result is not None:
        return mfcentral_result

    result = await _extract_with_casparser_rich(pdf_data, password)
    if result is not None:
        return result

    # Non-AI fallback: many AMC / broker PDF statements are ordinary digital
    # tables (not CAS). Extract their tables and reuse the CSV column mapping —
    # this works without the AI vision backend.
    table_holdings = _extract_pdf_tables(pdf_data, password)
    if table_holdings:
        logger.info("Extracted %d holdings from tabular PDF (non-AI)", len(table_holdings))
        return {
            "holdings": table_holdings,
            "investor_info": {"name": "", "email": "", "mobile": ""},
            "statement_period": {"from": "", "to": ""},
            "file_type": "TABULAR_PDF",
        }

    # Fallback — no rich metadata from Gemini
    logger.warning("casparser + table extraction failed, falling back to Gemini")
    holdings = await _extract_with_gemini(pdf_data, gemini_api_key)
    return {
        "holdings": holdings,
        "investor_info": {"name": "", "email": "", "mobile": ""},
        "statement_period": {"from": "", "to": ""},
        "file_type": "UNKNOWN",
    }


def _extract_pdf_tables(pdf_data: bytes, password: str | None = None) -> list[dict] | None:
    """Extract holdings from a digital (non-CAS) tabular PDF without AI.

    Uses PyMuPDF's table finder to pull tables off each page, renders each to
    CSV, and runs it through the smart CSV column mapper (parse_csv). Returns the
    holdings from the first table that yields any, else None.
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        logger.info("PyMuPDF not installed — skipping non-AI PDF table extraction")
        return None

    import csv as _csv
    import io as _io
    from app.services.importers.csv_parser import parse_csv

    doc = None
    try:
        doc = fitz.open(stream=pdf_data, filetype="pdf")
        if doc.needs_pass:
            if not password or not doc.authenticate(password):
                raise ValueError(
                    "Incorrect PDF password. Statement PDFs are usually protected "
                    "with your PAN number (e.g., ABCDE1234F)."
                )

        csv_blocks: list[str] = []
        for page in doc:
            try:
                found = page.find_tables()
            except Exception:
                continue
            for table in found.tables:
                try:
                    rows = table.extract()
                except Exception:
                    continue
                if not rows or len(rows) < 2:
                    continue
                buf = _io.StringIO()
                writer = _csv.writer(buf)
                nonempty = False
                for row in rows:
                    cells = [
                        "" if cell is None else str(cell).replace("\n", " ").strip()
                        for cell in row
                    ]
                    if any(cells):
                        writer.writerow(cells)
                        nonempty = True
                if nonempty:
                    csv_blocks.append(buf.getvalue())
    except ValueError:
        raise
    except Exception as exc:
        logger.warning("PDF table extraction failed: %s", exc)
        return None
    finally:
        if doc is not None:
            doc.close()

    for block in csv_blocks:
        try:
            holdings = parse_csv(block)
        except ValueError:
            continue
        if holdings:
            for holding in holdings:
                holding["_source_format"] = "pdf_table"
            return holdings
    return None


def _statement_number(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _parse_mfcentral_scheme_section(
    section: list[str],
    folio: str,
    amc: str,
) -> dict | None:
    from app.services.importers.csv_parser import (
        _cancel_reversed_events,
        _classify_transaction,
        _is_reversal_description,
        _is_unpersistable_cash_flow,
    )

    scheme_line = section[0]
    closing_line = next(
        (line for line in section if line.startswith("Closing Unit Balance:")),
        None,
    )
    nav_line = next(
        (line for line in section if line.lower().startswith("nav as on")),
        None,
    )
    valuation_line = next(
        (line for line in section if line.startswith("Valuation on")),
        None,
    )
    if not closing_line or not nav_line or not valuation_line:
        return None

    scheme_name = scheme_line.split("(Advisor:", 1)[0].strip()
    isin_match = re.search(r"\bISIN:\s*([A-Z0-9]{12})\b", scheme_line)
    closing_match = re.search(r":\s*([\d,]+(?:\.\d+)?)", closing_line)
    nav_match = re.search(r":\s*INR\s*([\d,]+(?:\.\d+)?)", nav_line)
    value_match = re.search(r":\s*INR\s*([\d,]+(?:\.\d+)?)", valuation_line)
    units = _statement_number(closing_match.group(1) if closing_match else None)
    current_nav = _statement_number(nav_match.group(1) if nav_match else None)
    current_value = _statement_number(value_match.group(1) if value_match else None)
    if not scheme_name or not units or units <= 0:
        return None

    transactions = []
    has_unpersisted_cash_flow = False
    date_pattern = re.compile(r"^\d{2}-[A-Za-z]{3}-\d{4}$")
    for index, line in enumerate(section):
        if not date_pattern.match(line) or index + 5 >= len(section):
            continue
        amount = _statement_number(section[index + 2])
        txn_units = _statement_number(section[index + 3])
        txn_nav = _statement_number(section[index + 4])
        balance = _statement_number(section[index + 5])
        if amount is None or txn_units is None:
            continue
        description = section[index + 1]
        if _is_unpersistable_cash_flow(description):
            has_unpersisted_cash_flow = True
            continue
        is_reversal = _is_reversal_description(description)
        txn_type = (
            None
            if is_reversal
            else _classify_transaction(description, amount, txn_units)
        )
        if txn_type is None and not is_reversal:
            if amount or txn_units:
                has_unpersisted_cash_flow = True
            continue
        normalized_description = description.lower()
        is_sip = not is_reversal and txn_type == "buy" and (
            "sip" in normalized_description
            or "systematic" in normalized_description
            or "sys. investment" in normalized_description
        )
        txn_date = datetime.strptime(line, "%d-%b-%Y").date().isoformat()
        original_type = (
            "REVERSAL"
            if is_reversal
            else (
                "PURCHASE_SIP"
                if is_sip
                else "PURCHASE" if txn_type == "buy" else "REDEMPTION"
            )
        )
        transactions.append({
            "date": txn_date,
            "type": txn_type,
            "amount": abs(amount),
            "units": abs(txn_units),
            "nav": txn_nav,
            "balance": balance,
            "description": description,
            "original_type": original_type,
            "is_reversal": is_reversal,
        })

    transactions, all_reversals_matched = _cancel_reversed_events(
        sorted(transactions, key=lambda transaction: transaction["date"])
    )
    raw_transactions = [
        {
            "date": transaction["date"],
            "type": transaction["original_type"],
            "amount": transaction["amount"],
        }
        for transaction in transactions
    ]
    is_sip, sip_amount, sip_day = _detect_sip_from_transactions(raw_transactions)
    net_transaction_units = sum(
        transaction["units"]
        * (1 if transaction["type"] == "buy" else -1)
        for transaction in transactions
    )
    return {
        "scheme_name": scheme_name,
        "scheme_code": None,
        "isin": isin_match.group(1) if isin_match else None,
        "units": units,
        "invested_amount": None,
        "current_value": current_value,
        "purchase_nav": None,
        "current_nav": current_nav,
        "folio": folio,
        "amc": amc,
        "is_sip": is_sip,
        "sip_amount": sip_amount,
        "sip_day": sip_day,
        "transactions": transactions,
        "_source_format": "mfcentral_detailed_pdf",
        "_match_type": "unmatched",
        "_match_score": 0,
        "_transaction_count": len(transactions),
        "_transaction_history_complete": (
            bool(transactions)
            and not has_unpersisted_cash_flow
            and all_reversals_matched
            and abs(net_transaction_units - units)
            <= max(0.000001, abs(units) * 0.000001)
        ),
        "_cost_basis_unavailable": True,
    }


def _parse_mfcentral_detailed_pages(page_texts: list[str]) -> dict | None:
    """Parse MFCentral's detailed digital CAS text without an external service."""
    full_text = "\n".join(page_texts)
    if "MFCentralDetailCAS_" not in full_text or "Closing Unit Balance:" not in full_text:
        return None

    period_match = re.search(
        r"From Date\s*:\s*(\d{2}-[A-Za-z]{3}-\d{4}).*?"
        r"To Date\s*:\s*(\d{2}-[A-Za-z]{3}-\d{4})",
        full_text,
        re.IGNORECASE | re.DOTALL,
    )
    statement_period = {"from": "", "to": ""}
    if period_match:
        for key, value in zip(("from", "to"), period_match.groups()):
            try:
                statement_period[key] = datetime.strptime(
                    value,
                    "%d-%b-%Y",
                ).date().isoformat()
            except ValueError:
                statement_period[key] = value

    holdings = []
    current_amc = ""

    lines = [line.strip() for line in full_text.splitlines() if line.strip()]
    folio_indices = [
        index for index, line in enumerate(lines)
        if line.upper().startswith("FOLIO NO:")
    ]
    for block_index, start in enumerate(folio_indices):
        for line in reversed(lines[:start]):
            if line.lower().endswith("mutual fund"):
                current_amc = line
                break
        end = (
            folio_indices[block_index + 1]
            if block_index + 1 < len(folio_indices)
            else len(lines)
        )
        block = lines[start:end]
        folio = block[0].split(":", 1)[1].strip()
        scheme_indices = [
            index for index, line in enumerate(block)
            if "(Advisor:" in line
        ]
        for scheme_index, scheme_start in enumerate(scheme_indices):
            scheme_end = (
                scheme_indices[scheme_index + 1]
                if scheme_index + 1 < len(scheme_indices)
                else len(block)
            )
            holding = _parse_mfcentral_scheme_section(
                block[scheme_start:scheme_end],
                folio,
                current_amc,
            )
            if holding:
                holdings.append(holding)

    if not holdings:
        return None
    return {
        "holdings": holdings,
        "investor_info": {"name": "", "email": "", "mobile": ""},
        "statement_period": statement_period,
        "file_type": "MFCENTRAL_DETAILED",
    }


def _extract_mfcentral_detailed_cas(
    pdf_data: bytes,
    password: str | None = None,
) -> dict | None:
    try:
        import fitz
    except ImportError:
        logger.info("PyMuPDF not installed - skipping MFCentral detailed CAS extraction")
        return None

    doc = None
    try:
        doc = fitz.open(stream=pdf_data, filetype="pdf")
        if doc.needs_pass:
            if not password or not doc.authenticate(password):
                raise ValueError(
                    "Incorrect PDF password. Statement PDFs are usually protected "
                    "with your PAN number (e.g., ABCDE1234F)."
                )

        result = _parse_mfcentral_detailed_pages(
            [page.get_text("text") for page in doc]
        )
        if result:
            logger.info(
                "Extracted %d holdings from MFCentral detailed CAS (non-AI)",
                len(result["holdings"]),
            )
        return result
    except ValueError:
        raise
    except Exception as exc:
        logger.warning("MFCentral detailed CAS extraction failed: %s", exc)
        return None
    finally:
        if doc is not None:
            doc.close()


async def _extract_with_casparser(
    pdf_data: bytes, password: str | None
) -> list[dict] | None:
    """Parse CAS PDF using casparser library. Returns None on failure."""
    try:
        import casparser
    except ImportError:
        logger.warning("casparser not installed, skipping")
        return None

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            suffix=".pdf", delete=False
        ) as tmp:
            tmp.write(pdf_data)
            tmp_path = tmp.name

        cas_data = casparser.read_cas_pdf(
            tmp_path, password or ""
        )
        cas_data = _normalize_casparser_output(cas_data)
        if not cas_data or not (
            cas_data.get("folios") or cas_data.get("accounts")
        ):
            logger.info("casparser returned no mutual-fund accounts")
            return None

        mapped = _map_casparser_output(cas_data)
        holdings = mapped["holdings"]
        logger.info(
            "casparser extracted %d holdings from %s statement",
            len(holdings),
            mapped.get("file_type", "UNKNOWN"),
        )
        return holdings

    except Exception as e:
        error_msg = str(e).lower()
        if "password" in error_msg or "encrypted" in error_msg:
            raise ValueError(
                "Incorrect PDF password. CAS PDFs are usually "
                "protected with your PAN number (e.g., ABCDE1234F)."
            )
        logger.warning("casparser extraction failed: %s", e)
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


async def _extract_with_casparser_rich(
    pdf_data: bytes, password: str | None
) -> dict | None:
    """Parse CAS PDF with casparser, returning rich metadata. Returns None on failure."""
    try:
        import casparser
    except ImportError:
        logger.warning("casparser not installed, skipping")
        return None

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            suffix=".pdf", delete=False
        ) as tmp:
            tmp.write(pdf_data)
            tmp_path = tmp.name

        cas_data = casparser.read_cas_pdf(
            tmp_path, password or ""
        )
        cas_data = _normalize_casparser_output(cas_data)
        if not cas_data or not (
            cas_data.get("folios") or cas_data.get("accounts")
        ):
            logger.info("casparser returned no mutual-fund accounts")
            return None

        result = _map_casparser_output(cas_data)
        logger.info(
            "casparser rich extraction: %d holdings, investor=%s, period=%s-%s",
            len(result["holdings"]),
            result["investor_info"].get("name", "N/A"),
            result["statement_period"].get("from", "?"),
            result["statement_period"].get("to", "?"),
        )
        return result

    except Exception as e:
        error_msg = str(e).lower()
        if "password" in error_msg or "encrypted" in error_msg:
            raise ValueError(
                "Incorrect PDF password. CAS PDFs are usually "
                "protected with your PAN number (e.g., ABCDE1234F)."
            )
        logger.warning("casparser rich extraction failed: %s", e)
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


async def _extract_with_gemini(
    pdf_data: bytes, gemini_api_key: str | None
) -> list[dict]:
    """Fallback: extract holdings from CAS PDF using Gemini Vision API."""
    if not gemini_api_key:
        raise ValueError(
            "Could not parse CAS PDF. Please ensure the file is a valid "
            "CAMS/KFintech Consolidated Account Statement and provide "
            "the correct password (usually your PAN)."
        )

    try:
        from google import genai
        from google.genai import types as genai_types
    except ImportError:
        raise ImportError("google-genai package required for CAS PDF fallback")

    import base64

    client = genai.Client(api_key=gemini_api_key)
    b64_data = base64.b64encode(pdf_data).decode("utf-8")

    prompt = """You are analyzing a CAMS/Karvy/MFCentral Consolidated Account Statement (CAS) PDF for Indian mutual funds.

Extract ALL mutual fund holdings with their current summary. For each fund, extract:
- fund_name: Full scheme name
- folio: Folio number
- units: Current unit balance (the latest/closing balance)
- invested_amount: Total cost/invested value
- current_value: Current market value (if shown)
- nav: Latest NAV used for valuation

Return ONLY a JSON array. Use null for missing values.
Example:
[
  {
    "fund_name": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth",
    "folio": "12345678",
    "units": 500.123,
    "invested_amount": 150000,
    "current_value": 195000,
    "nav": 390.25
  }
]

Important:
- Look at the SUMMARY/VALUATION section, not individual transactions
- Use the CLOSING BALANCE for units
- Include all folios and schemes
- Convert lakh notation (e.g., 1.5L) to actual numbers
- Return valid JSON only"""

    response = client.models.generate_content(
        model="gemini-2.0-flash",
        config=genai_types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=8192,
        ),
        contents=[
            genai_types.Content(
                parts=[
                    genai_types.Part(text=prompt),
                    genai_types.Part(
                        inline_data=genai_types.Blob(
                            mime_type="application/pdf",
                            data=b64_data,
                        )
                    ),
                ]
            )
        ],
    )

    raw = response.text.strip()
    logger.info("CAS PDF Gemini response length: %d", len(raw))

    if "```json" in raw:
        parts = raw.split("```json")
        if len(parts) > 1:
            raw = parts[1].split("```")[0].strip()
    elif "```" in raw:
        parts = raw.split("```")
        if len(parts) > 2:
            raw = parts[1].strip()

    try:
        funds = json.loads(raw)
    except json.JSONDecodeError:
        logger.error("Failed to parse CAS response: %s", raw[:500])
        raise ValueError(
            "Could not extract fund data from CAS PDF. "
            "Ensure it's a valid CAMS/Karvy statement."
        )

    if not isinstance(funds, list):
        funds = [funds]

    holdings = []
    for f in funds:
        if not f.get("fund_name"):
            continue
        holdings.append({
            "scheme_name": f["fund_name"].strip(),
            "units": f.get("units"),
            "invested_amount": f.get("invested_amount"),
            "current_value": f.get("current_value"),
            "purchase_nav": f.get("nav"),
            "folio": f.get("folio"),
            "is_sip": False,
            "sip_amount": None,
            "_source_format": "cas_pdf",
        })

    logger.info("Extracted %d holdings from CAS PDF (Gemini fallback)", len(holdings))
    return holdings
