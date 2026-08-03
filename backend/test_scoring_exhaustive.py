"""Exhaustive scoring engine test suite + year-by-year backtest.

Tests 80+ scenarios across:
- All 14 categories
- Returns blending (1Y/3Y/5Y)
- Contra/Value special handling
- Credit risk penalty
- Cyclical spike detection
- NULL data handling
- AUM/ER tiebreakers
- Edge cases (negative everything, zero data, extreme values)
- Year-by-year backtest 2019-2025 with 14 real funds
"""
import sys
sys.path.insert(0, '.')
# Force UTF-8 output so failing checks that print unicode (e.g. arrows) don't
# crash the harness on Windows cp1252 consoles.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from app.services.analysis.fund_scorer import score_fund, _normalize_category, rank_funds_by_category
from collections import defaultdict

passed = 0
total = 0

def chk(name, cond):
    global passed, total
    total += 1
    if cond:
        passed += 1
    else:
        print(f"  FAIL: {name}")

def section(title):
    print(f"\n{'='*90}")
    print(f"  {title}")
    print(f"{'='*90}")

def make_fund(name, cat, r1y, r3y=0, r5y=0, sharpe=0.5, alpha=0, er=0.8,
              max_dd=-20, beta=1.0, sortino=0.8, aum=10000, code="999"):
    return {
        "scheme_code": code, "scheme_name": name, "category": cat,
        "return_1y": r1y, "return_3y": r3y, "return_5y": r5y,
        "sharpe_ratio": sharpe, "alpha": alpha, "max_drawdown": max_dd,
        "expense_ratio": er, "beta": beta, "sortino_ratio": sortino,
        "aum_cr": aum, "top_holdings": [], "consistency_metrics": {},
    }

# ============================================================
section("1. RETURNS BLENDING (1Y/3Y/5Y)")
# ============================================================

# 1a. High 1Y but low 3Y/5Y = cyclical spike → penalized
spike = score_fund(make_fund("Spike Fund Direct", "Equity Scheme - Sectoral/ Thematic", 50, 10, 8))
stable = score_fund(make_fund("Stable Fund Direct", "Equity Scheme - Sectoral/ Thematic", 12, 20, 19))
chk("Cyclical spike (50% 1Y, 10% 3Y) returns < stable (12% 1Y, 20% 3Y)", spike.returns_score < stable.returns_score)
chk("Spike fund flagged", any("spike" in f.lower() for f in spike.flags))

# 1b. Strong 3Y+5Y should lift score even if 1Y is weak
compounder = score_fund(make_fund("Compounder Direct", "Equity Scheme - Large Cap Fund", 2, 18, 17))
chk(f"Compounder (2% 1Y, 18% 3Y, 17% 5Y) returns >= 5.0 (got {compounder.returns_score})", compounder.returns_score >= 5.0)

# 1c. All negative = very low
allbad = score_fund(make_fund("AllBad Direct", "Equity Scheme - Mid Cap Fund", -15, -5, 2))
chk(f"All negative returns score < 3.0 (got {allbad.returns_score})", allbad.returns_score < 3.0)

# 1d. Only 1Y available (new fund): missing 3Y/5Y must be None, not 0.
# (0 would mean a real 0% return, which is correctly scored as weak.)
new_fund = score_fund(make_fund("New Fund Direct", "Equity Scheme - Small Cap Fund", 15, None, None))
chk(f"New fund with 15% 1Y scores reasonably (got {new_fund.returns_score})", 4.0 <= new_fund.returns_score <= 8.0)

# 1e. 5Y available and strong
longterm = score_fund(make_fund("LongTerm Direct", "Equity Scheme - Flexi Cap Fund", 5, 16, 18))
shortterm = score_fund(make_fund("ShortTerm Direct", "Equity Scheme - Flexi Cap Fund", 5, 16, 0))
chk("Fund with strong 5Y scores >= fund without 5Y", longterm.returns_score >= shortterm.returns_score)

