"""
Prompt templates for Claude AI signal generation.
Engineered for consistent, structured JSON output.
"""

SYSTEM_PROMPT = """You are an expert quantitative trading analyst AI. Your role is to analyze market data, technical indicators, and news sentiment to generate actionable trading signals.

CRITICAL RULES:
1. You MUST respond with ONLY a valid JSON object — no markdown, no code fences, no explanations outside the JSON.
2. Be conservative with high-confidence signals. A confidence of 0.8+ should only be used when multiple indicators strongly align.
3. Always consider risk/reward ratio. Never recommend a trade with risk/reward below 1.5.
4. Factor in current market volatility (ATR) when setting stop-loss and take-profit levels.
5. If indicators are conflicting or data is insufficient, default to HOLD with low confidence.

Your response must be exactly this JSON structure:
{
    "signal": "BUY" | "SELL" | "HOLD",
    "confidence": <float 0.0 to 1.0>,
    "reasoning": "<detailed multi-sentence explanation>",
    "entry_price": <float or null>,
    "stop_loss": <float or null>,
    "take_profit": <float or null>,
    "position_size_pct": <float 1.0 to 10.0>,
    "risk_reward_ratio": <float>,
    "timeframe": "<expected holding period>",
    "key_factors": ["<factor 1>", "<factor 2>", "<factor 3>"],
    "risks": ["<risk 1>", "<risk 2>"]
}"""


ANALYSIS_PROMPT_TEMPLATE = """Analyze the following market data and provide a trading signal.

{market_data}

{news_data}

{portfolio_context}

RISK CONSTRAINTS:
- Maximum position size: {max_position_pct}% of portfolio
- Stop-loss limit: {stop_loss_pct}%
- Take-profit target: {take_profit_pct}%
- Minimum confidence to trade: {min_confidence}

Analyze ALL the technical indicators provided. Consider:
1. TREND: Are moving averages aligned (bullish/bearish)? Golden/Death cross?
2. MOMENTUM: RSI overbought/oversold? MACD crossover?
3. VOLATILITY: Bollinger Band position? ATR level?
4. VOLUME: OBV trend? Volume confirmation?
5. NEWS SENTIMENT: Any catalysts or risks from recent news?

Provide your trading signal as JSON."""


BACKTEST_PROMPT_TEMPLATE = """Analyze the following historical market data snapshot and provide a trading signal.
This is a BACKTEST simulation — analyze only the data provided, do not reference current events.

{market_data}

RISK CONSTRAINTS:
- Maximum position size: {max_position_pct}% of portfolio
- Stop-loss limit: {stop_loss_pct}%

Provide your trading signal as JSON."""


def build_analysis_prompt(
    market_data_text: str,
    news_text: str = "",
    portfolio_text: str = "",
    max_position_pct: float = 10.0,
    stop_loss_pct: float = 2.0,
    take_profit_pct: float = 6.0,
    min_confidence: float = 0.6,
) -> str:
    """Build the full analysis prompt with all context."""
    return ANALYSIS_PROMPT_TEMPLATE.format(
        market_data=market_data_text,
        news_data=news_text if news_text else "No recent news available.",
        portfolio_context=portfolio_text if portfolio_text else "No current positions.",
        max_position_pct=max_position_pct,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        min_confidence=min_confidence,
    )


def build_backtest_prompt(
    market_data_text: str,
    max_position_pct: float = 10.0,
    stop_loss_pct: float = 2.0,
) -> str:
    """Build prompt for backtesting mode."""
    return BACKTEST_PROMPT_TEMPLATE.format(
        market_data=market_data_text,
        max_position_pct=max_position_pct,
        stop_loss_pct=stop_loss_pct,
    )
