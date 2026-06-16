"""
layers/sr_zones.py
=================
LAYER 1 — SUPPORT & RESISTANCE ZONES (the structural map).

Zones are horizontal rectangles built from historical swing highs and lows:

  Resistance zone:  top    = wick tip of the rejection candle
                    bottom = body close of that same candle
  Support zone:     top    = body close of the lowest candle in the area
                    bottom = wick tip (lowest point price reached)

A zone is only VALID once price has reacted from it at least twice, and it
gains strength the more times it is respected. We always identify zones on
the higher timeframe first (Daily) and use them as the structural map, then
the scanner confirms entries on H4 / H1.

This module also detects:
  - approach   : price coming into a valid zone
  - breakout   : a full candle BODY closing beyond the zone
  - retest     : price pulling back to the broken zone
  - flip zone  : old resistance becoming support (or vice-versa)
"""

import pandas as pd

import numpy as np

from config import (SWING_WINDOW, ZONE_CLUSTER_PCT, ZONE_MIN_TOUCHES,
                    ZONE_APPROACH_PCT, ZONE_RETEST_PCT, ZONE_LOOKBACK)
from models import Zone


# ---------------------------------------------------------------------------
# SWING DETECTION
# ---------------------------------------------------------------------------
def _find_swings(df: pd.DataFrame, window: int):
    """
    Return two lists of (index, high_candle) and (index, low_candle) swing
    points. A swing high is a candle whose high is the highest within `window`
    candles on either side; a swing low is the mirror image.

    The centred rolling max/min is computed once at C-level, so we only touch
    each candle with a fast scalar compare instead of re-slicing the window
    (this is a hot path for the backtester / sweep).
    """
    highs, lows = [], []
    n = len(df)
    win = 2 * window + 1
    # A candle is a swing high iff its high equals the max of the surrounding
    # window (mirror for swing low). NaN at the edges -> those are skipped.
    cmax = df["high"].rolling(win, center=True).max().to_numpy()
    cmin = df["low"].rolling(win, center=True).min().to_numpy()
    high_arr = df["high"].to_numpy()
    low_arr = df["low"].to_numpy()
    for i in range(window, n - window):
        hi = high_arr[i]
        lo = low_arr[i]
        # Strict local maximum / minimum across the surrounding window.
        if hi >= cmax[i]:
            highs.append((i, df.iloc[i]))
        if lo <= cmin[i]:
            lows.append((i, df.iloc[i]))
    return highs, lows


def _candle_zone(candle, kind: str) -> Zone:
    """Build a single raw zone rectangle from one swing candle per the rules."""
    o, c = candle["open"], candle["close"]
    body_top = max(o, c)
    body_bottom = min(o, c)
    if kind == "resistance":
        # top = wick tip (high), bottom = body close side
        return Zone(kind="resistance", top=candle["high"], bottom=body_top, touches=1)
    else:
        # support: top = body close side, bottom = wick tip (low)
        return Zone(kind="support", top=body_bottom, bottom=candle["low"], touches=1)


def _cluster_zones(raw_zones, kind: str):
    """
    Merge raw zones whose mid-prices sit within ZONE_CLUSTER_PCT of each other
    into single, stronger zones. The touch count accumulates so that zones
    respected many times rank higher.
    """
    if not raw_zones:
        return []
    # Sort by mid price so neighbours are adjacent.
    raw_zones = sorted(raw_zones, key=lambda z: z.mid)
    clusters = [raw_zones[0]]
    for z in raw_zones[1:]:
        last = clusters[-1]
        if abs(z.mid - last.mid) / last.mid <= ZONE_CLUSTER_PCT:
            # Expand the rectangle to cover both and add a touch.
            last.top = max(last.top, z.top)
            last.bottom = min(last.bottom, z.bottom)
            last.touches += 1
        else:
            clusters.append(z)
    return clusters


