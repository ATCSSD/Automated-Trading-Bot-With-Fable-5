"""
Unit tests for the trading bot modules.
"""

import json
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime


# ── Signal Generator Tests ────────────────────────────────────────────

class TestSignalParsing:
    """Tests for Claude response parsing."""

    def test_parse_valid_json_buy(self):
        from src.ai.signal_generator import SignalGenerator

        # Mock the Anthropic client so we don't need a real API key
        with patch("src.ai.signal_generator.settings") as mock_settings:
            mock_settings.ANTHROPIC_API_KEY = "test-key"
            mock_settings.CLAUDE_MODEL = "claude-sonnet-4-20250514"
            mock_settings.MIN_CONFIDENCE = 0.6

            with patch("anthropic.Anthropic"):
                gen = SignalGenerator()

        raw = json.dumps({
            "signal": "BUY",
            "confidence": 0.78,
            "reasoning": "Strong bullish momentum with RSI rising",
            "entry_price": 150.25,
            "stop_loss": 147.50,
            "take_profit": 158.00,
            "position_size_pct": 8.0,
            "risk_reward_ratio": 2.8,
            "timeframe": "2-3 days",
            "key_factors": ["RSI oversold", "SMA crossover"],
            "risks": ["Market volatility"],
        })

        signal = gen._parse_response("AAPL", raw)

        assert signal is not None
        assert signal.symbol == "AAPL"
        assert signal.signal == "BUY"
        assert signal.confidence == 0.78
        assert signal.entry_price == 150.25
        assert signal.stop_loss == 147.50
        assert signal.take_profit == 158.00
        assert signal.is_actionable is True

    def test_parse_hold_signal(self):
        from src.ai.signal_generator import SignalGenerator

        with patch("src.ai.signal_generator.settings") as mock_settings:
            mock_settings.ANTHROPIC_API_KEY = "test-key"
            mock_settings.CLAUDE_MODEL = "claude-sonnet-4-20250514"
            mock_settings.MIN_CONFIDENCE = 0.6

            with patch("anthropic.Anthropic"):
                gen = SignalGenerator()

        raw = json.dumps({
            "signal": "HOLD",
            "confidence": 0.45,
            "reasoning": "Conflicting indicators",
        })

        signal = gen._parse_response("TSLA", raw)

        assert signal is not None
        assert signal.signal == "HOLD"
        assert signal.is_actionable is False

    def test_parse_json_with_code_fence(self):
        from src.ai.signal_generator import SignalGenerator

        with patch("src.ai.signal_generator.settings") as mock_settings:
            mock_settings.ANTHROPIC_API_KEY = "test-key"
            mock_settings.CLAUDE_MODEL = "claude-sonnet-4-20250514"
            mock_settings.MIN_CONFIDENCE = 0.6

            with patch("anthropic.Anthropic"):
                gen = SignalGenerator()

        raw = '```json\n{"signal": "SELL", "confidence": 0.7, "reasoning": "Bearish"}\n```'
        signal = gen._parse_response("NVDA", raw)

        assert signal is not None
        assert signal.signal == "SELL"

    def test_fallback_parse_from_text(self):
        from src.ai.signal_generator import SignalGenerator

        with patch("src.ai.signal_generator.settings") as mock_settings:
            mock_settings.ANTHROPIC_API_KEY = "test-key"
            mock_settings.CLAUDE_MODEL = "claude-sonnet-4-20250514"
            mock_settings.MIN_CONFIDENCE = 0.6

            with patch("anthropic.Anthropic"):
                gen = SignalGenerator()

        raw = "Based on my analysis, I recommend a BUY for this stock."
        signal = gen._fallback_parse("AAPL", raw)

        assert signal is not None
        assert signal.signal == "BUY"
        assert signal.confidence == 0.3  # Low confidence for fallback


# ── Risk Manager Tests ────────────────────────────────────────────────

