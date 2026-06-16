"""
data_feed.py
============
Fetches OHLCV candles for every market type and normalises them to a common
DataFrame with columns: [open, high, low, close, volume].

  - Forex / indices / commodities -> yfinance
  - Crypto                         -> ccxt (Binance primary)

H4 candles are not provided natively by yfinance, so we pull 1h data and
resample to 4h here. Fetches retry up to DATA_FETCH_RETRIES times before the
pair is skipped (the scan never crashes on one failure).
"""

import time
import pandas as pd

from config import (YF_INTERVAL, YF_PERIOD, CCXT_TIMEFRAME, CCXT_LIMIT,
                    CCXT_EXCHANGES, CCXT_HISTORY_EXCHANGES, CCXT_DEEP_LIMIT,
                    CCXT_DEEP_MAX_PAGES, DATA_FETCH_RETRIES,
                    DATA_FETCH_RETRY_DELAY, INDICES, COMMODITIES)
from logger import log

# Optional heavy deps — imported lazily so the rest of the bot can be tested
# even if one library is missing.
try:
    import yfinance as yf
except Exception:
    yf = None

try:
    import ccxt
except Exception:
    ccxt = None

_EXCHANGE = None
_HISTORY_EXCHANGE = None


def _get_history_exchange():
    """
    Lazily connect to the first reachable DEEP-HISTORY exchange (Bybit first).
    Separate from the live exchange so deep backtests don't disturb live data.
    """
    global _HISTORY_EXCHANGE
    if _HISTORY_EXCHANGE is not None or ccxt is None:
        return _HISTORY_EXCHANGE
    for name in CCXT_HISTORY_EXCHANGES:
        try:
            ex = getattr(ccxt, name)({"enableRateLimit": True})
            ex.load_markets()
            _HISTORY_EXCHANGE = ex
            log.info("Crypto HISTORY exchange connected: %s", name)
            return _HISTORY_EXCHANGE
        except Exception as exc:
            log.warning("History exchange %s unavailable (%s) — trying next.",
                        name, str(exc)[:80])
    log.error("No deep-history crypto exchange reachable.")
    return None


def _get_exchange():
    """
    Lazily create a single shared ccxt client, trying each exchange in
    CCXT_EXCHANGES until one is reachable (Binance is geo-blocked in some
    regions, so we transparently fall back to KuCoin / Kraken). The first
    working exchange is cached for the rest of the run.
    """
    global _EXCHANGE
    if _EXCHANGE is not None or ccxt is None:
        return _EXCHANGE
    for name in CCXT_EXCHANGES:
        try:
            ex = getattr(ccxt, name)({"enableRateLimit": True})
            ex.load_markets()          # forces a real connection / geo check
            _EXCHANGE = ex
            log.info("Crypto exchange connected: %s", name)
            return _EXCHANGE
        except Exception as exc:
            log.warning("Crypto exchange %s unavailable (%s) — trying next.",
                        name, str(exc)[:80])
    log.error("No crypto exchange reachable — crypto pairs will be skipped.")
    return None


# ---------------------------------------------------------------------------
# SYMBOL MAPPING
# ---------------------------------------------------------------------------
def yf_symbol(pair: str, market_type: str) -> str:
    """Translate an internal pair name into the yfinance ticker."""
    if market_type == "forex":
        return f"{pair}=X"
    if market_type == "index":
        return INDICES[pair]
    if market_type == "commodity":
        return COMMODITIES[pair]
    return pair


def ccxt_symbol(pair: str) -> str:
    """Translate 'BTCUSDT' -> 'BTC/USDT' for ccxt."""
    if pair.endswith("USDT"):
        return pair[:-4] + "/USDT"
    return pair