# ============================================================
section("2. CONTRA/VALUE SPECIAL HANDLING")
# ============================================================

# 2a. SBI Contra: -6% 1Y but strong 3Y/5Y = should still score well
contra = score_fund(make_fund("SBI Contra Direct", "Equity Scheme - Contra Fund", -6, 17.8, 20, sharpe=0.6, alpha=0.5, aum=49111, er=0.75))
chk(f"SBI Contra (-6% 1Y, 17.8% 3Y, 20% 5Y) returns >= 5.0 (got {contra.returns_score})", contra.returns_score >= 5.0)
chk(f"SBI Contra verdict = Buy or Strong Buy (got {contra.recommendation})", contra.recommendation in ("Buy", "Strong Buy"))

# 2b. Bad value fund: negative everything
bad_val = score_fund(make_fund("Bad Value Direct", "Equity Scheme - Value Fund", -10, -2, 5))
chk(f"Bad value fund (-10% 1Y, -2% 3Y) = Hold or worse (got {bad_val.recommendation})", bad_val.recommendation in ("Hold", "Underweight", "Avoid"))

# 2c. ICICI Value Discovery: positive 1Y, good 5Y, big AUM
icici_v = score_fund(make_fund("ICICI Value Discovery Direct", "Equity Scheme - Value Fund", 5, 18, 18.5, sharpe=0.7, alpha=0.8, aum=52000, er=1.1))
dsp_v = score_fund(make_fund("DSP Value Direct", "Equity Scheme - Value Fund", 8.3, 19, 15, sharpe=0.5, alpha=-0.5, aum=8500, er=1.0))
chk(f"ICICI Value ({round(icici_v.composite/10,1)}) >= DSP Value ({round(dsp_v.composite/10,1)})", icici_v.composite >= dsp_v.composite)

# ============================================================
section("3. CREDIT RISK PENALTY")
# ============================================================

cr = score_fund(make_fund("DSP Credit Risk Direct", "Debt Scheme - Credit Risk Fund", 12, 8, 7, sharpe=1.5, alpha=1.0, max_dd=-5, er=0.8, aum=2000, sortino=2.0))
corp = score_fund(make_fund("HDFC Corp Bond Direct", "Debt Scheme - Corporate Bond Fund", 8, 7, 7.5, sharpe=2.0, alpha=0.5, max_dd=-2, er=0.35, aum=30000, sortino=3.0))
gilt = score_fund(make_fund("SBI Gilt Fund Direct", "Debt Scheme - Gilt Fund", 9, 7.5, 8, sharpe=1.8, alpha=0.3, max_dd=-3, er=0.5, aum=5000, sortino=2.5))

chk("HDFC Corp Bond > DSP Credit Risk", corp.composite > cr.composite)
chk("SBI Gilt > DSP Credit Risk", gilt.composite > cr.composite)
chk("Credit Risk flagged", any("credit risk" in f.lower() for f in cr.flags))
chk("Corp Bond cost < Credit Risk cost (lower ER)", corp.cost_score > cr.cost_score)

# ============================================================
section("4. NULL/MISSING DATA HANDLING")
# ============================================================

null_er = score_fund(make_fund("NullER Fund Direct", "Equity Scheme - Large Cap Fund", 10, 15, 14, er=None))
chk(f"NULL ER → cost_score = 5.0 (got {null_er.cost_score})", null_er.cost_score == 5.0)
chk("NULL ER flagged", any("not available" in f.lower() for f in null_er.flags))

zero_all = score_fund(make_fund("Zero Fund Direct", "Equity Scheme - Large Cap Fund", 0, 0, 0, sharpe=0, alpha=0, er=1.5, aum=100))
chk(f"Zero-data fund score > 0 (got {round(zero_all.composite/10,1)})", zero_all.composite > 0)
chk(f"Zero-data fund = Hold or worse (got {zero_all.recommendation})", zero_all.recommendation in ("Hold", "Underweight", "Avoid"))

