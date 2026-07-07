"""
Automated Trading Bot with Claude AI (Fable 5)
Main entry point — orchestrates signal generation, risk checks, and execution.

Usage:
    python main.py                         # Run in default mode (from .env)
    python main.py --mode signals-only     # Only generate signals
    python main.py --mode paper-trade      # Auto-execute via Alpaca paper trading
    python main.py --dashboard             # Also start the web dashboard
    python main.py --once                  # Run one cycle and exit
"""

import argparse
import logging
import sys
import time
from datetime import datetime

import schedule

from config import settings
from src.ai.signal_generator import SignalGenerator
from src.data.market_data import MarketDataFetcher
from src.database.db import Database
from src.risk.risk_manager import RiskManager
from src.trading.executor import TradingExecutor
from src.trading.portfolio import Portfolio
from src.utils.logger import setup_logging, log_signal_banner

logger = logging.getLogger(__name__)


class TradingBot:
    """Main trading bot orchestrator."""

    def __init__(self, mode: str = None, dashboard: bool = False):
        self.mode = mode or settings.TRADING_MODE
        self.dashboard = dashboard

        # Override mode in settings for executor
        settings.TRADING_MODE = self.mode

        # Initialize components
        logger.info("Initializing trading bot components...")
        self.data_fetcher = MarketDataFetcher()
        self.signal_generator = SignalGenerator()
        self.risk_manager = RiskManager()
        self.executor = TradingExecutor()
        self.portfolio = Portfolio()
        self.db = Database()

        from src.data.event_aggregator import EventAggregator
        self.event_aggregator = EventAggregator()

        # Load account info if using Alpaca
        if self.mode in ("paper-trade", "live-trade"):
            account = self.executor.get_account_info()
            if account.get("balance"):
                self.portfolio = Portfolio(initial_cash=account["balance"])
                logger.info(f"Portfolio initialized with ${account['balance']:,.2f}")

        logger.info(f"Bot initialized | Mode: {self.mode} | Watchlist: {settings.WATCHLIST}")

    def run_cycle(self):
        """Run one full signal generation + execution cycle for all watchlist symbols."""
        logger.info(f"{'-' * 50}")
        logger.info(f"Starting signal cycle at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"{'-' * 50}")

        # Fetch external events daily
        logger.info("Fetching daily events from external sources (Polymarket, SEC, Fed, BBC, Bloomberg, X)...")
        try:
            external_events = self.event_aggregator.aggregate_all_events(settings.WATCHLIST)
            for event in external_events:
                self.db.save_daily_event(event)
        except Exception as e:
            logger.warning(f"Failed to fetch external events: {e}")
            external_events = []

        portfolio_context = self.portfolio.get_portfolio_context()
        signals_generated = 0
        signals_executed = 0

        for symbol in settings.WATCHLIST:
            try:
                # 1. Fetch market data
                logger.info(f"Fetching data for {symbol}...")
                snapshot = self.data_fetcher.get_snapshot(symbol)

                if not snapshot:
                    logger.warning(f"Skipping {symbol} — no data available")
                    continue

                # Filter events relevant to this symbol or macro events
                symbol_events = [
                    ev for ev in external_events
                    if ev.get("symbol") == symbol or ev.get("symbol") is None
                ]

                # 2. Generate AI signal
                signal = self.signal_generator.generate_signal(
                    snapshot=snapshot,
                    portfolio_context=portfolio_context,
                    external_events=symbol_events,
                )

                if not signal:
                    logger.warning(f"No signal generated for {symbol}")
                    continue

                signals_generated += 1

                # Log the signal prominently
                log_signal_banner(
                    symbol=signal.symbol,
                    signal=signal.signal,
                    confidence=signal.confidence,
                    reasoning=signal.reasoning,
                )

                # 3. Save signal to database
                signal_id = self.db.save_signal(signal.to_dict())

                # 4. Risk assessment
                risk = self.risk_manager.evaluate_signal(
                    signal=signal,
                    portfolio_value=self.portfolio.total_value,
                    current_exposure_pct=self.portfolio.exposure_pct,
                )

                if risk.warnings:
                    for w in risk.warnings:
                        logger.warning(f"  ⚠ {w}")

                # 5. Execute if approved
                if risk.approved and signal.is_actionable:
                    order = self.executor.execute_signal(
                        signal=signal,
                        risk_assessment=risk,
                        portfolio_value=self.portfolio.total_value,
                    )

                    if order:
                        signals_executed += 1

                        # Update portfolio tracking
                        if signal.signal == "BUY":
                            self.portfolio.open_position(
                                symbol=symbol,
                                qty=order.qty,
                                price=order.filled_price or snapshot.current_price,
                            )

                        # Save trade to database
                        self.db.save_trade({
                            "order_id": order.id,
                            "symbol": order.symbol,
                            "side": order.side,
                            "qty": order.qty,
                            "entry_price": order.filled_price,
                            "stop_loss": order.stop_loss,
                            "take_profit": order.take_profit,
                            "status": order.status,
                            "signal_id": signal_id,
                        })
                else:
                    logger.info(f"Signal not executed: {risk.reason}")

            except Exception as e:
                logger.error(f"Error processing {symbol}: {e}", exc_info=True)

        # Save portfolio snapshot
        metrics = self.portfolio.get_metrics()
        self.db.save_portfolio_snapshot({
            "total_value": metrics.total_value,
            "cash": metrics.cash,
            "positions_value": metrics.positions_value,
            "exposure_pct": metrics.exposure_pct,
            "total_pnl": metrics.total_pnl,
            "total_pnl_pct": metrics.total_pnl_pct,
        })

        # Check drawdown
        self.risk_manager.check_drawdown(
            portfolio_value=self.portfolio.total_value,
            starting_value=self.portfolio.initial_cash,
        )

        # Summary
        logger.info(f"\n{'=' * 50}")
        logger.info(f"Cycle complete: {signals_generated} signals generated, {signals_executed} executed")
        logger.info(f"Portfolio: ${self.portfolio.total_value:,.2f} | Exposure: {self.portfolio.exposure_pct:.1f}%")
        logger.info(f"{'=' * 50}\n")

    def run_scheduled(self):
        """Run the bot on a schedule."""
        logger.info(f"Starting scheduled mode — signals every {settings.SIGNAL_INTERVAL} minutes")
        logger.info("Press Ctrl+C to stop\n")

        # Run immediately once
        self.run_cycle()

        # Schedule subsequent runs
        schedule.every(settings.SIGNAL_INTERVAL).minutes.do(self.run_cycle)

        try:
            while True:
                schedule.run_pending()
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("\nBot stopped by user")
            self.shutdown()

    def run_with_dashboard(self):
        """Run the bot with the web dashboard."""
        import threading
        from src.dashboard.app import create_app

        app = create_app(self)

        # Run dashboard in a separate thread
        dashboard_thread = threading.Thread(
            target=lambda: app.run(
                host=settings.DASHBOARD_HOST,
                port=settings.DASHBOARD_PORT,
                debug=False,
                use_reloader=False,
            ),
            daemon=True,
        )
        dashboard_thread.start()
        logger.info(f"Dashboard running at http://localhost:{settings.DASHBOARD_PORT}")

        # Run the trading loop
        self.run_scheduled()

    def shutdown(self):
        """Clean shutdown."""
        logger.info("Shutting down...")
        self.db.close()
        logger.info("Goodbye!")


def main():
    parser = argparse.ArgumentParser(
        description="Automated Trading Bot with Claude AI (Fable 5)"
    )
    parser.add_argument(
        "--mode",
        choices=["signals-only", "paper-trade", "live-trade"],
        default=None,
        help="Trading mode (overrides .env setting)",
    )
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Start the web dashboard alongside the bot",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one signal cycle and exit",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level",
    )

    args = parser.parse_args()

    # Setup logging
    setup_logging(args.log_level)

    # Print banner
    print(f"""
    +------------------------------------------------------+
    |   Automated Trading Bot with Claude AI (Fable 5)     |
    |------------------------------------------------------|
    |   Mode: {(args.mode or settings.TRADING_MODE):<20s}                |
    |   Watchlist: {', '.join(settings.WATCHLIST[:4]):<38s} |
    |   Interval: Every {settings.SIGNAL_INTERVAL} min                        |
    +------------------------------------------------------+
    """)

    # Initialize and run
    bot = TradingBot(mode=args.mode, dashboard=args.dashboard)

    try:
        if args.once:
            bot.run_cycle()
            bot.shutdown()
        elif args.dashboard:
            bot.run_with_dashboard()
        else:
            bot.run_scheduled()
    except KeyboardInterrupt:
        bot.shutdown()
    except Exception as e:
        logger.critical(f"Fatal error: {e}", exc_info=True)
        bot.shutdown()
        sys.exit(1)


if __name__ == "__main__":
    main()
