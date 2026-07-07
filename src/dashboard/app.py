"""
Flask web dashboard for the trading bot.
Provides real-time signal monitoring, portfolio tracking, and backtest visualization.
"""

import json
import logging
from datetime import datetime

from flask import Flask, render_template, jsonify, request

from src.database.db import Database

logger = logging.getLogger(__name__)


def create_app(bot=None):
    """Create and configure the Flask dashboard application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    db = Database()

    @app.route("/")
    def dashboard():
        """Main dashboard page."""
        recent_signals = db.get_recent_signals(limit=10)
        open_trades = db.get_open_trades()
        portfolio_history = db.get_portfolio_history(limit=30)
        stats = db.get_stats_summary()
        daily_events = db.get_recent_daily_events(limit=15)

        # Get portfolio info from bot if available
        portfolio_info = {}
        if bot:
            portfolio_info = {
                "total_value": bot.portfolio.total_value,
                "cash": bot.portfolio.cash,
                "exposure_pct": bot.portfolio.exposure_pct,
                "positions": [
                    {
                        "symbol": sym,
                        "qty": p.qty,
                        "avg_entry": p.avg_entry_price,
                        "current_price": p.current_price,
                        "pnl": p.unrealized_pnl,
                        "pnl_pct": p.unrealized_pnl_pct,
                    }
                    for sym, p in bot.portfolio.positions.items()
                ],
            }
        else:
            latest_snapshot = portfolio_history[0] if portfolio_history else {}
            portfolio_info = {
                "total_value": latest_snapshot.get("total_value", 100000),
                "cash": latest_snapshot.get("cash", 100000),
                "exposure_pct": latest_snapshot.get("exposure_pct", 0),
                "positions": [],
            }

        return render_template(
            "dashboard.html",
            signals=recent_signals,
            open_trades=open_trades,
            portfolio=portfolio_info,
            stats=stats,
            events=daily_events,
            now=datetime.now(),
        )

    @app.route("/signals")
    def signals_page():
        """Signal history page."""
        symbol_filter = request.args.get("symbol")
        limit = int(request.args.get("limit", 50))
        signals = db.get_recent_signals(limit=limit, symbol=symbol_filter)
        return render_template("signals.html", signals=signals, filter_symbol=symbol_filter)

    @app.route("/portfolio")
    def portfolio_page():
        """Portfolio and P&L page."""
        history = db.get_portfolio_history(limit=100)
        trades = db.get_trade_history(limit=50)

        portfolio_info = {}
        if bot:
            metrics = bot.portfolio.get_metrics()
            portfolio_info = {
                "total_value": metrics.total_value,
                "cash": metrics.cash,
                "total_pnl": metrics.total_pnl,
                "total_pnl_pct": metrics.total_pnl_pct,
                "win_rate": metrics.win_rate,
                "total_trades": metrics.total_trades,
                "max_drawdown": metrics.max_drawdown or 0,
                "exposure_pct": metrics.exposure_pct,
            }

        return render_template(
            "portfolio.html",
            portfolio=portfolio_info,
            history=history,
            trades=trades,
        )

    @app.route("/backtest")
    def backtest_page():
        """Backtest page."""
        return render_template("backtest.html")

    # ── API Endpoints ─────────────────────────────────────────────────

    @app.route("/api/signals")
    def api_signals():
        """API: Get recent signals as JSON."""
        limit = int(request.args.get("limit", 20))
        symbol = request.args.get("symbol")
        signals = db.get_recent_signals(limit=limit, symbol=symbol)
        return jsonify(signals)

    @app.route("/api/portfolio")
    def api_portfolio():
        """API: Get portfolio state."""
        if bot:
            return jsonify(bot.portfolio.to_dict())
        return jsonify({"cash": 100000, "total_value": 100000, "positions": {}})

    @app.route("/api/stats")
    def api_stats():
        """API: Get summary stats."""
        return jsonify(db.get_stats_summary())

    @app.route("/api/daily-events")
    def api_daily_events():
        """API: Get daily external events."""
        limit = int(request.args.get("limit", 50))
        symbol = request.args.get("symbol")
        events = db.get_recent_daily_events(limit=limit, symbol=symbol)
        return jsonify(events)

    @app.route("/api/portfolio-history")
    def api_portfolio_history():
        """API: Get portfolio value history for charting."""
        history = db.get_portfolio_history(limit=200)
        return jsonify(history)

    @app.route("/api/run-backtest", methods=["POST"])
    def api_run_backtest():
        """API: Run a backtest."""
        try:
            data = request.get_json()
            symbol = data.get("symbol", "AAPL")
            period = data.get("period", "6mo")

            from src.backtest.backtester import Backtester

            backtester = Backtester()
            result = backtester.run(symbol=symbol, period=period)

            if result:
                return jsonify(result.to_dict())
            return jsonify({"error": "Backtest failed"}), 500

        except Exception as e:
            return jsonify({"error": str(e)}), 500

    return app