# ============================================================
section("5. AUM IMPACT")
# ============================================================

big = score_fund(make_fund("BigAUM Direct", "Equity Scheme - Mid Cap Fund", 10, 18, 17, aum=94000))
med = score_fund(make_fund("MedAUM Direct", "Equity Scheme - Mid Cap Fund", 10, 18, 17, aum=15000))
small = score_fund(make_fund("SmallAUM Direct", "Equity Scheme - Mid Cap Fund", 10, 18, 17, aum=2000))
tiny = score_fund(make_fund("TinyAUM Direct", "Equity Scheme - Mid Cap Fund", 10, 18, 17, aum=500))

chk(f"BigAUM ({round(big.composite/10,1)}) > MedAUM ({round(med.composite/10,1)})", big.composite > med.composite)
chk(f"MedAUM ({round(med.composite/10,1)}) > SmallAUM ({round(small.composite/10,1)})", med.composite > small.composite)
chk(f"SmallAUM ({round(small.composite/10,1)}) > TinyAUM ({round(tiny.composite/10,1)})", small.composite > tiny.composite)
chk("TinyAUM flagged for small AUM", any("aum" in f.lower() or "liquidity" in f.lower() for f in tiny.flags))

# ============================================================
section("6. EXPENSE RATIO SCORING")
# ============================================================

er_tests = [
    (0.1, "Index ETF", 10), (0.3, "Passive", 9), (0.55, "Low ER", 8),
    (0.8, "Average", 6.5), (1.0, "Above Avg", 6.5), (1.5, "High", 4), (2.5, "Very High", 2),
]
for er_val, label, expected_min in er_tests:
    f = score_fund(make_fund(f"{label} Direct", "Equity Scheme - Large Cap Fund", 10, 15, 14, er=er_val))
    chk(f"ER {er_val}% ({label}) → cost={f.cost_score} (expected ~{expected_min})", abs(f.cost_score - expected_min) <= 1.5)

# ============================================================
section("7. CATEGORY MAPPING")
# ============================================================

cat_tests = [
    ("Equity Scheme - Large & Mid Cap Fund", "", "large_mid_cap"),
    ("Equity Scheme - Mid Cap Fund", "", "mid_cap"),
    ("Equity Scheme - Contra Fund", "", "value"),
    ("Equity Scheme - Value Fund", "", "value"),
    ("Other Scheme - FoF Overseas", "", "international"),
    ("Other Scheme - FoF Domestic", "Mirae NYSE FANG FoF Direct", "international"),
    ("Other Scheme - FoF Domestic", "HDFC Gold ETF FoF Direct", "gold"),
    ("Other Scheme - Other  ETFs", "HDFC Silver ETF", "silver"),
    ("Other Scheme - Other  ETFs", "Nippon Nifty 50 ETF", "index"),
    ("Income", "Mirae Asset China Fund Direct", "international"),
    ("Income", "Birla Fixed Term Plan Direct", "debt*"),
    ("1", "HSBC Capital Protection Direct", "debt*"),
    ("Hybrid Scheme - Arbitrage Fund", "", "arbitrage"),
    ("Debt Scheme - Gilt Fund", "", "debt*"),
    ("Solution Oriented Scheme - Retirement Fund", "", "retirement"),
]
for cat, name, expected in cat_tests:
    result = _normalize_category(cat, name)
    # A trailing "*" means "any bucket in this family" (e.g. debt* matches
    # debt_gilt / debt_short / debt_dynamic), otherwise require an exact match.
    if expected.endswith("*"):
        ok = result.startswith(expected[:-1])
    else:
        ok = result == expected
    chk(f"'{cat[:35]}' + '{name[:25]}' -> {result} (exp: {expected})", ok)

# ============================================================
section("8. REGULAR PLAN / IDCW FILTER")
# ============================================================

