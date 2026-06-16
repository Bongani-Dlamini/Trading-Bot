"""
layers/fibonacci.py
==================
LAYER 3 — FIBONACCI (precise entry & exit coordinates).

Only these exact levels are used: 0.0%, 23.6%, 38.2%, 61.8%, 100.0%, 161.8%.

  Entry zone : 23.6% - 38.2% retracement
  TP1        : 61.8%
  TP2        : 100.0%
  TP3        : 161.8%  (major reversal zone)

Drawing rules:
  Uptrend   -> draw from swing LOW to swing HIGH
  Downtrend -> draw from swing HIGH to swing LOW

Levels are recalculated every time a new significant swing is detected.
"""

import pandas as pd

from config import (FIB_LEVELS, FIB_ENTRY_ZONE, FIB_PROXIMITY_PCT,
                    FIB_TP3, SWING_WINDOW)
from models import FibResult
from layers.sr_zones import _find_swings   # reuse the swing detector


def _latest_swings(df: pd.DataFrame, timeframe: str):
    """
    Find the most recent significant swing high and swing low.
    Returns (swing_low_price, swing_high_price, low_idx, high_idx).
    """
    window = SWING_WINDOW.get(timeframe, 5)
    highs, lows = _find_swings(df.reset_index(drop=True), window)
    if not highs or not lows:
        return None
    # "Most recent" = highest index in the dataframe.
    high_idx, high_candle = highs[-1]
    low_idx, low_candle = lows[-1]
    return (float(low_candle["low"]), float(high_candle["high"]), low_idx, high_idx)


def calculate_fib(df: pd.DataFrame, timeframe: str, macro_trend: str) -> FibResult:
    """
    Build the Fibonacci grid for one timeframe.

    The trend (from the Plutonic macro read) decides drawing direction so the
    retracement levels point the correct way:
      up   -> measured low->high, retracements sit below price
      down -> measured high->low, retracements sit above price
    """
    swings = _latest_swings(df, timeframe)
    if swings is None:
        return None
    swing_low, swing_high, low_idx, high_idx = swings
    price = float(df["close"].iloc[-1])

    span = swing_high - swing_low
    if span <= 0:
        return None

    # Direction: prefer the macro trend; fall back to swing recency.
    if macro_trend == "up" or (macro_trend == "flat" and low_idx < high_idx):
        direction = "up"
    else:
        direction = "down"

    # Compute each configured level as an actual price.
    # Uptrend (BUY): levels ascend from the swing low, so the 23.6-38.2% entry
    #   band sits low and TP1(61.8%) < TP2(100%) < TP3(161.8%) rise ABOVE it.
    # Downtrend (SELL): levels descend from the swing high, so the entry band
    #   sits high and the TPs fall BELOW it. The same formula covers the
    #   161.8% extension (ratio > 1 projects beyond the opposite swing).
    levels = {}
    for ratio in FIB_LEVELS:
        if direction == "up":
            levels[ratio] = swing_low + span * ratio
        else:
            levels[ratio] = swing_high - span * ratio

    # Is price currently inside the 23.6%-38.2% entry band?
    lo_ratio, hi_ratio = FIB_ENTRY_ZONE
    band = sorted([levels[lo_ratio], levels[hi_ratio]])
    in_entry_zone = band[0] <= price <= band[1]

    # Nearest level + proximity flag (within 0.1% of 23.6% or 38.2%).
    nearest = min(levels, key=lambda r: abs(price - levels[r]))
    near_entry = any(abs(price - levels[r]) / price <= FIB_PROXIMITY_PCT
                     for r in FIB_ENTRY_ZONE)
    if near_entry:
        in_entry_zone = True

    # Has price reached the 161.8% extension? -> flag a potential full reversal.
    reversal = _reached_extension(price, levels[FIB_TP3], direction)

    return FibResult(
        direction=direction,
        swing_low=swing_low,
        swing_high=swing_high,
        levels=levels,
        in_entry_zone=in_entry_zone,
        nearest_level=nearest,
        reversal_flagged=reversal,
    )


def _reached_extension(price: float, ext_price: float, direction: str) -> bool:
    """True when price has traded to/through the 161.8% extension."""
    if direction == "up":
        return price >= ext_price
    return price <= ext_price


def fib_aligns_with_zone(fib: FibResult, zone) -> bool:
    """
    Multi-timeframe confluence check: does the 23.6%-38.2% entry band overlap
    the given S&R zone rectangle? This is the most powerful entry condition.
    """
    if fib is None or zone is None:
        return False
    lo_ratio, hi_ratio = FIB_ENTRY_ZONE
    band = sorted([fib.levels[lo_ratio], fib.levels[hi_ratio]])
    # Overlap test between the fib band and the zone rectangle.
    return not (band[1] < zone.bottom or band[0] > zone.top)
