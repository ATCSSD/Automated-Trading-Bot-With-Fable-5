"""
Backtest runner script.

Usage:
    python run_backtest.py --symbol AAPL --period 6mo
    python run_backtest.py --symbol TSLA --period 1y --use-ai
    python run_backtest.py --symbols AAPL,TSLA,NVDA --period 3mo
"""

import argparse
import logging

from src.backtest.backtester import Backtester
from src.utils.logger import setup_logging


def main():
    parser = argparse.ArgumentParser(description="Run backtests on historical data")
    parser.add_argument(
        "--symbol", type=str, default="AAPL", help="Stock symbol to backtest"
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default=None,
        help="Comma-separated list of symbols to backtest",
    )
    parser.add_argument(
        "--period",
        type=str,
        default="6mo",
        help="Historical period (e.g., 3mo, 6mo, 1y, 2y)",
    )
    parser.add_argument(
        "--interval",
        type=str,
        default="1d",
        help="Data interval (e.g., 1d, 1h)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=100000.0,
        help="Initial capital for backtest",
    )
    parser.add_argument(
        "--use-ai",
        action="store_true",
        help="Use Claude AI for signal generation (costs API tokens)",
    )

    args = parser.parse_args()
    setup_logging("INFO")

    logger = logging.getLogger(__name__)

    symbols = args.symbols.split(",") if args.symbols else [args.symbol]

    print(f"""
    +------------------------------------------------------+
    |            Backtest Runner (Fable 5)                  |
    |------------------------------------------------------|
    |   Symbols: {', '.join(symbols):<40s} |
    |   Period: {args.period:<42s} |
    |   Capital: ${args.capital:>10,.2f}                            |
    |   AI Mode: {'ON (Claude)' if args.use_ai else 'OFF (Technical rules)':<37s}    |
    +------------------------------------------------------+
    """)

    signal_generator = None
    if args.use_ai:
        from src.ai.signal_generator import SignalGenerator
        signal_generator = SignalGenerator()

    backtester = Backtester(initial_capital=args.capital)

    results = []
    for symbol in symbols:
        symbol = symbol.strip().upper()
        result = backtester.run(
            symbol=symbol,
            period=args.period,
            interval=args.interval,
            use_ai=args.use_ai,
            signal_generator=signal_generator,
        )
        if result:
            results.append(result)
            print(result.summary())

    # Summary table for multiple symbols
    if len(results) > 1:
        print(f"\n{'═' * 70}")
        print(f"  {'Symbol':<8} {'Return':>10} {'Win Rate':>10} {'Trades':>8} {'Max DD':>10} {'vs B&H':>10}")
        print(f"  {'─' * 62}")
        for r in results:
            vs_bh = r.total_return_pct - r.buy_hold_return_pct
            emoji = "✅" if vs_bh > 0 else "❌"
            print(
                f"  {r.symbol:<8} {r.total_return_pct:>+9.2f}% {r.win_rate:>9.1f}% "
                f"{r.total_trades:>8} {r.max_drawdown:>9.2f}% {vs_bh:>+9.2f}% {emoji}"
            )
        print(f"{'═' * 70}\n")


if __name__ == "__main__":
    main()