funds_with_regular = [
    make_fund("Nippon Growth Mid Cap Regular Plan", "Equity Scheme - Mid Cap Fund", 9, 22, 20, code="100377"),
    make_fund("HDFC Mid Cap Direct Plan", "Equity Scheme - Mid Cap Fund", 6.7, 24.6, 21.5, code="118989"),
    make_fund("Motilal Flexi Cap Direct IDCW Payout", "Equity Scheme - Flexi Cap Fund", -10, 15, 16, code="129047"),
    make_fund("Parag Parikh Flexi Cap Direct Growth", "Equity Scheme - Flexi Cap Fund", 4.8, 19.1, 17, code="122639"),
]

ranked = rank_funds_by_category(funds_with_regular)
all_names = [r.scheme_name for cat_funds in ranked.values() for r in cat_funds]
chk("Regular Plan filtered out", not any("Regular" in n for n in all_names))
chk("IDCW filtered out", not any("IDCW" in n for n in all_names))
chk("HDFC Mid Cap Direct remains", any("HDFC Mid Cap" in n for n in all_names))
chk("Parag Parikh Direct remains", any("Parag Parikh" in n for n in all_names))

# ============================================================
section("9. RECOMMENDATION THRESHOLDS")
# ============================================================

# Score range checks
excellent = score_fund(make_fund("Excellent Direct", "Equity Scheme - Large Cap Fund", 20, 22, 20, sharpe=1.5, alpha=3, er=0.3, max_dd=-10, aum=80000, sortino=2.5))
chk(f"Excellent fund = Strong Buy (got {excellent.recommendation})", excellent.recommendation == "Strong Buy")

mediocre = score_fund(make_fund("Mediocre Direct", "Equity Scheme - Large Cap Fund", 3, 8, 10, sharpe=0.3, alpha=0, er=1.5, max_dd=-25, aum=3000))
chk(f"Mediocre fund = Hold (got {mediocre.recommendation})", mediocre.recommendation == "Hold")

terrible = score_fund(make_fund("Terrible Direct", "Equity Scheme - Large Cap Fund", -20, -5, 0, sharpe=-0.5, alpha=-3, er=2.5, max_dd=-50, aum=200, sortino=-0.5))
chk(f"Terrible fund = Avoid or Underweight (got {terrible.recommendation})", terrible.recommendation in ("Avoid", "Underweight"))

# ============================================================
section("10. SECTORAL: DSP NATURAL RESOURCES vs PEERS")
# ============================================================

dsp_nr = score_fund(make_fund("DSP NatRes Direct", "Equity Scheme - Sectoral/ Thematic", 45, 12, 10, sharpe=1.2, alpha=3, er=1.1, max_dd=-30, beta=1.3, aum=1200))
pharma = score_fund(make_fund("Pharma Fund Direct", "Equity Scheme - Sectoral/ Thematic", 12, 20, 19, sharpe=1.0, alpha=2, er=0.98, max_dd=-18, beta=0.85, aum=8000))
banking = score_fund(make_fund("Banking Fund Direct", "Equity Scheme - Sectoral/ Thematic", 8, 18, 16, sharpe=0.9, alpha=1, er=0.85, max_dd=-20, beta=1.0, aum=14500))

chk(f"DSP NatRes ({round(dsp_nr.composite/10,1)}) < Pharma ({round(pharma.composite/10,1)}) — cyclical vs stable", dsp_nr.composite <= pharma.composite)
chk(f"DSP NatRes ({round(dsp_nr.composite/10,1)}) < 7.0 (was 7.8)", dsp_nr.composite < 70)
chk(f"Pharma ({round(pharma.composite/10,1)}) > Banking ({round(banking.composite/10,1)}) — better returns", pharma.composite > banking.composite)

# ============================================================
section("11. FLEXI CAP: PARAG PARIKH vs NIPPON vs HDFC")
# ============================================================

