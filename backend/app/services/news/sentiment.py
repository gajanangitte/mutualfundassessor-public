"""
Sentiment analysis for mutual fund news.
Two-tier approach:
  1. Keyword-based quick scoring (-1 to +1) for all news
  2. AI summarization via Gemini/Groq for detailed market intelligence
"""
import logging
import re
from dataclasses import dataclass, field

from app.services.news.scraper import NewsItem

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Keyword-based sentiment scoring
# ---------------------------------------------------------------------------
_POSITIVE_KEYWORDS = {
    # Strong positive (weight 2)
    "rally": 2, "surge": 2, "soar": 2, "boom": 2, "record high": 2,
    "all-time high": 2, "bull run": 2, "breakout": 2, "outperform": 2,
    "upgrade": 2, "rate cut": 2, "stimulus": 2, "strong earnings": 2,
    # Moderate positive (weight 1)
    "growth": 1, "gain": 1, "rise": 1, "recover": 1, "positive": 1,
    "bullish": 1, "upbeat": 1, "optimistic": 1, "improve": 1,
    "inflow": 1, "buy": 1, "accumulate": 1, "strong": 1, "robust": 1,
    "expansion": 1, "profit": 1, "dividend": 1, "stable": 1,
    "opportunity": 1, "attractive": 1, "overweight": 1, "best pick": 1,
    "top performer": 1, "wealth creation": 1,
}

_NEGATIVE_KEYWORDS = {
    # Strong negative (weight 2)
    "crash": 2, "plunge": 2, "collapse": 2, "crisis": 2, "panic": 2,
    "recession": 2, "default": 2, "scam": 2, "fraud": 2, "ban": 2,
    "rate hike": 2, "downgrade": 2, "sell-off": 2, "bloodbath": 2,
    # Moderate negative (weight 1)
    "fall": 1, "drop": 1, "decline": 1, "loss": 1, "negative": 1,
    "bearish": 1, "concern": 1, "risk": 1, "volatility": 1, "volatile": 1,
    "uncertainty": 1, "outflow": 1, "sell": 1, "weak": 1, "slowdown": 1,
    "correction": 1, "warning": 1, "underperform": 1, "underweight": 1,
    "downside": 1, "pressure": 1, "inflation": 1, "expensive": 1,
    "overvalued": 1, "exit": 1, "tariff": 1, "sanction": 2,
    "tariffs": 1, "sanctions": 2, "war": 2, "wars": 2,
    "conflict": 2, "conflicts": 2, "blockade": 2, "blockades": 2,
    "disruption": 1, "disruptions": 1,
}

_EVENT_PATTERNS = {
    "tariff_trade": {
        "patterns": (
            "tariff", "tariffs", "trade war", "trade wars",
            "export duty", "export duties", "import duty", "import duties",
            "trade restriction", "trade restrictions",
        ),
        "channels": ("Export demand", "Imported inputs", "Trade diversion"),
    },
    "geopolitical": {
        "patterns": (
            "war", "wars", "conflict", "conflicts", "sanction", "sanctions",
            "blockade", "blockades", "geopolitical", "border tension", "border tensions",
        ),
        "channels": ("Risk appetite", "Oil", "Gold", "FX"),
    },
    "supply_chain": {
        "patterns": (
            "supply chain", "supply chains", "shipping disruption", "shipping disruptions",
            "freight", "port closure", "port closures", "shortage", "shortages",
            "delivery delay", "delivery delays",
        ),
        "channels": ("Freight", "Inventories", "Input costs"),
    },
    "commodity_energy": {
        "patterns": ("crude oil", "brent", "oil price", "oil prices", "natural gas", "opec"),
        "channels": ("Inflation", "INR", "Energy earnings", "Input costs"),
    },
    "rates_inflation": {
        "patterns": (
            "rate hike", "rate hikes", "rate cut", "rate cuts", "repo rate",
            "repo rates", "bond yield", "bond yields", "inflation",
        ),
        "channels": ("Bond duration", "Funding costs", "Equity valuation"),
    },
    "currency": {
        "patterns": (
            "rupee", "rupees", "usd/inr", "currency depreciation",
            "currency depreciations", "currency appreciation", "currency appreciations",
        ),
        "channels": ("Export revenue", "Import costs", "FX translation"),
    },
}


