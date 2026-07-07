"""
Portfolio tracking module.
Tracks positions, calculates metrics, and manages portfolio state.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """A single portfolio position."""

    symbol: str
    qty: float
    avg_entry_price: float
    current_price: float = 0.0
    side: str = "long"  # long or short
    opened_at: datetime = field(default_factory=datetime.now)
    highest_price: float = 0.0
    scaled_out: bool = False
    break_even_active: bool = False
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None

    @property
    def market_value(self) -> float:
        return self.qty * self.current_price

    @property
    def cost_basis(self) -> float:
        return self.qty * self.avg_entry_price

    @property
    def unrealized_pnl(self) -> float:
        if self.side == "long":
            return (self.current_price - self.avg_entry_price) * self.qty
        else:
            return (self.avg_entry_price - self.current_price) * self.qty

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.cost_basis == 0:
            return 0.0
        return (self.unrealized_pnl / self.cost_basis) * 100


@dataclass
class PortfolioMetrics:
    """Portfolio performance metrics."""

    total_value: float
    cash: float
    positions_value: float
    total_pnl: float
    total_pnl_pct: float
    win_rate: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    sharpe_ratio: Optional[float] = None
    max_drawdown: Optional[float] = None
    exposure_pct: float = 0.0


class Portfolio:
    """Tracks portfolio state and calculates metrics."""

    def __init__(self, initial_cash: float = 100000.0):
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.positions: dict[str, Position] = {}
        self.closed_trades: list[dict] = []
        self.equity_history: list[tuple[datetime, float]] = [
            (datetime.now(), initial_cash)
        ]

    @property
    def total_value(self) -> float:
        """Total portfolio value (cash + positions)."""
        positions_value = sum(p.market_value for p in self.positions.values())
        return self.cash + positions_value

    @property
    def positions_value(self) -> float:
        return sum(p.market_value for p in self.positions.values())

    @property
    def exposure_pct(self) -> float:
        """Current market exposure as percentage of total value."""
        if self.total_value <= 0:
            return 0.0
        return (self.positions_value / self.total_value) * 100

    def open_position(self, symbol: str, qty: float, price: float, side: str = "long"):
        """Open a new position or add to existing."""
        cost = qty * price

        if symbol in self.positions:
            # Average into existing position
            existing = self.positions[symbol]
            total_qty = existing.qty + qty
            avg_price = (
                (existing.avg_entry_price * existing.qty) + (price * qty)
            ) / total_qty
            existing.qty = total_qty
            existing.avg_entry_price = avg_price
            existing.current_price = price
        else:
            self.positions[symbol] = Position(
                symbol=symbol,
                qty=qty,
                avg_entry_price=price,
                current_price=price,
                side=side,
                highest_price=price,
            )

        self.cash -= cost
        logger.info(f"Position opened: {side.upper()} {qty}x {symbol} @ ${price:.2f}")

    def close_position(self, symbol: str, price: float, qty: Optional[float] = None) -> float:
        """
        Close a position (fully or partially).

        Returns:
            Realized P&L
        """
        if symbol not in self.positions:
            logger.warning(f"No position found for {symbol}")
            return 0.0

        position = self.positions[symbol]
        close_qty = qty if qty else position.qty

        if position.side == "long":
            pnl = (price - position.avg_entry_price) * close_qty
        else:
            pnl = (position.avg_entry_price - price) * close_qty

        proceeds = close_qty * price
        self.cash += proceeds

        # Record closed trade
        self.closed_trades.append({
            "symbol": symbol,
            "side": position.side,
            "qty": close_qty,
            "entry_price": position.avg_entry_price,
            "exit_price": price,
            "pnl": pnl,
            "pnl_pct": (pnl / (position.avg_entry_price * close_qty)) * 100,
            "opened_at": position.opened_at.isoformat(),
            "closed_at": datetime.now().isoformat(),
        })

        if close_qty >= position.qty:
            del self.positions[symbol]
        else:
            position.qty -= close_qty

        logger.info(
            f"Position closed: {symbol} {close_qty}x @ ${price:.2f} | P&L: ${pnl:+.2f}"
        )
        return pnl

    def update_prices(self, prices: dict[str, float]):
        """Update current prices for all positions and track peak prices."""
        for symbol, price in prices.items():
            if symbol in self.positions:
                pos = self.positions[symbol]
                pos.current_price = price
                if price > pos.highest_price:
                    pos.highest_price = price

        self.equity_history.append((datetime.now(), self.total_value))

    def get_metrics(self) -> PortfolioMetrics:
        """Calculate portfolio performance metrics."""
        winning = [t for t in self.closed_trades if t["pnl"] > 0]
        losing = [t for t in self.closed_trades if t["pnl"] < 0]
        total_trades = len(self.closed_trades)

        total_pnl = self.total_value - self.initial_cash
        total_pnl_pct = (total_pnl / self.initial_cash) * 100 if self.initial_cash else 0

        win_rate = len(winning) / total_trades * 100 if total_trades else 0

        # Max drawdown
        max_drawdown = self._calculate_max_drawdown()

        return PortfolioMetrics(
            total_value=self.total_value,
            cash=self.cash,
            positions_value=self.positions_value,
            total_pnl=total_pnl,
            total_pnl_pct=total_pnl_pct,
            win_rate=win_rate,
            total_trades=total_trades,
            winning_trades=len(winning),
            losing_trades=len(losing),
            max_drawdown=max_drawdown,
            exposure_pct=self.exposure_pct,
        )

    def _calculate_max_drawdown(self) -> float:
        """Calculate maximum drawdown from equity history."""
        if len(self.equity_history) < 2:
            return 0.0

        peak = self.equity_history[0][1]
        max_dd = 0.0

        for _, equity in self.equity_history:
            if equity > peak:
                peak = equity
            drawdown = ((peak - equity) / peak) * 100
            max_dd = max(max_dd, drawdown)

        return max_dd

    def get_portfolio_context(self) -> str:
        """Generate portfolio context text for AI prompt."""
        lines = ["=== Current Portfolio ==="]
        lines.append(f"Cash: ${self.cash:,.2f}")
        lines.append(f"Total Value: ${self.total_value:,.2f}")
        lines.append(f"Exposure: {self.exposure_pct:.1f}%")

        if self.positions:
            lines.append("\nOpen Positions:")
            for symbol, pos in self.positions.items():
                lines.append(
                    f"  {symbol}: {pos.qty}x @ ${pos.avg_entry_price:.2f} "
                    f"(current: ${pos.current_price:.2f}, P&L: ${pos.unrealized_pnl:+.2f})"
                )
        else:
            lines.append("\nNo open positions.")

        metrics = self.get_metrics()
        if metrics.total_trades > 0:
            lines.append(f"\nTrade History: {metrics.total_trades} trades, Win Rate: {metrics.win_rate:.0f}%")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize portfolio state."""
        return {
            "cash": self.cash,
            "total_value": self.total_value,
            "positions": {
                sym: {
                    "qty": p.qty,
                    "avg_entry_price": p.avg_entry_price,
                    "current_price": p.current_price,
                    "unrealized_pnl": p.unrealized_pnl,
                }
                for sym, p in self.positions.items()
            },
            "closed_trades_count": len(self.closed_trades),
        }