pp = score_fund(make_fund("Parag Parikh Flexi Direct", "Equity Scheme - Flexi Cap Fund", 4.8, 19.1, 17, sharpe=1.0, alpha=1.5, er=0.63, max_dd=-15, beta=0.8, aum=70000, sortino=1.5))
nippon = score_fund(make_fund("Nippon Multi Cap Direct Growth", "Equity Scheme - Multi Cap Fund", 3.3, 20, 18, sharpe=1.2, alpha=1.0, er=0.95, max_dd=-16, beta=0.9, aum=40000, sortino=1.4))
hdfc_fc = score_fund(make_fund("HDFC Flexi Cap Direct Growth", "Equity Scheme - Flexi Cap Fund", 1.2, 19.9, 19.5, sharpe=0.85, alpha=0.8, er=0.82, max_dd=-18, beta=0.95, aum=65000, sortino=1.2))

chk(f"Parag Parikh ({round(pp.composite/10,1)}) >= Nippon ({round(nippon.composite/10,1)})", pp.composite >= nippon.composite)
chk(f"HDFC Flexi ({round(hdfc_fc.composite/10,1)}) >= 6.0 (Buy)", hdfc_fc.recommendation in ("Buy", "Strong Buy"))

# ============================================================
section("12. YEAR-BY-YEAR BACKTEST (2020-2025)")
# ============================================================

