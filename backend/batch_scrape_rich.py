"""
Batch scrape rich data (holdings, AUM, ER, sector allocation) for all active funds.
Uses MoneyControl scraper with rate limiting.
Stores results back into the local prod copy DB.

Run: py -3 batch_scrape_rich.py
"""
import asyncio
import json
import logging
import sqlite3
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

DB_PATH = "mf_assessor_prod_copy.db"
MAX_CONCURRENT = 3
DELAY_BETWEEN = 1.5  # seconds between requests


async def scrape_fund(scraper, scheme_name, scheme_code):
    """Scrape a single fund from MoneyControl."""
    try:
        # Search by name — MC doesn't use AMFI scheme codes
        result = await scraper.scrape_fund_details(scheme_name)
        if not result:
            return None

        # Check if we got useful data
        has_data = (
            result.get("aum_cr") or
            result.get("expense_ratio") or
            result.get("top_holdings") or
            result.get("fund_manager")
        )
        if not has_data:
            return None

        return result
    except Exception as e:
        logger.warning("Failed to scrape %s: %s", scheme_name[:40], e)
        return None


async def main():
    from app.services.data_sources.moneycontrol_scraper import MoneyControlScraper

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get all active funds that DON'T have rich data yet
    rows = conn.execute("""
        SELECT scheme_code, scheme_name, category,
               aum_cr, expense_ratio, top_holdings, fund_manager
        FROM fund_cache
        WHERE (fund_status IS NULL OR fund_status = 'active')
        AND (top_holdings IS NULL OR top_holdings = '')
        ORDER BY scheme_name
    """).fetchall()

    total = len(rows)
    already_have = conn.execute("""
        SELECT COUNT(*) FROM fund_cache
        WHERE (fund_status IS NULL OR fund_status = 'active')
        AND top_holdings IS NOT NULL AND top_holdings != ''
    """).fetchone()[0]

    print(f"Active funds: {total + already_have}")
    print(f"Already have rich data: {already_have}")
    print(f"Need to scrape: {total}")
    print()

    if total == 0:
        print("Nothing to scrape!")
        conn.close()
        return

    scraper = MoneyControlScraper()
    scraped = 0
    failed = 0
    skipped = 0

    # Process in batches
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)

    async def process_one(row):
        nonlocal scraped, failed, skipped
        async with semaphore:
            name = row["scheme_name"]
            code = row["scheme_code"]

            # Skip non-direct plans (regular plans duplicate data)
            name_lower = name.lower()
            if "regular" in name_lower or "idcw" in name_lower or "dividend" in name_lower:
                skipped += 1
                return

            result = await scrape_fund(scraper, name, code)
            await asyncio.sleep(DELAY_BETWEEN)

            if result:
                # Update DB
                updates = []
                params = []
                for db_col, result_key in [
                    ("aum_cr", "aum_cr"),
                    ("expense_ratio", "expense_ratio"),
                    ("fund_manager", "fund_manager"),
                    ("fund_manager_tenure_years", "fund_manager_tenure"),
                    ("portfolio_turnover", "portfolio_turnover"),
                    ("exit_load", "exit_load"),
                ]:
                    val = result.get(result_key)
                    if val is not None:
                        updates.append(f"{db_col} = ?")
                        params.append(val)

                # JSON fields
                for db_col, result_key in [
                    ("top_holdings", "top_holdings"),
                    ("sector_allocation", "sector_allocation"),
                ]:
                    val = result.get(result_key)
                    if val:
                        updates.append(f"{db_col} = ?")
                        params.append(json.dumps(val) if not isinstance(val, str) else val)

                # Risk metrics
                risk = result.get("risk_metrics", {})
                if isinstance(risk, dict):
                    for db_col, risk_key in [
                        ("sharpe_ratio", "sharpe_ratio"),
                        ("sortino_ratio", "sortino_ratio"),
                        ("std_deviation", "std_deviation"),
                        ("beta", "beta"),
                        ("alpha", "alpha"),
                    ]:
                        val = risk.get(risk_key)
                        if val is not None:
                            updates.append(f"{db_col} = ?")
                            params.append(val)

                # Rating
                rating = result.get("rating")
                if rating is not None:
                    updates.append("rating_moneycontrol = ?")
                    params.append(rating)

                if updates:
                    params.append(code)
                    conn.execute(
                        f"UPDATE fund_cache SET {', '.join(updates)} WHERE scheme_code = ?",
                        params,
                    )
                    conn.commit()
                    scraped += 1
                    if scraped % 10 == 0:
                        logger.info(f"Progress: {scraped} scraped, {failed} failed, {skipped} skipped / {total}")
                else:
                    failed += 1
            else:
                failed += 1

    # Process all — batch of 20 at a time for progress reporting
    batch_size = 20
    for i in range(0, total, batch_size):
        batch = rows[i:i + batch_size]
        tasks = [process_one(row) for row in batch]
        await asyncio.gather(*tasks, return_exceptions=True)
        pct = min(100, (i + batch_size) / total * 100)
        logger.info(f"Batch {i//batch_size + 1}: {pct:.0f}% done ({scraped} scraped, {failed} failed)")

    print(f"\n{'=' * 60}")
    print(f"SCRAPING COMPLETE")
    print(f"{'=' * 60}")
    print(f"  Total attempted: {total}")
    print(f"  Scraped OK: {scraped}")
    print(f"  Failed: {failed}")
    print(f"  Skipped (regular/idcw): {skipped}")

    # Show coverage after scraping
    coverage = conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN top_holdings IS NOT NULL AND top_holdings != '' THEN 1 ELSE 0 END) as has_holdings,
            SUM(CASE WHEN aum_cr IS NOT NULL THEN 1 ELSE 0 END) as has_aum,
            SUM(CASE WHEN expense_ratio IS NOT NULL THEN 1 ELSE 0 END) as has_er,
            SUM(CASE WHEN fund_manager IS NOT NULL THEN 1 ELSE 0 END) as has_mgr
        FROM fund_cache
        WHERE fund_status IS NULL OR fund_status = 'active'
    """).fetchone()

    print(f"\n  COVERAGE AFTER SCRAPING:")
    print(f"    Holdings: {coverage['has_holdings']}/{coverage['total']}")
    print(f"    AUM:      {coverage['has_aum']}/{coverage['total']}")
    print(f"    ER:       {coverage['has_er']}/{coverage['total']}")
    print(f"    Manager:  {coverage['has_mgr']}/{coverage['total']}")

    conn.close()


if __name__ == "__main__":
    asyncio.run(main())
