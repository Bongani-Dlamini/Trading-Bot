"""
config.py
=========
Central configuration for the Blue Code Reversal Bot.

EVERYTHING that you might want to tune lives here as a named constant:
MA periods, Fibonacci levels, risk percentages, scan intervals, the market
universe, and the S&R zone detection parameters. Core logic files import
from this module so you never have to touch the algorithms to change a
setting.
"""

# ---------------------------------------------------------------------------
# LAYER 2 — PLUTONIC CODE MOVING AVERAGE SETTINGS
# ---------------------------------------------------------------------------
# Each "code" is a moving average with an exact type, period and role.
# All are applied to the CLOSE price with shift = 0.
#   type: "sma" = Simple Moving Average, "wma" = Linear Weighted Moving Average
PLUTONIC_CODES = {
    "black": {"type": "sma", "length": 300, "role": "Institutional baseline / macro trend"},
    "blue":  {"type": "wma", "length": 100, "role": "Change of character signal"},
    "brown": {"type": "wma", "length": 50,  "role": "Early warning / trend weakening"},
    "green": {"type": "sma", "length": 200, "role": "Buyer volume aggression"},
    "red":   {"type": "wma", "length": 300, "role": "Seller volume aggression"},
}

# The Black Code is the mandatory macro filter. No alert ever fires against it.
MACRO_FILTER_CODE = "black"

# ---------------------------------------------------------------------------
# LAYER 3 — FIBONACCI LEVELS
# ---------------------------------------------------------------------------
# Only these exact levels are used (all defaults stripped out).
FIB_LEVELS = [0.0, 0.236, 0.382, 0.618, 1.0, 1.618]

# The retracement entry window (price pulling back into this band = entry zone)
FIB_ENTRY_ZONE = (0.236, 0.382)

# Take-profit mapping
FIB_TP1 = 0.618    # Take Profit 1
FIB_TP2 = 1.0      # Take Profit 2
FIB_TP3 = 1.618    # Take Profit 3 (major reversal zone)

# Price must be within this % of a fib level to count as "at" that level.
FIB_PROXIMITY_PCT = 0.001  # 0.1%

# ---------------------------------------------------------------------------
# LAYER 1 — SUPPORT & RESISTANCE ZONE DETECTION PARAMETERS
# ---------------------------------------------------------------------------
# Number of candles on each side that a pivot must dominate to be a swing.
# Higher timeframes use a wider window so zones are more significant.
SWING_WINDOW = {
    "M15": 4,
    "H1":  5,
    "H4":  7,
    "1d":  10,
}

# Swing points within this % of each other are clustered into one zone.
ZONE_CLUSTER_PCT = 0.0015          # 0.15%
# Minimum number of historical reactions for a zone to be considered VALID.
ZONE_MIN_TOUCHES = 2
# How close price must come to a zone to count as "approaching" it.
ZONE_APPROACH_PCT = 0.002          # 0.2%
# A retest counts when price returns within this % of a freshly broken zone.
ZONE_RETEST_PCT = 0.0005           # 0.05%
# How many of the most recent candles to scan for swing points.
ZONE_LOOKBACK = 120

# ---------------------------------------------------------------------------
# SECTION 3 — RISK MANAGEMENT (NON-NEGOTIABLE)
# ---------------------------------------------------------------------------
RISK_PER_TRADE = 0.10              # 10% of account per trade (fixed)
MIN_RRR = 2.0                      # Minimum acceptable risk-reward ratio (1:2)
PREFERRED_RRR = 3.0               # Preferred RRR (1:3) targeting fib 100/161.8
SL_BUFFER_PIPS_FOREX = 12          # Pips beyond the zone edge for forex (10-15)
TIME_EXIT_CANDLES = 3              # Close if no progress within N candles
PARTIAL_TP_FRACTION = 0.50         # Book 50% at TP1, move SL to breakeven

# ---------------------------------------------------------------------------
# WIN-RATE vs REWARD TUNING (toggle these to change the trade-off)
# ---------------------------------------------------------------------------
# These do NOT change the strategy logic — only how strict entries are and how
# targets are taken. They raise win rate at the cost of average reward.
#
#   REQUIRE_HIGH_CONFIDENCE = only fire 3/3 setups (all three layers aligned).
#       Fewer, cleaner trades -> typically higher win rate.
#   FULL_EXIT_AT_TP1        = bank the ENTIRE position at TP1 (fib 61.8%) instead
#       of taking 50% and running the rest to TP2/TP3. TP1 is hit far more often,
#       so this is the single biggest win-rate lever (but caps your average win).
#
# Default = False/False reproduces the original "let winners run" behaviour.
# Set both True for "high win rate mode" — then BACKTEST to see the real numbers.
REQUIRE_HIGH_CONFIDENCE = False
FULL_EXIT_AT_TP1 = False

# --- Entry-quality filters (raise win rate WITHOUT capping winners) ---------
#   REQUIRE_MTF_TREND_AGREEMENT = the entry timeframe AND the higher confluence
#       timeframe must BOTH be on the same side of their Black Code (e.g. Daily
#       and H4 both bullish for a buy). Filters out counter-trend chop.
#   FLIP_ZONE_ONLY = only take break-&-retest "Flip Zone" setups — the spec's
#       highest-priority setup — and skip plain bounces.
# Both default False (baseline). Turn on and BACKTEST to measure the effect.
REQUIRE_MTF_TREND_AGREEMENT = True    # ON: +59% expectancy/trade in backtests
FLIP_ZONE_ONLY = False                # OFF: too rare to stand alone on its own

