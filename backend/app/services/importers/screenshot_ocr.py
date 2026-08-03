"""Screenshot/image portfolio importer using Gemini Vision AI."""

import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class ScreenshotServiceUnavailable(RuntimeError):
    """The vision backend is temporarily unavailable (quota/rate-limit/5xx) —
    distinct from an unreadable image (ValueError). Maps to HTTP 503 so users
    are told to retry later or use CSV/CAS import, not to "try a clearer image".
    """


def _is_service_unavailable(exc: Exception) -> bool:
    """True when a Gemini SDK error is a transient service/quota problem rather
    than a bad request we caused."""
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    msg = str(exc).lower()
    return any(
        s in msg
        for s in ("resource_exhausted", "quota", "credits are depleted",
                  "rate limit", "overloaded", "unavailable", "503", "429")
    )

SUPPORTED_MIME = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}

EXTRACTION_PROMPT = """You are analyzing a screenshot of an Indian mutual fund portfolio from an app like Groww, Zerodha Coin, Kuvera, ET Money, Paytm Money, or a broker statement.

Extract ALL mutual fund holdings visible in the image. For each fund, extract:
- fund_name: Full scheme name (e.g. "Axis Bluechip Fund Direct Plan Growth")
- units: Number of units held (decimal)
- invested_amount: Total amount invested in INR
- current_value: Current market value in INR (if shown)
- returns_pct: Returns percentage (if shown)
- is_sip: true if marked as SIP or recurring investment
- sip_amount: Monthly SIP amount if shown

Return ONLY a JSON array. If a value is not visible, use null.
Example:
[
  {
    "fund_name": "Axis Bluechip Fund Direct Plan Growth",
    "units": 125.432,
    "invested_amount": 50000,
    "current_value": 62000,
    "returns_pct": 24.0,
    "is_sip": true,
    "sip_amount": 5000
  }
]

Important:
- Extract ALL funds visible, even if partially visible
- Include "Direct" or "Regular" plan designation if visible
- Include "Growth" or "IDCW" option if visible
- Convert lakh/crore notation to actual numbers (1L = 100000, 1Cr = 10000000)
- If only total invested and returns% are shown, calculate current_value
- Return valid JSON only, no markdown or explanation"""


async def extract_from_image(
    image_data: bytes,
    mime_type: str = "image/png",
    gemini_api_key: str | None = None,
) -> list[dict]:
    """Extract mutual fund holdings from a portfolio screenshot using Gemini Vision.

    Args:
        image_data: Raw image bytes
        mime_type: MIME type of the image
        gemini_api_key: Gemini API key

    Returns:
        List of extracted holding dicts with fund_name, units, invested_amount, etc.
    """
    if not gemini_api_key:
        raise ValueError("Gemini API key required for screenshot import")

    if mime_type not in SUPPORTED_MIME:
        raise ValueError(f"Unsupported image type: {mime_type}. Use PNG, JPEG, or WebP.")

    try:
        from google import genai
        from google.genai import types as genai_types
    except ImportError:
        raise ImportError("google-genai package required. Install with: pip install google-genai")

    client = genai.Client(api_key=gemini_api_key)

    try:
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            config=genai_types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=4096,
            ),
            contents=[
                genai_types.Content(
                    parts=[
                        genai_types.Part(text=EXTRACTION_PROMPT),
                        genai_types.Part(
                            inline_data=genai_types.Blob(
                                mime_type=mime_type,
                                data=image_data,
                            )
                        ),
                    ]
                )
            ],
        )
    except ScreenshotServiceUnavailable:
        raise
    except Exception as e:
        if _is_service_unavailable(e):
            logger.warning("Gemini Vision unavailable: %s", e)
            raise ScreenshotServiceUnavailable(
                "AI image reading is temporarily unavailable. Please import via "
                "CSV or CAS PDF, or try again later."
            ) from e
        raise

    raw = response.text.strip()
    logger.info("Gemini Vision raw response length: %d", len(raw))

    # Extract JSON from response (may be wrapped in markdown code block)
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
        logger.error("Failed to parse Gemini response as JSON: %s", raw[:500])
        raise ValueError("Could not extract fund data from image. Try a clearer screenshot.")

    if not isinstance(funds, list):
        funds = [funds]

    # Normalize to our internal format
    holdings = []
    for f in funds:
        if not isinstance(f, dict) or not f.get("fund_name"):
            continue
        # Validate numeric fields from OCR
        def _safe_float(val):
            if val is None:
                return None
            try:
                return float(val)
            except (ValueError, TypeError):
                return None

        holdings.append({
            "scheme_name": str(f["fund_name"]).strip(),
            "units": _safe_float(f.get("units")),
            "invested_amount": _safe_float(f.get("invested_amount")),
            "current_value": _safe_float(f.get("current_value")),
            "is_sip": bool(f.get("is_sip", False)),
            "sip_amount": _safe_float(f.get("sip_amount")),
            "_source_format": "screenshot",
        })

    logger.info("Extracted %d holdings from screenshot", len(holdings))
    return holdings
