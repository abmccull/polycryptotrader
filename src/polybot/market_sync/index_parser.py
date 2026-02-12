"""Parser utilities for UMA ancillary data and market questions."""

import re
from typing import Optional

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


def parse_settlement_source(ancillary_data: str) -> str:
    """
    Parse the settlement data source from UMA ancillary data.

    Args:
        ancillary_data: UMA ancillary data string

    Returns:
        Data source name (e.g., "binance", "kaiko", "coinbase")
        Defaults to "binance" if not found
    """
    if not ancillary_data:
        return "binance"

    # Convert to lowercase for case-insensitive matching
    data_lower = ancillary_data.lower()

    # Check for known sources
    if "kaiko" in data_lower:
        return "kaiko"
    elif "coinbase" in data_lower:
        return "coinbase"
    elif "kraken" in data_lower:
        return "kraken"
    elif "binance" in data_lower:
        return "binance"
    elif "ftx" in data_lower:
        return "ftx"

    # Default to binance
    logger.debug(
        "settlement_source_not_found",
        ancillary_data=ancillary_data,
        defaulting_to="binance",
    )
    return "binance"


def parse_strike(question: str) -> Optional[float]:
    """
    Extract strike price from market question string.

    Looks for patterns like:
    - "above $42,000"
    - "below 42000.50"
    - "greater than $42,000.00"
    - "less than 42000"

    Args:
        question: Market question string

    Returns:
        Strike price as float, or None if not found
    """
    if not question:
        return None

    # Remove common words to simplify matching
    question_clean = question.lower()

    # Pattern 1: $42,000 or $42,000.50 (with dollar sign and optional commas)
    # More strict: require at least 2 digits for prices
    pattern1 = r"\$\s*([0-9]+(?:,?[0-9]{3})*(?:\.[0-9]+)?)"
    match = re.search(pattern1, question_clean)
    if match:
        # Remove commas and parse
        price_str = match.group(1).replace(",", "")
        try:
            price = float(price_str)
            # Sanity check: crypto prices typically between 0.01 and 1,000,000
            if 0.01 <= price <= 1_000_000:
                return price
        except ValueError:
            pass

    # Pattern 2: Plain number near "above", "below", "greater", "less"
    # Match numbers with optional commas and decimals - be more flexible with digits
    pattern2 = r"(?:above|below|greater|less|than)\s+([0-9]+(?:,?[0-9]{3})*(?:\.[0-9]+)?)"
    match = re.search(pattern2, question_clean)
    if match:
        price_str = match.group(1).replace(",", "")
        try:
            price = float(price_str)
            # Sanity check
            if 0.01 <= price <= 1_000_000:
                return price
        except ValueError:
            pass

    # Pattern 3: Any number that looks like a price (3-6 digits, optional decimals)
    pattern3 = r"\b([0-9]{3,6}(?:\.[0-9]+)?)\b"
    matches = re.findall(pattern3, question_clean)
    if matches:
        # Take the first reasonable-looking price
        for price_str in matches:
            try:
                price = float(price_str)
                # Sanity check: crypto prices typically between 0.01 and 1,000,000
                if 0.01 <= price <= 1_000_000:
                    return price
            except ValueError:
                continue

    logger.debug("strike_price_not_found", question=question)
    return None


def parse_symbol(question: str) -> Optional[str]:
    """
    Extract crypto symbol from market question string.

    Looks for common symbols like BTC, ETH, SOL, etc.

    Args:
        question: Market question string

    Returns:
        Symbol string (uppercase) or None if not found
    """
    if not question:
        return None

    question_upper = question.upper()

    # List of common crypto symbols to search for
    symbols = [
        "BTC",
        "ETH",
        "SOL",
        "MATIC",
        "AVAX",
        "BNB",
        "ADA",
        "DOT",
        "LINK",
        "UNI",
        "ATOM",
        "XRP",
        "DOGE",
        "SHIB",
        "LTC",
        "BCH",
        "ALGO",
        "XLM",
        "NEAR",
        "FTM",
        "SAND",
        "MANA",
        "AXS",
        "CRV",
        "AAVE",
        "MKR",
        "COMP",
        "YFI",
        "SNX",
    ]

    for symbol in symbols:
        # Look for symbol as a word boundary to avoid false matches
        pattern = rf"\b{symbol}\b"
        if re.search(pattern, question_upper):
            return symbol

    # Also check for "Bitcoin", "Ethereum" etc.
    symbol_names = {
        "BITCOIN": "BTC",
        "ETHEREUM": "ETH",
        "SOLANA": "SOL",
        "POLYGON": "MATIC",
        "AVALANCHE": "AVAX",
        "CARDANO": "ADA",
        "POLKADOT": "DOT",
        "CHAINLINK": "LINK",
        "UNISWAP": "UNI",
        "COSMOS": "ATOM",
        "RIPPLE": "XRP",
        "DOGECOIN": "DOGE",
        "LITECOIN": "LTC",
    }

    for name, symbol in symbol_names.items():
        if name in question_upper:
            return symbol

    logger.debug("crypto_symbol_not_found", question=question)
    return None


def parse_direction(question: str) -> Optional[str]:
    """
    Extract market direction (above/below) from question.

    Args:
        question: Market question string

    Returns:
        "above" or "below", or None if not found
    """
    if not question:
        return None

    question_lower = question.lower()

    if any(word in question_lower for word in ["above", "greater", "over", "higher"]):
        return "above"
    elif any(word in question_lower for word in ["below", "less", "under", "lower"]):
        return "below"

    return None
