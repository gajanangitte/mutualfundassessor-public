"""CLI entry point for backtesting.

Usage:
    cd backend
    python -m app.services.backtest                     # Full run
    python -m app.services.backtest --years 2023 2024   # Specific years
    python -m app.services.backtest --refresh-cache     # Re-fetch NAV data
    python -m app.services.backtest --version v2.1      # Tag this run
"""
import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from app.services.backtest.universe import BACKTEST_UNIVERSE, BENCHMARK_CODE, BENCHMARK_NAME, DEFAULT_YEARS
from app.services.backtest.data_cache import fetch_nav_history, prefetch_universe, cache_stats
from app.services.backtest.simulator import run_backtest_year, compute_forward_return

logging.basicConfig(level=logging.WARNING)


def main():
    parser = argparse.ArgumentParser(description="Backtest MF scoring algorithm")
    parser.add_argument("--years", nargs="+", type=int, default=DEFAULT_YEARS)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--version", default="current", help="Version tag for this run")
    args = parser.parse_args()

    print("=" * 70)
    print("MUTUAL FUND SCORER — BACKTEST ENGINE")
    print(f"Version: {args.version} | Years: {args.years}")
    print("=" * 70)

    # Step 1: Ensure NAV data is cached
    print("\n📥 Fetching NAV data (cached locally after first run)...")
    stats = cache_stats()
    if stats["cached_funds"] == 0 or args.refresh_cache:
        print("  Fetching from MFApi (this takes ~1 min)...")
        prefetch_universe(BACKTEST_UNIVERSE, force=args.refresh_cache)
        # Also fetch benchmark
        fetch_nav_history(BENCHMARK_CODE, force=args.refresh_cache)
        print(f"  ✓ Benchmark: {BENCHMARK_NAME}")
    else:
        print(f"  Using cache: {stats['cached_funds']} funds cached")

    # Load all NAV data into memory
    nav_cache = {}
    for cat, funds in BACKTEST_UNIVERSE.items():
        for code, name in funds:
            navs = fetch_nav_history(code)
            if navs:
                nav_cache[code] = navs
    benchmark_navs = fetch_nav_history(BENCHMARK_CODE)

    # Import our scorer
    from app.services.analysis.fund_scorer import score_fund

    # Step 2: Run backtest for each year
    all_results = {}
    total_picks = 0
    total_beats = 0
    total_outperformance = []

    for year in args.years:
        print(f"\n{'=' * 70}")
        print(f"📊 BACKTEST: Picks made Jan {year}, measured Dec {year}")
        print(f"{'=' * 70}")

        # Benchmark return for this year
        bench_fwd = compute_forward_return(benchmark_navs, datetime(year, 1, 1), 12)
        bench_str = f"{bench_fwd:+.1f}%" if bench_fwd is not None else "N/A"
        print(f"Nifty 50 benchmark return: {bench_str}")

        year_results = run_backtest_year(year, BACKTEST_UNIVERSE, nav_cache, score_fund)
        all_results[year] = year_results

        year_picks = 0
        year_beats = 0
        year_outperf = []

        for cat, data in sorted(year_results.items()):
            picks = data["picks"]
            cat_avg = data["category_avg_fwd"]
            if not picks:
                continue

            print(f"\n  {cat.upper().replace('_', ' ')}:")
            for p in picks:
                fwd = p["forward_1y"]
                if fwd is not None and cat_avg is not None:
                    beat = fwd > cat_avg
                    icon = "✅" if beat else "❌"
                    outperf = fwd - cat_avg
                    year_picks += 1
                    total_picks += 1
                    if beat:
                        year_beats += 1
                        total_beats += 1
                    year_outperf.append(outperf)
                    total_outperformance.append(outperf)
                    fwd_str = f"{fwd:+.1f}%"
                    avg_str = f"{cat_avg:+.1f}%"
                    print(f"    {icon} {p['name'][:40]:40s} Score:{p['score']:4.1f} → {fwd_str:>7s} (avg:{avg_str}) {outperf:+.1f}%")
                else:
                    print(f"    ⬜ {p['name'][:40]:40s} Score:{p['score']:4.1f} → N/A")

        # Year summary
        if year_picks > 0:
            win_rate = year_beats / year_picks * 100
            avg_out = sum(year_outperf) / len(year_outperf) if year_outperf else 0
            print(f"\n  📈 Year {year} Summary: Win rate {year_beats}/{year_picks} ({win_rate:.0f}%) | Avg outperformance: {avg_out:+.1f}%")

    # Step 3: Overall summary
    print(f"\n{'=' * 70}")
    print("📊 OVERALL BACKTEST RESULTS")
    print(f"{'=' * 70}")

    if total_picks > 0:
        overall_win = total_beats / total_picks * 100
        avg_outperf = sum(total_outperformance) / len(total_outperformance)

        # Per-year breakdown
        for year in args.years:
            yr = all_results.get(year, {})
            yr_fwds = []
            yr_beats_n = 0
            yr_total_n = 0
            for cat, data in yr.items():
                for p in data["picks"]:
                    if p["forward_1y"] is not None and data["category_avg_fwd"] is not None:
                        yr_total_n += 1
                        if p["forward_1y"] > data["category_avg_fwd"]:
                            yr_beats_n += 1
                        yr_fwds.append(p["forward_1y"] - data["category_avg_fwd"])
            if yr_fwds:
                yr_avg = sum(yr_fwds) / len(yr_fwds)
                yr_win = yr_beats_n / yr_total_n * 100 if yr_total_n else 0
                print(f"  {year}: Win {yr_beats_n}/{yr_total_n} ({yr_win:.0f}%) | Outperformance: {yr_avg:+.1f}%")

        print(f"\n  TOTAL: {total_beats}/{total_picks} picks beat category average ({overall_win:.0f}%)")
        print(f"  Average outperformance: {avg_outperf:+.1f}% per pick")
        if total_outperformance:
            print(f"  Best pick outperformance: {max(total_outperformance):+.1f}%")
            print(f"  Worst pick outperformance: {min(total_outperformance):+.1f}%")
    else:
        print("  No picks could be evaluated (insufficient data)")

    # Save results
    output_path = Path(__file__).parent / ".cache" / f"backtest_{args.version}_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
    output_path.parent.mkdir(exist_ok=True)
    with open(output_path, "w") as f:
        json.dump({
            "version": args.version,
            "timestamp": datetime.utcnow().isoformat(),
            "years": args.years,
            "total_picks": total_picks,
            "total_beats": total_beats,
            "win_rate": round(total_beats / total_picks * 100, 1) if total_picks else 0,
            "avg_outperformance": round(avg_outperf, 2) if total_outperformance else 0,
            "results": {str(y): {
                cat: {
                    "picks": data["picks"],
                    "category_avg_fwd": data["category_avg_fwd"],
                }
                for cat, data in yr_data.items()
            } for y, yr_data in all_results.items()},
        }, f, indent=2, default=str)
    print(f"\n  Results saved to: {output_path}")


if __name__ == "__main__":
    main()
