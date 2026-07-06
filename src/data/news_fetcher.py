"""
News fetcher for financial sentiment analysis.
Uses NewsAPI when available, falls back to RSS feeds.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import requests

from config import settings

logger = logging.getLogger(__name__)

# Free RSS sources as fallback
RSS_FEEDS = {
    "yahoo_finance": "https://finance.yahoo.com/news/rssindex",
    "google_finance": "https://news.google.com/rss/search?q=stock+market&hl=en-US&gl=US&ceid=US:en",
}


@dataclass
class NewsArticle:
    """A single news article."""

    title: str
    description: str
    source: str
    url: str
    published_at: str
    relevance_symbol: Optional[str] = None


class NewsFetcher:
    """Fetches financial news for sentiment analysis."""

    def __init__(self):
        self.api_key = settings.NEWSAPI_KEY
        self.base_url = "https://newsapi.org/v2"

    def get_news_for_symbol(self, symbol: str, max_articles: int = 10) -> list[NewsArticle]:
        """
        Fetch recent news articles related to a stock symbol.

        Args:
            symbol: Stock ticker (e.g. "AAPL")
            max_articles: Maximum number of articles to return

        Returns:
            List of NewsArticle objects
        """
        articles = []

        # Try NewsAPI first
        if self.api_key and self.api_key != "your_newsapi_key_here":
            articles = self._fetch_from_newsapi(symbol, max_articles)

        # Fallback to free RSS
        if not articles:
            articles = self._fetch_from_rss(symbol, max_articles)

        return articles[:max_articles]

    def get_market_news(self, max_articles: int = 15) -> list[NewsArticle]:
        """Fetch general market news."""
        if self.api_key and self.api_key != "your_newsapi_key_here":
            return self._fetch_from_newsapi("stock market", max_articles)
        return self._fetch_from_rss("market", max_articles)

    def format_for_ai(self, articles: list[NewsArticle]) -> str:
        """Format news articles as text for the AI prompt."""
        if not articles:
            return "No recent news available."

        lines = ["=== Recent News Headlines ==="]
        for i, article in enumerate(articles, 1):
            lines.append(f"\n{i}. [{article.source}] {article.title}")
            if article.description:
                # Truncate long descriptions
                desc = article.description[:200]
                if len(article.description) > 200:
                    desc += "..."
                lines.append(f"   {desc}")
            lines.append(f"   Published: {article.published_at}")

        return "\n".join(lines)

    def _fetch_from_newsapi(self, query: str, max_articles: int) -> list[NewsArticle]:
        """Fetch news from NewsAPI.org."""
        try:
            # Search for articles from the last 3 days
            from_date = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")

            params = {
                "q": query,
                "from": from_date,
                "sortBy": "relevancy",
                "language": "en",
                "pageSize": max_articles,
                "apiKey": self.api_key,
            }

            response = requests.get(
                f"{self.base_url}/everything",
                params=params,
                timeout=10,
            )
            response.raise_for_status()
            data = response.json()

            articles = []
            for item in data.get("articles", []):
                articles.append(
                    NewsArticle(
                        title=item.get("title", ""),
                        description=item.get("description", ""),
                        source=item.get("source", {}).get("name", "Unknown"),
                        url=item.get("url", ""),
                        published_at=item.get("publishedAt", ""),
                        relevance_symbol=query if len(query) <= 5 else None,
                    )
                )

            logger.info(f"Fetched {len(articles)} articles from NewsAPI for '{query}'")
            return articles

        except Exception as e:
            logger.warning(f"NewsAPI error: {e}")
            return []

    def _fetch_from_rss(self, query: str, max_articles: int) -> list[NewsArticle]:
        """Fetch news from free RSS feeds as fallback."""
        articles = []

        try:
            # Use Google News RSS with search query
            url = f"https://news.google.com/rss/search?q={query}+stock&hl=en-US&gl=US&ceid=US:en"
            response = requests.get(url, timeout=10)
            response.raise_for_status()

            # Simple XML parsing (no external dependency)
            content = response.text
            items = content.split("<item>")[1:]  # Skip header

            for item_xml in items[:max_articles]:
                title = self._extract_xml_tag(item_xml, "title")
                link = self._extract_xml_tag(item_xml, "link")
                pub_date = self._extract_xml_tag(item_xml, "pubDate")
                source = self._extract_xml_tag(item_xml, "source")

                if title:
                    articles.append(
                        NewsArticle(
                            title=title,
                            description="",
                            source=source or "Google News",
                            url=link or "",
                            published_at=pub_date or "",
                            relevance_symbol=query if len(query) <= 5 else None,
                        )
                    )

            logger.info(f"Fetched {len(articles)} articles from RSS for '{query}'")

        except Exception as e:
            logger.warning(f"RSS fetch error: {e}")

        return articles

    @staticmethod
    def _extract_xml_tag(xml: str, tag: str) -> str:
        """Extract text content from a simple XML tag."""
        try:
            start = xml.index(f"<{tag}>") + len(f"<{tag}>")
            end = xml.index(f"</{tag}>")
            text = xml[start:end].strip()
            # Remove CDATA wrappers
            if text.startswith("<![CDATA["):
                text = text[9:]
            if text.endswith("]]>"):
                text = text[:-3]
            return text
        except (ValueError, IndexError):
            return ""