def detect_zones(df: pd.DataFrame, timeframe: str):
    """
    Detect all valid support and resistance zones on a timeframe.
    Returns (supports, resistances) — each a list of valid Zone objects sorted
    by strength (touch count) descending.
    """
    work = df.tail(ZONE_LOOKBACK).reset_index(drop=True)
    window = SWING_WINDOW.get(timeframe, 5)
    highs, lows = _find_swings(work, window)

    raw_res = [_candle_zone(c, "resistance") for _, c in highs]
    raw_sup = [_candle_zone(c, "support") for _, c in lows]

    resistances = _cluster_zones(raw_res, "resistance")
    supports = _cluster_zones(raw_sup, "support")

    # Count additional reactions: any later candle that wicked into the zone
    # and closed back out is another respected touch.
    _count_reactions(work, supports + resistances)

    # Keep only zones with enough touches to be tradable.
    supports = [z for z in supports if z.touches >= ZONE_MIN_TOUCHES]
    resistances = [z for z in resistances if z.touches >= ZONE_MIN_TOUCHES]

    supports.sort(key=lambda z: z.touches, reverse=True)
    resistances.sort(key=lambda z: z.touches, reverse=True)
    return supports, resistances


def _count_reactions(df: pd.DataFrame, zones):
    """
    Increment each zone's touch count for every candle that reacts off it.
    Vectorised with numpy (no iterrows) — a reaction is a candle that traded
    INTO the zone but CLOSED back out of it.
    """
    low = df["low"].to_numpy()
    high = df["high"].to_numpy()
    close = df["close"].to_numpy()
    for z in zones:
        wicked_in = (low <= z.top) & (high >= z.bottom)
        closed_out = (close > z.top) | (close < z.bottom)
        reactions = int(np.count_nonzero(wicked_in & closed_out))
        # Blend the clustered touch count with measured reactions.
        z.touches = max(z.touches, reactions)


# ---------------------------------------------------------------------------
# PRICE / ZONE RELATIONSHIP HELPERS
# ---------------------------------------------------------------------------
def approaching_zone(price: float, zone: Zone) -> bool:
    """True when price is within ZONE_APPROACH_PCT of a zone boundary."""
    near_top = abs(price - zone.top) / price <= ZONE_APPROACH_PCT
    near_bottom = abs(price - zone.bottom) / price <= ZONE_APPROACH_PCT
    inside = zone.bottom <= price <= zone.top
    return near_top or near_bottom or inside


def body_break(candle, zone: Zone, direction: str) -> bool:
    """
    A breakout requires a full candle BODY close beyond the zone (not a wick).
    direction "up" = bullish break above resistance, "down" = break below
    support.
    """
    body_top = max(candle["open"], candle["close"])
    body_bottom = min(candle["open"], candle["close"])
    if direction == "up":
        return body_bottom > zone.top
    return body_top < zone.bottom


def detect_break_and_retest(df: pd.DataFrame, zones):
    """
    Look for the highest-priority setup: a confirmed body break of a zone
    followed by a pullback that retests the broken (now flipped) zone.

    Returns a dict describing the flip, or None. We deliberately DO NOT signal
    on the breakout candle itself — only once price has returned to retest.
    """
    if len(df) < 6:
        return None

    recent = df.tail(20).reset_index(drop=True)
    price = float(df["close"].iloc[-1])

    for z in zones:
        broke_up = broke_down = None
        # Walk recent candles to find a body break.
        for i in range(len(recent) - 1):
            candle = recent.iloc[i]
            if z.kind == "resistance" and body_break(candle, z, "up"):
                broke_up = i
            if z.kind == "support" and body_break(candle, z, "down"):
                broke_down = i

        # Bullish flip: resistance broken upward, price now retesting it as support.
        if broke_up is not None:
            retest = abs(price - z.top) / price <= ZONE_RETEST_PCT or \
                     abs(price - z.bottom) / price <= ZONE_RETEST_PCT
            if retest and price >= z.bottom:
                return {"direction": "BUY", "zone": z, "type": "Flip Zone",
                        "note": "Old resistance flipped to support after break & retest"}

        # Bearish flip: support broken downward, price now retesting it as resistance.
        if broke_down is not None:
            retest = abs(price - z.bottom) / price <= ZONE_RETEST_PCT or \
                     abs(price - z.top) / price <= ZONE_RETEST_PCT
            if retest and price <= z.top:
                return {"direction": "SELL", "zone": z, "type": "Flip Zone",
                        "note": "Old support flipped to resistance after break & retest"}
    return None


def nearest_zone(price: float, zones):
    """Return the zone whose mid price is closest to the current price."""
    if not zones:
        return None
    return min(zones, key=lambda z: abs(price - z.mid))
