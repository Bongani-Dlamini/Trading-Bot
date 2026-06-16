"""
indicators.py
=============
Thin wrapper around the moving-average maths.

The spec asks for pandas_ta (ta.sma / ta.wma). pandas_ta is great but it can
break on certain numpy versions, so we try it first and transparently fall
back to a pure-pandas implementation. Either way the numbers are identical:
  - SMA  = rolling simple mean
  - WMA  = linear weighted mean (most recent close weighted heaviest)
"""

import numpy as np
import pandas as pd

# Try to use pandas_ta exactly as requested in the spec. If the import fails
# for any reason we silently use the manual implementations below.
try:
    import pandas_ta as ta  # noqa: F401
    _HAS_PANDAS_TA = True
except Exception:           # pragma: no cover - depends on environment
    _HAS_PANDAS_TA = False


def sma(close: pd.Series, length: int) -> pd.Series:
    """Simple Moving Average applied to close prices."""
    if _HAS_PANDAS_TA:
        result = ta.sma(close, length=length)
        if result is not None:
            return result
    # Manual fallback: plain rolling mean.
    return close.rolling(window=length, min_periods=length).mean()


def wma(close: pd.Series, length: int) -> pd.Series:
    """Linear Weighted Moving Average (LWMA) applied to close prices."""
    if _HAS_PANDAS_TA:
        result = ta.wma(close, length=length)
        if result is not None:
            return result
    # Manual fallback: weights 1..length, newest candle weighted highest.
    # Vectorised with np.correlate (C-level) instead of rolling().apply() —
    # this is ~50-100x faster, which matters hugely for the backtester / sweep
    # that recompute this on every candle. Result is identical to the weighted
    # rolling mean: out[i] = dot(close[i-length+1 .. i], [1..length]) / sum.
    x = close.to_numpy(dtype="float64")
    if len(x) < length:
        return pd.Series(np.full(len(x), np.nan), index=close.index)
    weights = np.arange(1, length + 1, dtype="float64")
    corr = np.correlate(x, weights, mode="valid") / weights.sum()
    out = np.full(len(x), np.nan)
    out[length - 1:] = corr          # align so each value uses the trailing window
    return pd.Series(out, index=close.index)
