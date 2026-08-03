"""Transparent forward-looking macro scenario sensitivities.

These scenarios answer "what if this shock occurs?" They do not estimate the
probability of the event and must not be presented as return forecasts.
"""

from dataclasses import dataclass


ImpactRange = tuple[float, float, float]


@dataclass(frozen=True)
class MacroScenarioDefinition:
    scenario_id: str
    name: str
    description: str
    horizon: str
    assumptions: tuple[str, ...]
    transmission_channels: tuple[str, ...]
    asset_impacts: dict[str, ImpactRange]
    sector_impacts: dict[str, ImpactRange]
    sources: tuple[str, ...]


@dataclass
class ForwardScenarioResult:
    scenario_id: str
    scenario_name: str
    description: str
    horizon: str
    assumptions: list[str]
    transmission_channels: list[str]
    impact_low_pct: float
    impact_mid_pct: float
    impact_high_pct: float
    severity: str
    exposure_confidence: str
    calibrated_probability: None
    probability_status: str
    model_status: str
    per_fund_impact: list[dict]
    sources: list[str]

    def to_dict(self) -> dict:
        return {
            "scenario_id": self.scenario_id,
            "name": self.scenario_name,
            "description": self.description,
            "horizon": self.horizon,
            "assumptions": self.assumptions,
            "transmission_channels": self.transmission_channels,
            "impact_range_pct": {
                "low": self.impact_low_pct,
                "mid": self.impact_mid_pct,
                "high": self.impact_high_pct,
            },
            "severity": self.severity,
            "exposure_confidence": self.exposure_confidence,
            "calibrated_probability": self.calibrated_probability,
            "probability_status": self.probability_status,
            "model_status": self.model_status,
            "per_fund": self.per_fund_impact,
            "sources": self.sources,
        }


_SOURCES = {
    "gpr": "https://www.matteoiacoviello.com/gpr.htm",
    "gscpi": "https://www.newyorkfed.org/research/policy/gscpi",
    "rbi": "https://dbie.rbi.org.in/",
    "trade": "https://trade-analytics.commerce.gov.in/",
    "ppac": "https://ppac.gov.in/import-export",
    "wto": "https://apiportal.wto.org/",
}


