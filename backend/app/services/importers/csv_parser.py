"""CSV/Excel portfolio importer supporting Groww, Zerodha Coin, Kuvera, MFCentral, and generic formats."""

import csv
import io
import logging
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Optional

logger = logging.getLogger(__name__)


def _clean(val: str) -> str:
    """Strip whitespace and BOM."""
    return val.strip().strip("\ufeff").strip('"').strip()


def _parse_float(val: str) -> Optional[float]:
    """Parse a float from potentially formatted string (e.g. '1,23,456.78')."""
    if not val:
        return None
    val = str(val).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    # Drop trailing non-numeric noise (e.g. "1234.5 units")
    m = re.search(r"-?\d+(?:\.\d+)?", val)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _norm(s: str) -> str:
    """Normalize a header for fuzzy matching: lowercase, strip all non-alphanumerics.

    So 'Avg. NAV', 'Avg NAV', 'avg_nav', 'AVGNAV' all become 'avgnav'; and
    'Inv Amt', 'Invested Amt.', 'invested_amount' become 'invamt'/'investedamt'/…
    """
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# For each normalized field: exact normalized aliases (tried first), then loose
# substring tokens (any header CONTAINING the token matches). Fields are mapped
# in this dict's order so more specific ones (e.g. purchase_nav) claim their
# header before ambiguous ones (e.g. invested 'cost').
_FIELD_ALIASES = {
    "scheme_name": {
        "exact": ["schemename", "fundname", "fund", "scheme", "name", "mutualfund",
                  "mfname", "investment", "securityname", "security", "instrument", "instrumentname",
                  "tradingsymbol", "symbol", "description", "particulars"],
        "contains": ["schemename", "fundname", "mfname", "security", "scheme", "fund"],
    },
    "folio": {
        "exact": ["folio", "folionumber", "foliono", "folioid"],
        "contains": ["folio"],
    },
    "isin": {
        "exact": ["isin", "schemeisin", "securityisin"],
        "contains": ["isin"],
    },
    "units": {
        "exact": ["units", "unit", "quantity", "qty", "unitbalance", "unitsheld",
                  "balanceunits", "closingunits", "noofunits", "nounits", "unitsbalance",
                  "outstandingunits", "availableunits"],
        "contains": ["unit", "qty", "quantity"],
    },
    "current_nav": {
        "exact": ["currentnav", "curnav", "latestnav", "todaynav", "todaysnav",
                  "presentnav", "navcurrent", "currentprice", "latestprice", "ltp",
                  "closingnav"],
        "contains": ["currentnav", "curnav", "latestnav", "todaynav", "presentnav",
                     "closingnav", "ltp"],
    },
    "purchase_nav": {
        "exact": ["nav", "avgnav", "averagenav", "purchasenav", "buynav", "costnav",
                  "avgcost", "averagecost", "avgprice", "averageprice", "avgbuyprice",
                  "averagebuyprice", "buyprice", "purchaseprice", "costprice",
                  "avgpurchasenav", "acquisitionnav", "acquisitionprice"],
        "contains": ["avgcost", "avgprice", "avgbuyprice", "buyprice", "costprice",
                     "purchaseprice", "purchasenav", "avgnav", "nav"],
    },
    "invested_amount": {
        "exact": ["investedamount", "invested", "investedvalue", "investment",
                  "amountinvested", "invamt", "investedamt", "investamount",
                  "costvalue", "cost", "amount", "purchasecost", "purchasevalue",
                  "totalinvested", "totalinvestment", "principal", "buyvalue",
                  "purchaseamount", "netinvestment"],
        "contains": ["invest", "principal", "purchasecost", "purchasevalue", "buyvalue"],
    },
    "current_value": {
        "exact": ["currentvalue", "curval", "currentval", "marketvalue", "mktvalue",
                  "mktval", "marketval", "valuation", "currentamount", "presentvalue",
                  "currentmarketvalue", "value", "currentworth", "latestvalue",
                  "todaysvalue", "portfoliovalue"],
        "contains": ["current", "market", "valuation", "mktval", "presentvalue"],
    },
    "sip_amount": {
        "exact": ["sipamount", "monthlysip", "sipamt", "sip"],
        "contains": ["sipamount", "monthlysip"],
    },
}


def _map_columns(fieldnames: list[str]) -> dict[str, str]:
    """Smartly map normalized fields → the actual header string in the file.

    Handles abbreviated/full-length/messy headers via normalization + token
    fallback. Greedy: each header is claimed by at most one field, in the
    priority order of _FIELD_ALIASES.
    """
    # normalized_header -> original header (first wins on collision)
    norm_to_orig: dict[str, str] = {}
    for orig in fieldnames:
        if orig is None:
            continue
        n = _norm(orig)
        if n and n not in norm_to_orig:
            norm_to_orig[n] = orig

    used: set[str] = set()
    mapping: dict[str, str] = {}

    for field, spec in _FIELD_ALIASES.items():
        # 1) exact normalized alias
        chosen = None
        for alias in spec["exact"]:
            if alias in norm_to_orig and norm_to_orig[alias] not in used:
                chosen = norm_to_orig[alias]
                break
        # 2) substring/token fallback — any unused header containing a token
        if chosen is None:
            for token in spec["contains"]:
                for n, orig in norm_to_orig.items():
                    if orig in used:
                        continue
                    if field == "invested_amount" and "investor" in n:
                        continue
                    if token in n:
                        chosen = orig
                        break
                if chosen:
                    break
        if chosen:
            mapping[field] = chosen
            used.add(chosen)

    return mapping


def _detect_format(headers: list[str]) -> str:
    """Detect the CSV format from column headers (used for SIP hints + logging)."""
    h = {_norm(x) for x in headers}

    if "avgnav" in h or "investedvalue" in h:
        return "groww"
    if "tradingsymbol" in h or "avgcost" in h or "curval" in h:
        return "zerodha"
    if "averagenav" in h or ("fundname" in h and "sipamount" in h):
        return "kuvera"
    if "amcname" in h or "costvalue" in h:
        return "mfcentral"
    return "generic"


_TRANSACTION_ALIASES = {
    "scheme_name": [
        "schemename", "schemedescription", "symbol", "investment",
        "tradingsymbol", "securityname",
    ],
    "amc": ["mfname", "fundname", "amcname"],
    "folio": ["folio", "folionumber", "foliono"],
    "isin": ["isin", "schemeisin", "securityisin"],
    "date": [
        "tradedate", "transactiondate", "transdate", "date", "orderexecutiontime",
        "transactiondatetime",
    ],
    "transaction_type": [
        "tradetype", "transactiontype", "transtype", "transactiondescription",
        "transactionnarration",
    ],
    "amount": ["amount", "transactionamount", "grossamount", "netamount"],
    "units": ["units", "quantity", "qty"],
    "nav": ["nav", "purchnav", "price", "unitprice", "rate"],
}


def _map_transaction_columns(fieldnames: list[str]) -> dict[str, str]:
    normalized = {_norm(name): name for name in fieldnames if name and _norm(name)}
    mapping = {}
    for field, aliases in _TRANSACTION_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                mapping[field] = normalized[alias]
                break
    return mapping


def _is_transaction_ledger(mapping: dict[str, str]) -> bool:
    return (
        {"scheme_name", "date", "transaction_type"} <= set(mapping)
        and bool({"units", "amount"} & set(mapping))
    )


def _detect_transaction_format(headers: list[str]) -> str:
    normalized = {_norm(header) for header in headers if _norm(header)}
    if normalized == {
        "schemename", "transactiontype", "units", "nav", "amount", "date",
    }:
        return "groww_order_history"
    if {"symbol", "tradetype", "quantity", "price"} <= normalized:
        return "zerodha_coin_transactions"
    if {"mfname", "schemename", "tradedate", "transactiontype"} <= normalized:
        return "cams_transactions"
    if {"schemename", "transactiondescription", "date"} <= normalized:
        return "mfcentral_transactions"
    if {"schemedescription", "transactiondate", "transactiondescription"} <= normalized:
        return "kfintech_transactions"
    if {"schemename", "transdate", "transtype", "navbalance"} <= normalized:
        return "cams_derived_transactions"
    return "transaction_ledger"


