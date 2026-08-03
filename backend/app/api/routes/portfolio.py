from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete
from datetime import date, datetime, timedelta
from app.core.database import get_db
from app.core.config import get_settings
from app.core.auth import get_current_user
from app.models.models import PortfolioHolding, FundCache, Transaction, PortfolioSnapshot, UserProfile, Portfolio, SharedReport
from app.models.schemas import HoldingCreate, HoldingUpdate, HoldingResponse
from app.services.data_sources.amfi_client import AMFIClient
from app.services.importers.csv_parser import (
    match_scheme_codes,
    merge_holdings_by_scheme_code,
    parse_csv,
    parse_excel,
)
from app.services.importers.screenshot_ocr import extract_from_image, ScreenshotServiceUnavailable
from app.services.importers.cas_parser import extract_from_cas_pdf_rich
from slowapi import Limiter
from slowapi.util import get_remote_address
import logging
import math
import uuid as _uuid
from scipy.optimize import brentq


logger = logging.getLogger(__name__)

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


def _looks_like_text_upload(content: bytes) -> bool:
    encodings = ["utf-8-sig", "cp1252"]
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings.insert(1, "utf-16")

    for encoding in encodings:
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not text:
            return True
        non_text = sum(
            1 for char in text
            if not char.isprintable() and char not in "\r\n\t"
        )
        if non_text / len(text) < 0.05:
            return True
    return False


def _merge_confirmed_holdings(holdings: list[dict]) -> list[dict]:
    """Aggregate user-approved rows before the unique scheme-code upsert."""
    grouped: dict[str, dict] = {}
    order: list[str] = []
    for index, holding in enumerate(holdings):
        scheme_code = str(holding.get("scheme_code") or "")
        key = scheme_code or f"row:{index}"
        if key not in grouped:
            grouped[key] = {
                **holding,
                "transactions": list(holding.get("transactions") or []),
            }
            order.append(key)
            continue

        combined = grouped[key]
        for field in ("units", "invested_amount", "current_value"):
            first = combined.get(field)
            second = holding.get(field)
            if first is None or second is None:
                combined[field] = None
            else:
                try:
                    combined[field] = float(first) + float(second)
                except (TypeError, ValueError):
                    combined[field] = None

        folios = []
        for value in (combined.get("folio"), holding.get("folio")):
            for folio in str(value or "").split(","):
                cleaned = folio.strip()
                if cleaned and cleaned not in folios:
                    folios.append(cleaned)
        combined["folio"] = ", ".join(folios) or None
        combined["transactions"].extend(holding.get("transactions") or [])
        combined["transaction_count"] = (
            int(combined.get("transaction_count") or 0)
            + int(holding.get("transaction_count") or 0)
        )
        combined["transaction_history_complete"] = bool(
            combined.get("transaction_history_complete", True)
            and holding.get("transaction_history_complete", True)
        )
        combined["cost_basis_unavailable"] = bool(
            combined.get("cost_basis_unavailable")
            or holding.get("cost_basis_unavailable")
        )
        combined["match_conflict"] = bool(
            combined.get("match_conflict")
            or holding.get("match_conflict")
        )
        units = combined.get("units")
        invested = combined.get("invested_amount")
        combined["purchase_nav"] = (
            invested / units
            if units and invested is not None
            else None
        )
        combined["is_sip"] = bool(
            combined.get("is_sip") or holding.get("is_sip")
        )
        if not combined.get("sip_amount"):
            combined["sip_amount"] = holding.get("sip_amount")
        if not combined.get("sip_day"):
            combined["sip_day"] = holding.get("sip_day")

    return [grouped[key] for key in order]


def _xirr(cashflows: list[tuple[date, float]]) -> float | None:
    """Calculate XIRR (extended IRR) for a series of cashflows.

    Each cashflow is (date, amount) where negative = outflow, positive = inflow.
    Returns annualized return as decimal (e.g., 0.15 = 15%).
    """
    if not cashflows or len(cashflows) < 2:
        return None
    # Sort by date
    cashflows = sorted(cashflows, key=lambda x: x[0])
    d0 = cashflows[0][0]
    # NPV function
    def npv(rate):
        return sum(cf / (1 + rate) ** ((d - d0).days / 365.25) for d, cf in cashflows)
    try:
        return float(brentq(npv, -0.99, 10.0, maxiter=200))
    except (ValueError, RuntimeError):
        return None


