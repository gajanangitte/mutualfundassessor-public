"""
External market signals that go BEYOND NAV-based scoring.

These signals provide macro context that NAV history alone cannot capture:
1. Nifty level — market context (valuation is unavailable without verified EPS)
2. FII/DII flows — institutional money direction
3. Category AUM flows — where is new money going?
4. VIX (India Volatility Index) — fear gauge
5. Yield curve — 10Y vs 1Y GSec spread

All fetched from free public APIs/sources. Cached with TTL.
"""
import asyncio
import logging
import time
from datetime import datetime

logger = logging.getLogger(__name__)

# Simple in-memory cache
_market_signals_cache: dict = {}
_cache_ts: float = 0
CACHE_TTL = 3600  # 1 hour


async def _fetch_json(url: str, headers: dict = None) -> dict | list | None:
    """Fetch JSON from URL using urllib (no extra deps)."""
    import urllib.request
    import json

    try:
        req = urllib.request.Request(url, headers=headers or {"User-Agent": "MFAssessor/1.0"})
        loop = asyncio.get_event_loop()
        def _do():
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode())
        return await loop.run_in_executor(None, _do)
    except Exception as e:
        logger.warning("Failed to fetch %s: %s", url[:60], e)
        return None


async def fetch_nifty_pe() -> dict | None:
    """Fetch the Nifty 50 level without fabricating an earnings multiple."""
    try:
        # Try Yahoo Finance for Nifty 50
        data = await _fetch_json(
            "https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?interval=1d&range=1d",
            {"User-Agent": "Mozilla/5.0"}
        )
        if data and data.get("chart", {}).get("result"):
            result = data["chart"]["result"][0]
            price = result.get("meta", {}).get("regularMarketPrice", 0)
            if price > 0:
                return {
                    "nifty_price": round(price, 2),
                    "approx_pe": None,
                    "valuation": "Unavailable",
                    "valuation_status": "not_estimated",
                    "note": "A verified current earnings denominator is required for P/E.",
                    "source": "Yahoo Finance (index level only)",
                }
    except Exception as e:
        logger.warning("Nifty PE fetch failed: %s", e)
    return None


async def fetch_india_vix() -> dict | None:
    """Fetch India VIX (volatility/fear index).

    VIX > 25 = high fear, VIX < 15 = complacency.
    """
    try:
        data = await _fetch_json(
            "https://query1.finance.yahoo.com/v8/finance/chart/%5EINDIAVIX?interval=1d&range=5d",
            {"User-Agent": "Mozilla/5.0"}
        )
        if data and data.get("chart", {}).get("result"):
            result = data["chart"]["result"][0]
            closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
            valid = [c for c in closes if c is not None]
            if valid:
                current = valid[-1]
                avg_5d = sum(valid) / len(valid)
                return {
                    "vix": round(current, 2),
                    "vix_5d_avg": round(avg_5d, 2),
                    "fear_level": "High Fear" if current > 25 else ("Elevated" if current > 18 else ("Normal" if current > 12 else "Complacent")),
                    "source": "Yahoo Finance",
                }
    except Exception as e:
        logger.warning("VIX fetch failed: %s", e)
    return None


async def fetch_gsec_yield() -> dict | None:
    """Fetch India 10Y Government Bond yield.

    High yield = tight monetary policy = equity headwind.
    Low yield = easy money = equity tailwind.
    """
    try:
        data = await _fetch_json(
            "https://query1.finance.yahoo.com/v8/finance/chart/IN10Y.BM?interval=1d&range=5d",
            {"User-Agent": "Mozilla/5.0"}
        )
        if data and data.get("chart", {}).get("result"):
            result = data["chart"]["result"][0]
            closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
            valid = [c for c in closes if c is not None]
            if valid:
                current = valid[-1]
                return {
                    "yield_10y": round(current, 2),
                    "implication": "Tight (equity headwind)" if current > 7.5 else ("Neutral" if current > 6.5 else "Easy (equity tailwind)"),
                    "source": "Yahoo Finance",
                }
    except Exception as e:
        logger.warning("GSec yield fetch failed: %s", e)
    return None