MACRO_SCENARIOS: tuple[MacroScenarioDefinition, ...] = (
    MacroScenarioDefinition(
        scenario_id="oil_spike",
        name="Crude oil rises 30%",
        description=(
            "Conditional sensitivity to a sustained crude-price shock, including "
            "inflation, current-account, currency, and sector-margin channels."
        ),
        horizon="3-6 months",
        assumptions=("Brent crude rises 30% and remains elevated for at least three months.",),
        transmission_channels=("Inflation", "INR", "Input costs", "Energy earnings", "Interest rates"),
        asset_impacts={
            "equity": (-12.0, -6.0, -1.0),
            "hybrid": (-7.0, -3.0, 0.0),
            "debt": (-4.0, -1.0, 1.0),
            "cash": (-0.5, 0.0, 0.5),
            "gold": (3.0, 8.0, 15.0),
            "international": (-12.0, -6.0, 1.0),
        },
        sector_impacts={
            "oil & gas": (0.0, 10.0, 22.0),
            "energy": (-5.0, 6.0, 18.0),
            "aviation": (-24.0, -15.0, -7.0),
            "transport": (-18.0, -10.0, -4.0),
            "logistics": (-18.0, -10.0, -4.0),
            "paint": (-16.0, -9.0, -3.0),
            "chemicals": (-15.0, -8.0, -2.0),
            "automobile": (-13.0, -7.0, -2.0),
            "auto": (-13.0, -7.0, -2.0),
        },
        sources=(_SOURCES["ppac"], _SOURCES["rbi"]),
    ),
    MacroScenarioDefinition(
        scenario_id="geopolitical_escalation",
        name="Geopolitical conflict escalates",
        description=(
            "Conditional sensitivity to a broad geopolitical-risk shock with "
            "risk-off markets, commodity disruption, and safe-haven demand."
        ),
        horizon="1-6 months",
        assumptions=("Global geopolitical-risk measures move into an extreme historical range.",),
        transmission_channels=("Risk appetite", "Oil", "Gold", "FX", "Foreign flows"),
        asset_impacts={
            "equity": (-18.0, -9.0, -2.0),
            "hybrid": (-10.0, -5.0, 0.0),
            "debt": (-6.0, -2.0, 2.0),
            "cash": (0.0, 0.2, 0.8),
            "gold": (6.0, 12.0, 22.0),
            "international": (-22.0, -11.0, -2.0),
        },
        sector_impacts={
            "defence": (-3.0, 6.0, 18.0),
            "defense": (-3.0, 6.0, 18.0),
            "oil & gas": (-5.0, 7.0, 20.0),
            "energy": (-8.0, 3.0, 16.0),
            "aviation": (-25.0, -15.0, -5.0),
        },
        sources=(_SOURCES["gpr"], _SOURCES["ppac"]),
    ),
    MacroScenarioDefinition(
        scenario_id="tariff_escalation",
        name="Global tariff escalation",
        description=(
            "Conditional sensitivity to broad tariff increases affecting Indian "
            "exports, imported inputs, global demand, and supply substitution."
        ),
        horizon="6-18 months",
        assumptions=("Major trading partners raise effective tariffs by roughly 10 percentage points.",),
        transmission_channels=("Export demand", "Imported inputs", "Margins", "Trade diversion", "INR"),
        asset_impacts={
            "equity": (-12.0, -5.0, 1.0),
            "hybrid": (-7.0, -3.0, 1.0),
            "debt": (-2.0, 0.0, 2.0),
            "cash": (0.0, 0.2, 0.8),
            "gold": (1.0, 4.0, 9.0),
            "international": (-16.0, -7.0, 2.0),
        },
        sector_impacts={
            "metals": (-18.0, -8.0, 2.0),
            "automobile": (-16.0, -7.0, 2.0),
            "auto": (-16.0, -7.0, 2.0),
            "textile": (-16.0, -7.0, 3.0),
            "information technology": (-12.0, -4.0, 5.0),
            "technology": (-12.0, -4.0, 5.0),
            "pharma": (-10.0, -3.0, 5.0),
            "manufacturing": (-15.0, -6.0, 4.0),
        },
        sources=(_SOURCES["wto"], _SOURCES["trade"]),
    ),
    MacroScenarioDefinition(
        scenario_id="supply_chain_disruption",
        name="Supply-chain pressure surges",
        description=(
            "Conditional sensitivity to a renewed global logistics shock with "
            "longer delivery times, freight inflation, and component shortages."
        ),
        horizon="3-12 months",
        assumptions=("Global supply-chain pressure rises by about two historical standard deviations.",),
        transmission_channels=("Freight", "Inventories", "Input costs", "Delivery delays", "Inflation"),
        asset_impacts={
            "equity": (-12.0, -5.0, 0.0),
            "hybrid": (-7.0, -3.0, 1.0),
            "debt": (-4.0, -1.0, 1.0),
            "cash": (0.0, 0.2, 0.8),
            "gold": (1.0, 5.0, 11.0),
            "international": (-15.0, -7.0, 1.0),
        },
        sector_impacts={
            "manufacturing": (-18.0, -9.0, -2.0),
            "automobile": (-18.0, -10.0, -3.0),
            "auto": (-18.0, -10.0, -3.0),
            "electronics": (-20.0, -11.0, -3.0),
            "chemicals": (-16.0, -8.0, -2.0),
            "logistics": (-15.0, -7.0, 2.0),
            "consumer durables": (-15.0, -7.0, -1.0),
        },
        sources=(_SOURCES["gscpi"], _SOURCES["trade"]),
    ),
    MacroScenarioDefinition(
        scenario_id="inr_depreciation",
        name="INR depreciates 8%",
        description=(
            "Conditional sensitivity to a broad INR decline, separating export "
            "earnings, imported costs, and international-fund translation effects."
        ),
        horizon="3-12 months",
        assumptions=("The trade-weighted INR depreciates by approximately 8%.",),
        transmission_channels=("Export revenue", "Import costs", "Inflation", "Foreign flows", "FX translation"),
        asset_impacts={
            "equity": (-6.0, -2.0, 2.0),
            "hybrid": (-4.0, -1.0, 2.0),
            "debt": (-4.0, -1.0, 1.0),
            "cash": (0.0, 0.2, 0.8),
            "gold": (4.0, 8.0, 13.0),
            "international": (3.0, 8.0, 12.0),
        },
        sector_impacts={
            "information technology": (1.0, 5.0, 10.0),
            "technology": (1.0, 5.0, 10.0),
            "pharma": (0.0, 4.0, 9.0),
            "aviation": (-12.0, -7.0, -2.0),
            "oil & gas": (-10.0, -5.0, 2.0),
            "consumer durables": (-9.0, -4.0, 1.0),
        },
        sources=(_SOURCES["rbi"], _SOURCES["trade"]),
    ),
    MacroScenarioDefinition(
        scenario_id="rate_shock",
        name="Indian yields rise 100 bps",
        description=(
            "Conditional sensitivity to a parallel one-percentage-point rise in "
            "Indian yields, with duration-based debt impact."
        ),
        horizon="3-12 months",
        assumptions=("Indian government and high-grade bond yields rise by 100 basis points.",),
        transmission_channels=("Bond duration", "Discount rates", "Funding costs", "Equity valuation"),
        asset_impacts={
            "equity": (-10.0, -4.0, 1.0),
            "hybrid": (-7.0, -3.0, 0.0),
            "debt": (-6.0, -3.0, -0.5),
            "cash": (0.0, 0.5, 1.0),
            "gold": (-5.0, -2.0, 3.0),
            "international": (-10.0, -5.0, 1.0),
        },
        sector_impacts={
            "bank": (-10.0, -4.0, 2.0),
            "financial": (-11.0, -5.0, 1.0),
            "realty": (-16.0, -8.0, -2.0),
            "infrastructure": (-14.0, -7.0, -1.0),
        },
        sources=(_SOURCES["rbi"],),
    ),
)


