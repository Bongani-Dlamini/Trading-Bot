"""
layers/plutonic.py
==================
LAYER 2 — THE PLUTONIC CODES (real-time trend & sentiment).

Five moving averages, each with a defined role and exact settings:

  Black Code = SMA 300  -> institutional baseline / macro trend
  Blue  Code = LWMA 100 -> change of character signal
  Brown Code = LWMA 50  -> early warning / trend weakening
  Green Code = SMA 200  -> buyer volume aggression
  Red   Code = LWMA 300 -> seller volume aggression

All five codes are recalculated FRESH on every scan from the latest OHLCV
data — nothing here is cached.
"""

import pandas as pd

from config import PLUTONIC_CODES, MACRO_FILTER_CODE
from indicators import sma, wma
from models import PlutonicResult


def _calc_code(close: pd.Series, spec: dict) -> pd.Series:
    """Calculate a single code series from its {type, length} spec."""
    if spec["type"] == "sma":
        return sma(close, spec["length"])
    return wma(close, spec["length"])


def analyze_plutonic(df: pd.DataFrame) -> PlutonicResult:
    """
    Compute all five Plutonic Codes and derive the trend / sentiment read.

    Returns a PlutonicResult describing macro trend, which code is closest to
    price (Proximity Principle), whether the codes are stacked in clean order,
    and whether price has just closed past the Brown or Blue code.
    """
    close = df["close"]
    price = float(close.iloc[-1])

    # --- 1. Calculate every code fresh from the latest candles ---------------
    values = {}
    for name, spec in PLUTONIC_CODES.items():
        series = _calc_code(close, spec)
        latest = series.iloc[-1]
        # Store both the latest value and keep the series for cross checks.
        values[name] = float(latest) if pd.notna(latest) else None

    # If the macro (Black) code can't be computed yet (not enough history),
    # we cannot judge trend — bail out with a "flat" read.
    black = values.get(MACRO_FILTER_CODE)
    if black is None:
        return PlutonicResult(values=values, macro_trend="flat",
                              closest_code="", aligned=False, price=price)

    # --- 2. Macro trend: price above/below the Black Code --------------------
    if price > black:
        macro_trend = "up"
    elif price < black:
        macro_trend = "down"
    else:
        macro_trend = "flat"

    # --- 3. Proximity Principle: which code is closest to current price ------
    available = {k: v for k, v in values.items() if v is not None}
    closest_code = min(available, key=lambda k: abs(price - available[k]))

    # --- 4. Alignment: are the codes stacked in clean trend order? -----------
    # Bullish stack (price highest, then fast -> slow codes underneath):
    #   price > brown(50) > blue(100) > green(200)/black(300)
    aligned = _codes_aligned(price, values, macro_trend)

    # --- 5. Recent change of character: did price just close past brown/blue?-
    char_shift = _recent_cross(close, values)

    return PlutonicResult(
        values=values,
        macro_trend=macro_trend,
        closest_code=closest_code,
        aligned=aligned,
        recent_char_shift=char_shift,
        price=price,
    )


def _codes_aligned(price: float, values: dict, trend: str) -> bool:
    """
    True when the codes are stacked in a clean trend order beneath/above price.
    Fast codes (brown 50, blue 100) should sit between price and the slow
    macro codes (green 200, black/red 300) in a healthy trend.
    """
    needed = ["brown", "blue", "green", "black"]
    if any(values.get(c) is None for c in needed):
        return False

    brown, blue, green, black = (values["brown"], values["blue"],
                                 values["green"], values["black"])

    if trend == "up":
        # Price on top, fast codes above slow codes.
        return price > brown >= blue >= min(green, black)
    if trend == "down":
        # Price at the bottom, fast codes below slow codes.
        return price < brown <= blue <= max(green, black)
    return False


def _recent_cross(close: pd.Series, values: dict, lookback: int = 3) -> str:
    """
    Detect whether price has CLOSED past the Brown or Blue code within the
    last few candles (a behavioural / character shift).
    Returns "brown", "blue" or None.
    """
    if len(close) < lookback + 1:
        return None

    for name in ("blue", "brown"):   # blue is the more significant of the two
        spec = PLUTONIC_CODES[name]
        series = wma(close, spec["length"])
        if series.isna().iloc[-1]:
            continue
        recent_close = close.iloc[-lookback:]
        recent_ma = series.iloc[-lookback:]
        prev_close = close.iloc[-lookback - 1]
        prev_ma = series.iloc[-lookback - 1]
        # A cross occurred if price was on one side `lookback` candles ago and
        # is now on the other side.
        was_below = prev_close < prev_ma
        now_above = recent_close.iloc[-1] > recent_ma.iloc[-1]
        if was_below != now_above:   # side changed -> a close past the code
            return name
    return None


def codes_confirm_direction(result: PlutonicResult, direction: str) -> bool:
    """
    For a BUY the Green Code should be closest (buyer dominance) and price must
    be above the Black Code. For a SELL the Red Code should be closest and
    price below the Black Code.
    """
    if direction == "BUY":
        return result.macro_trend == "up" and result.closest_code == "green"
    if direction == "SELL":
        return result.macro_trend == "down" and result.closest_code == "red"
    return False
