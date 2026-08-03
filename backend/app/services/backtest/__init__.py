"""Backtesting infrastructure for the mutual fund scoring engine.

Usage:
    cd backend
    python -m app.services.backtest                    # Full backtest 2020-2025
    python -m app.services.backtest --years 2023 2024  # Specific years
    python -m app.services.backtest --refresh-cache     # Re-fetch NAV data

Architecture:
    data_cache.py   — Fetch & cache historical NAV (SQLite, fetch once)
    simulator.py    — Simulate scoring at any historical date
    reporter.py     — Generate reports, compare algo versions
    __main__.py     — CLI entry point
    universe.py     — Fund universe definition (scheme codes)
"""