def get_scenario_catalog() -> list[dict]:
    """Return assumptions and provenance without claiming event probabilities."""
    return [
        {
            "scenario_id": scenario.scenario_id,
            "name": scenario.name,
            "description": scenario.description,
            "horizon": scenario.horizon,
            "assumptions": list(scenario.assumptions),
            "transmission_channels": list(scenario.transmission_channels),
            "calibrated_probability": None,
            "probability_status": "not_estimated",
            "model_status": "conditional_sensitivity_not_forecast",
            "sources": list(scenario.sources),
        }
        for scenario in MACRO_SCENARIOS
    ]


def _asset_class(fund: dict) -> str:
    text = f"{fund.get('category') or ''} {fund.get('scheme_name') or ''}".lower()
    if any(term in text for term in ("gold", "silver", "commodity")):
        return "gold"
    if any(term in text for term in ("international", "overseas", "global", "nasdaq", "s&p 500", "hang seng")):
        return "international"
    if any(term in text for term in ("overnight", "liquid", "money market", "ultra short")):
        return "cash"
    if any(term in text for term in ("debt", "bond", "gilt", "duration", "credit risk", "floater")):
        return "debt"
    if any(term in text for term in ("hybrid", "balanced", "equity savings", "multi asset")):
        return "hybrid"
    return "equity"


def _sector_entries(fund: dict) -> list[tuple[str, float]]:
    raw = fund.get("sector_allocation") or []
    entries: list[tuple[str, float]] = []
    for item in raw:
        if isinstance(item, str):
            entries.append((item.lower(), 1.0))
            continue
        if not isinstance(item, dict):
            continue
        name = item.get("sector") or item.get("name") or item.get("label")
        value = item.get("percentage", item.get("allocation", item.get("weight", item.get("value"))))
        if not name:
            continue
        try:
            weight = float(value) if value is not None else 1.0
        except (TypeError, ValueError):
            weight = 1.0
        if weight > 0:
            entries.append((str(name).lower(), weight))
    total = sum(weight for _, weight in entries)
    if total <= 0:
        return []
    return [(name, weight / total) for name, weight in entries]


def _matching_sector_impact(text: str, scenario: MacroScenarioDefinition) -> tuple[str, ImpactRange] | None:
    matches = [
        (term, impact)
        for term, impact in scenario.sector_impacts.items()
        if term in text
    ]
    return max(matches, key=lambda item: len(item[0])) if matches else None