def _keyword_sentiment(text: str) -> float:
    """
    Score text sentiment from -1.0 to +1.0 using keyword matching.
    Returns 0 if neutral or no keywords found.
    """
    text_lower = text.lower()
    pos_score = 0
    neg_score = 0

    for keyword, weight in _POSITIVE_KEYWORDS.items():
        count = len(re.findall(r"\b" + re.escape(keyword) + r"\b", text_lower))
        pos_score += count * weight

    for keyword, weight in _NEGATIVE_KEYWORDS.items():
        count = len(re.findall(r"\b" + re.escape(keyword) + r"\b", text_lower))
        neg_score += count * weight

    total = pos_score + neg_score
    if total == 0:
        return 0.0
    raw = (pos_score - neg_score) / total
    return max(-1.0, min(1.0, raw))


# ---------------------------------------------------------------------------
# Scored news item
# ---------------------------------------------------------------------------
@dataclass
class ScoredNews:
    item: NewsItem
    sentiment_score: float  # -1.0 to +1.0
    sentiment_label: str    # "positive", "negative", "neutral"
    impact_level: str       # "high", "medium", "low"
    event_types: list[str] = field(default_factory=list)
    transmission_channels: list[str] = field(default_factory=list)
    event_confidence: str = "Low"

    def to_dict(self):
        d = self.item.to_dict()
        d["sentiment_score"] = round(self.sentiment_score, 2)
        d["sentiment_label"] = self.sentiment_label
        d["impact_level"] = self.impact_level
        d["event_types"] = self.event_types
        d["transmission_channels"] = self.transmission_channels
        d["event_confidence"] = self.event_confidence
        return d


def _label_from_score(score: float) -> str:
    if score >= 0.2:
        return "positive"
    elif score <= -0.2:
        return "negative"
    return "neutral"


def _impact_from_category(category: str, abs_score: float) -> str:
    """Determine impact level based on category and sentiment strength."""
    if abs_score >= 0.5:
        return "high"
    if category in ("fund", "equity", "debt") and abs_score >= 0.2:
        return "medium"
    if category in ("macro", "trade", "geopolitical", "supply_chain", "commodity") and abs_score >= 0.3:
        return "high"
    if abs_score >= 0.15:
        return "medium"
    return "low"


def classify_forward_events(text: str) -> tuple[list[str], list[str], str]:
    """Tag forward-risk events without asking an LLM to invent numeric impacts."""
    text_lower = text.lower()
    event_types = []
    channels = set()
    match_count = 0
    for event_type, definition in _EVENT_PATTERNS.items():
        matches = sum(
            1
            for pattern in definition["patterns"]
            if re.search(rf"(?<!\w){re.escape(pattern)}(?!\w)", text_lower)
        )
        if matches:
            event_types.append(event_type)
            channels.update(definition["channels"])
            match_count += matches
    confidence = "High" if match_count >= 3 else "Medium" if match_count >= 1 else "Low"
    return event_types, sorted(channels), confidence


def score_news_items(items: list[NewsItem]) -> list[ScoredNews]:
    """Score all news items using keyword-based sentiment."""
    scored = []
    for item in items:
        text = f"{item.title} {item.snippet}"
        score = _keyword_sentiment(text)
        label = _label_from_score(score)
        impact = _impact_from_category(item.category, abs(score))
        event_types, channels, event_confidence = classify_forward_events(text)
        if event_types and impact == "low":
            impact = "medium"
        scored.append(ScoredNews(
            item=item,
            sentiment_score=score,
            sentiment_label=label,
            impact_level=impact,
            event_types=event_types,
            transmission_channels=channels,
            event_confidence=event_confidence,
        ))
    return scored


# ---------------------------------------------------------------------------
# Aggregate sentiment by category
# ---------------------------------------------------------------------------
@dataclass
class CategorySentiment:
    category: str
    avg_score: float
    positive_count: int
    negative_count: int
    neutral_count: int
    top_headlines: list[str]
    summary: str = ""  # filled by AI later

    def to_dict(self):
        return {
            "category": self.category,
            "avg_score": round(self.avg_score, 2),
            "positive_count": self.positive_count,
            "negative_count": self.negative_count,
            "neutral_count": self.neutral_count,
            "top_headlines": self.top_headlines[:5],
            "summary": self.summary,
        }