# ---------------------------------------------------------------------------
# FETCHERS
# ---------------------------------------------------------------------------
def _resample_h4(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate 1h candles into 4h candles."""
    agg = {"open": "first", "high": "max", "low": "min",
           "close": "last", "volume": "sum"}
    return df.resample("4h").agg(agg).dropna()


def _fetch_yfinance(pair: str, market_type: str, timeframe: str) -> pd.DataFrame:
    """Pull and normalise candles from yfinance for one timeframe."""
    if yf is None:
        raise RuntimeError("yfinance is not installed")

    symbol = yf_symbol(pair, market_type)
    # H4 is built from 1h data; everything else maps directly.
    interval = "60m" if timeframe == "H4" else YF_INTERVAL[timeframe]
    period = YF_PERIOD[timeframe]

    raw = yf.download(symbol, interval=interval, period=period,
                      progress=False, auto_adjust=False)
    if raw is None or raw.empty:
        raise RuntimeError(f"yfinance returned no data for {symbol}")

    # yfinance sometimes returns a MultiIndex on the columns — flatten it.
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    df = raw.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    df = df.dropna()
    if timeframe == "H4":
        df = _resample_h4(df)
    return df


def _paginate_ccxt(ex, symbol: str, tf: str, target: int):
    """
    Page backward through history by walking the `since` cursor forward from
    (now - target candles). Accumulates up to `target` candles of deep history,
    deduped and sorted. Stops at the live edge or the safety page cap.
    """
    tf_ms = ex.parse_timeframe(tf) * 1000
    now = ex.milliseconds()
    since = now - target * tf_ms          # start this far back in time
    rows = []
    for _ in range(CCXT_DEEP_MAX_PAGES):
        batch = ex.fetch_ohlcv(symbol, timeframe=tf, since=since, limit=1000)
        if not batch:
            break
        rows.extend(batch)
        last_ts = batch[-1][0]
        if last_ts + tf_ms >= now:        # caught up to the present
            break
        nxt = last_ts + tf_ms
        if nxt <= since:                  # no forward progress -> stop
            break
        since = nxt
        time.sleep(ex.rateLimit / 1000.0)  # be polite to the API
    # Dedupe by timestamp (pages can overlap) and sort chronologically.
    dedup = {r[0]: r for r in rows}
    return [dedup[k] for k in sorted(dedup)]


def _fetch_ccxt(pair: str, timeframe: str, deep: bool = False) -> pd.DataFrame:
    """
    Pull and normalise crypto candles from ccxt.
      deep=False -> one fast call to the LIVE exchange (recent ~1000 candles).
      deep=True  -> paginated DEEP history from a history-capable exchange
                    (for backtesting), going back thousands of candles.
    """
    symbol = ccxt_symbol(pair)
    tf = CCXT_TIMEFRAME[timeframe]
    if deep:
        ex = _get_history_exchange()
        if ex is None:
            raise RuntimeError("no deep-history crypto exchange reachable")
        ohlcv = _paginate_ccxt(ex, symbol, tf, CCXT_DEEP_LIMIT)
    else:
        ex = _get_exchange()
        if ex is None:
            raise RuntimeError("no crypto exchange reachable")
        ohlcv = ex.fetch_ohlcv(symbol, timeframe=tf, limit=CCXT_LIMIT)
    if not ohlcv:
        raise RuntimeError(f"ccxt returned no data for {symbol}")
    df = pd.DataFrame(ohlcv, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms")
    return df.set_index("ts")


def get_ohlcv(pair: str, market_type: str, timeframe: str,
              deep: bool = False) -> pd.DataFrame:
    """
    Public entry point. Returns a normalised OHLCV DataFrame or None after
    exhausting retries (so the caller can simply skip the pair).

    deep=True requests paginated DEEP history for crypto (backtesting only);
    it has no effect on forex/indices/commodities, which already span years.
    """
    for attempt in range(1, DATA_FETCH_RETRIES + 1):
        try:
            if market_type == "crypto":
                return _fetch_ccxt(pair, timeframe, deep=deep)
            return _fetch_yfinance(pair, market_type, timeframe)
        except Exception as exc:
            log.warning("Fetch %s %s %s failed (attempt %d/%d): %s",
                        pair, timeframe, market_type, attempt,
                        DATA_FETCH_RETRIES, exc)
            time.sleep(DATA_FETCH_RETRY_DELAY)
    log.error("Giving up on %s %s after %d attempts.",
              pair, timeframe, DATA_FETCH_RETRIES)
    return None