def _duration_impact(fund: dict) -> tuple[ImpactRange, str]:
    text = f"{fund.get('category') or ''} {fund.get('scheme_name') or ''}".lower()
    durations = (
        ("long duration", 7.0),
        ("gilt", 6.0),
        ("medium duration", 4.0),
        ("corporate bond", 3.0),
        ("short duration", 2.0),
        ("ultra short", 0.5),
        ("money market", 0.2),
        ("liquid", 0.1),
        ("overnight", 0.02),
    )
    duration = next((years for term, years in durations if term in text), 3.0)
    central = -duration
    width = max(0.5, duration * 0.4)
    return (central - width, central, min(-0.01, central + width)), f"category duration estimate {duration:g}y"


def _fund_impact(fund: dict, scenario: MacroScenarioDefinition) -> tuple[ImpactRange, str, list[str]]:
    asset = _asset_class(fund)
    base = scenario.asset_impacts[asset]

    if scenario.scenario_id == "rate_shock" and asset == "debt":
        impact, driver = _duration_impact(fund)
        return impact, "Low", [driver]

    if asset == "equity":
        sectors = _sector_entries(fund)
        if sectors:
            low = mid = high = 0.0
            drivers = []
            for sector, weight in sectors:
                match = _matching_sector_impact(sector, scenario)
                impact = match[1] if match else base
                if match:
                    drivers.append(match[0])
                low += impact[0] * weight
                mid += impact[1] * weight
                high += impact[2] * weight
            confidence = "High" if len(sectors) >= 3 else "Medium"
            return (low, mid, high), confidence, sorted(set(drivers)) or ["broad equity sensitivity"]

        text = f"{fund.get('category') or ''} {fund.get('scheme_name') or ''}".lower()
        match = _matching_sector_impact(text, scenario)
        if match:
            return match[1], "Medium", [f"name/category match: {match[0]}"]

    return base, "Low", [f"{asset} category sensitivity"]


def _severity(impact_low: float) -> str:
    if impact_low <= -20:
        return "Critical"
    if impact_low <= -12:
        return "High"
    if impact_low <= -6:
        return "Medium"
    return "Low"


def run_forward_macro_scenarios(funds: list[dict]) -> list[ForwardScenarioResult]:
    """Estimate conditional portfolio sensitivity for each transparent scenario."""
    if not funds:
        return []

    amounts = [
        max(0.0, float(fund.get("current_value") or fund.get("invested_amount") or 0))
        for fund in funds
    ]
    total = sum(amounts)
    weights = [amount / total for amount in amounts] if total > 0 else [1 / len(funds)] * len(funds)

    results: list[ForwardScenarioResult] = []
    for scenario in MACRO_SCENARIOS:
        portfolio_low = portfolio_mid = portfolio_high = 0.0
        confidence_weight = {"Low": 0.0, "Medium": 0.0, "High": 0.0}
        per_fund = []

        for fund, weight in zip(funds, weights):
            impact, confidence, drivers = _fund_impact(fund, scenario)
            portfolio_low += impact[0] * weight
            portfolio_mid += impact[1] * weight
            portfolio_high += impact[2] * weight
            confidence_weight[confidence] += weight
            per_fund.append({
                "fund_name": fund.get("scheme_name", "Unknown"),
                "impact_low_pct": round(impact[0], 2),
                "impact_mid_pct": round(impact[1], 2),
                "impact_high_pct": round(impact[2], 2),
                "exposure_confidence": confidence,
                "drivers": drivers,
            })

        overall_confidence = (
            "High" if confidence_weight["High"] >= 0.7
            else "Medium" if confidence_weight["High"] + confidence_weight["Medium"] >= 0.5
            else "Low"
        )
        results.append(ForwardScenarioResult(
            scenario_id=scenario.scenario_id,
            scenario_name=scenario.name,
            description=scenario.description,
            horizon=scenario.horizon,
            assumptions=list(scenario.assumptions),
            transmission_channels=list(scenario.transmission_channels),
            impact_low_pct=round(portfolio_low, 2),
            impact_mid_pct=round(portfolio_mid, 2),
            impact_high_pct=round(portfolio_high, 2),
            severity=_severity(portfolio_low),
            exposure_confidence=overall_confidence,
            calibrated_probability=None,
            probability_status="not_estimated",
            model_status="conditional_sensitivity_not_forecast",
            per_fund_impact=per_fund,
            sources=list(scenario.sources),
        ))

    return results
