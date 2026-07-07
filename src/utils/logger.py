"""
Structured logging with color-coded output for trading signals.
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

from config import settings


# ANSI color codes for terminal output
class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"


class ColoredFormatter(logging.Formatter):
    """Custom formatter with color-coded log levels."""

    LEVEL_COLORS = {
        logging.DEBUG: Colors.GRAY,
        logging.INFO: Colors.CYAN,
        logging.WARNING: Colors.YELLOW,
        logging.ERROR: Colors.RED,
        logging.CRITICAL: Colors.RED + Colors.BOLD,
    }

    def format(self, record):
        color = self.LEVEL_COLORS.get(record.levelno, Colors.WHITE)
        timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")

        # Shorten module name
        module = record.name.split(".")[-1] if "." in record.name else record.name

        formatted = (
            f"{Colors.GRAY}{timestamp}{Colors.RESET} "
            f"{color}{record.levelname:<8}{Colors.RESET} "
            f"{Colors.BLUE}[{module}]{Colors.RESET} "
            f"{record.getMessage()}"
        )
        return formatted


def setup_logging(level: str = "INFO") -> logging.Logger:
    """
    Configure structured logging for the trading bot.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR)

    Returns:
        Root logger
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Clear existing handlers
    root_logger.handlers.clear()

    # Console handler with colors
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(ColoredFormatter())
    root_logger.addHandler(console_handler)

    # File handler (no colors)
    log_file = settings.LOG_DIR / f"bot_{datetime.now().strftime('%Y%m%d')}.log"
    file_handler = logging.FileHandler(str(log_file), encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root_logger.addHandler(file_handler)

    # Reduce noise from third-party libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("yfinance").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    return root_logger


def log_signal_banner(symbol: str, signal: str, confidence: float, reasoning: str):
    """Print a prominent signal banner to the console."""
    colors = {
        "BUY": Colors.GREEN,
        "SELL": Colors.RED,
        "HOLD": Colors.YELLOW,
    }
    color = colors.get(signal, Colors.WHITE)
    icon = {"BUY": "[BUY]", "SELL": "[SELL]", "HOLD": "[HOLD]"}.get(signal, "[?]")

    width = 60
    print()
    print(f"{color}{'=' * width}{Colors.RESET}")
    print(f"{color}{Colors.BOLD}  {icon} {signal} SIGNAL -- {symbol}  |  Confidence: {confidence:.0%}{Colors.RESET}")
    print(f"{color}{'-' * width}{Colors.RESET}")
    print(f"  {reasoning[:width - 4]}")
    if len(reasoning) > width - 4:
        print(f"  {reasoning[width - 4:2 * (width - 4)]}")
    print(f"{color}{'=' * width}{Colors.RESET}")
    print()

