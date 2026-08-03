"""
In-memory cache for news data with 24-hour TTL and staleness tracking.
"""
import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Optional

from app.services.news.scraper import fetch_all_news
from app.services.news.sentiment import (
    ScoredNews,
    CategorySentiment,
    score_news_items,
    aggregate_by_category,
    generate_ai_summaries,
    get_fund_sentiment,
)

logger = logging.getLogger(__name__)

_CACHE_TTL = timedelta(hours=24)


@dataclass
class NewsCacheEntry:
    scored_items: list[ScoredNews]
    categories: dict[str, CategorySentiment]
    fetched_at: datetime
    fund_names: list[str]
    sectors: list[str]

    @property
    def is_stale(self) -> bool:
        return datetime.now(timezone.utc) - self.fetched_at > _CACHE_TTL

    @property
    def staleness_text(self) -> str:
        age = datetime.now(timezone.utc) - self.fetched_at
        hours = int(age.total_seconds() / 3600)
        if hours < 1:
            minutes = int(age.total_seconds() / 60)
            return f"Updated {minutes} minutes ago"
        if hours == 1:
            return "Updated 1 hour ago"
        return f"Updated {hours} hours ago"


class NewsCache:
    """Singleton cache for market intelligence data."""

    def __init__(self):
        self._cache: Optional[NewsCacheEntry] = None
        self._lock = asyncio.Lock()
        self._fetching = False

    async def get_market_intelligence(
        self,
        fund_names: list[str] | None = None,
        sectors: list[str] | None = None,
        ai_engine=None,
        force_refresh: bool = False,
    ) -> dict:
        """
        Get cached or fresh market intelligence.
        Returns dict with categories, staleness info, and scored items.
        Serves stale data to concurrent requests while one refreshes.
        """
        if self._cache and not force_refresh and not self._cache.is_stale:
            return self._format_response(self._cache)

        # If someone is already fetching, serve stale data rather than blocking
        if self._fetching and self._cache:
            return self._format_response(self._cache)

        async with self._lock:
            # Double-check after acquiring lock
            if self._cache and not force_refresh and not self._cache.is_stale:
                return self._format_response(self._cache)

            try:
                self._fetching = True
                logger.info("Fetching fresh news data...")

                raw_items = await fetch_all_news(
                    fund_names=fund_names or [],
                    sectors=sectors or [],
                )

                scored = score_news_items(raw_items)
                categories = aggregate_by_category(scored)

                if ai_engine:
                    categories = await generate_ai_summaries(categories, ai_engine)

                self._cache = NewsCacheEntry(
                    scored_items=scored,
                    categories=categories,
                    fetched_at=datetime.now(timezone.utc),
                    fund_names=fund_names or [],
                    sectors=sectors or [],
                )
                logger.info(
                    "News cache refreshed: %d items, %d categories",
                    len(scored),
                    len(categories),
                )
            except Exception as e:
                logger.error("Failed to refresh news cache: %s", e)
                if self._cache:
                    return self._format_response(self._cache)
                return {
                    "categories": {},
                    "staleness": "Unable to fetch news",
                    "last_updated": None,
                    "total_items": 0,
                    "error": str(e),
                }
            finally:
                self._fetching = False

        return self._format_response(self._cache)

    def get_fund_sentiment_score(self, fund_name: str, fund_sectors: list[str] | None = None) -> float:
        """Get sentiment adjustment for a specific fund from cached data."""
        if not self._cache:
            return 0.0
        return get_fund_sentiment(self._cache.scored_items, fund_name, fund_sectors)

    def _format_response(self, entry: NewsCacheEntry) -> dict:
        """Format cache entry for API response."""
        # Separate visible categories (sector, macro) from hidden (fund, equity, debt)
        visible_categories = {}
        hidden_categories = {}

        category_labels = {
            "sector": "📊 Sector Trends",
            "macro": "🌍 Market & Economy",
            "equity": "📈 Equity Markets",
            "debt": "🏦 Debt & Bond Markets",
            "fund": "🏢 Fund & AMC Updates",
            "trade": "🌐 Tariffs & Trade",
            "geopolitical": "🛡️ Geopolitical Risk",
            "supply_chain": "🚢 Supply Chains",
            "commodity": "🛢️ Energy & Commodities",
        }

        for cat, data in entry.categories.items():
            labeled = data.to_dict()
            labeled["label"] = category_labels.get(cat, cat.title())
            # Show fund, sector, macro, equity to user; only hide debt if low impact
            if cat in (
                "sector", "macro", "fund", "equity", "trade",
                "geopolitical", "supply_chain", "commodity",
            ):
                visible_categories[cat] = labeled
            else:
                hidden_categories[cat] = labeled

        # Top news items for display — all categories, prioritize fund-relevant
        display_news = [
            sn.to_dict() for sn in entry.scored_items
            if sn.impact_level in ("high", "medium")
        ]
        # Sort: fund first, then by sentiment strength
        display_news.sort(key=lambda x: (
            0 if x["category"] == "fund" else 1 if x["category"] == "sector" else 2,
            -abs(x["sentiment_score"]),
        ))
        display_news = display_news[:15]

        # Overall market sentiment
        all_scores = [sn.sentiment_score for sn in entry.scored_items]
        overall_sentiment = sum(all_scores) / len(all_scores) if all_scores else 0

        return {
            "categories": visible_categories,
            "hidden_categories": hidden_categories,
            "display_news": display_news,
            "overall_sentiment": round(overall_sentiment, 2),
            "overall_label": (
                "Positive headline tone 🟢" if overall_sentiment > 0.15
                else "Negative headline tone 🔴" if overall_sentiment < -0.15
                else "Mixed headline tone 🟡"
            ),
            "interpretation": "Headline tone is descriptive context, not a market-return forecast.",
            "staleness": entry.staleness_text,
            "last_updated": entry.fetched_at.isoformat(),
            "total_items": len(entry.scored_items),
            "is_stale": entry.is_stale,
        }


# Singleton instance
news_cache = NewsCache()
