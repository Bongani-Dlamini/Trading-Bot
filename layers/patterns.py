"""
layers/patterns.py
=================
Candlestick confirmation patterns used as the final trigger at a zone.

Bullish confirmations: pin bar / hammer, bullish engulfing.
Bearish confirmations: shooting star, bearish engulfing, (evening-star proxy).

Each function looks at the most recent completed candle(s) and returns a
human-readable pattern name, or None.
"""

import pandas as pd
from config import WICK_BODY_RATIO


def _body(c):       return abs(c["close"] - c["open"])
def _upper_wick(c): return c["high"] - max(c["open"], c["close"])
def _lower_wick(c): return min(c["open"], c["close"]) - c["low"]


def bullish_confirmation(df: pd.DataFrame):
    """Return the name of a bullish reversal candle at the last bar, or None."""
    if len(df) < 2:
        return None
    last = df.iloc[-1]
    prev = df.iloc[-2]
    body = _body(last) or 1e-9

    # Hammer / bullish pin bar: long lower wick (>= 2x body), small upper wick.
    if _lower_wick(last) >= WICK_BODY_RATIO * body and _upper_wick(last) <= body:
        return "Hammer / bullish pin bar"

    # Bullish engulfing: up candle whose body fully covers the prior down body.
    prev_down = prev["close"] < prev["open"]
    last_up = last["close"] > last["open"]
    if (prev_down and last_up and
            last["close"] >= prev["open"] and last["open"] <= prev["close"]):
        return "Bullish engulfing"
    return None


def bearish_confirmation(df: pd.DataFrame):
    """Return the name of a bearish reversal candle at the last bar, or None."""
    if len(df) < 3:
        return None
    last = df.iloc[-1]
    prev = df.iloc[-2]
    body = _body(last) or 1e-9

    # Shooting star: long upper wick (>= 2x body), small lower wick.
    if _upper_wick(last) >= WICK_BODY_RATIO * body and _lower_wick(last) <= body:
        return "Shooting star"

    # Bearish engulfing: down candle whose body fully covers the prior up body.
    prev_up = prev["close"] > prev["open"]
    last_down = last["close"] < last["open"]
    if (prev_up and last_down and
            last["open"] >= prev["close"] and last["close"] <= prev["open"]):
        return "Bearish engulfing"

    # Evening-star proxy: up, small-bodied indecision, then strong down candle.
    a, b, c = df.iloc[-3], df.iloc[-2], df.iloc[-1]
    if (a["close"] > a["open"] and _body(b) < _body(a) and
            c["close"] < c["open"] and c["close"] < (a["open"] + a["close"]) / 2):
        return "Evening star"
    return None


def confirmation_for(direction: str, df: pd.DataFrame):
    """Dispatch to the correct confirmation check for BUY / SELL."""
    if direction == "BUY":
        return bullish_confirmation(df)
    if direction == "SELL":
        return bearish_confirmation(df)
    return None
