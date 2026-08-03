"""Historical NAV data cache using local SQLite.

Fetches NAV history from MFApi once and caches locally.
Subsequent backtest runs use the cache — no API calls needed.
"""
import json
import logging
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).parent / ".cache"
CACHE_DB = CACHE_DIR / "nav_history.db"
MFAPI_BASE = "https://api.mfapi.in/mf"
USER_AGENT = "MFAssessor-Backtest/1.0"
RATE_LIMIT = 1.5  # seconds between requests


def _get_db() -> sqlite3.Connection:
    """Get or create the cache database."""
    CACHE_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(CACHE_DB))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS nav_cache (
            scheme_code TEXT PRIMARY KEY,
            scheme_name TEXT,
            nav_data TEXT,  -- JSON array of {date, nav}
            fetched_at TEXT
        )
    """)
    conn.commit()
    return conn


def fetch_nav_history(scheme_code: str, force: bool = False) -> list[dict]:
    """Fetch full NAV history for a fund. Uses cache if available.

    Returns list of {"date": "DD-MM-YYYY", "nav": float} sorted newest first.
    """
    conn = _get_db()

    if not force:
        row = conn.execute(
            "SELECT nav_data FROM nav_cache WHERE scheme_code = ?", (scheme_code,)
        ).fetchone()
        if row:
            return json.loads(row[0])

    # Fetch from MFApi
    url = f"{MFAPI_BASE}/{scheme_code}"
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
        data = r.json()
        time.sleep(RATE_LIMIT)

        nav_list = data.get("data", [])
        scheme_name = data.get("meta", {}).get("scheme_name", "")

        # Parse and validate
        parsed = []
        for entry in nav_list:
            try:
                nav_val = float(entry.get("nav", 0))
                if nav_val > 0:
                    parsed.append({"date": entry["date"], "nav": nav_val})
            except (ValueError, TypeError, KeyError):
                continue

        if parsed:
            conn.execute(
                "INSERT OR REPLACE INTO nav_cache (scheme_code, scheme_name, nav_data, fetched_at) VALUES (?, ?, ?, ?)",
                (scheme_code, scheme_name, json.dumps(parsed), datetime.utcnow().isoformat()),
            )
            conn.commit()
            logger.info("Cached %d NAV entries for %s (%s)", len(parsed), scheme_code, scheme_name)

        return parsed
    except Exception as e:
        logger.warning("Failed to fetch NAV for %s: %s", scheme_code, e)
        return []
    finally:
        conn.close()


def get_cached_name(scheme_code: str) -> str:
    """Get the cached scheme name for a code."""
    conn = _get_db()
    row = conn.execute("SELECT scheme_name FROM nav_cache WHERE scheme_code = ?", (scheme_code,)).fetchone()
    conn.close()
    return row[0] if row else scheme_code


def cache_stats() -> dict:
    """Return cache statistics."""
    conn = _get_db()
    count = conn.execute("SELECT COUNT(*) FROM nav_cache").fetchone()[0]
    oldest = conn.execute("SELECT MIN(fetched_at) FROM nav_cache").fetchone()[0]
    newest = conn.execute("SELECT MAX(fetched_at) FROM nav_cache").fetchone()[0]
    conn.close()
    return {"cached_funds": count, "oldest_fetch": oldest, "newest_fetch": newest}


def prefetch_universe(universe: dict, force: bool = False) -> int:
    """Pre-fetch NAV history for all funds in the universe."""
    total = 0
    for category, funds in universe.items():
        for code, name in funds:
            navs = fetch_nav_history(code, force=force)
            if navs:
                total += 1
                print(f"  ✓ {name[:45]:45s} | {len(navs):>5} NAV entries")
            else:
                print(f"  ✗ {name[:45]:45s} | FAILED")
    return total
