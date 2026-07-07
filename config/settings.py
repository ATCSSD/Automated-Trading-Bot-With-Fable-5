"""
Central configuration module.
Reads all settings from environment variables (.env file).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


# ── Anthropic (Claude AI) ─────────────────────────────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")

# ── Alpaca (Broker) ───────────────────────────────────────────────────
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "")
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"

# ── NewsAPI ───────────────────────────────────────────────────────────
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "")

# ── Trading Parameters ───────────────────────────────────────────────
WATCHLIST = [
    s.strip()
    for s in os.getenv("WATCHLIST", "AAPL,TSLA,NVDA,MSFT,GOOGL").split(",")
    if s.strip()
]

SIGNAL_INTERVAL = int(os.getenv("SIGNAL_INTERVAL", "15"))  # minutes

# signals-only | paper-trade | live-trade
TRADING_MODE = os.getenv("TRADING_MODE", "signals-only")

# ── Risk Management ──────────────────────────────────────────────────
MAX_POSITION_PCT = float(os.getenv("MAX_POSITION_PCT", "10"))
MAX_EXPOSURE_PCT = float(os.getenv("MAX_EXPOSURE_PCT", "60"))
STOP_LOSS_PCT = float(os.getenv("STOP_LOSS_PCT", "2"))
TAKE_PROFIT_PCT = float(os.getenv("TAKE_PROFIT_PCT", "6"))
MIN_CONFIDENCE = float(os.getenv("MIN_CONFIDENCE", "0.6"))
MAX_DRAWDOWN_PCT = float(os.getenv("MAX_DRAWDOWN_PCT", "5"))

# Advanced Risk Settings
RISK_PROFILE = os.getenv("RISK_PROFILE", "conservative").lower()  # conservative | aggressive
TRAILING_STOP_PCT = float(os.getenv("TRAILING_STOP_PCT", "1.5"))
SCALE_OUT_PCT = float(os.getenv("SCALE_OUT_PCT", "3.0"))
SCALE_IN_PCT = float(os.getenv("SCALE_IN_PCT", "1.5"))

# ── Dashboard ─────────────────────────────────────────────────────────
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "5000"))
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")

# ── Paths ─────────────────────────────────────────────────────────────
DB_PATH = PROJECT_ROOT / "trading_bot.db"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