@limiter.limit("60/minute")
@router.get("/holdings", response_model=list[HoldingResponse])
async def list_holdings(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = result.scalars().all()

    responses = []
    for h in holdings:
        try:
            resp = HoldingResponse.model_validate(h)
        except Exception:
            logger.warning("Skipping corrupt holding id=%s scheme=%s", getattr(h, 'id', '?'), getattr(h, 'scheme_code', '?'))
            continue
        # Enrich with current NAV if cached AND fresh
        cache_result = await db.execute(
            select(FundCache).where(FundCache.scheme_code == h.scheme_code)
        )
        cache = cache_result.scalar_one_or_none()
        if cache and cache.latest_nav:
            resp.current_nav = cache.latest_nav
            # Check freshness and compute staleness info
            if cache.last_refreshed:
                try:
                    last_ref = cache.last_refreshed
                    if hasattr(last_ref, 'replace') and last_ref.tzinfo:
                        last_ref = last_ref.replace(tzinfo=None)
                    age_seconds = (datetime.utcnow() - last_ref).total_seconds()
                    resp.nav_age_days = int(age_seconds / 86400)
                    resp.nav_stale = resp.nav_age_days > 7
                except Exception:
                    pass

            units = float(h.units or 0)
            invested = float(h.invested_amount or 0)
            nav_value = round(units * cache.latest_nav, 4)  # Keep 4 decimals for precision
            # ALWAYS use NAV-computed value — user-entered current_value goes stale
            # and misleads P&L for months. NAV × units is the source of truth.
            resp.current_value = round(nav_value, 2)  # Display to 2 decimals

            resp.gain_loss = round(resp.current_value - invested, 2)
            if invested > 0:
                resp.gain_loss_pct = round(
                    (resp.gain_loss / invested) * 100, 4
                )
            # Compute XIRR using SIP transactions if available, else single cashflow
            if invested > 0:
                try:
                    # For SIP funds: use individual transactions for accurate XIRR
                    txn_result = await db.execute(
                        select(Transaction).where(
                            Transaction.holding_id == h.id,
                            Transaction.status.in_(["confirmed", "completed"]),
                        )
                    )
                    txns = txn_result.scalars().all()

                    if txns and len(txns) > 1:
                        # Multi-cashflow XIRR from transaction dates
                        cashflows = [(t.txn_date if isinstance(t.txn_date, date) else date.fromisoformat(str(t.txn_date)[:10]), -t.amount) for t in txns if t.amount and t.txn_date]
                        cashflows.append((date.today(), resp.current_value or nav_value))
                    else:
                        # Single cashflow: use purchase_date or sip_start_date
                        start_dt = h.sip_start_date or h.purchase_date or h.created_at
                        if start_dt:
                            try:
                                purchase_dt = start_dt if isinstance(start_dt, date) else date.fromisoformat(str(start_dt)[:10])
                            except (ValueError, TypeError):
                                purchase_dt = None
                            if purchase_dt:
                                cashflows = [
                                    (purchase_dt, -invested),
                                    (date.today(), resp.current_value or nav_value),
                                ]
                            else:
                                cashflows = []
                        else:
                            cashflows = []

                    if len(cashflows) >= 2:
                        xirr_val = _xirr(cashflows)
                        if xirr_val is not None:
                            resp.xirr = round(xirr_val * 100, 4)
                except Exception:
                    pass
        elif not cache or not cache.latest_nav:
            # No cached NAV — try to fetch it
            try:
                from app.services.data_sources.aggregator import DataAggregator
                aggregator = DataAggregator(db)
                refreshed_cache = await aggregator.refresh_fund(h.scheme_code, h.scheme_name, max_age_hours=1)
                if refreshed_cache and refreshed_cache.latest_nav:
                    resp.current_nav = refreshed_cache.latest_nav
                    resp.current_value = round(float(h.units or 0) * refreshed_cache.latest_nav, 2)
                    resp.gain_loss = round(resp.current_value - float(h.invested_amount or 0), 2)
                    if float(h.invested_amount or 0) > 0:
                        resp.gain_loss_pct = round((resp.gain_loss / float(h.invested_amount)) * 100, 4)
                elif h.current_value:
                    resp.current_value = h.current_value
                    resp.gain_loss = round(resp.current_value - float(h.invested_amount or 0), 2)
            except Exception:
                if h.current_value:
                    resp.current_value = h.current_value
                    resp.gain_loss = round(resp.current_value - float(h.invested_amount or 0), 2)
        responses.append(resp)
    return responses


@router.post("/holdings/refresh-nav")
@limiter.limit("2/minute")
async def refresh_holdings_nav(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Refresh NAV data for all user's holdings from AMFI. Also processes pending SIP installments.
    Rate-limited to 2/minute because each call refreshes ALL holdings (5-20 API calls).
    Aggregator enforces 5-min cooldown per fund to prevent external API stampede.
    """
    from app.services.data_sources.aggregator import DataAggregator
    from app.services.tracker import process_sip_installments

    result = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = result.scalars().all()
    if not holdings:
        return {"refreshed": 0, "sips_processed": 0, "message": "No holdings to refresh"}

    aggregator = DataAggregator(db)
    refreshed = 0
    skipped = 0
    errors = 0
    for h in holdings:
        try:
            fund = await aggregator.refresh_fund(h.scheme_code)
            # aggregator returns cached if <5min old — count as skipped
            if fund and fund.last_refreshed:
                age_min = (datetime.utcnow() - fund.last_refreshed).total_seconds() / 60
                if age_min < 1:
                    refreshed += 1
                else:
                    skipped += 1
            else:
                refreshed += 1
        except Exception:
            errors += 1

    # Process SIP installments (scoped to this user only)
    sip_result = await process_sip_installments(db, user_id=user.id)

    return {
        "refreshed": refreshed,
        "skipped": skipped,
        "errors": errors,
        "sips_processed": sip_result.get("created", 0),
        "message": f"Refreshed {refreshed} funds ({skipped} already fresh), processed {sip_result.get('created', 0)} SIP installments",
    }


@limiter.limit("30/minute")
@router.post("/holdings", response_model=HoldingResponse)
async def add_holding(
    request: Request,
    data: HoldingCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    holding_data = data.model_dump()

    # Validate inputs
    if holding_data.get("units", 0) <= 0:
        raise HTTPException(400, "Units must be greater than 0")
    if holding_data.get("invested_amount", 0) <= 0:
        raise HTTPException(400, "Invested amount must be greater than 0")
    if holding_data.get("sip_day") and not (1 <= holding_data["sip_day"] <= 28):
        raise HTTPException(400, "SIP day must be between 1 and 28")

    # Validate scheme_code exists in AMFI (best-effort, don't block if API is down)
    scheme_code = holding_data.get("scheme_code", "")
    if scheme_code and not scheme_code.isdigit():
        raise HTTPException(400, "Scheme code must be numeric (e.g., 119551)")
    if scheme_code and len(scheme_code) < 5:
        raise HTTPException(400, "Scheme code must be at least 5 digits")

    # Verify scheme exists in our database or can be fetched from AMFI
    cache_check = await db.execute(
        select(FundCache).where(FundCache.scheme_code == scheme_code)
    )
    if not cache_check.scalar_one_or_none():
        # Try to fetch from AMFI before rejecting
        try:
            from app.services.data_sources.aggregator import DataAggregator
            aggregator = DataAggregator(db)
            fetched = await aggregator.refresh_fund(scheme_code, holding_data.get("scheme_name"), force=True)
            if not fetched or not fetched.latest_nav:
                raise HTTPException(400, f"Scheme code {scheme_code} not found in AMFI database. Please verify the code from your fund statement.")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(400, f"Could not verify scheme code {scheme_code}. Please check and try again.")

    # Duplicate detection
    existing = await db.execute(
        select(PortfolioHolding).where(
            PortfolioHolding.user_id == user.id,
            PortfolioHolding.scheme_code == holding_data["scheme_code"]
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(400, f"You already hold {holding_data.get('scheme_name', 'this fund')}. Edit the existing holding instead.")

    # Auto-fill purchase_date — for SIP funds, use sip_start_date if available
    if not holding_data.get("purchase_date"):
        if holding_data.get("is_sip") and holding_data.get("sip_start_date"):
            holding_data["purchase_date"] = holding_data["sip_start_date"]
        else:
            holding_data["purchase_date"] = datetime.utcnow()

    # Auto-fill purchase_nav from FundCache if not provided
    if not holding_data.get("purchase_nav"):
        cache_result = await db.execute(
            select(FundCache).where(FundCache.scheme_code == holding_data["scheme_code"])
        )
        cache = cache_result.scalar_one_or_none()
        if cache and cache.latest_nav:
            holding_data["purchase_nav"] = cache.latest_nav
            # Also set current_value if not provided
            if not holding_data.get("current_value"):
                holding_data["current_value"] = round(holding_data["units"] * cache.latest_nav, 2)

    holding = PortfolioHolding(user_id=user.id, **holding_data)
    db.add(holding)
    await db.flush()
    await db.refresh(holding)
    resp = HoldingResponse.model_validate(holding)
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == holding.scheme_code)
    )
    cache = cache_result.scalar_one_or_none()
    if cache and cache.latest_nav:
        resp.current_nav = cache.latest_nav
        nav_value = round(holding.units * cache.latest_nav, 4)  # Keep 4 decimals for precision
        resp.current_value = round(nav_value, 2)  # Display to 2 decimals
        resp.gain_loss = round(resp.current_value - holding.invested_amount, 2)
        if holding.invested_amount > 0:
            resp.gain_loss_pct = round(
                (resp.gain_loss / holding.invested_amount) * 100, 4
            )
    elif holding.current_value:
        resp.current_value = holding.current_value
        resp.gain_loss = round(resp.current_value - holding.invested_amount, 2)
        if holding.invested_amount > 0:
            resp.gain_loss_pct = round(
                (resp.gain_loss / holding.invested_amount) * 100, 4
            )

    # Capture a snapshot after adding a holding
    try:
        from app.services.tracker import take_portfolio_snapshot
        await take_portfolio_snapshot(db, user_id=user.id)
    except Exception as e:
        logger.warning("Portfolio snapshot failed: %s", e)

    return resp


@limiter.limit("30/minute")
@router.put("/holdings/{holding_id}", response_model=HoldingResponse)
async def update_holding(
    request: Request,
    holding_id: int,
    data: HoldingUpdate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    holding = result.scalar_one_or_none()
    if not holding:
        raise HTTPException(404, "Holding not found")
    for key, val in data.model_dump(exclude_unset=True).items():
        setattr(holding, key, val)
    await db.flush()
    await db.refresh(holding)
    resp = HoldingResponse.model_validate(holding)
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code == holding.scheme_code)
    )
    cache = cache_result.scalar_one_or_none()
    if cache and cache.latest_nav:
        resp.current_nav = cache.latest_nav
        nav_value = round(holding.units * cache.latest_nav, 4)  # Keep 4 decimals for precision
        resp.current_value = round(nav_value, 2)  # Display to 2 decimals
        resp.gain_loss = round(resp.current_value - holding.invested_amount, 2)
        if holding.invested_amount > 0:
            resp.gain_loss_pct = round(
                (resp.gain_loss / holding.invested_amount) * 100, 4
            )
    elif holding.current_value:
        resp.current_value = holding.current_value
        resp.gain_loss = round(resp.current_value - holding.invested_amount, 2)
        if holding.invested_amount > 0:
            resp.gain_loss_pct = round(
                (resp.gain_loss / holding.invested_amount) * 100, 4
            )

    # Re-capture snapshot after portfolio change
    try:
        from app.services.tracker import take_portfolio_snapshot
        await take_portfolio_snapshot(db, user_id=user.id)
    except Exception as e:
        logger.warning("Portfolio snapshot failed: %s", e)

    return resp


@limiter.limit("30/minute")
@router.delete("/holdings/{holding_id}")
async def delete_holding(
    request: Request,
    holding_id: int,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    holding = result.scalar_one_or_none()
    if not holding:
        raise HTTPException(404, "Holding not found")
    await db.delete(holding)
    return {"deleted": True}


@limiter.limit("10/minute")
@router.post("/import")
async def import_portfolio(
    request: Request,
    file: UploadFile = File(...),
    import_type: str = Form("auto"),
    password: str = Form(""),
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Import portfolio holdings from CSV, Excel, screenshot, or CAS PDF.

    Args:
        file: Uploaded file (CSV, XLS/XLSX, image, or PDF)
        import_type: "csv", "excel", "screenshot", "cas_pdf", or "auto"
        password: Exact case-sensitive PDF password for CAS files
    """
    content = await file.read()
    # Reject files larger than 5MB
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(400, "File too large. Maximum size is 5MB.")
    if len(content) == 0:
        raise HTTPException(400, "Empty file uploaded.")
    filename = (file.filename or "").lower()
    content_type = file.content_type or ""

    # Validate file content via magic bytes
    _MAGIC = {
        b'\x89PNG': 'image', b'\xff\xd8\xff': 'image',  # PNG, JPEG
        b'GIF8': 'image', b'RIFF': 'image',              # GIF, WebP
        b'%PDF': 'pdf',
        b'PK\x03\x04': 'zip',                            # xlsx (also docx/zip)
        b'\xd0\xcf\x11\xe0': 'ole',                      # legacy xls (also doc)
    }
    detected_type = None
    for magic, ftype in _MAGIC.items():
        if content[:len(magic)] == magic:
            detected_type = ftype
            break
    if detected_type in ('zip', 'ole'):
        # Excel workbooks: .xlsx is a zip, legacy .xls is an OLE2 container.
        # Only accept when the filename/content-type says spreadsheet.
        is_excel = (filename.endswith('.xlsx') or filename.endswith('.xls')
                    or 'spreadsheet' in content_type or 'ms-excel' in content_type)
        if is_excel:
            detected_type = 'excel'
        else:
            raise HTTPException(400, "Unsupported file format. Upload CSV, Excel, PDF, or image files only.")
    # CSV and web-generated Excel files are text. Accept common statement
    # encodings while rejecting binary data without a supported signature.
    elif detected_type is None:
        if _looks_like_text_upload(content):
            detected_type = 'text'
        else:
            raise HTTPException(400, "Unsupported file format. Upload CSV, Excel, PDF, or image files only.")

    # Older clients labelled the combined CSV/Excel tab as "csv". Correct that
    # mismatch from the validated file signature/extension before dispatching.
    if import_type == "csv" and (
        detected_type == "excel" or filename.endswith((".xlsx", ".xls"))
    ):
        import_type = "excel"

    # Auto-detect import type
    if import_type == "auto":
        if detected_type == 'excel' or filename.endswith((".xlsx", ".xls")):
            import_type = "excel"
        elif filename.endswith(".csv") or filename.endswith(".tsv") or filename.endswith(".txt"):
            import_type = "csv"
        elif filename.endswith(".pdf"):
            import_type = "cas_pdf"
        elif any(filename.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif")):
            import_type = "screenshot"
        elif "spreadsheet" in content_type or "ms-excel" in content_type:
            import_type = "excel"
        elif "text/csv" in content_type or "text/plain" in content_type:
            import_type = "csv"
        elif "application/pdf" in content_type:
            import_type = "cas_pdf"
        elif "image/" in content_type:
            import_type = "screenshot"
        else:
            raise HTTPException(400, "Could not detect file type. Use import_type parameter (csv, excel, screenshot, cas_pdf).")

    settings = get_settings()
    amfi = AMFIClient()
    cas_metadata = {}

    try:
        if import_type == "csv":
            parsed = parse_csv(content)
        elif import_type == "excel":
            parsed = parse_excel(content)
        elif import_type == "screenshot":
            mime = content_type if content_type.startswith("image/") else "image/png"
            parsed = await extract_from_image(content, mime, settings.GEMINI_API_KEY)
        elif import_type == "cas_pdf":
            rich_result = await extract_from_cas_pdf_rich(
                content,
                gemini_api_key=settings.GEMINI_API_KEY,
                password=password or None,
            )
            parsed = rich_result["holdings"]
            cas_metadata = {
                "investor_info": rich_result.get("investor_info", {}),
                "statement_period": rich_result.get("statement_period", {}),
                "file_type": rich_result.get("file_type", "UNKNOWN"),
            }
        else:
            raise HTTPException(400, f"Unknown import type: {import_type}")
    except HTTPException:
        raise
    except ScreenshotServiceUnavailable as e:
        # AI vision backend is out of quota / rate-limited / down — a transient
        # service problem, not a bad upload. 503 keeps it distinct from 4xx.
        logger.warning("Screenshot import unavailable: %s", e)
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(422, f"Could not read this file: {e}")
    except Exception:
        logger.error("Import parsing failed (type=%s)", import_type, exc_info=True)
        # A user-uploaded file we couldn't process is a client-side problem
        # (not a CAS statement, wrong PDF password, unreadable image, no Gemini
        # key, etc.), so return an actionable 422 rather than a 500 — a 500 both
        # implies a server fault and makes the importer look broken to the user.
        _hint = {
            "cas_pdf": (
                "This doesn't look like a readable CAS statement. Download your "
                "Consolidated Account Statement (PDF) from CAMS/KFintech or your "
                "broker, enter the correct PDF password if it is protected, or "
                "export a CSV and import that instead."
            ),
            "screenshot": (
                "We couldn't read holdings from this image. Upload a clear, "
                "full-resolution screenshot of your holdings table, or import a "
                "CSV / CAS PDF instead."
            ),
            "csv": (
                "We couldn't parse this CSV. Make sure it has a fund-name column "
                "and at least a units or invested-amount column."
            ),
            "excel": (
                "We couldn't read this Excel file. Ensure the sheet has a fund-name "
                "column plus units and/or invested amount. Supported formats include "
                "MFCentral/CAMS .xls and .xlsx exports."
            ),
        }.get(import_type, "Please check the file format and try again.")
        raise HTTPException(
            422,
            f"Could not read the uploaded {import_type.replace('_', ' ')} file. {_hint}",
        )

    if not parsed:
        raise HTTPException(400, "No holdings found in the uploaded file.")

    # For CAS imports with AMFI codes from casparser, skip fuzzy matching
    # for holdings that already have scheme_code
    needs_matching = [h for h in parsed if not h.get("scheme_code")]
    already_matched = [h for h in parsed if h.get("scheme_code")]

    if needs_matching:
        matched_results = await match_scheme_codes(needs_matching, amfi)
    else:
        matched_results = []

    all_holdings = merge_holdings_by_scheme_code(already_matched + matched_results)

    # Build response
    results = []
    for h in all_holdings:
        try:
            units = float(h.get("units"))
            has_valid_units = math.isfinite(units) and units > 0
        except (TypeError, ValueError):
            has_valid_units = False
        try:
            invested_amount = float(h.get("invested_amount"))
            has_valid_invested_amount = (
                math.isfinite(invested_amount)
                and invested_amount > 0
            )
        except (TypeError, ValueError):
            has_valid_invested_amount = False
        entry = {
            "scheme_name": h.get("scheme_name", ""),
            "source_scheme_name": h.get("_source_scheme_name"),
            "scheme_code": h.get("scheme_code"),
            "units": h.get("units"),
            "invested_amount": h.get("invested_amount"),
            "current_value": h.get("current_value"),
            "purchase_nav": h.get("purchase_nav"),
            "is_sip": h.get("is_sip", False),
            "sip_amount": h.get("sip_amount"),
            "sip_day": h.get("sip_day"),
            "folio": h.get("folio"),
            "amc": h.get("amc"),
            "isin": h.get("isin"),
            "match_type": h.get("_match_type", "unknown"),
            "match_score": h.get("_match_score", 0),
            "match_warning": h.get("_match_warning"),
            "match_conflict": h.get("_match_conflict", False),
            "source_format": h.get("_source_format", import_type),
            "transaction_count": h.get("_transaction_count", 0),
            "transaction_history_complete": h.get(
                "_transaction_history_complete",
                False,
            ),
            "cost_basis_method": h.get("_cost_basis_method"),
            "cost_basis_unavailable": h.get(
                "_cost_basis_unavailable",
                h.get("invested_amount") is None,
            ) or not has_valid_units or not has_valid_invested_amount,
            "transactions": h.get("transactions", []),
        }
        results.append(entry)

    response = {
        "import_type": import_type,
        "total_found": len(results),
        "matched": sum(1 for r in results if r["scheme_code"]),
        "unmatched": sum(1 for r in results if not r["scheme_code"]),
        "holdings": results,
    }

    # Include CAS metadata (investor info, statement period) if available
    if cas_metadata:
        response["investor_info"] = cas_metadata.get("investor_info")
        response["statement_period"] = cas_metadata.get("statement_period")
        response["file_type"] = cas_metadata.get("file_type")

    return response
@router.post("/import/confirm")
async def confirm_import(
    request: Request,
    holdings: list[dict],
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Confirm and save imported holdings to the database.

    Accepts the holdings array from the /import response (after user review/edit).
    Only holdings with scheme_code will be saved.
    """
    # Input size limit to prevent DoS
    if len(holdings) > 200:
        raise HTTPException(400, "Too many holdings. Maximum 200 per import.")
    holdings = _merge_confirmed_holdings(holdings)

    saved = []
    skipped = []
    transactions_saved = 0

    for h in holdings:
        if not h.get("scheme_code") or not h.get("scheme_name"):
            skipped.append({"scheme_name": h.get("scheme_name", "Unknown"), "reason": "Missing scheme code"})
            continue

        units = h.get("units")
        invested = h.get("invested_amount")

        if h.get("match_conflict"):
            skipped.append({
                "scheme_name": h["scheme_name"],
                "reason": "Scheme name and identifier conflict. Add this holding manually after verification.",
            })
            continue

        if h.get("cost_basis_unavailable"):
            skipped.append({
                "scheme_name": h["scheme_name"],
                "reason": (
                    "Cost basis unavailable. Import a provider holdings or Excel "
                    "statement that includes invested amount, or add it manually."
                ),
            })
            continue

        if units is None or invested is None:
            skipped.append({
                "scheme_name": h["scheme_name"],
                "reason": "Missing units or invested amount",
            })
            continue

        try:
            units = float(units)
            invested = float(invested)
        except (TypeError, ValueError):
            skipped.append({
                "scheme_name": h["scheme_name"],
                "reason": "Invalid units or invested amount",
            })
            continue
        if (
            not math.isfinite(units)
            or not math.isfinite(invested)
            or units <= 0
            or invested <= 0
        ):
            skipped.append({
                "scheme_name": h["scheme_name"],
                "reason": "Units and invested amount must be positive finite numbers",
            })
            continue

        existing_result = await db.execute(
            select(PortfolioHolding).where(
                PortfolioHolding.user_id == user.id,
                PortfolioHolding.scheme_code == h["scheme_code"],
            )
        )
        holding = existing_result.scalar_one_or_none()
        if holding is None:
            holding = PortfolioHolding(
                user_id=user.id,
                scheme_code=h["scheme_code"],
            )
            db.add(holding)
        holding.scheme_name = h["scheme_name"]
        holding.units = units
        holding.invested_amount = invested
        holding.current_value = (
            float(h["current_value"]) if h.get("current_value") else None
        )
        holding.purchase_nav = (
            float(h["purchase_nav"]) if h.get("purchase_nav") else None
        )
        holding.is_sip = bool(h.get("is_sip", False))
        holding.sip_amount = (
            float(h["sip_amount"]) if h.get("sip_amount") else None
        )
        holding.sip_day = int(h["sip_day"]) if h.get("sip_day") else None
        await db.flush()  # get holding.id for transactions

        # Save transaction history from CAS import
        txn_count = 0
        history_complete = h.get("transaction_history_complete", True)
        transactions = h.get("transactions", []) if history_complete else []
        if history_complete:
            await db.execute(
                delete(Transaction).where(
                    Transaction.holding_id == holding.id,
                    Transaction.is_auto.is_(False),
                )
            )
        for txn in transactions:
            txn_date = txn.get("date")
            txn_type = txn.get("type")  # "buy" or "sell"
            txn_amount = txn.get("amount")
            if not txn_date or not txn_type or not txn_amount:
                continue

            from datetime import datetime as dt
            if isinstance(txn_date, str):
                try:
                    parsed_date = dt.strptime(txn_date, "%Y-%m-%d").date()
                except ValueError:
                    continue
            elif hasattr(txn_date, "date"):
                parsed_date = txn_date if isinstance(txn_date, date) else txn_date.date()
            else:
                continue

            transaction = Transaction(
                holding_id=holding.id,
                txn_date=parsed_date,
                txn_type=txn_type,
                amount=float(txn_amount),
                nav=float(txn.get("nav")) if txn.get("nav") else None,
                units=float(txn.get("units")) if txn.get("units") else None,
                is_auto=False,
                status="confirmed",
            )
            db.add(transaction)
            txn_count += 1

        saved.append(h["scheme_name"])
        transactions_saved += txn_count

    await db.flush()

    return {
        "saved": len(saved),
        "skipped": len(skipped),
        "saved_funds": saved,
        "skipped_details": skipped,
        "transactions_saved": transactions_saved,
    }


# ── Transaction endpoints ──


@limiter.limit("60/minute")
@router.get("/holdings/{holding_id}/transactions")
async def list_transactions(
    request: Request,
    holding_id: int,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all transactions for a holding."""
    # Verify holding belongs to user
    h_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    if not h_result.scalar_one_or_none():
        raise HTTPException(404, "Holding not found")
    result = await db.execute(
        select(Transaction)
        .where(Transaction.holding_id == holding_id)
        .order_by(Transaction.txn_date.desc())
    )
    txns = result.scalars().all()
    return [
        {
            "id": t.id,
            "txn_date": t.txn_date.isoformat() if t.txn_date else None,
            "txn_type": t.txn_type,
            "amount": t.amount,
            "nav": t.nav,
            "units": t.units,
            "is_auto": t.is_auto,
            "status": t.status,
        }
        for t in txns
    ]


@limiter.limit("30/minute")
@router.post("/holdings/{holding_id}/transactions")
async def add_transaction(
    request: Request,
    holding_id: int,
    body: dict,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually add a transaction (buy/sell)."""
    holding = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    h = holding.scalar_one_or_none()
    if not h:
        raise HTTPException(status_code=404, detail="Holding not found")

    # Input validation
    try:
        amount = float(body["amount"])
        nav = float(body["nav"]) if body.get("nav") else None
        units = float(body["units"]) if body.get("units") else None
        txn_type = body.get("txn_type", "buy")
        txn_date = date.fromisoformat(body["txn_date"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid transaction data. Required: txn_date, amount.")

    if amount <= 0 or amount > 100_000_000:
        raise HTTPException(status_code=400, detail="Amount must be between ₹1 and ₹10 crore.")
    if nav is not None and (nav <= 0 or nav > 100_000):
        raise HTTPException(status_code=400, detail="NAV must be between ₹0.01 and ₹1,00,000.")
    if units is not None and (units <= 0 or units > 10_000_000):
        raise HTTPException(status_code=400, detail="Units must be positive and reasonable.")
    if txn_type not in ("buy", "sell", "switch_in", "switch_out", "dividend"):
        raise HTTPException(status_code=400, detail="Invalid transaction type.")
    if txn_date > date.today():
        raise HTTPException(status_code=400, detail="Transaction date cannot be in the future.")

    txn = Transaction(
        holding_id=holding_id,
        txn_date=txn_date,
        txn_type=txn_type,
        amount=amount,
        nav=nav,
        units=units,
        is_auto=False,
        status="confirmed",
    )
    # Auto-calculate units if NAV is provided
    if txn.nav and txn.nav > 0 and not txn.units:
        txn.units = round(txn.amount / txn.nav, 4)

    db.add(txn)

    # Update holding totals
    if txn.txn_type == "buy":
        h.invested_amount = (h.invested_amount or 0) + txn.amount
        h.units = (h.units or 0) + (txn.units or 0)
    elif txn.txn_type == "sell" and txn.units:
        h.units = max(0, (h.units or 0) - txn.units)

    return {"status": "ok", "transaction_id": txn.id}


@limiter.limit("30/minute")
@router.patch("/transactions/{txn_id}")
async def update_transaction_status(
    request: Request,
    txn_id: int,
    body: dict,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Confirm, skip, or edit a pending SIP transaction."""
    # Verify txn belongs to user's holding
    result = await db.execute(
        select(Transaction).join(PortfolioHolding).where(
            Transaction.id == txn_id,
            PortfolioHolding.user_id == user.id,
        )
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")

    new_status = body.get("status")
    if new_status in ("confirmed", "skipped"):
        old_status = txn.status
        txn.status = new_status

        # If confirming a pending auto-SIP, update holding totals
        if new_status == "confirmed" and old_status == "pending" and txn.txn_type == "buy":
            h_result = await db.execute(
                select(PortfolioHolding).where(PortfolioHolding.id == txn.holding_id)
            )
            h = h_result.scalar_one_or_none()
            if h:
                h.invested_amount = (h.invested_amount or 0) + txn.amount
                h.units = (h.units or 0) + (txn.units or 0)

    # Allow editing amount/nav/units
    if "amount" in body:
        txn.amount = float(body["amount"])
    if "nav" in body:
        txn.nav = float(body["nav"])
    if "units" in body:
        txn.units = float(body["units"])

    return {"status": "ok"}


# ── SIP control endpoints ──


@limiter.limit("30/minute")
@router.patch("/holdings/{holding_id}/sip")
async def update_sip_settings(
    request: Request,
    holding_id: int,
    body: dict,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Pause, resume, or stop a SIP. Set SIP day, end date."""
    result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    h = result.scalar_one_or_none()
    if not h:
        raise HTTPException(status_code=404, detail="Holding not found")

    try:
        if "sip_active" in body:
            h.sip_active = bool(body["sip_active"])
        if "sip_day" in body:
            sip_day = int(body["sip_day"])
            if not 1 <= sip_day <= 28:
                raise HTTPException(status_code=400, detail="SIP day must be between 1 and 28")
            h.sip_day = sip_day
        if "sip_amount" in body:
            h.sip_amount = float(body["sip_amount"])
        if "sip_end_date" in body:
            h.sip_end_date = datetime.fromisoformat(body["sip_end_date"]) if body["sip_end_date"] else None
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid SIP field value: {e}")

    return {
        "status": "ok",
        "sip_active": h.sip_active,
        "sip_day": h.sip_day,
        "sip_amount": h.sip_amount,
        "sip_end_date": h.sip_end_date.isoformat() if h.sip_end_date else None,
    }


# ── Portfolio snapshots & performance ──


@limiter.limit("60/minute")
@router.get("/snapshots")
async def list_snapshots(
    request: Request,
    days: int = Query(90, ge=1, le=365),
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get portfolio value snapshots for performance chart."""
    cutoff = date.today() - __import__("datetime").timedelta(days=days)
    result = await db.execute(
        select(PortfolioSnapshot)
        .where(
            and_(
                PortfolioSnapshot.user_id == user.id,
                PortfolioSnapshot.snapshot_date >= cutoff,
            )
        )
        .order_by(PortfolioSnapshot.snapshot_date.asc())
    )
    snapshots = result.scalars().all()
    return [
        {
            "date": s.snapshot_date.isoformat(),
            "total_invested": s.total_invested,
            "total_current_value": s.total_current_value,
            "total_gain": s.total_gain,
            "total_gain_pct": s.total_gain_pct,
            "num_holdings": s.num_holdings,
        }
        for s in snapshots
    ]


@limiter.limit("30/minute")
@router.post("/snapshots/take")
async def take_snapshot_now(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger a portfolio snapshot (also backfills missing days)."""
    from app.services.tracker import take_portfolio_snapshot, backfill_snapshots
    backfilled = await backfill_snapshots(db)
    snap = await take_portfolio_snapshot(db, user_id=user.id)
    return {"snapshot": snap, "backfilled": backfilled}


@limiter.limit("60/minute")
@router.get("/xirr")
async def calculate_xirr(
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Calculate XIRR for the portfolio using transaction history."""
    from scipy.optimize import brentq

    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings_result.scalars().all()
    if not holdings:
        return {"xirr": None, "message": "No holdings found"}

    # Gather all confirmed transactions
    holding_ids = [h.id for h in holdings]
    txn_result = await db.execute(
        select(Transaction).where(
            and_(
                Transaction.holding_id.in_(holding_ids),
                Transaction.status.in_(["confirmed", "completed"]),
            )
        ).order_by(Transaction.txn_date.asc())
    )
    txns = txn_result.scalars().all()

    # Build cash flows: negative for buys, positive for sells
    cash_flows = []
    for t in txns:
        amt = -t.amount if t.txn_type == "buy" else t.amount
        cash_flows.append((t.txn_date, amt))

    # If no transaction log, fall back to holding-level data
    if not cash_flows:
        for h in holdings:
            d = h.purchase_date.date() if h.purchase_date else h.created_at.date()
            cash_flows.append((d, -float(h.invested_amount or 0)))

    # Add current portfolio value as final positive cash flow
    nav_codes = [h.scheme_code for h in holdings]
    cache_result = await db.execute(
        select(FundCache).where(FundCache.scheme_code.in_(nav_codes))
    )
    nav_map = {f.scheme_code: f.latest_nav for f in cache_result.scalars().all()}
    total_current = 0
    for h in holdings:
        nav = nav_map.get(h.scheme_code, 0) or 0
        units = h.units or 0
        nav_value = nav * units
        # Use NAV-based value if available, otherwise fall back to stored current_value
        if nav_value > 0:
            total_current += nav_value
        elif h.current_value and h.current_value > 0:
            total_current += float(h.current_value)
        else:
            # Last resort: assume current value = invested (0% return, better than -100%)
            total_current += float(h.invested_amount or 0)
    cash_flows.append((date.today(), total_current))

    if len(cash_flows) < 2:
        return {"xirr": None, "message": "Insufficient data for XIRR"}

    # XIRR calculation
    dates = [cf[0] for cf in cash_flows]
    amounts = [cf[1] for cf in cash_flows]
    d0 = min(dates)

    # Need at least some time span for XIRR to be meaningful
    days_span = (max(dates) - d0).days
    if days_span < 7:
        # Too short for XIRR — just return simple return
        total_out = sum(-a for a in amounts if a < 0)
        total_in = sum(a for a in amounts if a > 0)
        simple_return = ((total_in - total_out) / total_out * 100) if total_out > 0 else 0
        return {"xirr": round(simple_return, 2), "num_transactions": len(cash_flows) - 1, "note": "Simple return (holding period < 7 days)"}

    def xnpv(rate):
        return sum(a / (1 + rate) ** ((d - d0).days / 365.25) for d, a in zip(dates, amounts))

    try:
        xirr_val = brentq(xnpv, -0.99, 10.0, xtol=1e-6)
        return {"xirr": round(xirr_val * 100, 2), "num_transactions": len(cash_flows) - 1}
    except (ValueError, RuntimeError):
        # Fallback: simple absolute return
        total_out = sum(-a for a in amounts if a < 0)
        total_in = sum(a for a in amounts if a > 0)
        simple_return = ((total_in - total_out) / total_out * 100) if total_out > 0 else 0
        return {"xirr": round(simple_return, 2), "num_transactions": len(cash_flows) - 1, "note": "Absolute return (XIRR did not converge)"}


# ------------------------------------------------------------------
# F11 — Multi-Portfolio Support  (DB-persisted)
# ------------------------------------------------------------------


@limiter.limit("60/minute")
@router.get("/portfolios")
async def list_portfolios(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Portfolio).where(Portfolio.user_id == user.id))
    portfolios = result.scalars().all()
    if not portfolios:
        # Auto-create default portfolio
        default = Portfolio(user_id=user.id, name="My Portfolio", is_default=True)
        db.add(default)
        await db.commit()
        await db.refresh(default)
        portfolios = [default]
    return {"portfolios": [{"id": p.id, "name": p.name, "is_default": p.is_default} for p in portfolios]}


@limiter.limit("30/minute")
@router.post("/portfolios")
async def create_portfolio(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    body = await request.json()
    name = body.get("name", "New Portfolio")
    portfolio = Portfolio(user_id=user.id, name=name, is_default=False)
    db.add(portfolio)
    await db.commit()
    await db.refresh(portfolio)
    return {"message": "Portfolio created", "portfolio": {"id": portfolio.id, "name": portfolio.name, "is_default": portfolio.is_default}}


# ------------------------------------------------------------------
# F15 — Exit Load Calculator
# ------------------------------------------------------------------

@limiter.limit("60/minute")
@router.get("/holdings/{holding_id}/exit-load")
async def calculate_exit_load(request: Request, holding_id: int, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    holding = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.id == holding_id, PortfolioHolding.user_id == user.id)
    )
    holding = holding.scalar_one_or_none()
    if not holding:
        raise HTTPException(404, "Holding not found")

    fund = await db.execute(select(FundCache).where(FundCache.scheme_code == holding.scheme_code))
    fund = fund.scalar_one_or_none()

    invested_date = holding.created_at or datetime.utcnow() - timedelta(days=180)
    days_held = (datetime.utcnow() - invested_date).days

    exit_load_pct = 0
    exit_load_text = ""
    if fund:
        exit_load_text = fund.exit_load or ""
        if "1%" in exit_load_text and days_held < 365:
            exit_load_pct = 1.0
        elif "0.5%" in exit_load_text and days_held < 180:
            exit_load_pct = 0.5
        elif days_held < 365 and ("equity" in (fund.category or "").lower()):
            exit_load_pct = 1.0

    current_value = float(holding.current_value or holding.invested_amount or 0)
    load_amount = current_value * exit_load_pct / 100

    return {
        "holding_id": holding_id,
        "fund_name": holding.scheme_name,
        "days_held": days_held,
        "exit_load_pct": exit_load_pct,
        "exit_load_amount": round(load_amount, 2),
        "exit_load_rule": exit_load_text or "1% if redeemed within 1 year (standard equity)",
        "is_load_free": exit_load_pct == 0,
        "load_free_date": (invested_date + timedelta(days=365)).strftime("%Y-%m-%d") if exit_load_pct > 0 else None,
    }


# ------------------------------------------------------------------
# F16 — Capital Gains Statement
# ------------------------------------------------------------------

@limiter.limit("60/minute")
@router.get("/gains-statement")
async def gains_statement(request: Request, fy: str = Query("2024-25"), user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    holdings = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings.scalars().all()

    gains = []
    total_ltcg = 0
    total_stcg = 0

    for h in holdings:
        invested = float(h.invested_amount or 0)
        current = float(h.current_value or invested)
        gain = current - invested

        invested_date = h.created_at or datetime.utcnow() - timedelta(days=180)
        days_held = (datetime.utcnow() - invested_date).days

        is_ltcg = days_held >= 365
        category = (h.scheme_name or "").lower()
        is_equity = not any(k in category for k in ("debt", "liquid", "gilt", "bond"))

        if is_equity:
            if is_ltcg:
                tax_rate = 12.5
            else:
                tax_rate = 20
        else:
            if is_ltcg:
                tax_rate = 20
            else:
                tax_rate = 30

        if gain > 0:
            if is_ltcg:
                total_ltcg += gain
            else:
                total_stcg += gain

        gains.append({
            "fund_name": h.scheme_name,
            "scheme_code": h.scheme_code,
            "invested": invested,
            "current_value": current,
            "gain": round(gain, 2),
            "days_held": days_held,
            "type": "LTCG" if is_ltcg else "STCG",
            "tax_rate": tax_rate,
            "estimated_tax": round(max(gain, 0) * tax_rate / 100, 2),
        })

    return {
        "financial_year": fy,
        "holdings": gains,
        "summary": {
            "total_ltcg": round(total_ltcg, 2),
            "total_stcg": round(total_stcg, 2),
            "total_gains": round(total_ltcg + total_stcg, 2),
            "ltcg_exemption": 125000,
            "taxable_ltcg": round(max(total_ltcg - 125000, 0), 2),
        }
    }


# ------------------------------------------------------------------
# F27 — Shareable Report  (DB-persisted)
# ------------------------------------------------------------------

@limiter.limit("30/minute")
@router.post("/share")
async def share_portfolio(request: Request, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Generate a shareable read-only portfolio link."""
    holdings = await db.execute(select(PortfolioHolding).where(PortfolioHolding.user_id == user.id))
    holdings = holdings.scalars().all()

    share_id = str(_uuid.uuid4())
    expires_at = datetime.utcnow() + timedelta(days=7)

    snapshot = {
        "created_at": datetime.utcnow().isoformat(),
        "expires_at": expires_at.isoformat(),
        "holdings": [
            {"fund_name": h.scheme_name, "scheme_code": h.scheme_code,
             "invested": float(h.invested_amount or 0), "current": float(h.current_value or h.invested_amount or 0),
             "units": float(h.units or 0)}
            for h in holdings
        ],
        "count": len(holdings),
    }
    report = SharedReport(share_id=share_id, user_id=user.id, snapshot=snapshot, expires_at=expires_at)
    db.add(report)
    await db.commit()
    return {"share_id": share_id, "share_url": f"/shared/{share_id}", "expires_in_days": 7}


@limiter.limit("60/minute")
@router.get("/shared/{share_id}")
async def get_shared_report(request: Request, share_id: str, db: AsyncSession = Depends(get_db)):
    """Public endpoint — no auth required."""
    result = await db.execute(select(SharedReport).where(SharedReport.share_id == share_id))
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(404, "Report not found or expired")
    if report.expires_at and report.expires_at < datetime.utcnow():
        await db.delete(report)
        await db.commit()
        raise HTTPException(410, "Report has expired")
    return report.snapshot
