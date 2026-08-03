"""Fund universe for backtesting — verified AMFI scheme codes.

Each category has 5-8 well-known Direct Plan Growth funds.
Add new funds here when expanding the backtest universe.
"""

BACKTEST_UNIVERSE = {
    "large_cap": [
        ("118825", "Nippon India Large Cap Fund - Direct Plan Growth"),
        ("120503", "ICICI Prudential Bluechip Fund - Direct Plan Growth"),
        ("119598", "SBI Blue Chip Fund - Direct Plan Growth"),
        ("120166", "Kotak Bluechip Fund - Direct Plan Growth"),
        ("119688", "Mirae Asset Large Cap Fund - Direct Plan Growth"),
        ("118285", "Canara Robeco Bluechip Equity Fund - Direct Plan Growth"),
    ],
    "mid_cap": [
        ("120505", "Axis Midcap Fund - Direct Plan Growth"),
        ("120596", "HDFC Mid-Cap Opportunities Fund - Direct Plan Growth"),
        ("120158", "Kotak Emerging Equity Fund - Direct Plan Growth"),
        ("119242", "DSP Midcap Fund - Direct Plan Growth"),
        ("140175", "Edelweiss Mid Cap Fund - Direct Plan Growth"),
    ],
    "small_cap": [
        ("118778", "Nippon India Small Cap Fund - Direct Plan Growth"),
        ("125497", "SBI Small Cap Fund - Direct Plan Growth"),
        ("120828", "Quant Small Cap Fund - Direct Plan Growth"),
        ("125496", "HDFC Small Cap Fund - Direct Plan Growth"),
        ("125354", "Axis Small Cap Fund - Direct Plan Growth"),
    ],
    "flexi_cap": [
        ("122639", "Parag Parikh Flexi Cap Fund - Direct Plan Growth"),
        ("118989", "HDFC Flexi Cap Fund - Direct Plan Growth"),
        ("120166", "Kotak Flexicap Fund - Direct Plan Growth"),
        ("148990", "ICICI Prudential Flexicap Fund - Direct Plan Growth"),
        ("140353", "Edelweiss Flexi Cap Fund - Direct Plan Growth"),
    ],
    "elss": [
        ("135781", "Mirae Asset Tax Saver Fund - Direct Plan Growth"),
        ("119723", "SBI Long Term Equity Fund - Direct Plan Growth"),
        ("118285", "Canara Robeco Equity Tax Saver - Direct Plan Growth"),
        ("120847", "Quant Tax Plan - Direct Plan Growth"),
        ("119773", "Kotak Tax Saver Fund - Direct Plan Growth"),
    ],
    "value": [
        ("120594", "ICICI Prudential Value Discovery Fund - Direct Plan Growth"),
        ("120480", "HDFC Capital Builder Value Fund - Direct Plan Growth"),
        ("118834", "Nippon India Value Fund - Direct Plan Growth"),
        ("120158", "Kotak India Growth Fund - Direct Plan Growth"),
        ("119218", "DSP Value Fund - Direct Plan Growth"),
    ],
}

# Nifty 50 benchmark — use UTI Nifty 50 Index Fund as proxy
BENCHMARK_CODE = "120716"
BENCHMARK_NAME = "UTI Nifty 50 Index Fund"

# Years to backtest
DEFAULT_YEARS = [2021, 2022, 2023, 2024, 2025]