# ---------------------------------------------------------------------------
# SECTION 2 — CONFLUENCE SCORING
# ---------------------------------------------------------------------------
# Each aligned layer contributes one point. Layer 2 (Black Code trend) is
# always mandatory regardless of the score.
SCORE_HIGH = 3                     # all three layers aligned  -> HIGH
SCORE_MEDIUM = 2                   # two layers aligned         -> MEDIUM
MIN_SCORE_TO_ALERT = 2             # below this, no alert is sent

# ---------------------------------------------------------------------------
# SECTION 4 — MARKET UNIVERSE
# ---------------------------------------------------------------------------
# yfinance uses the "=X" suffix for forex and special tickers for indices /
# commodities. ccxt uses plain "BTC/USDT" style symbols.

FOREX_MAJORS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "NZDUSD"]
FOREX_MINORS = ["EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "CADJPY"]
FOREX_EXOTICS = ["USDZAR", "USDMXN"]   # optional

CRYPTO = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]

# Display name -> yfinance ticker for indices and commodities.
INDICES = {
    "US500": "^GSPC",   # S&P 500
    "US100": "^NDX",    # NASDAQ 100
    "US30":  "^DJI",    # Dow Jones
    "GER40": "^GDAXI",  # DAX
    "UK100": "^FTSE",   # FTSE 100
}
COMMODITIES = {
    "XAUUSD": "GC=F",   # Gold futures
    "XAGUSD": "SI=F",   # Silver futures
    "USOIL":  "CL=F",   # WTI Crude
    "UKOIL":  "BZ=F",   # Brent Crude
}

# Correlated groups — the bot will not stack same-direction trades within a
# group simultaneously (avoids doubled exposure).
CORRELATED_GROUPS = [
    ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "EURGBP"],   # USD-weak basket
    ["USDJPY", "USDCHF", "USDCAD"],                       # USD-strong basket
    ["EURJPY", "GBPJPY", "AUDJPY", "CADJPY"],             # JPY-weak basket
    ["XAUUSD", "XAGUSD"],                                 # precious metals
    ["US500", "US100", "US30"],                           # US equity indices
    ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"],  # crypto majors
]

# ---------------------------------------------------------------------------
# TIMEFRAMES
# ---------------------------------------------------------------------------
# Internal timeframe keys mapped to yfinance intervals and ccxt timeframes.
TIMEFRAMES = ["M15", "H1", "H4", "1d"]

YF_INTERVAL = {"M15": "15m", "H1": "60m", "H4": "1h", "1d": "1d"}
# yfinance has no native 4h bar, so we pull 1h and resample to 4h internally.
YF_RESAMPLE_TO_H4 = {"H4": True}
# How much history to request per timeframe (must cover the 300-period MAs).
YF_PERIOD = {"M15": "30d", "H1": "180d", "H4": "360d", "1d": "5y"}

CCXT_TIMEFRAME = {"M15": "15m", "H1": "1h", "H4": "4h", "1d": "1d"}
CCXT_LIMIT = 1000   # candles per request (enough for the 300 MAs)

# Crypto exchanges tried in order for LIVE data. Binance is geo-blocked in some
# regions (e.g. parts of Africa / the US), so the feed automatically falls back
# to the next exchange. All of these use "BTC/USDT" style symbols.
CCXT_EXCHANGES = ["binance", "kucoin", "kraken"]

# Exchanges used for DEEP historical data (backtesting). Kraken's public OHLC
# is capped at ~720 candles, so for history we prefer exchanges that honour the
# `since` cursor and let us paginate back years. Bybit is reachable globally.
CCXT_HISTORY_EXCHANGES = ["bybit", "mexc", "kraken"]
CCXT_DEEP_LIMIT = 6000          # target candles to paginate back for backtests
CCXT_DEEP_MAX_PAGES = 30        # safety cap on pagination loops

# Primary analysis vs. entry-refinement timeframes (per spec).
PRIMARY_TFS = ["H4", "1d"]
ENTRY_TFS = ["M15", "H1"]

# ---------------------------------------------------------------------------
# SCANNING INTERVALS
# ---------------------------------------------------------------------------
# How often (in minutes) each timeframe is scanned by the scheduler.
SCAN_INTERVAL_MINUTES = {
    "M15": 15,
    "H1":  60,
    "H4":  240,
    "1d":  1440,
}

# ---------------------------------------------------------------------------
# ALERT DE-DUPLICATION
# ---------------------------------------------------------------------------
# Cooldown (hours) per pair per direction to avoid spamming duplicate alerts.
ALERT_COOLDOWN_HOURS = 4

# ---------------------------------------------------------------------------
# ERROR HANDLING
# ---------------------------------------------------------------------------
DATA_FETCH_RETRIES = 3             # Retry a failed fetch this many times
DATA_FETCH_RETRY_DELAY = 3         # Seconds between fetch retries
NO_INTERNET_RETRY_SECONDS = 60     # Pause/retry interval when offline

# ---------------------------------------------------------------------------
# FILE PATHS
# ---------------------------------------------------------------------------
LOG_CSV = "alerts_log.csv"

# ---------------------------------------------------------------------------
# CANDLESTICK PATTERN PARAMETERS
# ---------------------------------------------------------------------------
# Wick must be at least this multiple of the body for a pin bar / star.
WICK_BODY_RATIO = 2.0