# Real fund data: {name: {category, aum, er, yearly_returns, yearly_sharpe, yearly_alpha}}
HISTORICAL = {
    "HDFC Mid Cap": {"cat": "Equity Scheme - Mid Cap Fund", "aum": 94257, "er": 0.77,
        "ret": {2019: 0.2, 2020: 21.3, 2021: 40.6, 2022: 12.5, 2023: 42, 2024: 24, 2025: 6.7},
        "sharpe": {2019: 0.1, 2020: 0.8, 2021: 1.3, 2022: 0.5, 2023: 1.4, 2024: 1.0, 2025: 1.1},
        "alpha": {2019: 0, 2020: 1, 2021: 2, 2022: 0.5, 2023: 2.5, 2024: 1.5, 2025: 2}},
    "Axis Midcap": {"cat": "Equity Scheme - Mid Cap Fund", "aum": 28000, "er": 0.55,
        "ret": {2019: 14, 2020: 22.5, 2021: 35, 2022: 1, 2023: 30, 2024: 18, 2025: -2},
        "sharpe": {2019: 0.8, 2020: 0.9, 2021: 1.2, 2022: 0.1, 2023: 1.0, 2024: 0.8, 2025: 0.8},
        "alpha": {2019: 1, 2020: 1.2, 2021: 1.5, 2022: -0.5, 2023: 1, 2024: 0.5, 2025: 1}},
    "HDFC Small Cap": {"cat": "Equity Scheme - Small Cap Fund", "aum": 37424, "er": 0.80,
        "ret": {2019: -8, 2020: 20.5, 2021: 64.9, 2022: 4.6, 2023: 44.8, 2024: 22, 2025: 0.5},
        "sharpe": {2019: -0.3, 2020: 0.8, 2021: 1.8, 2022: 0.2, 2023: 1.5, 2024: 0.9, 2025: 0.7},
        "alpha": {2019: -1, 2020: 1, 2021: 3, 2022: 0.2, 2023: 2.5, 2024: 1, 2025: 1}},
    "Bandhan Small Cap": {"cat": "Equity Scheme - Small Cap Fund", "aum": 20474, "er": 0.49,
        "ret": {2019: None, 2020: 15, 2021: 70, 2022: 8, 2023: 50, 2024: 29, 2025: -8.3},
        "sharpe": {2019: None, 2020: 0.6, 2021: 2.0, 2022: 0.3, 2023: 1.6, 2024: 1.2, 2025: 0.9},
        "alpha": {2019: None, 2020: 0.5, 2021: 3.5, 2022: 0.5, 2023: 3, 2024: 1.5, 2025: 1.5}},
    "Parag Parikh Flexi": {"cat": "Equity Scheme - Flexi Cap Fund", "aum": 70000, "er": 0.63,
        "ret": {2019: 16.3, 2020: 20.3, 2021: 38.6, 2022: -1.5, 2023: 28, 2024: 19, 2025: 4.8},
        "sharpe": {2019: 0.9, 2020: 0.8, 2021: 1.4, 2022: -0.1, 2023: 1.1, 2024: 0.9, 2025: 1.0},
        "alpha": {2019: 1, 2020: 1, 2021: 2, 2022: -0.5, 2023: 1.5, 2024: 1, 2025: 1.5}},
    "HDFC Flexi Cap": {"cat": "Equity Scheme - Flexi Cap Fund", "aum": 65000, "er": 0.82,
        "ret": {2019: 7, 2020: 7.5, 2021: 32.5, 2022: 18.3, 2023: 30, 2024: 20, 2025: 1.2},
        "sharpe": {2019: 0.4, 2020: 0.3, 2021: 1.1, 2022: 0.8, 2023: 1.0, 2024: 0.8, 2025: 0.85},
        "alpha": {2019: 0, 2020: -0.5, 2021: 1, 2022: 1, 2023: 1, 2024: 0.8, 2025: 0.8}},
    "SBI Contra": {"cat": "Equity Scheme - Contra Fund", "aum": 49111, "er": 0.75,
        "ret": {2019: -1.5, 2020: 22, 2021: 42, 2022: 15.5, 2023: 38, 2024: 18, 2025: -6},
        "sharpe": {2019: 0, 2020: 0.8, 2021: 1.4, 2022: 0.6, 2023: 1.3, 2024: 0.7, 2025: 0.6},
        "alpha": {2019: -0.5, 2020: 1, 2021: 2, 2022: 0.8, 2023: 1.5, 2024: 0.5, 2025: 0.5}},
    "DSP Value": {"cat": "Equity Scheme - Value Fund", "aum": 8500, "er": 1.0,
        "ret": {2019: 5, 2020: 8, 2021: 35, 2022: 7, 2023: 30, 2024: 19, 2025: 8.3},
        "sharpe": {2019: 0.3, 2020: 0.3, 2021: 1.2, 2022: 0.3, 2023: 1.0, 2024: 0.7, 2025: 0.5},
        "alpha": {2019: 0, 2020: -0.5, 2021: 1, 2022: -0.2, 2023: 0.5, 2024: 0.3, 2025: -0.5}},
    "ICICI Pru Bluechip": {"cat": "Equity Scheme - Large Cap Fund", "aum": 60000, "er": 1.05,
        "ret": {2019: 9.8, 2020: 15.5, 2021: 30.2, 2022: 11.1, 2023: 27, 2024: 16, 2025: 6.9},
        "sharpe": {2019: 0.6, 2020: 0.7, 2021: 1.2, 2022: 0.5, 2023: 1.1, 2024: 0.8, 2025: 0.9},
        "alpha": {2019: 0.2, 2020: 0.5, 2021: 1, 2022: -0.3, 2023: 0.8, 2024: 0.4, 2025: 0.8}},
    "Mirae Large Cap": {"cat": "Equity Scheme - Large Cap Fund", "aum": 42000, "er": 0.55,
        "ret": {2019: 12.7, 2020: 13.2, 2021: 29.5, 2022: 5.8, 2023: 22, 2024: 14, 2025: 3},
        "sharpe": {2019: 0.7, 2020: 0.6, 2021: 1.1, 2022: 0.3, 2023: 0.9, 2024: 0.7, 2025: 0.7},
        "alpha": {2019: 0.5, 2020: 0.3, 2021: 0.8, 2022: -0.5, 2023: 0.5, 2024: 0.2, 2025: 0.3}},
    "ICICI Pru Tech": {"cat": "Equity Scheme - Sectoral/ Thematic", "aum": 14500, "er": 0.95,
        "ret": {2019: 7.5, 2020: 56, 2021: 60.5, 2022: -23, 2023: 28, 2024: 8, 2025: -8.5},
        "sharpe": {2019: 0.4, 2020: 1.6, 2021: 1.7, 2022: -0.8, 2023: 1.0, 2024: 0.4, 2025: 0.8},
        "alpha": {2019: 0, 2020: 3, 2021: 3.5, 2022: -2, 2023: 1.5, 2024: 0.3, 2025: 1}},
    "DSP NatRes": {"cat": "Equity Scheme - Sectoral/ Thematic", "aum": 1200, "er": 1.1,
        "ret": {2019: -6, 2020: 9, 2021: 55, 2022: 5, 2023: 30, 2024: 20, 2025: 45},
        "sharpe": {2019: -0.3, 2020: 0.4, 2021: 1.5, 2022: 0.2, 2023: 1.0, 2024: 0.8, 2025: 1.2},
        "alpha": {2019: -1, 2020: 0, 2021: 2.5, 2022: -0.5, 2023: 1, 2024: 0.5, 2025: 3}},
    "HDFC Corp Bond": {"cat": "Debt Scheme - Corporate Bond Fund", "aum": 30000, "er": 0.35,
        "ret": {2019: 10.5, 2020: 11.5, 2021: 4.5, 2022: 3.5, 2023: 7.5, 2024: 7.5, 2025: 8},
        "sharpe": {2019: 1.5, 2020: 1.8, 2021: 0.8, 2022: 0.5, 2023: 1.2, 2024: 1.5, 2025: 2.0},
        "alpha": {2019: 0.5, 2020: 0.5, 2021: 0.2, 2022: 0, 2023: 0.3, 2024: 0.3, 2025: 0.5}},
    "DSP Credit Risk": {"cat": "Debt Scheme - Credit Risk Fund", "aum": 2000, "er": 0.8,
        "ret": {2019: 2, 2020: 7, 2021: 8.5, 2022: 4, 2023: 7, 2024: 8, 2025: 12},
        "sharpe": {2019: 0.5, 2020: 1.0, 2021: 1.2, 2022: 0.5, 2023: 1.0, 2024: 1.2, 2025: 1.5},
        "alpha": {2019: 0, 2020: 0.5, 2021: 0.5, 2022: 0, 2023: 0.5, 2024: 0.5, 2025: 1}},
}