def _parse_transaction_date(value) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in (
        "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%d-%m-%Y",
        "%Y/%m/%d", "%d %b %Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _classify_transaction(description: str, amount: Optional[float], units: Optional[float]) -> Optional[str]:
    normalized = re.sub(r"\s+", " ", (description or "").strip().lower())
    if not normalized:
        if (amount is not None and amount < 0) or (units is not None and units < 0):
            return "sell"
        return None

    skip_patterns = (
        "address updated", "bank mandate", "nomination", "registration of nominee",
        "change of contact", "change / regn of nominee", "kyc", "cancelled",
        "upload benposs", "merger", "idcw paid", "dividend paid", "dividend payout",
        "reversal", "rejected", "rejection", "dishonoured", "dishonored",
    )
    if any(pattern in normalized for pattern in skip_patterns):
        return None

    buy_patterns = (
        "buy", "purchase", "sip", "systematic investment", "switch in",
        "sys. investment", "idcw reinvest", "dividend reinvest", "allotment",
    )
    if any(pattern in normalized for pattern in buy_patterns):
        return "buy"

    sell_patterns = ("sell", "sold", "sale", "redemption", "switch out")
    if any(pattern in normalized for pattern in sell_patterns):
        return "sell"

    if (amount is not None and amount < 0) or (units is not None and units < 0):
        return "sell"
    return None


def _is_reversal_description(description: str) -> bool:
    normalized = re.sub(r"\s+", " ", (description or "").strip().lower())
    return any(
        pattern in normalized
        for pattern in (
            "reversal", "rejected", "rejection", "dishonoured", "dishonored",
            "cancelled", "canceled",
        )
    )


def _is_unpersistable_cash_flow(description: str) -> bool:
    normalized = re.sub(r"\s+", " ", (description or "").strip().lower())
    if "reinvest" in normalized:
        return False
    return (
        "dividend" in normalized
        or "idcw" in normalized
        or any(
            word in normalized
            for word in (
                "stamp duty", "tds", "stt", "tax", "fee", "charges",
                "merger", "segregation", "gift", "bonus",
            )
        )
    )


def _cancel_reversed_events(events: list[dict]) -> tuple[list[dict], bool]:
    """Remove matched reversals and report whether every reversal was resolved."""
    effective = []
    all_reversals_matched = True
    for event in events:
        if not event.get("is_reversal"):
            effective.append(event)
            continue

        description = (event.get("description") or "").lower()
        target_type = (
            "sell"
            if any(word in description for word in ("redemption", "sell", "switch out"))
            else "buy"
        )
        matching_index = None
        for index in range(len(effective) - 1, -1, -1):
            candidate = effective[index]
            if candidate.get("type") != target_type:
                continue
            amount_matches = abs(
                float(candidate.get("amount") or 0) - float(event.get("amount") or 0)
            ) <= 0.01
            units_matches = abs(
                float(candidate.get("units") or 0) - float(event.get("units") or 0)
            ) <= 0.000001
            if amount_matches and units_matches:
                matching_index = index
                break
        if matching_index is not None:
            effective.pop(matching_index)
        else:
            all_reversals_matched = False

    return (
        [
            {
                key: value
                for key, value in event.items()
                if key != "is_reversal"
            }
            for event in effective
        ],
        all_reversals_matched,
    )


def _defer_uncovered_same_day_sells(
    events: list[dict],
) -> tuple[list[dict], bool]:
    """Preserve source order unless a same-day sell has no units to redeem yet."""
    ordered = []
    units_balance = 0.0
    deferred_any = False
    index = 0
    while index < len(events):
        event_date = events[index].get("date")
        day_events = []
        while (
            index < len(events)
            and events[index].get("date") == event_date
        ):
            day_events.append(events[index])
            index += 1

        deferred_sells = []
        for event in day_events:
            units = float(event.get("units") or 0)
            if event.get("type") == "buy":
                ordered.append(event)
                units_balance += units
            elif units_balance + 1e-8 >= units:
                ordered.append(event)
                units_balance = max(0.0, units_balance - units)
            else:
                deferred_sells.append(event)
                deferred_any = True

        for event in deferred_sells:
            ordered.append(event)
            units_balance = max(
                0.0,
                units_balance - float(event.get("units") or 0),
            )

    return ordered, deferred_any


def _aggregate_transaction_rows(
    reader: csv.DictReader,
    mapping: dict[str, str],
    source_format: str,
) -> list[dict]:
    def get(row, field):
        column = mapping.get(field)
        return row.get(column) if column else None

    grouped: dict[str, dict] = {}
    for row_index, row in enumerate(reader):
        scheme_name = _clean(get(row, "scheme_name") or "")
        if not scheme_name or scheme_name.lower() in ("total", "grand total", "sum"):
            continue

        txn_date = _parse_transaction_date(get(row, "date"))
        raw_amount = _parse_float(get(row, "amount"))
        raw_units = _parse_float(get(row, "units"))
        nav = _parse_float(get(row, "nav"))
        description = _clean(get(row, "transaction_type") or "")
        has_unpersisted_cash_flow = _is_unpersistable_cash_flow(description)
        is_reversal = _is_reversal_description(description)
        txn_type = (
            None
            if is_reversal
            else _classify_transaction(description, raw_amount, raw_units)
        )
        isin = _clean(get(row, "isin") or "")
        group_key = isin.upper() if isin else _norm(scheme_name)
        group = grouped.setdefault(group_key, {
            "scheme_name": scheme_name,
            "isin": isin or None,
            "folios": set(),
            "events": [],
            "has_unpersisted_cash_flow": False,
        })
        folio = _clean(get(row, "folio") or "")
        if folio:
            group["folios"].add(folio)
        if has_unpersisted_cash_flow:
            group["has_unpersisted_cash_flow"] = True
            continue
        if not txn_date or (not txn_type and not is_reversal):
            if txn_date and (raw_amount or raw_units):
                group["has_unpersisted_cash_flow"] = True
            continue

        units = abs(raw_units or 0)
        amount = abs(raw_amount or 0)
        if units <= 0 and amount > 0 and nav and nav > 0:
            units = amount / nav
        if amount <= 0 and units > 0 and nav and nav > 0:
            amount = units * nav
        if units <= 0 or amount <= 0:
            group["has_unpersisted_cash_flow"] = True
            continue

        group["events"].append({
            "row_index": row_index,
            "date": txn_date,
            "type": txn_type,
            "amount": amount,
            "units": units,
            "nav": nav,
            "description": description,
            "is_reversal": is_reversal,
            "is_sip": not is_reversal and txn_type == "buy" and (
                "sip" in description.lower()
                or "systematic" in description.lower()
                or "sys. investment" in description.lower()
            ),
        })

    holdings = []
    for group in grouped.values():
        units_balance = 0.0
        cost_basis = 0.0
        transactions = []
        sip_amounts = []
        events, all_reversals_matched = _cancel_reversed_events(
            sorted(
                group["events"],
                key=lambda item: (
                    item["date"],
                    bool(item.get("is_reversal")),
                    item["row_index"],
                ),
            )
        )
        events, deferred_same_day_sell = _defer_uncovered_same_day_sells(events)
        transaction_history_complete = (
            not group["has_unpersisted_cash_flow"]
            and all_reversals_matched
            and not deferred_same_day_sell
        )
        for event in events:
            units = event["units"]
            amount = event["amount"]
            transaction_units = units
            transaction_amount = amount
            if event["type"] == "buy":
                units_balance += units
                cost_basis += amount
                if event["is_sip"] and amount > 0:
                    sip_amounts.append(round(amount, 2))
            else:
                if units_balance <= 1e-8:
                    transaction_history_complete = False
                    continue
                units_sold = min(units, units_balance)
                if units_sold < units:
                    transaction_history_complete = False
                    # Keep only the redemption portion backed by purchase history
                    # in this export so saved transactions reconcile to the holding.
                    covered_ratio = units_sold / units
                    transaction_units = units_sold
                    transaction_amount = amount * covered_ratio
                average_cost = cost_basis / units_balance if units_balance else 0
                cost_basis = max(0.0, cost_basis - average_cost * units_sold)
                units_balance = max(0.0, units_balance - units_sold)
                if units_balance <= 1e-8:
                    sip_amounts.clear()

            transactions.append({
                "date": event["date"].isoformat(),
                "type": event["type"],
                "amount": round(transaction_amount, 2),
                "units": round(transaction_units, 6),
                "nav": event["nav"],
                "description": event["description"],
            })

        if units_balance <= 1e-8:
            continue

        sip_amount = None
        if sip_amounts:
            sip_amount = Counter(sip_amounts).most_common(1)[0][0]
        holding = {
            "scheme_name": group["scheme_name"],
            "isin": group["isin"],
            "units": round(units_balance, 6),
            "invested_amount": round(cost_basis, 2),
            "current_value": None,
            "purchase_nav": round(cost_basis / units_balance, 6) if cost_basis > 0 else None,
            "current_nav": None,
            "is_sip": bool(sip_amounts),
            "sip_amount": sip_amount,
            "folio": ", ".join(sorted(group["folios"])) or None,
            "transactions": transactions,
            "_transaction_count": len(transactions),
            "_source_format": source_format,
            "_cost_basis_method": "weighted_average_from_transactions",
            "_transaction_history_complete": transaction_history_complete,
            "_cost_basis_unavailable": not transaction_history_complete,
        }
        holdings.append(holding)

    logger.info(
        "Aggregated %d holdings from %d %s rows",
        len(holdings),
        sum(len(group["events"]) for group in grouped.values()),
        source_format,
    )
    return holdings


def _parse_transaction_events(content: str) -> list[dict]:
    """Parse raw ledger events for enriching a separate holdings snapshot."""
    delimiter, table_content, headers = _locate_table(content)
    if not headers:
        return []

    reader = csv.DictReader(io.StringIO(table_content), delimiter=delimiter)
    if not reader.fieldnames:
        return []
    mapping = _map_transaction_columns(reader.fieldnames)
    if not _is_transaction_ledger(mapping):
        return []
    source_format = _detect_transaction_format(reader.fieldnames)
    if source_format == "groww_order_history":
        return []

    def get(row, field):
        column = mapping.get(field)
        return row.get(column) if column else None

    grouped = {}
    for row_index, row in enumerate(reader):
        scheme_name = _clean(get(row, "scheme_name") or "")
        txn_date = _parse_transaction_date(get(row, "date"))
        amount = _parse_float(get(row, "amount"))
        units = _parse_float(get(row, "units"))
        nav = _parse_float(get(row, "nav"))
        description = _clean(get(row, "transaction_type") or "")
        has_unpersisted_cash_flow = _is_unpersistable_cash_flow(description)
        is_reversal = _is_reversal_description(description)
        txn_type = (
            None
            if is_reversal
            else _classify_transaction(description, amount, units)
        )
        if not scheme_name:
            continue

        folio = _clean(get(row, "folio") or "")
        key = (_norm(scheme_name), _norm(folio))
        group = grouped.setdefault(key, {
            "scheme_name": scheme_name,
            "folio": folio or None,
            "events": [],
            "has_unpersisted_cash_flow": False,
        })
        if has_unpersisted_cash_flow:
            group["has_unpersisted_cash_flow"] = True
            continue
        if not txn_date or (not txn_type and not is_reversal):
            if txn_date and (amount or units):
                group["has_unpersisted_cash_flow"] = True
            continue

        amount = abs(amount or 0)
        units = abs(units or 0)
        if units <= 0 and amount > 0 and nav and nav > 0:
            units = amount / nav
        if amount <= 0 and units > 0 and nav and nav > 0:
            amount = units * nav
        if units <= 0 or amount <= 0:
            group["has_unpersisted_cash_flow"] = True
            continue

        normalized_description = description.lower()
        is_sip = not is_reversal and txn_type == "buy" and (
            "sip" in normalized_description
            or "systematic" in normalized_description
            or "sys. investment" in normalized_description
        )
        group["events"].append({
            "date": txn_date.isoformat(),
            "type": txn_type,
            "amount": round(amount, 2),
            "units": round(units, 6),
            "nav": nav,
            "description": description,
            "is_reversal": is_reversal,
            "is_sip": is_sip,
            "_row_index": row_index,
        })

    results = []
    for group in grouped.values():
        events = sorted(
            group["events"],
            key=lambda event: (event["date"], event["_row_index"]),
        )
        sip_amounts = [
            event["amount"] for event in events
            if event["is_sip"] and event["amount"] > 0
        ]
        results.append({
            "scheme_name": group["scheme_name"],
            "folio": group["folio"],
            "transactions": events,
            "_transaction_count": len(events),
            "_source_format": source_format,
            "_transaction_history_complete": not group["has_unpersisted_cash_flow"],
            "is_sip": bool(sip_amounts),
            "sip_amount": (
                Counter(sip_amounts).most_common(1)[0][0]
                if sip_amounts
                else None
            ),
        })
    return results


def parse_csv(content: str | bytes) -> list[dict]:
    """Parse CSV content and return list of normalized holdings.

    Returns list of dicts with:
        scheme_name, units, invested_amount, current_value, purchase_nav,
        is_sip, sip_amount, folio (all optional except scheme_name)
    """
    if isinstance(content, bytes):
        # Try UTF-8, fallback to latin-1
        decoded = None
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                decoded = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValueError("Could not decode file. Ensure it's a valid CSV/text file.")
        content = decoded

    # Locate the real header row + delimiter. Handles preamble/title lines that
    # some AMC / CAS exports put above the table, and auto-detects tab/comma/
    # semicolon delimiters by finding the first line that maps to valid columns.
    delimiter, content, header_fields = _locate_table(content)
    if header_fields is None:
        # Fall back to the old first-line behaviour so the error message still
        # reflects the actual first header row.
        first_line = content.split("\n")[0]
        delimiter = "\t" if "\t" in first_line else (";" if ";" in first_line and "," not in first_line else ",")
        probe = csv.DictReader(io.StringIO(content), delimiter=delimiter)
        raise ValueError(
            f"Couldn't find the expected columns. Detected headers: {probe.fieldnames}. "
            "Need a fund/scheme name column plus units and/or invested amount. "
            "Supported: Groww, Zerodha Coin, Dhan, Kuvera, ET Money, Paytm Money, "
            "MF Central/CAMS, and most AMC statements."
        )

    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("CSV file has no headers")

    fmt = _detect_format(reader.fieldnames)
    transaction_map = _map_transaction_columns(reader.fieldnames)
    if _is_transaction_ledger(transaction_map):
        transaction_format = _detect_transaction_format(reader.fieldnames)
        if transaction_format == "groww_order_history":
            raise ValueError(
                "Groww Order History is not a complete portfolio snapshot and can "
                "omit older or transferred units. In Groww, open Profile > Reports "
                "> Mutual Funds - Holdings statement, download the .xlsx file, and "
                "upload that Holdings statement instead."
            )
        return _aggregate_transaction_rows(
            reader,
            transaction_map,
            transaction_format,
        )

    colmap = _map_columns(reader.fieldnames)
    logger.info("CSV format=%s, column map=%s (headers=%s)", fmt, colmap, reader.fieldnames)

    holdings = []
    for row in reader:
        h = _parse_row(row, fmt, colmap)
        if h and h.get("scheme_name"):
            holdings.append(h)

    logger.info("Parsed %d holdings from %s CSV", len(holdings), fmt)
    return holdings


def _locate_table(content: str) -> tuple[str, str, Optional[list[str]]]:
    """Find the delimiter and the header row of the holdings table.

    Scans the first 100 lines under each candidate delimiter and picks
    the first line that maps to a valid portfolio header (a name column plus
    units and/or invested amount). This skips preamble/title rows (common in
    CAMS/KFintech/AMC statements) and auto-detects tab/comma/semicolon files.

    Returns (delimiter, content_from_header_onwards, header_fields). If no valid
    header is found, header_fields is None and content is unchanged.
    """
    lines = content.splitlines()
    for delim in ("\t", ",", ";"):
        for i, line in enumerate(lines[:100]):
            if not line.strip():
                continue
            try:
                fields = next(csv.reader([line], delimiter=delim), [])
            except csv.Error:
                continue
            if len(fields) < 2:
                continue
            cm = _map_columns(fields)
            transaction_map = _map_transaction_columns(fields)
            is_holding_table = (
                "scheme_name" in cm
                and bool({"units", "invested_amount"} & set(cm))
            )
            if is_holding_table or _is_transaction_ledger(transaction_map):
                return delim, "\n".join(lines[i:]), fields
    return ",", content, None


def _rows_to_csv(rows) -> str:
    """Render spreadsheet rows to CSV text for the shared smart column mapper."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    wrote = False
    for row in rows:
        cells = ["" if c is None else str(c) for c in row]
        if any(x.strip() for x in cells):
            writer.writerow(cells)
            wrote = True
    return buf.getvalue() if wrote else ""


def _sheet_to_csv(ws) -> str:
    """Render an openpyxl worksheet to CSV text (numbers/dates stringified)."""
    return _rows_to_csv(ws.iter_rows(values_only=True))


def _scheme_variant_key(name: str) -> tuple[tuple[str, ...], str, str]:
    return (
        tuple(_name_tokens(name)),
        _plan_variant(name) or "",
        _option_variant(name) or "",
    )


def _scheme_keys_compatible(
    first: tuple[tuple[str, ...], str, str],
    second: tuple[tuple[str, ...], str, str],
) -> bool:
    return (
        first[0] == second[0]
        and (not first[1] or not second[1] or first[1] == second[1])
        and _options_compatible(first[2] or None, second[2] or None)
    )


def _resolve_scheme_key(
    key: tuple[tuple[str, ...], str, str],
    available_keys: set[tuple[tuple[str, ...], str, str]],
) -> tuple[tuple[str, ...], str, str]:
    candidates = {
        candidate
        for candidate in available_keys
        if _scheme_keys_compatible(key, candidate)
        and (key[1] or candidate[1])
        and (key[2] or candidate[2])
    }
    return next(iter(candidates)) if len(candidates) == 1 else key


def _transaction_signature(transaction: dict) -> tuple:
    description = (transaction.get("description") or "").lower()
    reversal_type = (
        "sell"
        if transaction.get("is_reversal")
        and any(word in description for word in ("redemption", "sell", "switch out"))
        else "buy"
        if transaction.get("is_reversal")
        else transaction.get("type")
    )
    return (
        transaction.get("date"),
        reversal_type,
        transaction.get("amount"),
        transaction.get("units"),
        bool(transaction.get("is_reversal")),
    )


def _combine_transaction_rows(
    rows: list[dict],
    preferred_base: Optional[dict] = None,
) -> dict:
    base = preferred_base or max(
        rows,
        key=lambda row: len(row.get("transactions", [])),
    )
    history_complete = all(
        row.get("_transaction_history_complete", True)
        for row in rows
    )
    transactions_by_signature = {}
    for row in rows:
        sheet_index = row.get("_sheet_index", 0)
        for transaction in row.get("transactions", []):
            tagged_transaction = {
                **transaction,
                "_sheet_index": sheet_index,
            }
            signature = _transaction_signature(tagged_transaction)
            transactions_by_signature.setdefault(signature, {}).setdefault(
                sheet_index,
                [],
            ).append(tagged_transaction)

    combined_events = []
    for transactions_by_sheet in transactions_by_signature.values():
        if len(transactions_by_sheet) > 1:
            history_complete = False
        representative_events = max(transactions_by_sheet.values(), key=len)
        enrichment_events = [
            transaction
            for sheet_transactions in transactions_by_sheet.values()
            for transaction in sheet_transactions
        ]
        enrichment = max(
            enrichment_events,
            key=lambda transaction: sum(
                transaction.get(field) not in (None, "")
                for field in ("nav", "description")
            ),
        )
        for transaction in representative_events:
            merged_transaction = dict(transaction)
            for field in ("nav", "description"):
                if (
                    merged_transaction.get(field) in (None, "")
                    and enrichment.get(field) not in (None, "")
                ):
                    merged_transaction[field] = enrichment[field]
            merged_transaction["is_sip"] = any(
                event.get("is_sip")
                for event in enrichment_events
            )
            combined_events.append(merged_transaction)

    ordered_events = sorted(
        combined_events,
        key=lambda event: (
            event.get("date") or "",
            bool(event.get("is_reversal")),
            event.get("_sheet_index", 0),
            event.get("_row_index", 0),
        ),
    )
    effective_events, all_reversals_matched = _cancel_reversed_events(
        ordered_events
    )
    same_day_metadata = {}
    for event in effective_events:
        metadata = same_day_metadata.setdefault(
            event.get("date"),
            {"types": set(), "sheets": set()},
        )
        metadata["types"].add(event.get("type"))
        metadata["sheets"].add(event.get("_sheet_index", 0))
    cross_sheet_order_ambiguous = any(
        {"buy", "sell"} <= metadata["types"]
        and len(metadata["sheets"]) > 1
        for metadata in same_day_metadata.values()
    )
    effective_events, deferred_same_day_sell = _defer_uncovered_same_day_sells(
        effective_events
    )
    history_complete = history_complete and all_reversals_matched
    history_complete = (
        history_complete
        and not deferred_same_day_sell
        and not cross_sheet_order_ambiguous
    )
    sip_amounts = [
        event["amount"]
        for event in effective_events
        if event.get("is_sip") and event.get("amount", 0) > 0
    ]
    transactions = [
        {
            key: value
            for key, value in event.items()
            if key not in {"_row_index", "_sheet_index", "is_sip"}
        }
        for event in effective_events
    ]
    source_formats = {
        row.get("_source_format")
        for row in rows
        if row.get("_source_format")
    }
    return {
        **{
            key: value
            for key, value in base.items()
            if key != "_sheet_index"
        },
        "transactions": transactions,
        "_transaction_count": len(transactions),
        "_transaction_history_complete": history_complete,
        "_source_format": (
            next(iter(source_formats))
            if len(source_formats) == 1
            else "multi_sheet_transactions"
        ),
        "is_sip": bool(sip_amounts),
        "sip_amount": (
            Counter(sip_amounts).most_common(1)[0][0]
            if sip_amounts
            else None
        ),
    }


def _attach_workbook_transactions(
    holdings: list[dict],
    transaction_sheets: list[list[dict]],
) -> list[dict]:
    """Attach a workbook's transaction sheet without replacing its snapshot."""
    transaction_keys = {
        _scheme_variant_key(row.get("scheme_name") or "")
        for rows in transaction_sheets
        for row in rows
    }
    holding_keys = {
        _scheme_variant_key(holding.get("scheme_name") or "")
        for holding in holdings
    }
    available_keys = transaction_keys | holding_keys
    scheme_counts = Counter(
        _scheme_variant_key(holding.get("scheme_name") or "")
        for holding in holdings
    )
    exact_rows = {}
    scheme_rows = {}

    for sheet_index, rows in enumerate(transaction_sheets):
        for row in rows:
            scheme_key = _resolve_scheme_key(
                _scheme_variant_key(row.get("scheme_name") or ""),
                available_keys,
            )
            folio_key = _norm(row.get("folio") or "")
            tagged_row = {**row, "_sheet_index": sheet_index}
            if folio_key:
                exact_rows.setdefault((scheme_key, folio_key), []).append(tagged_row)
            else:
                scheme_rows.setdefault(scheme_key, []).append(tagged_row)

    for holding in holdings:
        scheme_key = _scheme_variant_key(holding.get("scheme_name") or "")
        folio_key = _norm(holding.get("folio") or "")
        exact_matches = exact_rows.get((scheme_key, folio_key), [])
        all_scheme_matches = scheme_rows.get(scheme_key, [])
        scheme_matches = (
            all_scheme_matches
            if scheme_counts[scheme_key] == 1
            else []
        )
        has_ambiguous_compatible_rows = any(
            other_key != scheme_key
            and _scheme_keys_compatible(other_key, scheme_key)
            and rows
            for other_key, rows in scheme_rows.items()
        ) or any(
            other_key != scheme_key
            and _scheme_keys_compatible(other_key, scheme_key)
            and rows
            for (other_key, _), rows in exact_rows.items()
        )
        ambiguous_scheme_history_complete = (
            False
            if (
                all_scheme_matches
                and scheme_counts[scheme_key] > 1
            )
            or has_ambiguous_compatible_rows
            else True
        )
        ambiguous_folio_assignment = bool(exact_matches and scheme_matches)
        selected_rows = exact_matches + scheme_matches
        transaction_row = (
            _combine_transaction_rows(
                selected_rows,
                preferred_base=exact_matches[0] if exact_matches else None,
            )
            if selected_rows
            else None
        )
        if not transaction_row:
            if not ambiguous_scheme_history_complete:
                holding["_transaction_history_complete"] = False
            continue
        holding["transactions"] = transaction_row.get("transactions", [])
        holding["_transaction_count"] = transaction_row.get("_transaction_count", 0)
        holding["_transaction_source_format"] = transaction_row.get("_source_format")
        net_transaction_units = sum(
            float(transaction.get("units") or 0)
            * (1 if transaction.get("type") == "buy" else -1)
            for transaction in holding["transactions"]
        )
        holding_units = float(holding.get("units") or 0)
        holding["_transaction_history_complete"] = (
            transaction_row.get("_transaction_history_complete", True)
            and ambiguous_scheme_history_complete
            and not ambiguous_folio_assignment
            and abs(net_transaction_units - holding_units)
            <= max(0.000001, abs(holding_units) * 0.000001)
        )
        if transaction_row.get("is_sip"):
            holding["is_sip"] = True
            holding["sip_amount"] = transaction_row.get("sip_amount")
    return holdings


def _snapshot_row_richness(row: dict) -> int:
    return sum(
        row.get(field) not in (None, "")
        for field in (
            "units",
            "invested_amount",
            "current_value",
            "purchase_nav",
            "current_nav",
            "folio",
            "isin",
        )
    )


def _same_snapshot_scheme(first: dict, second: dict) -> bool:
    first_name = first.get("scheme_name") or ""
    second_name = second.get("scheme_name") or ""
    first_tokens = _name_tokens(first_name)
    second_tokens = _name_tokens(second_name)
    if first_tokens and second_tokens:
        if first_tokens != second_tokens:
            return False
    elif _norm(first_name) != _norm(second_name):
        return False

    first_plan = _plan_variant(first_name)
    second_plan = _plan_variant(second_name)
    if first_plan and second_plan and first_plan != second_plan:
        return False
    first_option = _option_variant(first_name)
    second_option = _option_variant(second_name)
    return _options_compatible(first_option, second_option)


def _merge_snapshot_rows(first: dict, second: dict) -> dict:
    first_units = _parse_float(first.get("units"))
    second_units = _parse_float(second.get("units"))
    units_reconcile = (
        first_units is None
        or second_units is None
        or abs(first_units - second_units)
        <= max(0.000001, abs(first_units) * 0.000001)
    )
    if not units_reconcile:
        return (
            second
            if _snapshot_row_richness(second) > _snapshot_row_richness(first)
            else first
        )

    primary, secondary = (
        (second, first)
        if _snapshot_row_richness(second) > _snapshot_row_richness(first)
        else (first, second)
    )
    merged = dict(primary)
    has_conflict = False
    for field in (
        "units",
        "invested_amount",
        "current_value",
        "purchase_nav",
        "current_nav",
        "folio",
    ):
        primary_value = _parse_float(merged.get(field))
        secondary_value = _parse_float(secondary.get(field))
        if (
            field != "folio"
            and primary_value is not None
            and secondary_value is not None
            and abs(primary_value - secondary_value)
            > max(0.000001, abs(primary_value) * 0.000001)
        ):
            merged[field] = None
            has_conflict = True
        elif merged.get(field) in (None, "") and secondary.get(field) not in (None, ""):
            merged[field] = secondary[field]
    primary_isin = _normalize_isin(merged.get("isin"))
    secondary_isin = _normalize_isin(secondary.get("isin"))
    if primary_isin and secondary_isin and primary_isin != secondary_isin:
        merged["isin"] = None
        has_conflict = True
    elif not primary_isin and secondary_isin:
        merged["isin"] = secondary.get("isin")
    merged["is_sip"] = bool(first.get("is_sip") or second.get("is_sip"))
    merged["_cost_basis_unavailable"] = bool(
        first.get("_cost_basis_unavailable")
        or second.get("_cost_basis_unavailable")
    )
    merged["_transaction_history_complete"] = (
        first.get("_transaction_history_complete", True)
        and second.get("_transaction_history_complete", True)
        and not has_conflict
    )
    if has_conflict:
        merged["_multi_sheet_snapshot_conflict"] = True
        merged["_cost_basis_unavailable"] = True
    if not merged.get("sip_amount"):
        merged["sip_amount"] = (
            first.get("sip_amount")
            or second.get("sip_amount")
        )
    return merged


def _snapshot_units_reconcile(first: dict, second: dict) -> bool:
    first_units = _parse_float(first.get("units"))
    second_units = _parse_float(second.get("units"))
    return (
        first_units is None
        or second_units is None
        or abs(first_units - second_units)
        <= max(0.000001, abs(first_units) * 0.000001)
    )


def _mark_snapshot_conflict(
    rows: list[dict],
    positions: list[int],
) -> None:
    for position in positions:
        rows[position] = {
            **rows[position],
            "_multi_sheet_summary_conflict": True,
            "_cost_basis_unavailable": True,
            "_transaction_history_complete": False,
        }


def _aggregate_snapshot_values_conflict(
    summary: dict,
    detailed_rows: list[dict],
) -> bool:
    for field in ("invested_amount", "current_value"):
        summary_value = _parse_float(summary.get(field))
        if summary_value is None:
            continue
        detailed_values = [
            _parse_float(row.get(field))
            for row in detailed_rows
        ]
        if any(value is None for value in detailed_values):
            return True
        detailed_total = sum(detailed_values)
        if abs(summary_value - detailed_total) > max(
            0.01,
            abs(summary_value) * 0.000001,
        ):
            return True
    return False


def _partial_summary_conflict_fields(
    summary: dict,
    detailed_rows: list[dict],
) -> set[str]:
    conflicts = set()
    for field in ("invested_amount", "current_value"):
        summary_value = _parse_float(summary.get(field))
        detailed_values = [
            _parse_float(row.get(field))
            for row in detailed_rows
        ]
        known_detail_total = sum(
            value
            for value in detailed_values
            if value is not None
        )
        if summary_value is None:
            if known_detail_total > 0:
                conflicts.add(field)
            continue
        if known_detail_total - summary_value > max(
            0.01,
            abs(summary_value) * 0.000001,
        ):
            conflicts.add(field)
    return conflicts


def _combine_snapshot_sheets(snapshot_sheets: list[list[dict]]) -> list[dict]:
    """Combine holdings from every valid sheet without double-counting summaries."""
    ranked_sheets = sorted(
        snapshot_sheets,
        key=lambda rows: (
            sum(_snapshot_row_richness(row) for row in rows),
            len(rows),
        ),
        reverse=True,
    )
    combined: list[dict] = []
    raw_scheme_keys = {
        _scheme_variant_key(row.get("scheme_name") or "")
        for rows in ranked_sheets
        for row in rows
    }

    for sheet_index, rows in enumerate(ranked_sheets):
        for row in rows:
            if not _norm(row.get("scheme_name") or ""):
                continue
            tagged_row = {
                **row,
                "_snapshot_sheet_index": sheet_index,
                "_snapshot_scheme_key": _resolve_scheme_key(
                    _scheme_variant_key(row.get("scheme_name") or ""),
                    raw_scheme_keys,
                ),
            }
            folio_key = _norm(row.get("folio") or "")
            tagged_isin = _valid_isin(tagged_row.get("isin"))
            same_isin_position = next(
                (
                    index
                    for index, existing in enumerate(combined)
                    if tagged_isin
                    and _valid_isin(existing.get("isin")) == tagged_isin
                    and _norm(existing.get("folio") or "") == folio_key
                    and (
                        bool(folio_key)
                        or existing.get("_snapshot_sheet_index") != sheet_index
                    )
                ),
                None,
            )
            exact_position = next(
                (
                    index
                    for index, existing in enumerate(combined)
                    if (
                        (
                            tagged_isin
                            and _valid_isin(existing.get("isin")) == tagged_isin
                            and _same_snapshot_scheme(existing, tagged_row)
                        )
                        or (
                            existing.get("_snapshot_scheme_key")
                            == tagged_row["_snapshot_scheme_key"]
                        )
                    )
                    and _norm(existing.get("folio") or "") == folio_key
                    and (
                        bool(folio_key)
                        or existing.get("_snapshot_sheet_index") != sheet_index
                    )
                ),
                None,
            )
            if exact_position is None and same_isin_position is not None:
                combined[same_isin_position] = {
                    **combined[same_isin_position],
                    "_multi_sheet_snapshot_conflict": True,
                    "_cost_basis_unavailable": True,
                    "_transaction_history_complete": False,
                }
                combined.append({
                    **tagged_row,
                    "_multi_sheet_snapshot_conflict": True,
                    "_cost_basis_unavailable": True,
                    "_transaction_history_complete": False,
                })
            elif exact_position is None:
                combined.append(tagged_row)
            elif not _snapshot_units_reconcile(
                combined[exact_position],
                tagged_row,
            ):
                if (
                    folio_key
                    and combined[exact_position].get("_snapshot_sheet_index")
                    != sheet_index
                ):
                    combined[exact_position] = {
                        **_merge_snapshot_rows(
                            combined[exact_position],
                            tagged_row,
                        ),
                        "units": None,
                        "_multi_sheet_snapshot_conflict": True,
                        "_cost_basis_unavailable": True,
                        "_transaction_history_complete": False,
                    }
                else:
                    combined.append(tagged_row)
            else:
                combined[exact_position] = _merge_snapshot_rows(
                    combined[exact_position],
                    tagged_row,
                )

    result = [
        row
        for row in combined
        if _norm(row.get("folio") or "")
    ]
    summaries = sorted(
        (
            row
            for row in combined
            if not _norm(row.get("folio") or "")
        ),
        key=lambda row: _plan_variant(row.get("scheme_name") or "") is None,
    )
    for summary in summaries:
        summary_plan = _plan_variant(summary.get("scheme_name") or "")
        matching_positions = [
            index
            for index, row in enumerate(result)
            if (
                (
                    _norm(row.get("folio") or "")
                    or (
                        summary_plan is None
                        and _plan_variant(row.get("scheme_name") or "") is not None
                    )
                )
                and _same_snapshot_scheme(row, summary)
            )
        ]
        if not matching_positions:
            result.append(summary)
            continue

        detailed_rows = [result[index] for index in matching_positions]
        explicit_plans = {
            _plan_variant(row.get("scheme_name") or "")
            for row in detailed_rows
            if _plan_variant(row.get("scheme_name") or "")
        }
        summary_units = _parse_float(summary.get("units"))
        detailed_units = [_parse_float(row.get("units")) for row in detailed_rows]
        if (
            summary_plan is None
            and len(explicit_plans) > 1
        ):
            if (
                summary_units is None
                or any(units is None for units in detailed_units)
                or abs(summary_units - sum(detailed_units))
                > max(0.000001, abs(summary_units) * 0.000001)
                or _aggregate_snapshot_values_conflict(summary, detailed_rows)
            ):
                _mark_snapshot_conflict(result, matching_positions)
            continue
        if summary_units is None:
            continue
        if any(units is None for units in detailed_units):
            result = [
                row
                for index, row in enumerate(result)
                if index not in matching_positions
            ]
            result.append(summary)
            continue
        detailed_total = sum(detailed_units)
        units_reconcile = abs(summary_units - detailed_total) <= max(
            0.000001,
            abs(summary_units) * 0.000001,
        )
        if units_reconcile:
            if len(detailed_rows) == 1:
                result[matching_positions[0]] = _merge_snapshot_rows(
                    detailed_rows[0],
                    summary,
                )
            elif _aggregate_snapshot_values_conflict(summary, detailed_rows):
                _mark_snapshot_conflict(result, matching_positions)
            continue
        if summary_units > detailed_total:
            conflict_fields = _partial_summary_conflict_fields(
                summary,
                detailed_rows,
            )
            result = [
                row
                for index, row in enumerate(result)
                if index not in matching_positions
            ]
            replacement = dict(summary)
            if conflict_fields:
                for field in conflict_fields:
                    replacement[field] = None
                replacement.update({
                    "_multi_sheet_summary_conflict": True,
                    "_cost_basis_unavailable": True,
                    "_transaction_history_complete": False,
                })
            result.append(replacement)
        else:
            _mark_snapshot_conflict(result, matching_positions)

    return [
        {
            key: value
            for key, value in row.items()
            if key not in {
                "_snapshot_sheet_index",
                "_snapshot_scheme_key",
            }
        }
        for row in result
    ]


def _combine_transaction_event_sheets(
    transaction_sheets: list[list[dict]],
) -> list[dict]:
    """Rebuild transaction-only holdings from every workbook sheet."""
    raw_keys = {
        _scheme_variant_key(row.get("scheme_name") or "")
        for rows in transaction_sheets
        for row in rows
    }
    rows_by_scheme: dict[tuple[tuple[str, ...], str, str], list[dict]] = {}
    scheme_order = []
    for sheet_index, rows in enumerate(transaction_sheets):
        for row in rows:
            scheme_name = row.get("scheme_name") or ""
            scheme_key = _resolve_scheme_key(
                _scheme_variant_key(scheme_name),
                raw_keys,
            )
            if not scheme_key[0]:
                continue
            if scheme_key not in rows_by_scheme:
                rows_by_scheme[scheme_key] = []
                scheme_order.append(scheme_key)
            rows_by_scheme[scheme_key].append({
                **row,
                "_sheet_index": sheet_index,
            })

    forced_incomplete_keys = set()
    for scheme_key in list(scheme_order):
        if scheme_key not in rows_by_scheme:
            continue
        candidates = [
            candidate
            for candidate in scheme_order
            if candidate != scheme_key
            and candidate in rows_by_scheme
            and _scheme_keys_compatible(scheme_key, candidate)
        ]
        if (
            (not scheme_key[1] or not scheme_key[2])
            and len(candidates) > 1
        ):
            for candidate in candidates:
                rows_by_scheme[scheme_key].extend(
                    rows_by_scheme.pop(candidate)
                )
            forced_incomplete_keys.add(scheme_key)

    grouped_rows: list[tuple[list[dict], bool, Optional[dict]]] = []
    for scheme_key in scheme_order:
        if scheme_key not in rows_by_scheme:
            continue
        rows = rows_by_scheme[scheme_key]
        folio_groups: dict[str, list[dict]] = {}
        scheme_rows = []
        for row in rows:
            folio_key = _norm(row.get("folio") or "")
            if folio_key:
                folio_groups.setdefault(folio_key, []).append(row)
            else:
                scheme_rows.append(row)

        if len(folio_groups) == 1:
            only_rows = next(iter(folio_groups.values()))
            grouped_rows.append((
                only_rows + scheme_rows,
                bool(scheme_rows) or scheme_key in forced_incomplete_keys,
                only_rows[0],
            ))
        elif len(folio_groups) > 1:
            if scheme_rows:
                exact_rows = [
                    row
                    for folio_rows in folio_groups.values()
                    for row in folio_rows
                ]
                aggregate_base = {
                    **max(
                        exact_rows + scheme_rows,
                        key=lambda row: len(row.get("transactions", [])),
                    ),
                    "folio": None,
                }
                grouped_rows.append((
                    exact_rows + scheme_rows,
                    True,
                    aggregate_base,
                ))
            else:
                for exact_rows in folio_groups.values():
                    grouped_rows.append((
                        exact_rows,
                        scheme_key in forced_incomplete_keys,
                        exact_rows[0],
                    ))
        elif scheme_rows:
            grouped_rows.append((
                scheme_rows,
                scheme_key in forced_incomplete_keys,
                None,
            ))

    holdings = []
    for rows, force_incomplete, preferred_base in grouped_rows:
        combined_row = _combine_transaction_rows(
            rows,
            preferred_base=preferred_base,
        )
        base = combined_row
        history_complete = (
            not force_incomplete
            and combined_row.get("_transaction_history_complete", True)
        )

        units_balance = 0.0
        cost_basis = 0.0
        transactions = []
        sip_amounts = []
        for transaction in combined_row.get("transactions", []):
            units = float(transaction.get("units") or 0)
            amount = float(transaction.get("amount") or 0)
            if units <= 0 or amount <= 0:
                history_complete = False
                continue

            transaction_units = units
            transaction_amount = amount
            if transaction.get("type") == "buy":
                units_balance += units
                cost_basis += amount
                description = (transaction.get("description") or "").lower()
                if any(word in description for word in ("sip", "systematic", "sys. investment")):
                    sip_amounts.append(round(amount, 2))
            else:
                if units_balance <= 1e-8:
                    history_complete = False
                    continue
                units_sold = min(units, units_balance)
                if units_sold < units:
                    history_complete = False
                    covered_ratio = units_sold / units
                    transaction_units = units_sold
                    transaction_amount = amount * covered_ratio
                average_cost = cost_basis / units_balance if units_balance else 0
                cost_basis = max(0.0, cost_basis - average_cost * units_sold)
                units_balance = max(0.0, units_balance - units_sold)
                if units_balance <= 1e-8:
                    sip_amounts.clear()

            transactions.append({
                **transaction,
                "amount": round(transaction_amount, 2),
                "units": round(transaction_units, 6),
            })

        if units_balance <= 1e-8:
            continue

        source_formats = {
            row.get("_source_format")
            for row in rows
            if row.get("_source_format")
        }
        holdings.append({
            **base,
            "units": round(units_balance, 6),
            "invested_amount": (
                None
                if force_incomplete
                else round(cost_basis, 2)
            ),
            "current_value": None,
            "purchase_nav": (
                round(cost_basis / units_balance, 6)
                if cost_basis > 0 and not force_incomplete
                else None
            ),
            "current_nav": None,
            "is_sip": bool(sip_amounts),
            "sip_amount": (
                Counter(sip_amounts).most_common(1)[0][0]
                if sip_amounts
                else None
            ),
            "transactions": transactions,
            "_transaction_count": len(transactions),
            "_source_format": (
                next(iter(source_formats))
                if len(source_formats) == 1
                else "multi_sheet_transactions"
            ),
            "_cost_basis_method": "weighted_average_from_transactions",
            "_transaction_history_complete": history_complete,
            "_cost_basis_unavailable": not history_complete,
        })

    return holdings


def _parse_sheet_texts(sheet_texts) -> list[dict]:
    """Return a workbook snapshot, enriched by any transaction-ledger sheets."""
    last_err: Optional[Exception] = None
    parsed_sheets: list[list[dict]] = []
    transaction_events: list[list[dict]] = []
    for text in sheet_texts:
        if not text.strip():
            continue
        raw_events = _parse_transaction_events(text)
        if raw_events:
            transaction_events.append(raw_events)
        try:
            rows = parse_csv(text)
        except ValueError as e:
            last_err = e
            continue
        if rows:
            parsed_sheets.append(rows)

    snapshots = [
        rows for rows in parsed_sheets
        if not any(row.get("transactions") for row in rows)
    ]
    transaction_sheets = [
        rows for rows in parsed_sheets
        if any(row.get("transactions") for row in rows)
    ]
    if snapshots:
        combined_snapshots = _combine_snapshot_sheets(snapshots)
        return _attach_workbook_transactions(
            combined_snapshots,
            transaction_events or transaction_sheets,
        )
    if transaction_events:
        return _combine_transaction_event_sheets(
            transaction_events
        )
    if parsed_sheets:
        return parsed_sheets[0]

    if last_err:
        raise last_err
    raise ValueError("Could not find a holdings table in the spreadsheet.")


def _parse_xlsx(content: bytes) -> list[dict]:
    try:
        import openpyxl
    except ImportError:
        raise ValueError("Excel support is unavailable on the server (openpyxl not installed).")

    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:
        raise ValueError(f"Could not open the .xlsx file: {str(e)[:120]}")

    try:
        return _parse_sheet_texts(_sheet_to_csv(ws) for ws in wb.worksheets)
    finally:
        wb.close()


def _parse_xls(content: bytes) -> list[dict]:
    try:
        import xlrd
    except ImportError:
        raise ValueError("Legacy .xls support is unavailable on the server (xlrd not installed).")

    try:
        wb = xlrd.open_workbook(file_contents=content, on_demand=True)
    except Exception as e:
        raise ValueError(f"Could not open the .xls file: {str(e)[:120]}")

    def sheet_rows(sheet):
        for row_index in range(sheet.nrows):
            if not hasattr(sheet, "cell") or not hasattr(sheet, "ncols"):
                yield sheet.row_values(row_index)
                continue
            values = []
            for column_index in range(sheet.ncols):
                cell = sheet.cell(row_index, column_index)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    converter = getattr(xlrd, "xldate_as_datetime", None)
                    if converter is None:
                        converter = xlrd.xldate.xldate_as_datetime
                    values.append(converter(cell.value, wb.datemode))
                else:
                    values.append(cell.value)
            yield values

    try:
        return _parse_sheet_texts(
            _rows_to_csv(sheet_rows(sheet))
            for sheet in wb.sheets()
        )
    finally:
        release = getattr(wb, "release_resources", None)
        if release:
            release()


def _decode_spreadsheet_text(content: bytes) -> str:
    encodings = ["utf-8-sig"]
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings.append("utf-16")
    encodings.append("cp1252")

    for encoding in encodings:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode the spreadsheet.")


def _html_table_texts(text: str) -> list[str]:
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []

    soup = BeautifulSoup(text, "lxml")
    tables = []
    for table in soup.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = tr.find_all(["th", "td"])
            if cells:
                rows.append([cell.get_text(" ", strip=True) for cell in cells])
        if rows:
            tables.append(_rows_to_csv(rows))
    return tables


def _xml_table_texts(text: str) -> list[str]:
    """Extract rows from Excel 2003 SpreadsheetML files saved with an .xls suffix."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []

    def local_name(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    tables = []
    for table in (node for node in root.iter() if local_name(node.tag) == "Table"):
        rows = []
        for row in (node for node in table if local_name(node.tag) == "Row"):
            values = []
            for cell in (node for node in row if local_name(node.tag) == "Cell"):
                index = next(
                    (value for key, value in cell.attrib.items() if local_name(key) == "Index"),
                    None,
                )
                if index and index.isdigit():
                    values.extend([""] * max(0, int(index) - 1 - len(values)))
                data = next(
                    (node for node in cell.iter() if local_name(node.tag) == "Data"),
                    None,
                )
                values.append("" if data is None else "".join(data.itertext()).strip())
            if values:
                rows.append(values)
        if rows:
            tables.append(_rows_to_csv(rows))
    return tables


def parse_excel(content: bytes) -> list[dict]:
    """Parse modern, legacy, and web-generated Excel portfolio exports.

    Supports real .xlsx, binary .xls, SpreadsheetML, and HTML tables saved with
    an .xls suffix. Every table is routed through parse_csv so the same fuzzy
    headers, preamble skipping, and number normalization are reused.
    """
    if content.startswith(b"PK\x03\x04"):
        return _parse_xlsx(content)
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        return _parse_xls(content)

    text = _decode_spreadsheet_text(content)
    table_texts = _xml_table_texts(text)
    if not table_texts:
        table_texts = _html_table_texts(text)
    if table_texts:
        return _parse_sheet_texts(table_texts)
    return parse_csv(text)


def _parse_row(row: dict, fmt: str, colmap: dict[str, str]) -> Optional[dict]:
    """Parse a single CSV row using the smart column map."""
    result = {
        "scheme_name": None,
        "units": None,
        "invested_amount": None,
        "current_value": None,
        "purchase_nav": None,
        "current_nav": None,
        "is_sip": False,
        "sip_amount": None,
        "folio": None,
        "isin": None,
        "_source_format": fmt,
    }

    def get(field):
        col = colmap.get(field)
        return row.get(col) if col else None

    result["scheme_name"] = _clean(get("scheme_name") or "")
    result["units"] = _parse_float(get("units"))
    result["invested_amount"] = _parse_float(get("invested_amount"))
    result["current_value"] = _parse_float(get("current_value"))
    result["purchase_nav"] = _parse_float(get("purchase_nav"))
    result["current_nav"] = _parse_float(get("current_nav"))
    if colmap.get("folio"):
        result["folio"] = _clean(get("folio") or "")
    if colmap.get("isin"):
        result["isin"] = _clean(get("isin") or "") or None

    # A bare "NAV" is provider-dependent. Decide whether it is acquisition or
    # valuation NAV by checking which supplied amount it reconciles to.
    if (
        _norm(colmap.get("purchase_nav") or "") == "nav"
        and result["current_nav"] is None
        and result["purchase_nav"] is not None
        and result["units"]
        and result["current_value"] is not None
    ):
        implied_value = abs(result["units"] * result["purchase_nav"])
        current_error = abs(implied_value - result["current_value"]) / max(
            abs(result["current_value"]),
            1,
        )
        invested_error = float("inf")
        if result["invested_amount"] is not None:
            invested_error = abs(implied_value - result["invested_amount"]) / max(
                abs(result["invested_amount"]),
                1,
            )
        if current_error < invested_error:
            result["current_nav"] = result["purchase_nav"]
            result["purchase_nav"] = None

    if (
        result["purchase_nav"] is None
        and result["units"]
        and result["units"] > 0
        and result["invested_amount"]
        and result["invested_amount"] > 0
    ):
        result["purchase_nav"] = round(
            result["invested_amount"] / result["units"],
            6,
        )

    # Derive current value from units × current NAV when it isn't given directly
    # (some exports only carry units + latest NAV).
    if result["current_value"] is None and result["units"] and result["current_nav"]:
        result["current_value"] = round(result["units"] * result["current_nav"], 2)

    # SIP detection: explicit SIP amount column, or a "Type"/"Mode"/"SIP/Lumpsum"
    # column saying SIP.
    sip_amt = _parse_float(get("sip_amount"))
    if sip_amt and sip_amt > 0:
        result["is_sip"] = True
        result["sip_amount"] = sip_amt
    # Look for a mode/type column indicating SIP vs Lumpsum
    _MODE_COLS = {
        "type", "mode", "investmenttype", "investmentmode", "transactiontype",
        "siplumpsum", "siporlumpsum", "siporonetime", "purchasetype", "ordertype",
        "modeofinvestment", "investmentplan", "planmode", "sipmode", "sipstatus",
    }
    for k, v in row.items():
        if k is None or v is None:
            continue
        nk = _norm(k)
        if nk in _MODE_COLS:
            sval = str(v).strip().upper()
            if sval in ("SIP", "YES", "ACTIVE", "SYSTEMATIC") or "SIP" in sval.split("/"):
                result["is_sip"] = True

    # Skip empty/invalid / total rows
    name = result["scheme_name"]
    if not name or name.lower() in ("", "-", "total", "grand total", "totals", "sum"):
        return None
    if not result["units"] and not result["invested_amount"]:
        return None

    return result


# Words that carry no fund-identity signal (they appear in almost every name)
# and only muddy token matching. Plan/option words are handled separately by
# _plan_quality so the matcher can pick the best variant of the right fund.
_NAME_NOISE = {
    "fund", "scheme", "plan", "option", "the", "of", "and", "mutual",
    "series", "open", "ended", "openended",
}
_PLAN_WORDS = {
    "direct", "dir", "regular", "reg", "growth", "gr",
    "idcw", "dividend", "payout",
    "reinvestment", "reinvest", "bonus", "income", "distribution",
}


def _name_tokens(s: str) -> list[str]:
    """Identity tokens for a fund name: lowercase alphanumerics with noise and
    plan/option words removed, preserving order (first token ≈ AMC / house)."""
    toks = re.split(r"[^a-z0-9]+", (s or "").lower())
    return [t for t in toks if t and t not in _NAME_NOISE and t not in _PLAN_WORDS]


def _plan_quality(name_lower: str) -> int:
    """Rank plan variants of the SAME fund. Higher = more canonical for scoring
    (Direct + Growth beats Regular / IDCW / dividend variants)."""
    q = 0
    if _plan_variant(name_lower) == "direct":
        q += 3
    elif _plan_variant(name_lower) == "regular":
        q += 1
    if _option_variant(name_lower) == "growth":
        q += 2
    if _option_variant(name_lower) == "idcw":
        q -= 3
    return q


def _plan_variant(name: str) -> str | None:
    tokens = set(re.split(r"[^a-z0-9]+", (name or "").lower()))
    if "direct" in tokens or "dir" in tokens:
        return "direct"
    if "regular" in tokens or "reg" in tokens:
        return "regular"
    return None


def _candidate_plan_variant(name: str) -> str:
    # AMFI normally omits the word "Regular" from Regular-plan scheme names.
    return _plan_variant(name) or "regular"


def _option_variant(name: str) -> str | None:
    name_lower = (name or "").lower()
    tokens = set(re.split(r"[^a-z0-9]+", name_lower))
    if tokens & {"reinvest", "reinvestment"}:
        return "idcw_reinvestment"
    if "payout" in tokens:
        return "idcw_payout"
    if "idcw" in tokens:
        return "idcw"
    if "growth" in tokens or "gr" in tokens:
        return "growth"
    if "option" in tokens and tokens & {
        "dividend", "distribution", "income", "bonus",
    }:
        return "idcw"
    if "dividend" in tokens and tokens & {
        "daily", "weekly", "fortnightly", "monthly", "quarterly",
        "halfyearly", "annual", "annually", "yearly",
    }:
        return "idcw"
    if (
        "dividend yield" not in name_lower
        and re.search(r"\bdividend(?:\s+plan)?\s*$", name_lower)
    ):
        return "idcw"
    return None


def _options_compatible(query_option: str | None, candidate_option: str | None) -> bool:
    if not query_option or not candidate_option:
        return True
    if query_option == candidate_option:
        return True
    idcw_subtypes = {"idcw_payout", "idcw_reinvestment"}
    return (
        query_option == "idcw" and candidate_option in idcw_subtypes
    ) or (
        candidate_option == "idcw" and query_option in idcw_subtypes
    )


def _explicit_variant_conflict(
    query_plan: str | None,
    query_option: str | None,
    candidate_name: str,
) -> bool:
    candidate_plan = _candidate_plan_variant(candidate_name)
    candidate_option = _option_variant(candidate_name)
    return bool(
        (query_plan and candidate_plan != query_plan)
        or not _options_compatible(query_option, candidate_option)
    )


def _holding_current_nav(holding: dict) -> float | None:
    current_nav = _parse_float(holding.get("current_nav"))
    if current_nav and current_nav > 0:
        return current_nav
    units = _parse_float(holding.get("units"))
    current_value = _parse_float(holding.get("current_value"))
    if units and units > 0 and current_value and current_value > 0:
        return current_value / units
    return None


def _nav_fit(candidate_nav, expected_nav: float | None) -> float:
    nav = _parse_float(candidate_nav)
    if not expected_nav or not nav or nav <= 0:
        return -99.0
    relative_error = abs(nav - expected_nav) / max(abs(nav), abs(expected_nav), 1)
    return -relative_error


def _normalize_isin(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _valid_isin(value) -> str:
    normalized = _normalize_isin(value)
    return normalized if re.fullmatch(r"INF[A-Z0-9]{9}", normalized) else ""


def _match_score(qtoks: list[str], ftoks: list[str], qlower: str, flower: str) -> float:
    """Token-aware similarity in [0, 1] that anchors on the AMC/house token so
    'SBI Small Cap' can't match 'HSBC Small Cap' and 'HDFC Mid-Cap Opportunities'
    can't match 'HDFC Housing Opportunities'. The sequence ratio is computed on
    identity tokens only, so plan variants (Growth/IDCW/Direct/Regular) of the
    same fund score identically and defer to _plan_quality for tiebreaking."""
    if not qtoks or not ftoks:
        return SequenceMatcher(None, qlower, flower).ratio()
    qset, fset = set(qtoks), set(ftoks)
    inter = qset & fset
    coverage = len(inter) / len(qset)            # how much of the query is present
    jaccard = len(inter) / len(qset | fset)
    seq = SequenceMatcher(None, " ".join(qtoks), " ".join(ftoks)).ratio()
    score = 0.50 * coverage + 0.20 * jaccard + 0.30 * seq
    # AMC / fund-house anchor: the first identity token must be present.
    if qtoks[0] not in fset:
        score *= 0.55
    # AMC-only guard: if a multi-token query shares ONLY the fund-house token
    # (e.g. 'Axis Bluechip' vs 'Axis Value'), that's a fund-house coincidence,
    # not a real match — leaving it unmatched beats importing the wrong scheme.
    elif len(qtoks) >= 2 and not (inter - {qtoks[0]}):
        score *= 0.45
    return score


def merge_holdings_by_scheme_code(holdings: list[dict]) -> list[dict]:
    """Combine same-scheme folios before persistence uniqueness is enforced."""
    grouped = {}
    order = []
    for holding in holdings:
        scheme_code = holding.get("scheme_code")
        requires_individual_review = (
            holding.get("_match_type") == "fuzzy"
            or
            holding.get("_match_conflict")
            or holding.get("_multi_sheet_snapshot_conflict")
        )
        key = (
            ("code", str(scheme_code))
            if scheme_code and not requires_individual_review
            else ("row", id(holding))
        )
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(holding)

    merged = []
    for key in order:
        rows = grouped[key]
        if len(rows) == 1:
            merged.append(rows[0])
            continue

        units_values = [row.get("units") for row in rows]
        units = (
            None
            if any(value is None for value in units_values)
            else sum(float(value) for value in units_values)
        )

        def sum_if_complete(field):
            values = [row.get(field) for row in rows]
            if any(value is None for value in values):
                return None
            return round(sum(float(value) for value in values), 2)

        invested_amount = sum_if_complete("invested_amount")
        current_value = sum_if_complete("current_value")
        purchase_nav = None
        if invested_amount is not None and units is not None and units > 0:
            purchase_nav = round(invested_amount / units, 6)
        elif (
            units is not None
            and units > 0
            and all(row.get("purchase_nav") is not None for row in rows)
        ):
            purchase_nav = round(
                sum(
                    float(row["purchase_nav"]) * float(row["units"])
                    for row in rows
                ) / units,
                6,
            )

        transactions = [
            transaction
            for row in rows
            for transaction in row.get("transactions", [])
        ]
        folios = []
        for row in rows:
            for folio in str(row.get("folio") or "").split(","):
                cleaned = folio.strip()
                if cleaned and cleaned not in folios:
                    folios.append(cleaned)

        combined = {
            **rows[0],
            "units": round(units, 6) if units is not None else None,
            "invested_amount": invested_amount,
            "current_value": current_value,
            "purchase_nav": purchase_nav,
            "folio": ", ".join(folios) or None,
            "is_sip": any(row.get("is_sip") for row in rows),
            "transactions": transactions,
            "_transaction_count": len(transactions),
            "_match_score": max(float(row.get("_match_score") or 0) for row in rows),
        }
        match_types = {row.get("_match_type") for row in rows if row.get("_match_type")}
        match_warnings = list(dict.fromkeys(
            row.get("_match_warning")
            for row in rows
            if row.get("_match_warning")
        ))
        if "fuzzy" in match_types:
            combined["_match_type"] = "fuzzy"
            combined["_match_score"] = min(
                float(row.get("_match_score") or 0)
                for row in rows
                if row.get("_match_type") == "fuzzy"
            )
        if match_warnings:
            combined["_match_warning"] = " ".join(match_warnings)
        if any(row.get("_match_conflict") for row in rows):
            combined["_match_conflict"] = True
        net_transaction_units = sum(
            float(transaction.get("units") or 0)
            * (1 if transaction.get("type") == "buy" else -1)
            for transaction in transactions
        )
        combined["_transaction_history_complete"] = (
            bool(transactions)
            and units is not None
            and all(row.get("_transaction_history_complete") for row in rows)
            and abs(net_transaction_units - units)
            <= max(0.000001, abs(units) * 0.000001)
        )
        combined["_cost_basis_unavailable"] = (
            invested_amount is None
            or units is None
            or any(row.get("_cost_basis_unavailable") for row in rows)
        )
        if combined["is_sip"]:
            combined["sip_amount"] = next(
                (row.get("sip_amount") for row in rows if row.get("sip_amount")),
                None,
            )
            combined["sip_day"] = next(
                (row.get("sip_day") for row in rows if row.get("sip_day")),
                None,
            )
        merged.append(combined)
    return merged


async def match_scheme_codes(holdings: list[dict], amfi_client) -> list[dict]:
    """Match parsed holdings to AMFI scheme codes using token-aware fuzzy matching.

    Enriches each holding dict with 'scheme_code' and cleaned 'scheme_name'.
    """
    all_funds = await amfi_client.fetch_all_funds()

    # Build exact identifier/name indexes and pre-tokenize once.
    fund_index = {}
    isin_index = {}
    prepared = []  # (fund, ftoks, flower, plan_quality)
    for f in all_funds:
        flower = f["scheme_name"].lower().strip()
        fund_index.setdefault(flower, f)
        for field in ("isin_payout", "isin_reinvestment"):
            normalized_isin = _normalize_isin(f.get(field))
            if normalized_isin:
                isin_index.setdefault(normalized_isin, []).append(f)
        prepared.append((f, _name_tokens(f["scheme_name"]), flower, _plan_quality(flower)))

    for h in holdings:
        name = h["scheme_name"]
        name_lower = name.lower().strip()
        h.setdefault("_source_scheme_name", name)
        query_plan = _plan_variant(name_lower)
        query_option = _option_variant(name_lower)
        holding_isin = _normalize_isin(h.get("isin"))
        isin_candidates = isin_index.get(holding_isin, [])
        exact_name_match = fund_index.get(name_lower)
        unique_isin_match = isin_candidates[0] if len(isin_candidates) == 1 else None

        if exact_name_match:
            isin_candidate_codes = {
                str(candidate.get("scheme_code"))
                for candidate in isin_candidates
            }
            name_code = str(exact_name_match.get("scheme_code"))
            identifier_conflict = (
                unique_isin_match
                and str(unique_isin_match.get("scheme_code")) != name_code
            ) or (
                len(isin_candidates) > 1
                and name_code not in isin_candidate_codes
            )
            h["scheme_code"] = exact_name_match["scheme_code"]
            h["scheme_name"] = exact_name_match["scheme_name"]
            h["_match_type"] = "fuzzy" if identifier_conflict else "exact"
            h["_match_score"] = 1.0
            if identifier_conflict:
                h["_match_warning"] = (
                    "The statement name and ISIN point to different AMFI schemes."
                )
                h["_match_conflict"] = True
            continue

        # Official provider exports commonly include an ISIN even when their
        # display name differs from AMFI punctuation or current naming. Some
        # AMFI rows reuse an ISIN, so only a unique identifier is authoritative.
        if unique_isin_match:
            variant_conflict = _explicit_variant_conflict(
                query_plan,
                query_option,
                unique_isin_match["scheme_name"],
            )
            h["scheme_code"] = unique_isin_match["scheme_code"]
            h["scheme_name"] = unique_isin_match["scheme_name"]
            h["_match_type"] = "fuzzy" if variant_conflict else "exact_isin"
            h["_match_score"] = 1.0
            if variant_conflict:
                h["_match_warning"] = (
                    "The statement name and ISIN disagree on the plan or option."
                )
                h["_match_conflict"] = True
            continue

        qtoks = _name_tokens(name)
        expected_nav = _holding_current_nav(h)
        ambiguous_isin = len(isin_candidates) > 1
        if ambiguous_isin:
            candidate_codes = {
                str(candidate.get("scheme_code"))
                for candidate in isin_candidates
            }
            candidate_pool = [
                item
                for item in prepared
                if str(item[0].get("scheme_code")) in candidate_codes
            ]
        else:
            candidate_pool = prepared

        best_key = (-1.0, -99, -99, -99.0, -99)
        best_fund = None
        best_raw = 0.0
        for f, ftoks, flower, pq in candidate_pool:
            candidate_plan = _candidate_plan_variant(flower)
            candidate_option = _option_variant(flower)
            if _explicit_variant_conflict(query_plan, query_option, flower):
                continue
            score = _match_score(qtoks, ftoks, name_lower, flower)
            plan_compatibility = (
                2 if query_plan and candidate_plan == query_plan
                else -2 if query_plan and candidate_plan and candidate_plan != query_plan
                else -1 if query_plan
                else 0
            )
            option_compatibility = (
                2 if query_option and candidate_option == query_option
                else 1 if query_option and _options_compatible(query_option, candidate_option)
                else -2 if query_option and candidate_option
                else -1 if query_option
                else 0
            )
            key = (
                round(score, 3),
                plan_compatibility,
                option_compatibility,
                _nav_fit(f.get("nav"), expected_nav),
                pq,
            )
            if key > best_key:
                best_key = key
                best_fund = f
                best_raw = score

        if best_fund and best_raw >= 0.45:
            h["scheme_code"] = best_fund["scheme_code"]
            h["scheme_name"] = best_fund["scheme_name"]
            best_name = best_fund["scheme_name"].lower()
            plan_compatible = (
                not query_plan
                or _candidate_plan_variant(best_name) == query_plan
            )
            option_compatible = _options_compatible(
                query_option,
                _option_variant(best_name),
            )
            identity_candidates = [
                candidate
                for candidate, candidate_tokens, candidate_name, _ in candidate_pool
                if candidate_tokens == qtoks
                and not _explicit_variant_conflict(
                    query_plan,
                    query_option,
                    candidate_name,
                )
            ]
            identity_plans = {
                _candidate_plan_variant(candidate["scheme_name"])
                for candidate in identity_candidates
            }
            identity_options = {
                _option_variant(candidate["scheme_name"]) or "unspecified"
                for candidate in identity_candidates
            }
            omitted_variant_ambiguous = (
                (not query_plan and len(identity_plans) > 1)
                or (not query_option and len(identity_options) > 1)
            )
            if (
                qtoks
                and qtoks == _name_tokens(best_fund["scheme_name"])
                and plan_compatible
                and option_compatible
                and not ambiguous_isin
                and not omitted_variant_ambiguous
                and len(identity_candidates) == 1
            ):
                h["_match_type"] = "normalized"
                h["_match_score"] = 1.0
            else:
                h["_match_type"] = "fuzzy"
                h["_match_score"] = round(best_raw, 2)
        else:
            h["scheme_code"] = None
            h["_match_type"] = "unmatched"
            h["_match_score"] = round(best_raw, 2) if best_fund else 0

    return holdings