class TestRiskManager:
    """Tests for risk management rules."""

    def _make_signal(self, signal="BUY", confidence=0.8, entry_price=150.0):
        from src.ai.signal_generator import TradingSignal

        return TradingSignal(
            symbol="AAPL",
            signal=signal,
            confidence=confidence,
            reasoning="Test signal",
            entry_price=entry_price,
            stop_loss=entry_price * 0.98,
            take_profit=entry_price * 1.06,
            position_size_pct=8.0,
            risk_reward_ratio=3.0,
        )

    def test_approve_valid_buy(self):
        from src.risk.risk_manager import RiskManager

        with patch("src.risk.risk_manager.settings") as mock_settings:
            mock_settings.MAX_POSITION_PCT = 10.0
            mock_settings.MAX_EXPOSURE_PCT = 60.0
            mock_settings.STOP_LOSS_PCT = 2.0
            mock_settings.TAKE_PROFIT_PCT = 6.0
            mock_settings.MIN_CONFIDENCE = 0.6
            mock_settings.MAX_DRAWDOWN_PCT = 5.0
            mock_settings.RISK_PROFILE = "conservative"

            rm = RiskManager()

        signal = self._make_signal()
        assessment = rm.evaluate_signal(
            signal=signal,
            portfolio_value=100000,
            current_exposure_pct=20.0,
        )

        assert assessment.approved is True
        assert assessment.adjusted_position_size > 0

    def test_reject_low_confidence(self):
        from src.risk.risk_manager import RiskManager

        with patch("src.risk.risk_manager.settings") as mock_settings:
            mock_settings.MAX_POSITION_PCT = 10.0
            mock_settings.MAX_EXPOSURE_PCT = 60.0
            mock_settings.STOP_LOSS_PCT = 2.0
            mock_settings.TAKE_PROFIT_PCT = 6.0
            mock_settings.MIN_CONFIDENCE = 0.6
            mock_settings.MAX_DRAWDOWN_PCT = 5.0
            mock_settings.RISK_PROFILE = "conservative"

            rm = RiskManager()

        signal = self._make_signal(confidence=0.3)
        assessment = rm.evaluate_signal(
            signal=signal,
            portfolio_value=100000,
            current_exposure_pct=20.0,
        )

        assert assessment.approved is False

    def test_reject_max_exposure(self):
        from src.risk.risk_manager import RiskManager

        with patch("src.risk.risk_manager.settings") as mock_settings:
            mock_settings.MAX_POSITION_PCT = 10.0
            mock_settings.MAX_EXPOSURE_PCT = 60.0
            mock_settings.STOP_LOSS_PCT = 2.0
            mock_settings.TAKE_PROFIT_PCT = 6.0
            mock_settings.MIN_CONFIDENCE = 0.6
            mock_settings.MAX_DRAWDOWN_PCT = 5.0
            mock_settings.RISK_PROFILE = "conservative"

            rm = RiskManager()

        signal = self._make_signal()
        assessment = rm.evaluate_signal(
            signal=signal,
            portfolio_value=100000,
            current_exposure_pct=60.0,  # Already at max
        )

        assert assessment.approved is False

    def test_reject_when_halted(self):
        from src.risk.risk_manager import RiskManager

        with patch("src.risk.risk_manager.settings") as mock_settings:
            mock_settings.MAX_POSITION_PCT = 10.0
            mock_settings.MAX_EXPOSURE_PCT = 60.0
            mock_settings.STOP_LOSS_PCT = 2.0
            mock_settings.TAKE_PROFIT_PCT = 6.0
            mock_settings.MIN_CONFIDENCE = 0.6
            mock_settings.MAX_DRAWDOWN_PCT = 5.0
            mock_settings.RISK_PROFILE = "conservative"

            rm = RiskManager()

        rm.is_halted = True
        signal = self._make_signal()
        assessment = rm.evaluate_signal(
            signal=signal,
            portfolio_value=100000,
            current_exposure_pct=0,
        )

        assert assessment.approved is False
        assert "HALTED" in assessment.reason

    def test_hold_signal_not_approved(self):
        from src.risk.risk_manager import RiskManager

        with patch("src.risk.risk_manager.settings") as mock_settings:
            mock_settings.MAX_POSITION_PCT = 10.0
            mock_settings.MAX_EXPOSURE_PCT = 60.0
            mock_settings.STOP_LOSS_PCT = 2.0
            mock_settings.TAKE_PROFIT_PCT = 6.0
            mock_settings.MIN_CONFIDENCE = 0.6
            mock_settings.MAX_DRAWDOWN_PCT = 5.0
            mock_settings.RISK_PROFILE = "conservative"

            rm = RiskManager()

        signal = self._make_signal(signal="HOLD")
        assessment = rm.evaluate_signal(
            signal=signal,
            portfolio_value=100000,
            current_exposure_pct=0,
        )

        assert assessment.approved is False


