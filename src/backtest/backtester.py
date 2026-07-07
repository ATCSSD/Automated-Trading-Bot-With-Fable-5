"""
Backtesting engine.
Replays historical data through the signal generator and simulates trades.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import pandas as pd

from config import settings
from src.ai.prompts import SYSTEM_PROMPT, build_backtest_prompt
from src.data.market_data import MarketDataFetcher, MarketSnapshot
from src.trading.portfolio import Portfolio

logger = logging.getLogger(__name__)


@dataclass
class BacktestResult:
    """Results from a backtest run."""

    symbol: str
    period: str
    start_date: str
    end_date: str
    initial_capital: float
    final_value: float
    total_return: float
    total_return_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    max_drawdown: float
    buy_hold_return: float
    buy_hold_return_pct: float
    signals: list = field(default_factory=list)
    equity_curve: list = field(default_factory=list)

    def summary(self) -> str:
        """Human-readable backtest summary."""
        lines = [
            f"\n{'=' * 60}",
            f"  BACKTEST RESULTS -- {self.symbol} ({self.period})",
            f"  {self.start_date} -> {self.end_date}",
            f"{'=' * 60}",
            f"  Initial Capital:    ${self.initial_capital:,.2f}",
            f"  Final Value:        ${self.final_value:,.2f}",
            f"  Total Return:       ${self.total_return:,.2f} ({self.total_return_pct:+.2f}%)",
            f"  Buy & Hold Return:  ${self.buy_hold_return:,.2f} ({self.buy_hold_return_pct:+.2f}%)",
            f"{'-' * 60}",
            f"  Total Trades:       {self.total_trades}",
            f"  Winning Trades:     {self.winning_trades}",
            f"  Losing Trades:      {self.losing_trades}",
            f"  Win Rate:           {self.win_rate:.1f}%",
            f"  Max Drawdown:       {self.max_drawdown:.2f}%",
            f"{'=' * 60}",
        ]

        # Strategy vs buy-and-hold comparison
        if self.total_return_pct > self.buy_hold_return_pct:
            lines.append(f"  [OK] Strategy OUTPERFORMED buy-and-hold by {self.total_return_pct - self.buy_hold_return_pct:.2f}%")
        else:
            lines.append(f"  [X] Strategy UNDERPERFORMED buy-and-hold by {self.buy_hold_return_pct - self.total_return_pct:.2f}%")

        lines.append(f"{'=' * 60}\n")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "period": self.period,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "initial_capital": self.initial_capital,
            "final_value": self.final_value,
            "total_return": self.total_return,
            "total_return_pct": self.total_return_pct,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": self.win_rate,
            "max_drawdown": self.max_drawdown,
            "buy_hold_return": self.buy_hold_return,
            "buy_hold_return_pct": self.buy_hold_return_pct,
        }


class Backtester:
    """Backtesting engine that replays historical data."""

    def __init__(self, initial_capital: float = 100000.0):
        self.initial_capital = initial_capital
        self.data_fetcher = MarketDataFetcher()

    def run(
        self,
        symbol: str,
        period: str = "6mo",
        interval: str = "1d",
        use_ai: bool = False,
        signal_generator=None,
    ) -> Optional[BacktestResult]:
        """
        Run a backtest on historical data.

        Args:
            symbol: Stock ticker
            period: Historical period (e.g., "6mo", "1y", "2y")
            interval: Data interval (e.g., "1d", "1h")
            use_ai: Whether to use Claude AI for signals (costs API tokens)
            signal_generator: SignalGenerator instance (required if use_ai=True)

        Returns:
            BacktestResult with performance metrics
        """
        logger.info(f"Starting backtest: {symbol} | Period: {period} | Interval: {interval}")

        # Fetch historical data
        df = self.data_fetcher.get_historical_data(symbol, period, interval)
        if df is None or len(df) < 50:
            logger.error(f"Insufficient data for backtesting {symbol}")
            return None

        # Run the backtest
        portfolio = Portfolio(initial_cash=self.initial_capital)
        signals = []
        equity_curve = []

        # Need at least 200 bars for SMA(200)
        lookback = 200
        start_idx = min(lookback, len(df) - 10)

        for i in range(start_idx, len(df)):
            current_bar = df.iloc[i]
            historical_slice = df.iloc[max(0, i - lookback):i + 1]

            current_price = float(current_bar["close"])

            # Update portfolio prices
            portfolio.update_prices({symbol: current_price})
            equity_curve.append({
                "date": str(current_bar.name),
                "equity": portfolio.total_value,
            })

            # Generate signal
            if use_ai and signal_generator:
                signal = self._get_ai_signal(signal_generator, symbol, historical_slice)
            else:
                signal = self._get_technical_signal(symbol, historical_slice)

            if signal:
                signals.append({
                    "date": str(current_bar.name),
                    "signal": signal["signal"],
                    "confidence": signal["confidence"],
                    "price": current_price,
                })

                # Execute signal
                if signal["signal"] == "BUY" and symbol not in portfolio.positions:
                    # Sizing based on risk profile
                    alloc_pct = 0.02 if getattr(settings, "RISK_PROFILE", "conservative") == "conservative" else 0.15
                    position_value = portfolio.total_value * alloc_pct
                    qty = int(position_value / current_price)
                    if qty > 0:
                        portfolio.open_position(symbol, qty, current_price)

                elif signal["signal"] == "SELL" and symbol in portfolio.positions:
                    portfolio.close_position(symbol, current_price)

            # Check stop-loss and take-profit for open positions
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pnl_pct = pos.unrealized_pnl_pct

                # A. Scale-out profit target (take 50% profit, set stop to break-even)
                if not pos.scaled_out and pnl_pct >= getattr(settings, "SCALE_OUT_PCT", 3.0):
                    logger.info(f"   [SCALE-OUT] Booking 50% profit at +{pnl_pct:.2f}%")
                    portfolio.close_position(symbol, current_price, qty=pos.qty * 0.5)
                    pos.scaled_out = True
                    pos.break_even_active = True
                    pos.highest_price = current_price

                # B. Trailing Stop-Loss check
                drop_from_peak = ((pos.highest_price - current_price) / pos.highest_price) * 100
                trailing_limit = getattr(settings, "TRAILING_STOP_PCT", 1.5)

                # C. Stop-Loss Trigger (either trailing stop or break-even stop)
                is_stop_triggered = False
                stop_reason = ""

                if pos.break_even_active and current_price <= pos.avg_entry_price:
                    is_stop_triggered = True
                    stop_reason = f"Break-even stop triggered at ${current_price:.2f}"
                elif drop_from_peak >= trailing_limit:
                    is_stop_triggered = True
                    stop_reason = f"Trailing stop triggered: dropped {drop_from_peak:.2f}% from peak ${pos.highest_price:.2f}"

                # D. Scale-in (DCA backup buy) if price dips but remains positive
                elif not pos.break_even_active and pnl_pct <= -getattr(settings, "SCALE_IN_PCT", 1.5):
                    if getattr(pos, "scaled_in", False) is False:
                        # scale in with 50% of original position value
                        alloc_pct = 0.02 if getattr(settings, "RISK_PROFILE", "conservative") == "conservative" else 0.15
                        backup_value = portfolio.total_value * alloc_pct * 0.5
                        backup_qty = int(backup_value / current_price)
                        if backup_qty > 0:
                            logger.info(f"   [SCALE-IN BACKUP] Averaging down on dip of {pnl_pct:.2f}% at ${current_price:.2f}")
                            portfolio.open_position(symbol, backup_qty, current_price)
                            pos.scaled_in = True

                # E. Execute exit
                if is_stop_triggered:
                    portfolio.close_position(symbol, current_price)
                    logger.info(f"   [STOP EXIT] {stop_reason}")

                # F. Final static take-profit fallback
                elif pnl_pct >= getattr(settings, "TAKE_PROFIT_PCT", 6.0):
                    portfolio.close_position(symbol, current_price)
                    logger.info(f"   [PROFIT EXIT] Take-profit hit at +{pnl_pct:.2f}%")

        # Close any remaining positions at last price
        last_price = float(df.iloc[-1]["close"])
        if symbol in portfolio.positions:
            portfolio.close_position(symbol, last_price)

        # Calculate buy-and-hold return
        first_price = float(df.iloc[start_idx]["close"])
        buy_hold_return = last_price - first_price
        buy_hold_return_pct = (buy_hold_return / first_price) * 100

        # Build result
        metrics = portfolio.get_metrics()

        result = BacktestResult(
            symbol=symbol,
            period=period,
            start_date=str(df.index[start_idx]),
            end_date=str(df.index[-1]),
            initial_capital=self.initial_capital,
            final_value=portfolio.total_value,
            total_return=metrics.total_pnl,
            total_return_pct=metrics.total_pnl_pct,
            total_trades=metrics.total_trades,
            winning_trades=metrics.winning_trades,
            losing_trades=metrics.losing_trades,
            win_rate=metrics.win_rate,
            max_drawdown=portfolio._calculate_max_drawdown(),
            buy_hold_return=buy_hold_return * int(self.initial_capital * 0.10 / first_price),
            buy_hold_return_pct=buy_hold_return_pct,
            signals=signals,
            equity_curve=equity_curve,
        )

        logger.info(result.summary())
        return result

    def _get_technical_signal(self, symbol: str, df: pd.DataFrame) -> Optional[dict]:
        """Generate a signal using basic technical rules (no AI)."""
        if len(df) < 50:
            return None

        latest = df.iloc[-1]

        # Compute basic indicators
        sma_20 = df["close"].rolling(20).mean().iloc[-1]
        sma_50 = df["close"].rolling(50).mean().iloc[-1]
        price = float(latest["close"])

        # RSI calculation
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean().iloc[-1]
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean().iloc[-1]
        rsi = 100 - (100 / (1 + gain / loss)) if loss != 0 else 50

        # Simple rules-based signal
        confidence = 0.5
        signal = "HOLD"

        # Bullish: price above SMA20, SMA20 above SMA50, RSI not overbought
        if price > sma_20 and sma_20 > sma_50 and rsi < 70:
            signal = "BUY"
            confidence = min(0.8, 0.5 + (price - sma_20) / sma_20)

        # Bearish: price below SMA20, SMA20 below SMA50, RSI not oversold
        elif price < sma_20 and sma_20 < sma_50 and rsi > 30:
            signal = "SELL"
            confidence = min(0.8, 0.5 + (sma_20 - price) / sma_20)

        if signal == "HOLD":
            return None

        return {"signal": signal, "confidence": confidence}

    def _get_ai_signal(self, signal_generator, symbol: str, df: pd.DataFrame) -> Optional[dict]:
        """Generate a signal using Claude AI (costs API tokens)."""
        try:
            # Build a mini snapshot from historical data
            computed_df = self.data_fetcher._compute_indicators(df.copy())
            snapshot = self.data_fetcher._build_snapshot(symbol, computed_df)

            signal = signal_generator.generate_signal(
                snapshot=snapshot,
                include_news=False,  # No news for backtesting
            )

            if signal:
                return {"signal": signal.signal, "confidence": signal.confidence}
        except Exception as e:
            logger.debug(f"AI signal error in backtest: {e}")

        return None
