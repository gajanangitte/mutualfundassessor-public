"""Enrich fund_cache with returns computed from MFApi NAV history.

Runs locally — fetches NAV history for each fund from MFApi,
computes 1Y/3Y/5Y returns + max_drawdown, then updates Azure DB directly.

Usage: cd backend && python enrich_funds.py
"""
import asyncio
import math
import os
import sys
import time
from datetime import datetime, timedelta

import requests

sys.path.insert(0, os.path.dirname(__file__))

MFAPI_BASE = "https://api.mfapi.in/mf"
UA = "MFAssessor-Enrich/1.0"
RATE_LIMIT = 0.8  # seconds between requests


def fetch_nav_history(scheme_code: str) -> list[dict] | None:
    """Fetch NAV history from MFApi."""
    try:
        r = requests.get(f"{MFAPI_BASE}/{scheme_code}", headers={"User-Agent": UA}, timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        if data.get("status") != "SUCCESS":
            return None
        return data
    except Exception:
        return None


def compute_returns(nav_entries: list[dict]) -> dict:
    """Compute 1Y, 3Y, 5Y returns + max drawdown from NAV history."""
    navs = []
    for entry in nav_entries:
        try:
            d = datetime.strptime(entry["date"], "%d-%m-%Y")
            n = float(entry["nav"])
            if n > 0:
                navs.append((d, n))
        except (ValueError, KeyError):
            continue

    navs.sort(key=lambda x: x[0])
    if len(navs) < 30:
        return {}

    latest_date, latest_nav = navs[-1]

    def _find_nav(days_ago):
        target = latest_date - timedelta(days=days_ago)
        best, best_diff = None, 999
        for d, n in navs:
            diff = abs((d - target).days)
            if diff < best_diff:
                best_diff = diff
                best = n
        return best if best_diff <= 20 else None

    result = {}

    # 1Y return
    nav_1y = _find_nav(365)
    if nav_1y and nav_1y > 0:
        result["return_1y"] = round((latest_nav / nav_1y - 1) * 100, 2)

    # 3Y CAGR
    nav_3y = _find_nav(365 * 3)
    if nav_3y and nav_3y > 0:
        result["return_3y"] = round(((latest_nav / nav_3y) ** (1 / 3) - 1) * 100, 2)

    # 5Y CAGR
    nav_5y = _find_nav(365 * 5)
    if nav_5y and nav_5y > 0:
        result["return_5y"] = round(((latest_nav / nav_5y) ** (1 / 5) - 1) * 100, 2)

    # Max drawdown (all-time)
    peak = navs[0][1]
    max_dd = 0
    for _, n in navs[1:]:
        if n > peak:
            peak = n
        dd = (n - peak) / peak * 100
        if dd < max_dd:
            max_dd = dd
    if max_dd < 0:
        result["max_drawdown"] = round(max_dd, 2)

    # Volatility (1Y daily returns)
    one_year_navs = [(d, n) for d, n in navs if d >= latest_date - timedelta(days=365)]
    if len(one_year_navs) >= 100:
        daily_rets = []
        for i in range(1, len(one_year_navs)):
            prev = one_year_navs[i-1][1]
            curr = one_year_navs[i][1]
            if prev > 0:
                daily_rets.append(curr / prev - 1)
        if daily_rets:
            mean_r = sum(daily_rets) / len(daily_rets)
            variance = sum((r - mean_r) ** 2 for r in daily_rets) / len(daily_rets)
            std_dev = math.sqrt(variance) * math.sqrt(252) * 100
            result["std_deviation"] = round(std_dev, 2)
            # Sharpe
            risk_free = 6.5
            r1y = result.get("return_1y")
            if r1y is not None and std_dev > 0:
                result["sharpe_ratio"] = round((r1y - risk_free) / std_dev, 2)

    return result


async def main():
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
    from sqlalchemy import text

    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        # Try to get from .env
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("DATABASE_URL="):
                        db_url = line.split("=", 1)[1].strip().strip('"')
                        break

    if not db_url:
        print("Set DATABASE_URL environment variable")
        return

    # Convert to asyncpg URL
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if "?" in db_url:
        db_url = db_url.split("?")[0]

    import ssl
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    engine = create_async_engine(db_url, connect_args={"ssl": ssl_ctx}, pool_size=3)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        # Get funds that need enrichment (have NAV but no returns)
        result = await session.execute(
            text("SELECT scheme_code, scheme_name FROM fund_cache WHERE return_1y IS NULL OR category IS NULL ORDER BY scheme_code LIMIT 500")
        )
        funds = result.all()
        print(f"Found {len(funds)} funds needing enrichment")

        enriched = 0
        failed = 0
        for i, (code, name) in enumerate(funds):
            api_response = fetch_nav_history(code)
            time.sleep(RATE_LIMIT)

            if not api_response:
                failed += 1
                continue

            nav_entries = api_response.get("data", [])
            returns = compute_returns(nav_entries)
            if not returns:
                failed += 1
                continue

            # Extract category + AMC from MFApi metadata
            meta = api_response.get("meta", {})
            if meta.get("scheme_category"):
                returns["category"] = meta["scheme_category"]
            if meta.get("fund_house"):
                returns["amc"] = meta["fund_house"]
            if meta.get("scheme_type"):
                returns["scheme_type"] = meta["scheme_type"]

            # Update DB
            set_parts = []
            params = {"code": code}
            for key, val in returns.items():
                set_parts.append(f"{key} = :{key}")
                params[key] = val

            if set_parts:
                sql = f"UPDATE fund_cache SET {', '.join(set_parts)} WHERE scheme_code = :code"
                await session.execute(text(sql), params)
                enriched += 1

            if enriched % 25 == 0 and enriched > 0:
                await session.commit()
                print(f"  Progress: {enriched}/{i+1} enriched ({failed} failed) — {name[:40]}")

        await session.commit()
        print(f"\nDone: {enriched} enriched, {failed} failed out of {len(funds)}")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