async def fetch_usd_inr() -> dict | None:
    """Fetch USD/INR exchange rate.

    Weakening rupee = bad for equity (FII selling), good for IT sector.
    """
    try:
        data = await _fetch_json(
            "https://query1.finance.yahoo.com/v8/finance/chart/USDINR=X?interval=1d&range=1mo",
            {"User-Agent": "Mozilla/5.0"}
        )
        if data and data.get("chart", {}).get("result"):
            result = data["chart"]["result"][0]
            closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
            valid = [float(value) for value in closes if value is not None and value > 0]
            if valid:
                price = valid[-1]
                five_day_base = valid[-6] if len(valid) >= 6 else valid[0]
                month_base = valid[0]
                change_5d = (price / five_day_base - 1) * 100
                change_1m = (price / month_base - 1) * 100
                trend = (
                    "Rupee weakening" if change_5d > 0.5
                    else "Rupee strengthening" if change_5d < -0.5
                    else "Stable"
                )
                return {
                    "usd_inr": round(price, 2),
                    "change_5d_pct": round(change_5d, 2),
                    "change_1m_pct": round(change_1m, 2),
                    "trend": trend,
                    "source": "Yahoo Finance",
                }
    except Exception as e:
        logger.warning("USD/INR fetch failed: %s", e)
    return None


async def fetch_fii_dii_flows() -> dict | None:
    """Fetch FII/DII daily trading data from NSE.

    FII net selling + DII net buying = typical correction pattern.
    Sustained FII buying = bullish signal.
    """
    try:
        # NSE provides daily FII/DII data
        data = await _fetch_json(
            "https://www.nseindia.com/api/fiidiiTradeReact",
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json",
                "Referer": "https://www.nseindia.com/",
            }
        )
        if not data or not isinstance(data, list):
            return None

        fii_data = next((d for d in data if "FII" in (d.get("category") or "")), None)
        dii_data = next((d for d in data if d.get("category") == "DII"), None)

        result = {"source": "NSE India", "date": None}

        if fii_data:
            fii_net = float(fii_data.get("netValue", "0").replace(",", ""))
            result["fii_net_cr"] = round(fii_net, 2)
            result["fii_buy_cr"] = round(float(fii_data.get("buyValue", "0").replace(",", "")), 2)
            result["fii_sell_cr"] = round(float(fii_data.get("sellValue", "0").replace(",", "")), 2)
            result["date"] = fii_data.get("date")
            result["fii_stance"] = (
                "Heavy selling" if fii_net < -3000
                else "Selling" if fii_net < -500
                else "Neutral" if abs(fii_net) < 500
                else "Buying" if fii_net < 3000
                else "Heavy buying"
            )

        if dii_data:
            dii_net = float(dii_data.get("netValue", "0").replace(",", ""))
            result["dii_net_cr"] = round(dii_net, 2)
            result["dii_buy_cr"] = round(float(dii_data.get("buyValue", "0").replace(",", "")), 2)
            result["dii_sell_cr"] = round(float(dii_data.get("sellValue", "0").replace(",", "")), 2)
            result["dii_stance"] = (
                "Heavy selling" if dii_net < -3000
                else "Selling" if dii_net < -500
                else "Neutral" if abs(dii_net) < 500
                else "Buying" if dii_net < 3000
                else "Heavy buying"
            )

        # Composite flow signal
        fii_net = result.get("fii_net_cr", 0)
        dii_net = result.get("dii_net_cr", 0)
        if fii_net < -2000 and dii_net > 2000:
            result["flow_signal"] = "ROTATION — FIIs exiting, DIIs absorbing (correction pattern)"
        elif fii_net > 2000 and dii_net > 0:
            result["flow_signal"] = "BULLISH — both FII and DII buying"
        elif fii_net < -3000:
            result["flow_signal"] = "BEARISH — heavy FII selling"
        elif fii_net > 3000:
            result["flow_signal"] = "STRONG BULL — heavy FII buying"
        else:
            result["flow_signal"] = "Mixed — no clear institutional direction"

        return result
    except Exception as e:
        logger.warning("FII/DII fetch failed: %s", e)
    return None


