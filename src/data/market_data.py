"""
Market data fetcher and technical indicator calculator.
Uses yfinance for price data and pandas-ta for indicators.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import pandas as pd
import yfinance as yf

try:
    import pandas_ta as ta
except ImportError:
    ta = None

logger = logging.getLogger(__name__)


@dataclass
class MarketSnapshot:
    """A complete snapshot of market data + indicators for a single symbol."""

    symbol: str
    timestamp: datetime
    current_price: float
    open_price: float
    high_price: float
    low_price: float
    volume: int
    change_pct: float

    # Technical indicators
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    ema_12: Optional[float] = None
    ema_26: Optional[float] = None
    rsi_14: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_histogram: Optional[float] = None
    bbands_upper: Optional[float] = None
    bbands_middle: Optional[float] = None
    bbands_lower: Optional[float] = None
    atr_14: Optional[float] = None
    obv: Optional[float] = None
    stoch_k: Optional[float] = None
    stoch_d: Optional[float] = None
    vwap: Optional[float] = None

    # Recent price history (last 5 closes)
    recent_closes: list = field(default_factory=list)

    def to_analysis_text(self) -> str:
        """Format snapshot as human-readable text for the AI prompt."""
        lines = [
            f"=== {self.symbol} Market Data ({self.timestamp.strftime('%Y-%m-%d %H:%M')}) ===",
            f"Price: ${self.current_price:.2f}  |  Change: {self.change_pct:+.2f}%",
            f"Open: ${self.open_price:.2f}  |  High: ${self.high_price:.2f}  |  Low: ${self.low_price:.2f}",
            f"Volume: {self.volume:,}",
            "",
            "--- Technical Indicators ---",
        ]

        if self.sma_20 is not None:
            sma_50_str = f"${self.sma_50:.2f}" if self.sma_50 is not None else "N/A"
            sma_200_str = f"${self.sma_200:.2f}" if self.sma_200 is not None else "N/A"
            lines.append(f"SMA(20): ${self.sma_20:.2f}  |  SMA(50): {sma_50_str}  |  SMA(200): {sma_200_str}")
            # Trend signals
            if self.current_price > self.sma_20:
                lines.append("  -> Price ABOVE SMA(20) -- short-term bullish")
            else:
                lines.append("  -> Price BELOW SMA(20) -- short-term bearish")
            if self.sma_50 is not None and self.sma_200 is not None:
                if self.sma_50 > self.sma_200:
                    lines.append("  -> Golden Cross (SMA50 > SMA200) -- bullish trend")
                else:
                    lines.append("  -> Death Cross (SMA50 < SMA200) -- bearish trend")

        if self.ema_12 is not None:
            ema_26_str = f"${self.ema_26:.2f}" if self.ema_26 is not None else "N/A"
            lines.append(f"EMA(12): ${self.ema_12:.2f}  |  EMA(26): {ema_26_str}")

        if self.rsi_14 is not None:
            rsi_label = "OVERSOLD" if self.rsi_14 < 30 else "OVERBOUGHT" if self.rsi_14 > 70 else "NEUTRAL"
            lines.append(f"RSI(14): {self.rsi_14:.1f} -- {rsi_label}")

        if self.macd is not None:
            sig_str = f"{self.macd_signal:.4f}" if self.macd_signal is not None else "N/A"
            hist_str = f"{self.macd_histogram:.4f}" if self.macd_histogram is not None else "N/A"
            macd_trend = "BULLISH" if self.macd_histogram and self.macd_histogram > 0 else "BEARISH"
            lines.append(f"MACD: {self.macd:.4f}  |  Signal: {sig_str}  |  Histogram: {hist_str} -- {macd_trend}")

        if self.bbands_upper is not None:
            mid_str = f"${self.bbands_middle:.2f}" if self.bbands_middle is not None else "N/A"
            low_str = f"${self.bbands_lower:.2f}" if self.bbands_lower is not None else "N/A"
            bb_pos = "NEAR UPPER BAND" if self.current_price > self.bbands_upper * 0.98 else \
                     "NEAR LOWER BAND" if self.bbands_lower and self.current_price < self.bbands_lower * 1.02 else "WITHIN BANDS"
            lines.append(f"Bollinger Bands: Upper=${self.bbands_upper:.2f}  Mid={mid_str}  Lower={low_str} -- {bb_pos}")

        if self.atr_14 is not None:
            lines.append(f"ATR(14): ${self.atr_14:.2f} (volatility measure)")

        if self.stoch_k is not None:
            d_str = f"{self.stoch_d:.1f}" if self.stoch_d is not None else "N/A"
            stoch_label = "OVERSOLD" if self.stoch_k < 20 else "OVERBOUGHT" if self.stoch_k > 80 else "NEUTRAL"
            lines.append(f"Stochastic: %K={self.stoch_k:.1f}  %D={d_str} -- {stoch_label}")

        if self.obv is not None:
            lines.append(f"OBV: {self.obv:,.0f}")

        if self.vwap is not None:
            lines.append(f"VWAP: ${self.vwap:.2f}")

        if self.recent_closes:
            closes_str = ", ".join(f"${c:.2f}" for c in self.recent_closes[-5:])
            lines.append(f"\nRecent Closes (last 5): {closes_str}")

        return "\n".join(lines)


class MarketDataFetcher:
    """Fetches market data and computes technical indicators."""

    def __init__(self):
        self._cache: dict[str, tuple[datetime, pd.DataFrame]] = {}
        self._cache_ttl = 60  # seconds

    def get_snapshot(self, symbol: str, period: str = "3mo", interval: str = "1d") -> Optional[MarketSnapshot]:
        """
        Fetch market data for a symbol and compute all indicators.

        Args:
            symbol: Stock ticker (e.g. "AAPL")
            period: Data period (e.g. "3mo", "6mo", "1y")
            interval: Data interval (e.g. "1d", "1h", "15m")

        Returns:
            MarketSnapshot with all indicators, or None on failure.
        """
        try:
            df = self._fetch_data(symbol, period, interval)
            if df is None or df.empty:
                logger.error(f"No data returned for {symbol}")
                return None

            df = self._compute_indicators(df)
            return self._build_snapshot(symbol, df)

        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            return None

    def get_historical_data(self, symbol: str, period: str = "1y", interval: str = "1d") -> Optional[pd.DataFrame]:
        """Fetch raw historical data for backtesting."""
        return self._fetch_data(symbol, period, interval)

    def _fetch_data(self, symbol: str, period: str, interval: str) -> Optional[pd.DataFrame]:
        """Fetch OHLCV data from Yahoo Finance."""
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval=interval)

            if df.empty:
                logger.warning(f"Empty dataframe for {symbol}")
                return None

            # Normalize column names
            df.columns = [c.lower() for c in df.columns]
            logger.info(f"Fetched {len(df)} bars for {symbol} ({period}/{interval})")
            return df

        except Exception as e:
            logger.error(f"yfinance error for {symbol}: {e}")
            return None

    def _compute_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute all technical indicators on the dataframe."""
        if ta is None:
            # Fallback: compute basic indicators with pandas
            return self._compute_indicators_pandas(df)

        try:
            # Moving Averages
            df["sma_20"] = ta.sma(df["close"], length=20)
            df["sma_50"] = ta.sma(df["close"], length=50)
            df["sma_200"] = ta.sma(df["close"], length=200)
            df["ema_12"] = ta.ema(df["close"], length=12)
            df["ema_26"] = ta.ema(df["close"], length=26)

            # RSI
            df["rsi_14"] = ta.rsi(df["close"], length=14)

            # MACD
            macd = ta.macd(df["close"], fast=12, slow=26, signal=9)
            if macd is not None:
                df = pd.concat([df, macd], axis=1)

            # Bollinger Bands
            bbands = ta.bbands(df["close"], length=20, std=2)
            if bbands is not None:
                df = pd.concat([df, bbands], axis=1)

            # ATR
            df["atr_14"] = ta.atr(df["high"], df["low"], df["close"], length=14)

            # OBV
            df["obv"] = ta.obv(df["close"], df["volume"])

            # Stochastic
            stoch = ta.stoch(df["high"], df["low"], df["close"])
            if stoch is not None:
                df = pd.concat([df, stoch], axis=1)

            # VWAP (only for intraday data)
            if "vwap" not in df.columns:
                try:
                    vwap = ta.vwap(df["high"], df["low"], df["close"], df["volume"])
                    if vwap is not None:
                        df["vwap"] = vwap
                except Exception:
                    pass

        except Exception as e:
            logger.warning(f"pandas-ta error, falling back to pandas: {e}")
            df = self._compute_indicators_pandas(df)

        return df

    def _compute_indicators_pandas(self, df: pd.DataFrame) -> pd.DataFrame:
        """Fallback indicator computation using pure pandas."""
        # SMAs
        df["sma_20"] = df["close"].rolling(window=20).mean()
        df["sma_50"] = df["close"].rolling(window=50).mean()
        df["sma_200"] = df["close"].rolling(window=200).mean()

        # EMAs
        df["ema_12"] = df["close"].ewm(span=12, adjust=False).mean()
        df["ema_26"] = df["close"].ewm(span=26, adjust=False).mean()

        # RSI
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss.replace(0, float("nan"))
        df["rsi_14"] = 100 - (100 / (1 + rs))

        # MACD
        df["MACD_12_26_9"] = df["ema_12"] - df["ema_26"]
        df["MACDs_12_26_9"] = df["MACD_12_26_9"].ewm(span=9, adjust=False).mean()
        df["MACDh_12_26_9"] = df["MACD_12_26_9"] - df["MACDs_12_26_9"]

        # Bollinger Bands
        df["BBM_20_2.0"] = df["sma_20"]
        bb_std = df["close"].rolling(window=20).std()
        df["BBU_20_2.0"] = df["sma_20"] + (2 * bb_std)
        df["BBL_20_2.0"] = df["sma_20"] - (2 * bb_std)

        # ATR
        high_low = df["high"] - df["low"]
        high_close = (df["high"] - df["close"].shift()).abs()
        low_close = (df["low"] - df["close"].shift()).abs()
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df["atr_14"] = true_range.rolling(window=14).mean()

        # OBV
        obv = [0]
        for i in range(1, len(df)):
            if df["close"].iloc[i] > df["close"].iloc[i - 1]:
                obv.append(obv[-1] + df["volume"].iloc[i])
            elif df["close"].iloc[i] < df["close"].iloc[i - 1]:
                obv.append(obv[-1] - df["volume"].iloc[i])
            else:
                obv.append(obv[-1])
        df["obv"] = obv

        return df

    def _build_snapshot(self, symbol: str, df: pd.DataFrame) -> MarketSnapshot:
        """Build a MarketSnapshot from the most recent row of the dataframe."""
        latest = df.iloc[-1]
        prev_close = df["close"].iloc[-2] if len(df) > 1 else latest["close"]

        # Extract MACD columns (pandas-ta names them dynamically)
        macd_val = self._safe_get(latest, ["MACD_12_26_9", "macd"])
        macd_signal = self._safe_get(latest, ["MACDs_12_26_9", "macd_signal"])
        macd_hist = self._safe_get(latest, ["MACDh_12_26_9", "macd_hist"])

        # Extract Bollinger Bands
        bb_upper = self._safe_get(latest, ["BBU_20_2.0", "bbu"])
        bb_middle = self._safe_get(latest, ["BBM_20_2.0", "bbm"])
        bb_lower = self._safe_get(latest, ["BBL_20_2.0", "bbl"])

        # Extract Stochastic
        stoch_k = self._safe_get(latest, ["STOCHk_14_3_3", "stoch_k"])
        stoch_d = self._safe_get(latest, ["STOCHd_14_3_3", "stoch_d"])

        return MarketSnapshot(
            symbol=symbol,
            timestamp=datetime.now(),
            current_price=float(latest["close"]),
            open_price=float(latest["open"]),
            high_price=float(latest["high"]),
            low_price=float(latest["low"]),
            volume=int(latest.get("volume", 0)),
            change_pct=((latest["close"] - prev_close) / prev_close) * 100 if prev_close else 0,
            sma_20=self._safe_float(latest, "sma_20"),
            sma_50=self._safe_float(latest, "sma_50"),
            sma_200=self._safe_float(latest, "sma_200"),
            ema_12=self._safe_float(latest, "ema_12"),
            ema_26=self._safe_float(latest, "ema_26"),
            rsi_14=self._safe_float(latest, "rsi_14"),
            macd=macd_val,
            macd_signal=macd_signal,
            macd_histogram=macd_hist,
            bbands_upper=bb_upper,
            bbands_middle=bb_middle,
            bbands_lower=bb_lower,
            atr_14=self._safe_float(latest, "atr_14"),
            obv=self._safe_float(latest, "obv"),
            stoch_k=stoch_k,
            stoch_d=stoch_d,
            vwap=self._safe_float(latest, "vwap"),
            recent_closes=df["close"].tail(5).tolist(),
        )

    @staticmethod
    def _safe_float(row: pd.Series, key: str) -> Optional[float]:
        """Safely extract a float from a row."""
        try:
            val = row.get(key)
            if val is not None and pd.notna(val):
                return float(val)
        except (KeyError, TypeError, ValueError):
            pass
        return None

    @staticmethod
    def _safe_get(row: pd.Series, keys: list[str]) -> Optional[float]:
        """Try multiple column names, return the first valid float."""
        for key in keys:
            try:
                val = row.get(key)
                if val is not None and pd.notna(val):
                    return float(val)
            except (KeyError, TypeError, ValueError):
                continue
        return None
