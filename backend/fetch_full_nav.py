"""
Fetch full NAV history (inception to today) from MFAPI for established funds.
Store locally in SQLite for extended backtesting.

Direct plans started Jan 2013 in India — max ~13 years of history.
MFAPI endpoint: https://api.mfapi.in/mf/{scheme_code}
"""
import json
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import datetime

DB_PATH = "backtest_full_history.db"

# Established direct-plan growth funds across categories (10+ years)
# These are the largest, most-tracked funds with full history
FUNDS_TO_FETCH = {
    # Large Cap
    "120503": "Axis Bluechip Fund - Direct Plan - Growth",
    "120505": "HDFC Top 100 Fund - Direct Plan - Growth",
    "120586": "SBI Blue Chip Fund - Direct Plan - Growth",
    "120587": "ICICI Prudential Bluechip Fund - Direct Plan - Growth",
    "118834": "Mirae Asset Large Cap Fund - Direct Plan - Growth",
    "120513": "Kotak Bluechip Fund - Direct Plan - Growth",
    "120540": "Nippon India Large Cap Fund - Direct Plan - Growth",
    "120164": "UTI Nifty 50 Index Fund - Direct Plan - Growth",
    "120716": "Canara Robeco Bluechip Equity Fund - Direct Plan - Growth",
    # Mid Cap
    "120504": "Axis Midcap Fund - Direct Plan - Growth",
    "120514": "Kotak Emerging Equity Fund - Direct Plan - Growth",
    "120543": "Nippon India Growth Fund - Direct Plan - Growth",
    "120506": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth",
    "125497": "Motilal Oswal Midcap Fund - Direct Growth",
    "120588": "SBI Magnum Midcap Fund - Direct Plan - Growth",
    # Small Cap
    "125354": "Quant Small Cap Fund - Direct Plan - Growth",
    "120582": "SBI Small Cap Fund - Direct Plan - Growth",
    "120542": "Nippon India Small Cap Fund - Direct Plan - Growth",
    "118989": "Axis Small Cap Fund - Direct Plan - Growth",
    "125307": "Kotak Small Cap Fund - Direct Plan - Growth",
    # Flexi Cap / Multi Cap
    "122639": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
    "120507": "HDFC Flexi Cap Fund - Direct Plan - Growth",
    "120466": "UTI Flexi Cap Fund - Direct Plan - Growth",
    "118825": "Kotak Flexicap Fund - Direct Plan - Growth",
    "120716": "Canara Robeco Flexi Cap Fund - Direct Plan - Growth",
    # ELSS
    "120508": "HDFC Tax Saver - Direct Plan - Growth",
    "120590": "SBI Magnum Tax Gain Scheme - Direct Plan - Growth",
    "120841": "Quant Tax Plan - Direct Plan - Growth",
    "120168": "Axis Long Term Equity Fund - Direct Plan - Growth",
    "118624": "Mirae Asset Tax Saver Fund - Direct Plan - Growth",
    # Value / Contra
    "120510": "HDFC Capital Builder Value Fund - Direct Plan - Growth",
    "120593": "SBI Contra Fund - Direct Plan - Growth",
    "120546": "Nippon India Value Fund - Direct Plan - Growth",
    # Focused
    "120847": "Quant Focused Fund - Direct Plan - Growth",
    "120509": "HDFC Focused 30 Fund - Direct Plan - Growth",
    "120584": "SBI Focused Equity Fund - Direct Plan - Growth",
    # Index
    "120684": "UTI Nifty Next 50 Index Fund - Direct Plan - Growth",
    "120620": "HDFC Index Fund - NIFTY 50 Plan - Direct Plan",
    "119028": "ICICI Prudential Nifty 50 Index Fund - Direct Plan - Growth",
    # Hybrid
    "120511": "HDFC Balanced Advantage Fund - Direct Plan - Growth",
    "120594": "SBI Equity Hybrid Fund - Direct Plan - Growth",
    "119551": "ICICI Prudential Balanced Advantage Fund - Direct Plan - Growth",
    # Sectoral/Thematic
    "120848": "Quant Infrastructure Fund - Direct Plan - Growth",
    "120545": "Nippon India Pharma Fund - Direct Plan - Growth",
    "120602": "SBI Technology Opportunities Fund - Direct Plan - Growth",
    "120521": "ICICI Prudential Technology Fund - Direct Plan - Growth",
    # Debt (for comparison)
    "120597": "SBI Magnum Gilt Fund - Direct Plan - Growth",
    "119064": "HDFC Short Term Debt Fund - Direct Plan - Growth",
    "120548": "Nippon India Short Term Fund - Direct Plan - Growth",
}


