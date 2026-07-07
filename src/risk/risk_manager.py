"""
Risk management module.
Enforces position sizing, stop-losses, exposure limits, and drawdown protection.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from config import settings
from src.ai.signal_generator import TradingSignal

logger = logging.getLogger(__name__)


@dataclass
class RiskAssessment:
    """Result of a risk check on a trading signal."""

    approved: bool
    reason: str
    adjusted_position_size: float
    adjusted_stop_loss: Optional[float] = None
    adjusted_take_profit: Optional[float] = None
    warnings: list = None

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []


class RiskManager:
    """Validates and adjusts trading signals based on risk rules."""

    def __init__(self):
        self.profile = getattr(settings, "RISK_PROFILE", "conservative")
        
        # Apply profile constraints
        if self.profile == "conservative":
            self.max_position_pct = 2.0
            self.max_exposure_pct = 30.0
            self.stop_loss_pct = 1.5
            self.take_profit_pct = 4.5
            self.min_confidence = 0.75
        else:  # aggressive
            self.max_position_pct = 15.0
            self.max_exposure_pct = 70.0
            self.stop_loss_pct = 5.0
            self.take_profit_pct = 15.0
            self.min_confidence = 0.60

        self.max_drawdown_pct = settings.MAX_DRAWDOWN_PCT

        # State tracking
        self.consecutive_losses = 0
        self.max_consecutive_losses = 5
        self.daily_pnl = 0.0
        self.is_halted = False

    def evaluate_signal(
        self,
        signal: TradingSignal,
        portfolio_value: float,
        current_exposure_pct: float,
        current_position_in_symbol: float = 0.0,
    ) -> RiskAssessment:
        """
        Evaluate a trading signal against risk rules.

        Args:
            signal: The trading signal to evaluate
            portfolio_value: Total portfolio value in USD
            current_exposure_pct: Current total exposure as percentage
            current_position_in_symbol: Current position value in this symbol

        Returns:
            RiskAssessment with approval decision and adjustments
        """
        warnings = []

        # Check if trading is halted
        if self.is_halted:
            return RiskAssessment(
                approved=False,
                reason="Trading is HALTED due to drawdown protection.",
                adjusted_position_size=0,
                warnings=["System halted — max drawdown exceeded"],
            )

        # HOLD signals don't need risk checks
        if signal.signal == "HOLD":
            return RiskAssessment(
                approved=False,
                reason="HOLD signal — no action needed.",
                adjusted_position_size=0,
            )

        # 1. Confidence check
        if signal.confidence < self.min_confidence:
            return RiskAssessment(
                approved=False,
                reason=f"Confidence {signal.confidence:.0%} below minimum {self.min_confidence:.0%}",
                adjusted_position_size=0,
            )

        # 2. Consecutive losses check
        if self.consecutive_losses >= self.max_consecutive_losses:
            return RiskAssessment(
                approved=False,
                reason=f"Consecutive losses ({self.consecutive_losses}) exceeded limit ({self.max_consecutive_losses})",
                adjusted_position_size=0,
                warnings=["Consider reviewing strategy"],
            )

        # 3. Exposure limit check
        if signal.signal == "BUY" and current_exposure_pct >= self.max_exposure_pct:
            return RiskAssessment(
                approved=False,
                reason=f"Portfolio exposure {current_exposure_pct:.1f}% at max limit {self.max_exposure_pct:.1f}%",
                adjusted_position_size=0,
                warnings=["Portfolio fully allocated"],
            )

        # 4. Position sizing
        requested_pct = min(signal.position_size_pct, self.max_position_pct)

        # Scale position size by confidence (higher confidence → larger position)
        confidence_scaled_pct = requested_pct * signal.confidence
        adjusted_pct = max(1.0, round(confidence_scaled_pct, 1))

        # Check if adding this position exceeds exposure limit
        if signal.signal == "BUY":
            new_exposure = current_exposure_pct + adjusted_pct
            if new_exposure > self.max_exposure_pct:
                adjusted_pct = max(0, self.max_exposure_pct - current_exposure_pct)
                if adjusted_pct < 1.0:
                    return RiskAssessment(
                        approved=False,
                        reason="Insufficient room for minimum position size",
                        adjusted_position_size=0,
                    )
                warnings.append(f"Position reduced to {adjusted_pct:.1f}% due to exposure limit")

        # 5. Stop-loss validation
        adjusted_stop_loss = signal.stop_loss
        if signal.entry_price and signal.signal == "BUY":
            max_stop_loss = signal.entry_price * (1 - self.stop_loss_pct / 100)
            if adjusted_stop_loss is None or adjusted_stop_loss < max_stop_loss:
                adjusted_stop_loss = max_stop_loss
                warnings.append(f"Stop-loss adjusted to ${max_stop_loss:.2f} ({self.stop_loss_pct}% max)")
        elif signal.entry_price and signal.signal == "SELL":
            max_stop_loss = signal.entry_price * (1 + self.stop_loss_pct / 100)
            if adjusted_stop_loss is None or adjusted_stop_loss > max_stop_loss:
                adjusted_stop_loss = max_stop_loss

        # 6. Take-profit validation
        adjusted_take_profit = signal.take_profit
        if signal.entry_price and adjusted_take_profit is None:
            if signal.signal == "BUY":
                adjusted_take_profit = signal.entry_price * (1 + self.take_profit_pct / 100)
            elif signal.signal == "SELL":
                adjusted_take_profit = signal.entry_price * (1 - self.take_profit_pct / 100)
            warnings.append(f"Take-profit set to default {self.take_profit_pct}%")

        # 7. Risk/reward ratio check
        if signal.risk_reward_ratio and signal.risk_reward_ratio < 1.5:
            warnings.append(f"Low R/R ratio: {signal.risk_reward_ratio:.1f} (recommended > 1.5)")

        logger.info(
            f"Risk assessment for {signal.symbol}: APPROVED "
            f"(size={adjusted_pct:.1f}%, SL=${adjusted_stop_loss}, TP=${adjusted_take_profit})"
        )

        return RiskAssessment(
            approved=True,
            reason="Signal passed all risk checks",
            adjusted_position_size=adjusted_pct,
            adjusted_stop_loss=adjusted_stop_loss,
            adjusted_take_profit=adjusted_take_profit,
            warnings=warnings,
        )

    def record_trade_result(self, pnl: float):
        """Update risk state after a trade closes."""
        self.daily_pnl += pnl

        if pnl < 0:
            self.consecutive_losses += 1
            logger.warning(f"Loss recorded. Consecutive losses: {self.consecutive_losses}")
        else:
            self.consecutive_losses = 0

    def check_drawdown(self, portfolio_value: float, starting_value: float):
        """Check if portfolio drawdown exceeds limit."""
        if starting_value <= 0:
            return

        drawdown_pct = ((starting_value - portfolio_value) / starting_value) * 100

        if drawdown_pct >= self.max_drawdown_pct:
            self.is_halted = True
            logger.critical(
                f"🚨 TRADING HALTED — Drawdown {drawdown_pct:.1f}% exceeds limit {self.max_drawdown_pct:.1f}%"
            )

    def reset_daily(self):
        """Reset daily tracking counters."""
        self.daily_pnl = 0.0

    def resume_trading(self):
        """Manually resume trading after halt."""
        self.is_halted = False
        self.consecutive_losses = 0
        logger.info("Trading resumed manually")
