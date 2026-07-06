"""
Order execution module.
Interfaces with Alpaca API for paper/live trading.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from config import settings
from src.ai.signal_generator import TradingSignal
from src.risk.risk_manager import RiskAssessment

logger = logging.getLogger(__name__)


@dataclass
class Order:
    """Represents a submitted order."""

    id: str
    symbol: str
    side: str  # buy, sell
    qty: float
    order_type: str  # market, limit, stop
    status: str  # pending, filled, cancelled, rejected
    filled_price: Optional[float] = None
    submitted_at: datetime = field(default_factory=datetime.now)
    filled_at: Optional[datetime] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class TradingExecutor:
    """Executes trades via Alpaca API or logs signals in signal-only mode."""

    def __init__(self):
        self.mode = settings.TRADING_MODE
        self.alpaca_client = None
        self.orders: list[Order] = []

        if self.mode in ("paper-trade", "live-trade"):
            self._init_alpaca()

    def _init_alpaca(self):
        """Initialize Alpaca trading client."""
        try:
            from alpaca.trading.client import TradingClient

            self.alpaca_client = TradingClient(
                api_key=settings.ALPACA_API_KEY,
                secret_key=settings.ALPACA_SECRET_KEY,
                paper=settings.ALPACA_PAPER,
            )
            logger.info(
                f"Alpaca client initialized ({'PAPER' if settings.ALPACA_PAPER else 'LIVE'} mode)"
            )
        except ImportError:
            logger.error("alpaca-py not installed. Run: pip install alpaca-py")
            self.mode = "signals-only"
        except Exception as e:
            logger.error(f"Alpaca initialization failed: {e}")
            self.mode = "signals-only"

    def execute_signal(
        self,
        signal: TradingSignal,
        risk_assessment: RiskAssessment,
        portfolio_value: float,
    ) -> Optional[Order]:
        """
        Execute a trading signal based on current mode.

        Args:
            signal: The validated trading signal
            risk_assessment: Risk assessment with adjusted parameters
            portfolio_value: Current portfolio value for position sizing

        Returns:
            Order object if executed, None otherwise
        """
        if not risk_assessment.approved:
            logger.info(f"Signal not approved: {risk_assessment.reason}")
            return None

        # Calculate quantity
        position_value = portfolio_value * (risk_assessment.adjusted_position_size / 100)
        if signal.entry_price and signal.entry_price > 0:
            qty = int(position_value / signal.entry_price)
        else:
            qty = 1

        if qty <= 0:
            logger.warning(f"Calculated qty is 0 for {signal.symbol}")
            return None

        if self.mode == "signals-only":
            return self._log_signal_only(signal, qty, risk_assessment)
        elif self.mode in ("paper-trade", "live-trade"):
            return self._execute_alpaca(signal, qty, risk_assessment)
        else:
            logger.warning(f"Unknown trading mode: {self.mode}")
            return None

    def _log_signal_only(
        self, signal: TradingSignal, qty: int, risk: RiskAssessment
    ) -> Order:
        """Log the signal without executing (signal-only mode)."""
        order = Order(
            id=f"SIM-{datetime.now().strftime('%Y%m%d%H%M%S')}-{signal.symbol}",
            symbol=signal.symbol,
            side=signal.signal.lower(),
            qty=qty,
            order_type="market",
            status="simulated",
            filled_price=signal.entry_price,
            filled_at=datetime.now(),
            stop_loss=risk.adjusted_stop_loss,
            take_profit=risk.adjusted_take_profit,
        )

        self.orders.append(order)
        logger.info(
            f"📋 SIGNAL LOGGED (no execution): {signal.signal} {qty}x {signal.symbol} "
            f"@ ${signal.entry_price:.2f}"
        )
        return order

    def _execute_alpaca(
        self, signal: TradingSignal, qty: int, risk: RiskAssessment
    ) -> Optional[Order]:
        """Execute order via Alpaca API."""
        if not self.alpaca_client:
            logger.error("Alpaca client not initialized")
            return None

        try:
            from alpaca.trading.enums import OrderSide, TimeInForce
            from alpaca.trading.requests import MarketOrderRequest

            side = OrderSide.BUY if signal.signal == "BUY" else OrderSide.SELL

            order_request = MarketOrderRequest(
                symbol=signal.symbol,
                qty=qty,
                side=side,
                time_in_force=TimeInForce.GTC,
            )

            alpaca_order = self.alpaca_client.submit_order(order_data=order_request)

            order = Order(
                id=str(alpaca_order.id),
                symbol=signal.symbol,
                side=signal.signal.lower(),
                qty=qty,
                order_type="market",
                status=str(alpaca_order.status),
                filled_price=float(alpaca_order.filled_avg_price) if alpaca_order.filled_avg_price else signal.entry_price,
                submitted_at=datetime.now(),
                stop_loss=risk.adjusted_stop_loss,
                take_profit=risk.adjusted_take_profit,
            )

            self.orders.append(order)
            logger.info(
                f"✅ ORDER SUBMITTED: {signal.signal} {qty}x {signal.symbol} "
                f"via Alpaca (ID: {order.id})"
            )

            # Submit bracket orders for stop-loss and take-profit
            self._submit_bracket_orders(signal, qty, risk)

            return order

        except Exception as e:
            logger.error(f"Alpaca order execution failed: {e}")
            return None

    def _submit_bracket_orders(
        self, signal: TradingSignal, qty: int, risk: RiskAssessment
    ):
        """Submit stop-loss and take-profit orders."""
        if not self.alpaca_client:
            return

        try:
            from alpaca.trading.enums import OrderSide, TimeInForce
            from alpaca.trading.requests import StopOrderRequest, LimitOrderRequest

            # Stop-loss order
            if risk.adjusted_stop_loss:
                stop_side = OrderSide.SELL if signal.signal == "BUY" else OrderSide.BUY
                stop_request = StopOrderRequest(
                    symbol=signal.symbol,
                    qty=qty,
                    side=stop_side,
                    time_in_force=TimeInForce.GTC,
                    stop_price=round(risk.adjusted_stop_loss, 2),
                )
                self.alpaca_client.submit_order(order_data=stop_request)
                logger.info(f"   Stop-loss set at ${risk.adjusted_stop_loss:.2f}")

            # Take-profit order
            if risk.adjusted_take_profit:
                tp_side = OrderSide.SELL if signal.signal == "BUY" else OrderSide.BUY
                tp_request = LimitOrderRequest(
                    symbol=signal.symbol,
                    qty=qty,
                    side=tp_side,
                    time_in_force=TimeInForce.GTC,
                    limit_price=round(risk.adjusted_take_profit, 2),
                )
                self.alpaca_client.submit_order(order_data=tp_request)
                logger.info(f"   Take-profit set at ${risk.adjusted_take_profit:.2f}")

        except Exception as e:
            logger.warning(f"Bracket order submission failed: {e}")

    def get_account_info(self) -> dict:
        """Get Alpaca account information."""
        if not self.alpaca_client:
            return {"mode": self.mode, "balance": 100000.0, "status": "simulated"}

        try:
            account = self.alpaca_client.get_account()
            return {
                "mode": "paper" if settings.ALPACA_PAPER else "live",
                "balance": float(account.equity),
                "cash": float(account.cash),
                "buying_power": float(account.buying_power),
                "portfolio_value": float(account.portfolio_value),
                "status": str(account.status),
            }
        except Exception as e:
            logger.error(f"Failed to fetch account info: {e}")
            return {"mode": self.mode, "balance": 0, "status": "error"}

    def get_positions(self) -> list[dict]:
        """Get current positions from Alpaca."""
        if not self.alpaca_client:
            return []

        try:
            positions = self.alpaca_client.get_all_positions()
            return [
                {
                    "symbol": p.symbol,
                    "qty": float(p.qty),
                    "market_value": float(p.market_value),
                    "avg_entry": float(p.avg_entry_price),
                    "current_price": float(p.current_price),
                    "unrealized_pnl": float(p.unrealized_pl),
                    "unrealized_pnl_pct": float(p.unrealized_plpc) * 100,
                }
                for p in positions
            ]
        except Exception as e:
            logger.error(f"Failed to fetch positions: {e}")
            return []
