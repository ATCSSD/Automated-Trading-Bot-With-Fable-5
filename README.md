# 🤖 Automated Trading Bot with Claude AI (Fable 5)

Smart trading signals bot with **backtesting**, **LLM sentiment analysis**, and **risk management** — powered by Claude AI.

![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)
![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 🤖 **AI Signals** | Claude AI analyzes 15+ technical indicators + news sentiment to generate BUY/SELL/HOLD signals with confidence scores |
| 📊 **Technical Analysis** | SMA, EMA, RSI, MACD, Bollinger Bands, ATR, OBV, Stochastic — computed automatically |
| 📰 **News Sentiment** | Fetches real-time financial news and feeds it to Claude for sentiment analysis |
| ⚡ **Auto-Trading** | Optionally execute trades via Alpaca API (paper or live) |
| 🛡️ **Risk Management** | Position sizing, stop-loss, take-profit, drawdown protection, consecutive loss limits |
| 📈 **Backtesting** | Replay historical data to validate strategies before risking capital |
| 🖥️ **Web Dashboard** | Beautiful dark-themed dashboard to monitor signals, portfolio, and performance |
| 💾 **Trade Journal** | SQLite database stores all signals, trades, and portfolio snapshots |

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                  Web Dashboard (Flask + Plotly)               │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────┴──────────────────────────────────┐
│                    Trading Engine (Core)                      │
│  Market Data → Claude AI → Risk Manager → Order Executor     │
│  (yfinance)    (Anthropic)  (Rules-based)  (Alpaca API)      │
└──────────────────────────────────────────────────────────────┘
                            │
                       ┌────┴────┐
                       │ SQLite  │
                       └─────────┘
```

---

## 🚀 Quick Start

### 1. Clone & Install

```bash
git clone https://github.com/ATCSSD/Automated-Trading-Bot-With-Fable-5.git
cd Automated-Trading-Bot-With-Fable-5
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env with your API keys
```

**Required API Keys:**
- **Anthropic API Key** → [console.anthropic.com](https://console.anthropic.com)
- **Alpaca API Key** (optional, for auto-trading) → [alpaca.markets](https://app.alpaca.markets/signup)
- **NewsAPI Key** (optional, for news sentiment) → [newsapi.org](https://newsapi.org)

### 3. Run

```bash
# Generate signals only (no trading)
python main.py --mode signals-only

# Run once and exit
python main.py --once

# Auto-trade with Alpaca paper trading
python main.py --mode paper-trade

# Start with web dashboard
python main.py --dashboard

# Run a backtest
python run_backtest.py --symbol AAPL --period 6mo
```

---

## 📡 How It Works

1. **Data Fetching** — Pulls real-time OHLCV data from Yahoo Finance
2. **Indicator Calculation** — Computes 15+ technical indicators (RSI, MACD, Bollinger Bands, etc.)
3. **News Gathering** — Fetches recent financial news for sentiment context
4. **AI Analysis** — Sends all data to Claude, which returns a structured JSON signal:
   ```json
   {
     "signal": "BUY",
     "confidence": 0.78,
     "reasoning": "RSI oversold at 28, price near lower Bollinger Band...",
     "entry_price": 150.25,
     "stop_loss": 147.50,
     "take_profit": 158.00,
     "risk_reward_ratio": 2.8
   }
   ```
5. **Risk Check** — Validates against position limits, exposure caps, drawdown protection
6. **Execution** — Logs the signal or auto-executes via Alpaca

---

## 🖥️ Dashboard

Launch with `python main.py --dashboard` and visit `http://localhost:5000`

- **Dashboard** — Live signals feed, portfolio overview, equity chart
- **Signals** — Full signal history with AI reasoning (click to expand)
- **Portfolio** — P&L tracking, trade history, performance metrics
- **Backtest** — Run backtests and compare strategy vs buy-and-hold

---

## 📂 Project Structure

```
├── main.py                    # Main entry point
├── run_backtest.py            # Backtest runner
├── config/settings.py         # Central configuration
├── src/
│   ├── ai/
│   │   ├── signal_generator.py   # Claude AI integration
│   │   └── prompts.py            # Prompt templates
│   ├── data/
│   │   ├── market_data.py        # yfinance + indicators
│   │   └── news_fetcher.py       # News sentiment
│   ├── risk/risk_manager.py      # Risk management
│   ├── trading/
│   │   ├── executor.py           # Alpaca execution
│   │   └── portfolio.py          # Portfolio tracking
│   ├── backtest/backtester.py    # Backtesting engine
│   ├── database/db.py            # SQLite persistence
│   ├── utils/logger.py           # Colored logging
│   └── dashboard/                # Flask web app
└── tests/                        # Unit tests
```

---

## ⚠️ Disclaimer

> **This software is for educational and research purposes only.** Automated trading involves significant financial risk. Always use paper trading mode first. Never risk money you can't afford to lose. Past performance does not guarantee future results.

---

## 📄 License

Apache License 2.0 — see [LICENSE](LICENSE) for details.