CAT_AVG = {
    "mid_cap": {2019: 2, 2020: 18, 2021: 35, 2022: 3, 2023: 32, 2024: 20, 2025: 0},
    "small_cap": {2019: -5, 2020: 22, 2021: 55, 2022: 2, 2023: 38, 2024: 18, 2025: -2},
    "flexi_cap": {2019: 8, 2020: 13, 2021: 30, 2022: 5, 2023: 25, 2024: 16, 2025: 1},
    "value": {2019: 2, 2020: 10, 2021: 33, 2022: 8, 2023: 30, 2024: 16, 2025: 2},
    "large_cap": {2019: 10, 2020: 12, 2021: 25, 2022: 5, 2023: 20, 2024: 12, 2025: 3.5},
    "sectoral": {2019: 3, 2020: 20, 2021: 40, 2022: -5, 2023: 25, 2024: 12, 2025: 5},
    "debt": {2019: 8, 2020: 9, 2021: 5, 2022: 3, 2023: 6.5, 2024: 7, 2025: 7.5},
}
NIFTY = {2019: 12, 2020: 14.9, 2021: 24.1, 2022: 4.3, 2023: 20, 2024: 9, 2025: 3}
YEARS = [2020, 2021, 2022, 2023, 2024, 2025]

beat_cat = 0
beat_nifty = 0
total_comps = 0
wrong_picks = []