def aggregate_by_category(scored: list[ScoredNews]) -> dict[str, CategorySentiment]:
    """Aggregate scored news by category."""
    buckets: dict[str, list[ScoredNews]] = {}
    for s in scored:
        buckets.setdefault(s.item.category, []).append(s)

    result = {}
    for cat, items in buckets.items():
        scores = [s.sentiment_score for s in items]
        avg = sum(scores) / len(scores) if scores else 0
        pos = sum(1 for s in items if s.sentiment_label == "positive")
        neg = sum(1 for s in items if s.sentiment_label == "negative")
        neu = sum(1 for s in items if s.sentiment_label == "neutral")
        # Top headlines sorted by absolute sentiment (most impactful first)
        sorted_items = sorted(items, key=lambda x: abs(x.sentiment_score), reverse=True)
        headlines = [s.item.title for s in sorted_items[:5]]
        result[cat] = CategorySentiment(
            category=cat,
            avg_score=avg,
            positive_count=pos,
            negative_count=neg,
            neutral_count=neu,
            top_headlines=headlines,
        )
    return result


# ---------------------------------------------------------------------------
# AI-powered summary generation
# ---------------------------------------------------------------------------
_SUMMARY_PROMPT = """You are a financial news analyst for Indian mutual fund investors. 
Analyze these news headlines and provide a concise 2-3 sentence summary of the overall sentiment and what it means for mutual fund investors.

Category: {category}
Headlines:
{headlines}

Provide your summary in a direct, actionable tone. Focus on what matters for investors. No disclaimers."""


async def generate_ai_summaries(
    categories: dict[str, CategorySentiment],
    ai_engine=None,
) -> dict[str, CategorySentiment]:
    """Use AI to generate natural language summaries for each category."""
    if not ai_engine:
        return categories

    category_labels = {
        "fund": "Fund & AMC News",
        "sector": "Sector Trends",
        "macro": "Market & Economy",
        "equity": "Equity Markets",
        "debt": "Debt & Bond Markets",
    }

    for cat, cat_sent in categories.items():
        if not cat_sent.top_headlines:
            cat_sent.summary = "No significant news in this category."
            continue
        try:
            headlines_text = "\n".join(f"- {h}" for h in cat_sent.top_headlines)
            prompt = _SUMMARY_PROMPT.format(
                category=category_labels.get(cat, cat),
                headlines=headlines_text,
            )
            summary = await ai_engine.generate_text(prompt)
            cat_sent.summary = summary.strip() if summary else ""
        except Exception as e:
            logger.warning("AI summary failed for %s: %s", cat, e)
            # Fallback: keyword-based summary
            if cat_sent.avg_score > 0.15:
                cat_sent.summary = f"Overall positive sentiment with {cat_sent.positive_count} bullish signals."
            elif cat_sent.avg_score < -0.15:
                cat_sent.summary = f"Cautious outlook with {cat_sent.negative_count} concerning developments."
            else:
                cat_sent.summary = "Mixed signals — no clear directional trend."

    return categories


# ---------------------------------------------------------------------------
# Fund-level sentiment extraction (for silent ML score adjustment)
# ---------------------------------------------------------------------------
def get_fund_sentiment(
    scored_news: list[ScoredNews],
    fund_name: str,
    fund_sectors: list[str] | None = None,
) -> float:
    """
    Get sentiment adjustment for a specific fund.
    Combines fund-specific news + relevant sector/equity/debt news.
    Returns adjustment value between -0.3 and +0.3.
    """
    relevant_scores: list[float] = []
    weights: list[float] = []

    # Extract AMC name for matching
    amc_words = fund_name.split()[:2]
    amc_lower = " ".join(amc_words).lower()

    for sn in scored_news:
        title_lower = sn.item.title.lower()
        snippet_lower = sn.item.snippet.lower()
        combined = f"{title_lower} {snippet_lower}"

        # Direct fund/AMC mention — highest weight
        if amc_lower in combined or any(w.lower() in combined for w in amc_words if len(w) > 3):
            if sn.item.category == "fund":
                relevant_scores.append(sn.sentiment_score)
                weights.append(3.0)

        # Sector match
        if fund_sectors and sn.item.category == "sector":
            for sector in fund_sectors:
                if sector.lower() in combined:
                    relevant_scores.append(sn.sentiment_score)
                    weights.append(1.5)
                    break

        # Equity/debt market — lower weight
        if sn.item.category in ("equity", "macro") and sn.impact_level == "high":
            relevant_scores.append(sn.sentiment_score)
            weights.append(0.5)

    if not relevant_scores:
        return 0.0

    weighted_sum = sum(s * w for s, w in zip(relevant_scores, weights))
    total_weight = sum(weights)
    raw = weighted_sum / total_weight

    # Clamp to ±0.3
    return max(-0.3, min(0.3, raw))