async def fetch_category_aum_flows() -> dict | None:
    """Check category AUM-page availability without claiming to measure flows."""
    try:
        # MoneyControl category-wise returns page has AUM data
        import urllib.request

        url = "https://www.moneycontrol.com/mutual-funds/performance-tracker/returns/large-cap-fund.html"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})

        loop = asyncio.get_event_loop()
        def _fetch():
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read().decode("utf-8", errors="ignore")

        html = await loop.run_in_executor(None, _fetch)

        # Extract total AUM from page (simplified parsing)
        # MoneyControl shows category AUM totals
        import re
        aum_matches = re.findall(r'([\d,]+(?:\.\d+)?)\s*(?:Cr|crore)', html, re.IGNORECASE)
        fund_count_match = re.findall(r'(\d+)\s+(?:funds?|schemes?)', html, re.IGNORECASE)

        return {
            "source": "MoneyControl (indicative)",
            "note": "Page availability only; this is not a category flow time series.",
            "aum_samples_found": len(aum_matches),
            "fund_count_refs": len(fund_count_match),
            "status": "source_page_reachable" if aum_matches else "parse_failed",
            "is_flow_signal": False,
        }
    except Exception as e:
        logger.warning("Category AUM fetch failed: %s", e)
    return None


async def fetch_cost_analysis() -> dict | None:
    """Aggregate expense-ratio context without treating cost as turnover."""
    try:
        import sqlite3

        # Use local DB to compute turnover insights
        db_paths = ["mf_assessor_prod_copy.db", "instance/mf_assessor.db"]
        conn = None
        for p in db_paths:
            try:
                conn = sqlite3.connect(p)
                conn.execute("SELECT 1 FROM fund_cache LIMIT 1")
                break
            except Exception:
                conn = None

        if not conn:
            return None

        # Expense ratios measure cost, not portfolio turnover.
        rows = conn.execute("""
            SELECT category,
                   AVG(expense_ratio) as avg_er,
                   COUNT(*) as n_funds,
                   AVG(aum_cr) as avg_aum
            FROM fund_cache
            WHERE expense_ratio IS NOT NULL
            AND (fund_status IS NULL OR fund_status = 'active')
            GROUP BY category
            HAVING COUNT(*) >= 5
            ORDER BY AVG(expense_ratio) DESC
        """).fetchall()
        conn.close()

        if not rows:
            return None

        categories = []
        for r in rows[:15]:
            categories.append({
                "category": r[0][:30] if r[0] else "Unknown",
                "avg_er_pct": round(r[1], 2),
                "n_funds": r[2],
                "avg_aum_cr": round(r[3], 0) if r[3] else None,
                "cost_level": "High" if r[1] > 1.5 else ("Medium" if r[1] > 0.8 else "Low"),
            })

        overall_avg_er = sum(r[1] for r in rows) / len(rows)
        return {
            "overall_avg_er": round(overall_avg_er, 2),
            "cost_trend": "Expensive" if overall_avg_er > 1.2 else ("Moderate" if overall_avg_er > 0.7 else "Cheap"),
            "by_category": categories,
            "source": "MoneyControl scraped data",
            "insight": (
                "Active equity funds average {:.2f}% ER. "
                "Index/passive funds offer the same market exposure at 0.1-0.3%. "
                "Consider index funds for core allocation."
            ).format(overall_avg_er),
        }
    except Exception as e:
        logger.warning("Cost analysis failed: %s", e)
    return None


async def fetch_portfolio_turnover_signal() -> dict | None:
    """Backward-compatible alias for callers that used the old function name."""
    return await fetch_cost_analysis()


