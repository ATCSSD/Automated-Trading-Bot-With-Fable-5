"""
Claude AI Signal Generator.
The core engine that sends market data to Claude and parses trading signals.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import anthropic

from config import settings
from src.ai.prompts import SYSTEM_PROMPT, build_analysis_prompt
from src.data.market_data import MarketSnapshot
from src.data.news_fetcher import NewsFetcher

logger = logging.getLogger(__name__)


@dataclass
class TradingSignal:
    """Structured trading signal from Claude AI."""

    symbol: str
    signal: str  # BUY, SELL, HOLD
    confidence: float
    reasoning: str
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    position_size_pct: float = 5.0
    risk_reward_ratio: float = 0.0
    timeframe: str = "unknown"
    key_factors: list = field(default_factory=list)
    risks: list = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)
    raw_response: str = ""

    @property
    def is_actionable(self) -> bool:
        """Check if signal is actionable (not HOLD and above min confidence)."""
        return self.signal in ("BUY", "SELL") and self.confidence >= settings.MIN_CONFIDENCE

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "symbol": self.symbol,
            "signal": self.signal,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "position_size_pct": self.position_size_pct,
            "risk_reward_ratio": self.risk_reward_ratio,
            "timeframe": self.timeframe,
            "key_factors": json.dumps(self.key_factors),
            "risks": json.dumps(self.risks),
            "timestamp": self.timestamp.isoformat(),
        }

    def summary(self) -> str:
        """Human-readable signal summary."""
        emoji = {"BUY": "🟢", "SELL": "🔴", "HOLD": "🟡"}.get(self.signal, "⚪")
        lines = [
            f"{emoji} {self.signal} {self.symbol} | Confidence: {self.confidence:.0%}",
            f"   Entry: ${self.entry_price:.2f}" if self.entry_price else "",
            f"   Stop-Loss: ${self.stop_loss:.2f}" if self.stop_loss else "",
            f"   Take-Profit: ${self.take_profit:.2f}" if self.take_profit else "",
            f"   R/R Ratio: {self.risk_reward_ratio:.1f}" if self.risk_reward_ratio else "",
            f"   Timeframe: {self.timeframe}",
            f"   Reasoning: {self.reasoning[:150]}...",
        ]
        return "\n".join(line for line in lines if line)


class SignalGenerator:
    """Generates trading signals using Claude AI."""

    def __init__(self):
        if not settings.ANTHROPIC_API_KEY:
            raise ValueError(
                "ANTHROPIC_API_KEY not set. Please add it to your .env file."
            )

        self.client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        self.model = settings.CLAUDE_MODEL
        self.news_fetcher = NewsFetcher()
        self._request_count = 0
        self._last_request_time = 0.0

    def generate_signal(
        self,
        snapshot: MarketSnapshot,
        portfolio_context: str = "",
        include_news: bool = True,
        external_events: list[dict] = None,
    ) -> Optional[TradingSignal]:
        """
        Generate a trading signal for a market snapshot.

        Args:
            snapshot: MarketSnapshot with price data and indicators
            portfolio_context: Current portfolio state text
            include_news: Whether to fetch and include news sentiment
            external_events: Additional macro/external events from various sources

        Returns:
            TradingSignal or None on failure
        """
        try:
            # Rate limiting: minimum 1 second between requests
            self._rate_limit()

            # Build context
            market_text = snapshot.to_analysis_text()

            news_text = ""
            if include_news:
                articles = self.news_fetcher.get_news_for_symbol(snapshot.symbol)
                news_text = self.news_fetcher.format_for_ai(articles)

            if external_events:
                news_text += "\n\n=== External Events & Macro Sentiment ==="
                for idx, ev in enumerate(external_events, 1):
                    sym_info = f" (Ticker: {ev['symbol']})" if ev.get("symbol") else ""
                    news_text += f"\n{idx}. [{ev['source']}] {ev['title']}{sym_info}"
                    news_text += f"\n   Content: {ev.get('content', '')}"
                    news_text += f"\n   Sentiment: {ev.get('sentiment', 'neutral').upper()}"

            # Build prompt
            prompt = build_analysis_prompt(
                market_data_text=market_text,
                news_text=news_text,
                portfolio_text=portfolio_context,
                max_position_pct=settings.MAX_POSITION_PCT,
                stop_loss_pct=settings.STOP_LOSS_PCT,
                take_profit_pct=settings.TAKE_PROFIT_PCT,
                min_confidence=settings.MIN_CONFIDENCE,
            )

            # Call Claude API
            logger.info(f"Requesting signal for {snapshot.symbol} from Claude ({self.model})...")

            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )

            self._request_count += 1

            # Extract and parse response
            raw_text = response.content[0].text.strip()
            signal = self._parse_response(snapshot.symbol, raw_text)

            if signal:
                logger.info(f"Signal generated: {signal.summary()}")

            return signal

        except anthropic.APIError as e:
            logger.error(f"Claude API error: {e}")
            return None
        except Exception as e:
            logger.error(f"Signal generation error for {snapshot.symbol}: {e}")
            return None

    def generate_signals_batch(
        self,
        snapshots: list[MarketSnapshot],
        portfolio_context: str = "",
    ) -> list[TradingSignal]:
        """Generate signals for multiple symbols."""
        signals = []
        for snapshot in snapshots:
            signal = self.generate_signal(snapshot, portfolio_context)
            if signal:
                signals.append(signal)
        return signals

    def _parse_response(self, symbol: str, raw_text: str) -> Optional[TradingSignal]:
        """Parse Claude's JSON response into a TradingSignal."""
        try:
            # Clean potential markdown code fences
            text = raw_text.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

            # Handle json prefix
            if text.startswith("json"):
                text = text[4:].strip()

            data = json.loads(text)

            # Validate required fields
            signal_type = data.get("signal", "HOLD").upper()
            if signal_type not in ("BUY", "SELL", "HOLD"):
                logger.warning(f"Invalid signal type: {signal_type}, defaulting to HOLD")
                signal_type = "HOLD"

            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.5))))

            return TradingSignal(
                symbol=symbol,
                signal=signal_type,
                confidence=confidence,
                reasoning=data.get("reasoning", "No reasoning provided"),
                entry_price=data.get("entry_price"),
                stop_loss=data.get("stop_loss"),
                take_profit=data.get("take_profit"),
                position_size_pct=float(data.get("position_size_pct", 5.0)),
                risk_reward_ratio=float(data.get("risk_reward_ratio", 0.0)),
                timeframe=data.get("timeframe", "unknown"),
                key_factors=data.get("key_factors", []),
                risks=data.get("risks", []),
                timestamp=datetime.now(),
                raw_response=raw_text,
            )

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Claude response as JSON: {e}")
            logger.debug(f"Raw response: {raw_text[:500]}")

            # Attempt to extract signal from free-text response
            return self._fallback_parse(symbol, raw_text)

        except Exception as e:
            logger.error(f"Error parsing signal response: {e}")
            return None

    def _fallback_parse(self, symbol: str, text: str) -> Optional[TradingSignal]:
        """Attempt to extract a signal from non-JSON response."""
        text_upper = text.upper()

        if "BUY" in text_upper and "SELL" not in text_upper:
            signal_type = "BUY"
        elif "SELL" in text_upper and "BUY" not in text_upper:
            signal_type = "SELL"
        else:
            signal_type = "HOLD"

        return TradingSignal(
            symbol=symbol,
            signal=signal_type,
            confidence=0.3,  # Low confidence for fallback parsing
            reasoning=f"Parsed from free-text response: {text[:200]}",
            timestamp=datetime.now(),
            raw_response=text,
        )

    def _rate_limit(self):
        """Enforce minimum delay between API requests."""
        elapsed = time.time() - self._last_request_time
        if elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        self._last_request_time = time.time()
