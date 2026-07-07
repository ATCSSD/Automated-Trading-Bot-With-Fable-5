"""
SQLite database layer for persisting signals, trades, and portfolio snapshots.
"""

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import settings

logger = logging.getLogger(__name__)


class Database:
    """SQLite database for the trading bot."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or settings.DB_PATH
        self.conn = None
        self._connect()
        self._create_tables()

    def _connect(self):
        """Create database connection."""
        try:
            self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            logger.info(f"Database connected: {self.db_path}")
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            raise

    def _create_tables(self):
        """Create all required tables."""
        cursor = self.conn.cursor()

        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                signal TEXT NOT NULL,
                confidence REAL NOT NULL,
                reasoning TEXT,
                entry_price REAL,
                stop_loss REAL,
                take_profit REAL,
                position_size_pct REAL,
                risk_reward_ratio REAL,
                timeframe TEXT,
                key_factors TEXT,
                risks TEXT,
                raw_response TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT UNIQUE,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                qty REAL NOT NULL,
                entry_price REAL,
                exit_price REAL,
                stop_loss REAL,
                take_profit REAL,
                pnl REAL DEFAULT 0,
                pnl_pct REAL DEFAULT 0,
                status TEXT DEFAULT 'open',
                signal_id INTEGER,
                opened_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP,
                FOREIGN KEY (signal_id) REFERENCES signals(id)
            );

            CREATE TABLE IF NOT EXISTS portfolio_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                total_value REAL NOT NULL,
                cash REAL NOT NULL,
                positions_value REAL NOT NULL,
                exposure_pct REAL,
                total_pnl REAL,
                total_pnl_pct REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS performance_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                total_trades INTEGER DEFAULT 0,
                winning_trades INTEGER DEFAULT 0,
                losing_trades INTEGER DEFAULT 0,
                win_rate REAL DEFAULT 0,
                total_pnl REAL DEFAULT 0,
                max_drawdown REAL DEFAULT 0,
                sharpe_ratio REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
            CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at);
            CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
            CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);

            CREATE TABLE IF NOT EXISTS daily_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT,
                url TEXT,
                symbol TEXT,
                sentiment TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_daily_events_created ON daily_events(created_at);
            CREATE INDEX IF NOT EXISTS idx_daily_events_symbol ON daily_events(symbol);
        """)

        self.conn.commit()
        logger.info("Database tables initialized")

    # ── Signal Operations ─────────────────────────────────────────────

    def save_signal(self, signal_data: dict) -> int:
        """Save a trading signal and return its ID."""
        cursor = self.conn.cursor()
        cursor.execute(
            """INSERT INTO signals (symbol, signal, confidence, reasoning, entry_price,
               stop_loss, take_profit, position_size_pct, risk_reward_ratio,
               timeframe, key_factors, risks, raw_response)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                signal_data["symbol"],
                signal_data["signal"],
                signal_data["confidence"],
                signal_data.get("reasoning", ""),
                signal_data.get("entry_price"),
                signal_data.get("stop_loss"),
                signal_data.get("take_profit"),
                signal_data.get("position_size_pct"),
                signal_data.get("risk_reward_ratio"),
                signal_data.get("timeframe"),
                signal_data.get("key_factors", "[]"),
                signal_data.get("risks", "[]"),
                signal_data.get("raw_response", ""),
            ),
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_recent_signals(self, limit: int = 50, symbol: Optional[str] = None) -> list[dict]:
        """Get recent signals, optionally filtered by symbol."""
        cursor = self.conn.cursor()

        if symbol:
            cursor.execute(
                "SELECT * FROM signals WHERE symbol = ? ORDER BY created_at DESC LIMIT ?",
                (symbol, limit),
            )
        else:
            cursor.execute(
                "SELECT * FROM signals ORDER BY created_at DESC LIMIT ?", (limit,)
            )

        return [dict(row) for row in cursor.fetchall()]

    # ── Trade Operations ──────────────────────────────────────────────

    def save_trade(self, trade_data: dict) -> int:
        """Save a trade record."""
        cursor = self.conn.cursor()
        cursor.execute(
            """INSERT INTO trades (order_id, symbol, side, qty, entry_price,
               stop_loss, take_profit, status, signal_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trade_data.get("order_id"),
                trade_data["symbol"],
                trade_data["side"],
                trade_data["qty"],
                trade_data.get("entry_price"),
                trade_data.get("stop_loss"),
                trade_data.get("take_profit"),
                trade_data.get("status", "open"),
                trade_data.get("signal_id"),
            ),
        )
        self.conn.commit()
        return cursor.lastrowid

    def close_trade(self, order_id: str, exit_price: float, pnl: float, pnl_pct: float):
        """Update a trade as closed."""
        cursor = self.conn.cursor()
        cursor.execute(
            """UPDATE trades SET exit_price = ?, pnl = ?, pnl_pct = ?,
               status = 'closed', closed_at = ? WHERE order_id = ?""",
            (exit_price, pnl, pnl_pct, datetime.now().isoformat(), order_id),
        )
        self.conn.commit()

    def get_open_trades(self) -> list[dict]:
        """Get all currently open trades."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM trades WHERE status = 'open' ORDER BY opened_at DESC")
        return [dict(row) for row in cursor.fetchall()]

    def get_trade_history(self, limit: int = 100) -> list[dict]:
        """Get trade history."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM trades ORDER BY opened_at DESC LIMIT ?", (limit,))
        return [dict(row) for row in cursor.fetchall()]

    # ── Portfolio Snapshots ───────────────────────────────────────────

    def save_portfolio_snapshot(self, snapshot: dict):
        """Save a portfolio snapshot."""
        cursor = self.conn.cursor()
        cursor.execute(
            """INSERT INTO portfolio_snapshots (total_value, cash, positions_value,
               exposure_pct, total_pnl, total_pnl_pct)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                snapshot["total_value"],
                snapshot["cash"],
                snapshot["positions_value"],
                snapshot.get("exposure_pct", 0),
                snapshot.get("total_pnl", 0),
                snapshot.get("total_pnl_pct", 0),
            ),
        )
        self.conn.commit()

    def get_portfolio_history(self, limit: int = 100) -> list[dict]:
        """Get portfolio value history."""
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT * FROM portfolio_snapshots ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cursor.fetchall()]

    # ── Performance Metrics ───────────────────────────────────────────

    def save_performance_metrics(self, metrics: dict):
        """Save daily performance metrics."""
        cursor = self.conn.cursor()
        cursor.execute(
            """INSERT INTO performance_metrics (date, total_trades, winning_trades,
               losing_trades, win_rate, total_pnl, max_drawdown, sharpe_ratio)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                metrics.get("date", datetime.now().strftime("%Y-%m-%d")),
                metrics.get("total_trades", 0),
                metrics.get("winning_trades", 0),
                metrics.get("losing_trades", 0),
                metrics.get("win_rate", 0),
                metrics.get("total_pnl", 0),
                metrics.get("max_drawdown", 0),
                metrics.get("sharpe_ratio"),
            ),
        )
        self.conn.commit()

    # ── Utility ───────────────────────────────────────────────────────

    def get_stats_summary(self) -> dict:
        """Get a summary of database stats."""
        cursor = self.conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM signals")
        total_signals = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM trades")
        total_trades = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM trades WHERE status = 'open'")
        open_trades = cursor.fetchone()[0]

        cursor.execute("SELECT SUM(pnl) FROM trades WHERE status = 'closed'")
        total_pnl = cursor.fetchone()[0] or 0

        return {
            "total_signals": total_signals,
            "total_trades": total_trades,
            "open_trades": open_trades,
            "total_realized_pnl": total_pnl,
        }

    # ── Daily Event Operations ────────────────────────────────────────

    def save_daily_event(self, event_data: dict) -> int:
        """Save a daily event and return its ID (ignores duplicates in last 24h)."""
        cursor = self.conn.cursor()
        # Check duplicate in the last 24 hours
        cursor.execute(
            "SELECT id FROM daily_events WHERE title = ? AND source = ? AND created_at > datetime('now', '-1 day')",
            (event_data["title"], event_data["source"]),
        )
        existing = cursor.fetchone()
        if existing:
            return existing[0]

        cursor.execute(
            """INSERT INTO daily_events (source, title, content, url, symbol, sentiment)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                event_data["source"],
                event_data["title"],
                event_data.get("content", ""),
                event_data.get("url", ""),
                event_data.get("symbol"),
                event_data.get("sentiment", "neutral"),
            ),
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_recent_daily_events(self, limit: int = 50, symbol: Optional[str] = None) -> list[dict]:
        """Get recent daily events, optionally filtered by symbol."""
        cursor = self.conn.cursor()
        if symbol:
            cursor.execute(
                "SELECT * FROM daily_events WHERE symbol = ? ORDER BY created_at DESC LIMIT ?",
                (symbol, limit),
            )
        else:
            cursor.execute(
                "SELECT * FROM daily_events ORDER BY created_at DESC LIMIT ?", (limit,)
            )
        return [dict(row) for row in cursor.fetchall()]

    def clear_old_events(self, days: int = 7):
        """Delete events older than specified days."""
        cursor = self.conn.cursor()
        cursor.execute(
            "DELETE FROM daily_events WHERE created_at < datetime('now', ?)",
            (f"-{days} days",),
        )
        self.conn.commit()

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()
            logger.info("Database connection closed")