# ── Portfolio Tests ───────────────────────────────────────────────────

class TestPortfolio:
    """Tests for portfolio tracking."""

    def test_open_position(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)

        assert "AAPL" in p.positions
        assert p.positions["AAPL"].qty == 10
        assert p.cash == 98500.0  # 100000 - (10 * 150)

    def test_close_position_profit(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)
        pnl = p.close_position("AAPL", price=160.0)

        assert pnl == 100.0  # (160 - 150) * 10
        assert "AAPL" not in p.positions
        assert len(p.closed_trades) == 1

    def test_close_position_loss(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("TSLA", qty=5, price=200.0)
        pnl = p.close_position("TSLA", price=190.0)

        assert pnl == -50.0  # (190 - 200) * 5

    def test_total_value(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)
        p.update_prices({"AAPL": 160.0})

        # Cash: 98500, Position: 10 * 160 = 1600
        assert p.total_value == 100100.0

    def test_exposure_pct(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)
        p.update_prices({"AAPL": 150.0})

        # Exposure = (10 * 150) / 100000 * 100 = 1.5%
        assert abs(p.exposure_pct - 1.5) < 0.1

    def test_highest_price_tracking(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)
        assert p.positions["AAPL"].highest_price == 150.0

        p.update_prices({"AAPL": 155.0})
        assert p.positions["AAPL"].highest_price == 155.0

        # Price drops, peak should remain 155
        p.update_prices({"AAPL": 152.0})
        assert p.positions["AAPL"].highest_price == 155.0

    def test_partial_position_closure(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)
        p.open_position("AAPL", qty=10, price=150.0)
        pnl = p.close_position("AAPL", price=160.0, qty=5)

        assert pnl == 50.0  # (160 - 150) * 5
        assert p.positions["AAPL"].qty == 5
        assert p.cash == 99300.0  # 98500 + (5 * 160)


    def test_metrics(self):
        from src.trading.portfolio import Portfolio

        p = Portfolio(initial_cash=100000)

        # Win
        p.open_position("AAPL", qty=10, price=150.0)
        p.close_position("AAPL", price=160.0)

        # Loss
        p.open_position("TSLA", qty=5, price=200.0)
        p.close_position("TSLA", price=190.0)

        metrics = p.get_metrics()
        assert metrics.total_trades == 2
        assert metrics.winning_trades == 1
        assert metrics.losing_trades == 1
        assert metrics.win_rate == 50.0


# ── Market Data Tests ─────────────────────────────────────────────────

class TestMarketDataSnapshot:
    """Tests for MarketSnapshot."""

    def test_to_analysis_text(self):
        from src.data.market_data import MarketSnapshot

        snap = MarketSnapshot(
            symbol="AAPL",
            timestamp=datetime.now(),
            current_price=150.0,
            open_price=148.0,
            high_price=152.0,
            low_price=147.0,
            volume=50000000,
            change_pct=1.35,
            sma_20=148.5,
            sma_50=145.0,
            sma_200=140.0,
            rsi_14=55.0,
        )

        text = snap.to_analysis_text()

        assert "AAPL" in text
        assert "$150.00" in text
        assert "RSI(14): 55.0" in text
        assert "NEUTRAL" in text  # RSI 55 is neutral


# ── Event Aggregator Tests ────────────────────────────────────────────

class TestEventAggregator:
    """Tests for EventAggregator sentiment analysis and feed parsing helpers."""

    def test_detect_basic_sentiment(self):
        from src.data.event_aggregator import EventAggregator

        agg = EventAggregator()

        assert agg._detect_basic_sentiment("Market is bullish after FED cuts rates") == "positive"
        assert agg._detect_basic_sentiment("Downgrade and loss predicted for the stock") == "negative"
        assert agg._detect_basic_sentiment("AAPL plans new store opening in Seattle") == "neutral"

    def test_extract_xml_tag(self):
        from src.data.event_aggregator import EventAggregator

        agg = EventAggregator()

        xml = "<item><title>Test News Title</title><link>http://test.com</link></item>"
        assert agg._extract_xml_tag(xml, "title") == "Test News Title"
        assert agg._extract_xml_tag(xml, "link") == "http://test.com"
        assert agg._extract_xml_tag(xml, "nonexistent") == ""