def _derive_market_regime(signals: dict) -> dict:
    """Derive a coverage-aware stress state without filling missing inputs."""
    pe = (signals.get("nifty_pe") or {}).get("approx_pe")
    vix = (signals.get("india_vix") or {}).get("vix")
    yield_10y = (signals.get("gsec_yield") or {}).get("yield_10y")
    usd_change = (signals.get("usd_inr") or {}).get("change_5d_pct")
    fii_net = (signals.get("fii_dii_flows") or {}).get("fii_net_cr")
    fii_stance = (signals.get("fii_dii_flows") or {}).get("fii_stance", "Unavailable")

    inputs = {
        "verified_nifty_pe": pe,
        "india_vix": vix,
        "gsec_10y_yield": yield_10y,
        "usd_inr_5d_change": usd_change,
        "fii_net_flow": fii_net,
    }
    available = {name: value for name, value in inputs.items() if value is not None}
    available_count = len(available)

    if available_count < 2:
        return {
            "regime": "INSUFFICIENT DATA",
            "risk_level": "Unknown",
            "equity_stance": "No environment conclusion is available.",
            "confidence": "Insufficient",
            "available_signal_count": available_count,
            "expected_signal_count": len(inputs),
            "inputs": inputs,
            "is_predictive": False,
            "method": "transparent_threshold_context",
            "fii_stance": fii_stance,
        }

    stress_points = 0
    reasons = []
    if vix is not None:
        if vix >= 25:
            stress_points += 2
            reasons.append("India VIX is above 25")
        elif vix >= 18:
            stress_points += 1
            reasons.append("India VIX is elevated")
    if fii_net is not None:
        if fii_net <= -3000:
            stress_points += 2
            reasons.append("daily FII selling exceeds Rs3,000 crore")
        elif fii_net <= -1000:
            stress_points += 1
            reasons.append("daily FII flows are negative")
    if yield_10y is not None and yield_10y >= 7.5:
        stress_points += 1
        reasons.append("10Y yield is at least 7.5%")
    if usd_change is not None:
        if usd_change >= 1.5:
            stress_points += 2
            reasons.append("INR weakened at least 1.5% over five sessions")
        elif usd_change >= 0.5:
            stress_points += 1
            reasons.append("INR weakened over five sessions")
    if pe is not None and pe >= 25:
        stress_points += 1
        reasons.append("verified Nifty P/E is above 25")

    if stress_points >= 4:
        regime = "ELEVATED STRESS"
        risk_level = "High"
        stance = "Near-term market risk indicators are elevated; review scenario exposure."
    elif stress_points >= 2:
        regime = "CAUTION"
        risk_level = "Medium"
        stance = "Some near-term risk indicators are elevated; avoid treating them as a return forecast."
    else:
        regime = "STABLE SIGNALS"
        risk_level = "Low"
        stance = "Available indicators are not showing broad stress; this is not a bullish forecast."

    confidence = "High" if available_count >= 4 else "Medium" if available_count == 3 else "Low"
    return {
        "regime": regime,
        "risk_level": risk_level,
        "equity_stance": stance,
        "confidence": confidence,
        "available_signal_count": available_count,
        "expected_signal_count": len(inputs),
        "inputs": inputs,
        "reasons": reasons,
        "is_predictive": False,
        "method": "transparent_threshold_context",
        "fii_stance": fii_stance,
    }


async def get_all_market_signals() -> dict:
    """Fetch all market signals, cached for 1 hour."""
    global _market_signals_cache, _cache_ts

    if time.time() - _cache_ts < CACHE_TTL and _market_signals_cache:
        return _market_signals_cache

    # Fetch all in parallel
    results = await asyncio.gather(
        fetch_nifty_pe(),
        fetch_india_vix(),
        fetch_gsec_yield(),
        fetch_usd_inr(),
        fetch_fii_dii_flows(),
        fetch_category_aum_flows(),
        fetch_cost_analysis(),
        return_exceptions=True,
    )

    signals = {
        "nifty_pe": results[0] if isinstance(results[0], dict) else None,
        "india_vix": results[1] if isinstance(results[1], dict) else None,
        "gsec_yield": results[2] if isinstance(results[2], dict) else None,
        "usd_inr": results[3] if isinstance(results[3], dict) else None,
        "fii_dii_flows": results[4] if isinstance(results[4], dict) else None,
        "category_aum": results[5] if isinstance(results[5], dict) else None,
        "cost_analysis": results[6] if isinstance(results[6], dict) else None,
        "fetched_at": datetime.now().isoformat(),
    }

    signals["market_regime"] = _derive_market_regime(signals)

    _market_signals_cache = signals
    _cache_ts = time.time()
    return signals


def get_market_context_for_scoring() -> dict:
    """Synchronous version for use in score_fund().

    Returns cached signals if available, empty dict if not.
    Used to provide market context to the scoring engine.
    """
    if _market_signals_cache and time.time() - _cache_ts < CACHE_TTL:
        return _market_signals_cache
    return {}