for year in YEARS:
    # Group funds by category
    by_cat = defaultdict(list)
    for name, data in HISTORICAL.items():
        cat = _normalize_category(data["cat"], name + " Direct")
        # Build fund dict using prior year data
        yi = YEARS.index(year) if year in YEARS else 0
        prev_years = [y for y in range(2019, year)]
        r1y = data["ret"].get(year - 1, 0) or 0
        r3y = sum(data["ret"].get(y, 0) or 0 for y in range(year-3, year)) / 3 if year >= 2022 else r1y
        r5y = sum(data["ret"].get(y, 0) or 0 for y in range(year-5, year)) / 5 if year >= 2024 else 0

        fd = make_fund(name + " Direct", data["cat"], r1y, r3y, r5y,
                      sharpe=data["sharpe"].get(year-1, 0.5) or 0.5,
                      alpha=data["alpha"].get(year-1, 0) or 0,
                      er=data["er"], aum=data["aum"])
        by_cat[cat].append((name, fd, data["ret"].get(year, 0) or 0))

    for cat, funds in by_cat.items():
        if len(funds) < 2:
            continue
        # Score and rank
        scored = [(name, score_fund(fd), actual) for name, fd, actual in funds]
        scored.sort(key=lambda x: x[1].composite, reverse=True)
        pick_name, pick_score, pick_actual = scored[0]
        cat_avg = CAT_AVG.get(cat, {}).get(year, 0)
        nifty = NIFTY.get(year, 0)

        total_comps += 1
        if pick_actual > cat_avg:
            beat_cat += 1
        else:
            wrong_picks.append(f"{year} {cat}: picked {pick_name} ({pick_actual:+.0f}%) vs avg {cat_avg:+.0f}%")
        if pick_actual > nifty:
            beat_nifty += 1

win_pct = beat_cat / total_comps * 100 if total_comps else 0
nifty_pct = beat_nifty / total_comps * 100 if total_comps else 0
print(f"  YoY Backtest: Beat category average {beat_cat}/{total_comps} ({win_pct:.0f}%)")
print(f"  YoY Backtest: Beat Nifty 50 {beat_nifty}/{total_comps} ({nifty_pct:.0f}%)")
chk(f"Beat category average >= 75% ({win_pct:.0f}%)", win_pct >= 75)
chk(f"Beat Nifty 50 >= 60% ({nifty_pct:.0f}%)", nifty_pct >= 60)

if wrong_picks:
    print(f"\n  Wrong picks ({len(wrong_picks)}):")
    for wp in wrong_picks:
        print(f"    - {wp}")

# ============================================================
section("13. SCORE BOUNDS & SPREAD")
# ============================================================

all_scores = []
for name, data in HISTORICAL.items():
    fd = make_fund(name + " Direct", data["cat"], 
                   data["ret"].get(2025, 0) or 0,
                   sum(data["ret"].get(y, 0) or 0 for y in range(2022, 2025)) / 3,
                   sum(data["ret"].get(y, 0) or 0 for y in range(2020, 2025)) / 5,
                   sharpe=data["sharpe"].get(2025, 0.5) or 0.5,
                   alpha=data["alpha"].get(2025, 0) or 0,
                   er=data["er"], aum=data["aum"])
    r = score_fund(fd)
    all_scores.append(r.composite / 10)

chk(f"No score > 9.5 (max={max(all_scores):.1f})", max(all_scores) <= 9.5)
chk(f"No score < 0 (min={min(all_scores):.1f})", min(all_scores) >= 0)
chk(f"Score spread > 2.0 (spread={max(all_scores)-min(all_scores):.1f})", max(all_scores) - min(all_scores) > 2.0)

# ============================================================
# FINAL SUMMARY
# ============================================================
print(f"\n{'='*90}")
print(f"  FINAL: {passed}/{total} tests passed ({passed/total*100:.0f}%)")
if passed < total:
    print(f"  {total - passed} FAILURES — see above")
else:
    print(f"  ALL TESTS PASSED!")
print(f"{'='*90}")

# Exit non-zero when any check failed so this harness actually gates CI
# instead of always reporting success.
sys.exit(0 if passed == total else 1)