def fetch_nav_history(scheme_code):
    """Fetch full NAV history from MFAPI."""
    url = f"https://api.mfapi.in/mf/{scheme_code}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MFBacktest/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
        
        meta = data.get("meta", {})
        nav_data = data.get("data", [])
        
        # Convert to our format: [{date: "dd-mm-yyyy", nav: float}]
        nav_list = []
        for entry in nav_data:
            try:
                nav_val = float(entry.get("nav", 0))
                date_str = entry.get("date", "")
                if nav_val > 0 and date_str:
                    nav_list.append({"date": date_str, "nav": nav_val})
            except (ValueError, TypeError):
                continue
        
        return {
            "scheme_code": scheme_code,
            "scheme_name": meta.get("scheme_name", ""),
            "scheme_category": meta.get("scheme_category", ""),
            "fund_house": meta.get("fund_house", ""),
            "nav_history": nav_list,
            "nav_count": len(nav_list),
        }
    except Exception as e:
        print(f"  ERROR fetching {scheme_code}: {e}")
        return None


def init_db():
    """Create local SQLite database for full NAV history."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS fund_nav_full (
            scheme_code TEXT PRIMARY KEY,
            scheme_name TEXT,
            category TEXT,
            fund_house TEXT,
            nav_history TEXT,
            nav_count INTEGER,
            oldest_date TEXT,
            newest_date TEXT,
            years_of_data REAL,
            fetched_at TEXT
        )
    """)
    conn.commit()
    return conn


def main():
    conn = init_db()
    
    # Check what we already have
    existing = set()
    for row in conn.execute("SELECT scheme_code FROM fund_nav_full"):
        existing.add(row[0])
    
    to_fetch = {k: v for k, v in FUNDS_TO_FETCH.items() if k not in existing}
    print(f"Already have: {len(existing)} funds")
    print(f"Need to fetch: {len(to_fetch)} funds")
    print()
    
    fetched = 0
    for code, name in to_fetch.items():
        print(f"Fetching {code}: {name[:50]}...")
        result = fetch_nav_history(code)
        
        if result and result["nav_count"] > 0:
            # Find date range
            dates = []
            for n in result["nav_history"]:
                try:
                    d = datetime.strptime(n["date"], "%d-%m-%Y")
                    dates.append(d)
                except:
                    pass
            
            oldest = min(dates).strftime("%Y-%m-%d") if dates else ""
            newest = max(dates).strftime("%Y-%m-%d") if dates else ""
            years = (max(dates) - min(dates)).days / 365.25 if len(dates) >= 2 else 0
            
            conn.execute(
                "INSERT OR REPLACE INTO fund_nav_full VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    code,
                    result["scheme_name"] or name,
                    result["scheme_category"],
                    result["fund_house"],
                    json.dumps(result["nav_history"]),
                    result["nav_count"],
                    oldest,
                    newest,
                    round(years, 1),
                    datetime.now().isoformat(),
                )
            )
            conn.commit()
            fetched += 1
            print(f"  OK: {result['nav_count']} NAV entries, {years:.1f} years ({oldest} to {newest})")
        else:
            print(f"  FAILED or empty")
        
        time.sleep(0.5)  # Rate limit
    
    print(f"\nFetched {fetched} new funds")
    
    # Summary
    print("\n" + "=" * 70)
    print("FULL HISTORY DATABASE SUMMARY")
    print("=" * 70)
    rows = conn.execute(
        "SELECT scheme_name, category, nav_count, years_of_data, oldest_date, newest_date "
        "FROM fund_nav_full ORDER BY years_of_data DESC"
    ).fetchall()
    
    for r in rows:
        print(f"  {r[0][:45]:45s} {r[3]:5.1f}Y  {r[4]} to {r[5]}  ({r[2]} pts)")
    
    total = len(rows)
    yr10 = sum(1 for r in rows if r[3] >= 10)
    yr5 = sum(1 for r in rows if r[3] >= 5)
    print(f"\nTotal: {total} funds | 10Y+: {yr10} | 5Y+: {yr5}")
    
    conn.close()


if __name__ == "__main__":
    main()
