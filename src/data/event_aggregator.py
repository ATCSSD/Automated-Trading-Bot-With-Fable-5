"""
Event Aggregator for fetching market, macro, and corporate events daily.
Collects data from Polymarket, SEC EDGAR, Fed press, Bloomberg/X (via search RSS), and BBC.
"""

import json
import logging
import re
from datetime import datetime, timedelta
from typing import Optional

import requests

from config import settings

logger = logging.getLogger(__name__)

# Common ticker to CIK mapping for SEC EDGAR
TICKER_TO_CIK = {
    "AAPL": "0000320193",
    "TSLA": "0001318605",
    "NVDA": "0001045810",
    "MSFT": "0000789019",
    "GOOGL": "0001652044",
    "GOOG": "0001652044",
    "AMZN": "0001018724",
    "META": "0001326801",
    "NFLX": "0001065280",
    "AMD": "0000002488",
}


class EventAggregator:
    """Aggregates market and macro events from multiple external sources."""

    def __init__(self):
        self.user_agent = "shyamaldeepak deepakshyamal11@gmail.com"
        self.headers = {"User-Agent": self.user_agent}

    def aggregate_all_events(self, watchlist: list[str]) -> list[dict]:
        """
        Fetch and combine events from all configured sources.
        """
        all_events = []

        # 1. Fetch macro indicators from Polymarket
        all_events.extend(self.fetch_polymarket_events())

        # 2. Fetch Fed announcements
        all_events.extend(self.fetch_fed_news())

        # 3. Fetch BBC Business news
        all_events.extend(self.fetch_bbc_business())

        # 4. Fetch TradingView updates
        all_events.extend(self.fetch_tradingview_blog())

        # 5. Fetch SEC Filings, Bloomberg, and X (Twitter) for watchlist symbols
        for symbol in watchlist:
            all_events.extend(self.fetch_sec_filings(symbol))
            all_events.extend(self.fetch_bloomberg_news(symbol))
            all_events.extend(self.fetch_x_sentiment(symbol))

        logger.info(f"Aggregated {len(all_events)} external events")
        return all_events

    def fetch_polymarket_events(self) -> list[dict]:
        """Fetch general prediction market events from Polymarket Gamma API."""
        events = []
        try:
            url = "https://gamma-api.polymarket.com/events?limit=20&active=true"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                for item in data:
                    title = item.get("title", "")
                    description = item.get("description", "")
                    slug = item.get("slug", "")

                    # Look for macro/financial keywords
                    keywords = ["FED", "rate", "inflation", "CPI", "GDP", "market", "economy", "recession", "SEC"]
                    is_relevant = any(k.lower() in title.lower() or k.lower() in description.lower() for k in keywords)

                    if is_relevant:
                        events.append({
                            "source": "Polymarket",
                            "title": title,
                            "content": description or f"Prediction market event: {slug}",
                            "url": f"https://polymarket.com/event/{slug}",
                            "symbol": None,
                            "sentiment": "neutral",
                        })
            logger.info(f"Fetched {len(events)} Polymarket events")
        except Exception as e:
            logger.warning(f"Error fetching from Polymarket: {e}")
        return events

    def fetch_fed_news(self) -> list[dict]:
        """Fetch latest Federal Reserve press releases."""
        events = []
        try:
            url = "https://www.federalreserve.gov/feeds/pressall.xml"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                items = response.text.split("<item>")[1:]
                for item in items[:5]:
                    title = self._extract_xml_tag(item, "title")
                    desc = self._extract_xml_tag(item, "description")
                    link = self._extract_xml_tag(item, "link")

                    events.append({
                        "source": "Federal Reserve",
                        "title": title,
                        "content": desc,
                        "url": link,
                        "symbol": None,
                        "sentiment": self._detect_basic_sentiment(title + " " + desc),
                    })
            logger.info(f"Fetched {len(events)} Fed announcements")
        except Exception as e:
            logger.warning(f"Error fetching Fed news: {e}")
        return events

    def fetch_bbc_business(self) -> list[dict]:
        """Fetch business/market events from BBC."""
        events = []
        try:
            url = "https://feeds.bbci.co.uk/news/business/rss.xml"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                items = response.text.split("<item>")[1:]
                for item in items[:5]:
                    title = self._extract_xml_tag(item, "title")
                    desc = self._extract_xml_tag(item, "description")
                    link = self._extract_xml_tag(item, "link")

                    events.append({
                        "source": "BBC Business",
                        "title": title,
                        "content": desc,
                        "url": link,
                        "symbol": None,
                        "sentiment": self._detect_basic_sentiment(title + " " + desc),
                    })
            logger.info(f"Fetched {len(events)} BBC Business events")
        except Exception as e:
            logger.warning(f"Error fetching BBC news: {e}")
        return events

    def fetch_tradingview_blog(self) -> list[dict]:
        """Fetch general analysis/ideas from TradingView blog."""
        events = []
        try:
            url = "https://www.tradingview.com/blog/en/feed/"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                items = response.text.split("<item>")[1:]
                for item in items[:3]:
                    title = self._extract_xml_tag(item, "title")
                    desc = self._extract_xml_tag(item, "description")
                    link = self._extract_xml_tag(item, "link")

                    events.append({
                        "source": "TradingView",
                        "title": title,
                        "content": desc[:300] + "..." if len(desc) > 300 else desc,
                        "url": link,
                        "symbol": None,
                        "sentiment": "neutral",
                    })
            logger.info(f"Fetched {len(events)} TradingView events")
        except Exception as e:
            logger.warning(f"Error fetching TradingView blog: {e}")
        return events

    def fetch_sec_filings(self, symbol: str) -> list[dict]:
        """Fetch recent SEC annual/quarterly reports for a symbol."""
        events = []
        cik = TICKER_TO_CIK.get(symbol.upper())
        if not cik:
            return events

        try:
            # EDGAR submissions API
            url = f"https://data.sec.gov/submissions/CIK{cik}.json"
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                filings = data.get("filings", {}).get("recent", {})

                # Scan filings from the last 3 days
                three_days_ago = datetime.now() - timedelta(days=3)

                for idx, form in enumerate(filings.get("form", [])):
                    if form in ("10-K", "10-Q"):
                        filing_date_str = filings.get("filingDate", [])[idx]
                        filing_date = datetime.strptime(filing_date_str, "%Y-%m-%d")

                        if filing_date >= three_days_ago:
                            doc_num = filings.get("accessionNumber", [])[idx]
                            doc_num_no_dashes = doc_num.replace("-", "")
                            primary_doc = filings.get("primaryDocument", [])[idx]

                            filing_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{doc_num_no_dashes}/{primary_doc}"

                            events.append({
                                "source": "SEC EDGAR",
                                "title": f"{symbol} Filed Form {form}",
                                "content": f"{symbol} has submitted regulatory filing Form {form} on {filing_date_str}.",
                                "url": filing_url,
                                "symbol": symbol,
                                "sentiment": "neutral",
                            })
            logger.info(f"Checked SEC filings for {symbol}: found {len(events)}")
        except Exception as e:
            logger.warning(f"Error checking SEC filings for {symbol}: {e}")
        return events

    def fetch_bloomberg_news(self, symbol: str) -> list[dict]:
        """Fetch symbol-specific Bloomberg news via Google News RSS search proxy."""
        events = []
        try:
            # Query for Bloomberg articles for specific symbol within last 24h
            query = f"when:24h+allinurl:bloomberg.com+{symbol}"
            url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                items = response.text.split("<item>")[1:]
                for item in items[:2]:
                    title = self._extract_xml_tag(item, "title")
                    link = self._extract_xml_tag(item, "link")

                    events.append({
                        "source": "Bloomberg",
                        "title": title,
                        "content": f"Recent Bloomberg coverage on {symbol}.",
                        "url": link,
                        "symbol": symbol,
                        "sentiment": self._detect_basic_sentiment(title),
                    })
            logger.info(f"Fetched {len(events)} Bloomberg events for {symbol}")
        except Exception as e:
            logger.warning(f"Error fetching Bloomberg news for {symbol}: {e}")
        return events

    def fetch_x_sentiment(self, symbol: str) -> list[dict]:
        """Fetch X (Twitter) stock sentiment via Google News RSS search proxy."""
        events = []
        try:
            query = f"site:twitter.com+{symbol}+stock"
            url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                items = response.text.split("<item>")[1:]
                for item in items[:2]:
                    title = self._extract_xml_tag(item, "title")
                    link = self._extract_xml_tag(item, "link")

                    # Basic parsing of username from Twitter headline structure
                    events.append({
                        "source": "X/Twitter",
                        "title": f"Community update: {symbol}",
                        "content": title,
                        "url": link,
                        "symbol": symbol,
                        "sentiment": self._detect_basic_sentiment(title),
                    })
            logger.info(f"Fetched {len(events)} X/Twitter events for {symbol}")
        except Exception as e:
            logger.warning(f"Error fetching X/Twitter sentiment for {symbol}: {e}")
        return events

    @staticmethod
    def _extract_xml_tag(xml: str, tag: str) -> str:
        """Extract text content from a simple XML tag."""
        try:
            start = xml.index(f"<{tag}>") + len(f"<{tag}>")
            end = xml.index(f"</{tag}>")
            text = xml[start:end].strip()
            if text.startswith("<![CDATA["):
                text = text[9:]
            if text.endswith("]]>"):
                text = text[:-3]
            return text
        except (ValueError, IndexError):
            return ""

    @staticmethod
    def _detect_basic_sentiment(text: str) -> str:
        """Simple rules-based sentiment analyzer."""
        text_lower = text.lower()
        pos_words = ["bullish", "upgrade", "outperform", "growth", "profit", "positive", "surge", "gain", "high", "success", "cut rates", "dovish"]
        neg_words = ["bearish", "downgrade", "underperform", "loss", "negative", "drop", "decline", "fall", "low", "failure", "hike rates", "hawkish"]

        pos_count = sum(1 for w in pos_words if w in text_lower)
        neg_count = sum(1 for w in neg_words if w in text_lower)

        if pos_count > neg_count:
            return "positive"
        elif neg_count > pos_count:
            return "negative"
        return "neutral"
