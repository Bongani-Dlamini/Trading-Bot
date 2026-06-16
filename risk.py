"""
risk.py
=======
SECTION 3 — RISK MANAGEMENT (non-negotiable).

Builds stop-loss, take-profits, risk-reward ratio and the position-size
formula into every signal:

  - Risk 10% of account per trade (fixed)
  - SL placed just beyond the S&R zone boundary (10-15 pips for forex,
    proportionally scaled for crypto / indices / commodities)
  - Minimum 1:2 RRR, preferred 1:3 targeting fib 100% / 161.8%
  - Position Size = (Account x 0.10) / (SL pips x pip value)
"""

from config import (RISK_PER_TRADE, MIN_RRR, SL_BUFFER_PIPS_FOREX,
                    TIME_EXIT_CANDLES)
from models import Signal, Zone, FibResult


# ---------------------------------------------------------------------------
# PIP / POINT SIZING PER MARKET TYPE
# ---------------------------------------------------------------------------
def pip_size(pair: str, market_type: str) -> float:
    """
    The price increment of one 'pip' (or point) for the instrument.
    Forex: 0.0001, except JPY pairs which use 0.01.
    Crypto / indices / commodities use a point of 1.0 (price moves in points).
    """
    if market_type == "forex":
        return 0.01 if pair.endswith("JPY") else 0.0001
    if market_type == "commodity":
        # Metals quote in cents; oil in points. 0.01 is a sensible pip.
        return 0.01
    # Crypto and indices -> treat 1.0 price unit as a point.
    return 1.0


def to_pips(price_distance: float, pair: str, market_type: str) -> float:
    """Convert a raw price distance into pips/points for display & sizing."""
    return abs(price_distance) / pip_size(pair, market_type)


def sl_buffer(pair: str, market_type: str) -> float:
    """
    Distance to place the stop beyond the zone edge, expressed in price terms.
    Forex uses a fixed 10-15 pip buffer; other markets scale proportionally
    off their point size.
    """
    ps = pip_size(pair, market_type)
    if market_type == "forex":
        return SL_BUFFER_PIPS_FOREX * ps
    if market_type == "crypto":
        # 0.25% of price gives a sensible volatility-scaled buffer for crypto.
        return 0.0  # handled by caller using percentage; see build_risk
    return SL_BUFFER_PIPS_FOREX * ps


def build_risk(signal: Signal, zone: Zone, fib: FibResult,
               account_balance: float) -> Signal:
    """
    Populate every risk field on the signal: SL, TP1-3, pip distances, RRR and
    the position-size formula string. Returns the same signal mutated in place
    or None if the setup fails the minimum 1:2 RRR filter.
    """
    pair, mtype, direction = signal.pair, signal.market_type, signal.direction
    entry = signal.entry
    ps = pip_size(pair, mtype)

    # --- Stop loss: just beyond the far side of the zone --------------------
    if mtype == "crypto":
        buf = entry * 0.0025               # 0.25% volatility buffer
    else:
        buf = sl_buffer(pair, mtype)

    if direction == "BUY":
        signal.stop_loss = zone.bottom - buf
    else:
        signal.stop_loss = zone.top + buf

    sl_distance = abs(entry - signal.stop_loss)
    if sl_distance <= 0:
        return None

    # The stop must sit on the PROTECTIVE side of entry (below for a buy,
    # above for a sell). If the chosen zone leaves it on the wrong side the
    # setup is invalid (e.g. price already blew through the zone) — reject it.
    if direction == "BUY" and signal.stop_loss >= entry:
        return None
    if direction == "SELL" and signal.stop_loss <= entry:
        return None

    # --- Take profits straight off the Fibonacci grid ----------------------
    signal.tp1 = fib.levels[0.618]
    signal.tp2 = fib.levels[1.0]
    signal.tp3 = fib.levels[1.618]

    # --- Coherence guard: every TP must sit on the PROFIT side of entry -----
    # If price has already run past the swing (e.g. broken below the swing low
    # on a sell), the fib targets would straddle the entry and the move is
    # already spent. Reject such setups instead of issuing a nonsensical trade.
    tps = [signal.tp1, signal.tp2, signal.tp3]
    if direction == "BUY" and not all(tp > entry for tp in tps):
        return None
    if direction == "SELL" and not all(tp < entry for tp in tps):
        return None

    # --- Distances in pips for the alert ------------------------------------
    signal.sl_pips = round(sl_distance / ps, 1)
    signal.tp1_pips = round(abs(signal.tp1 - entry) / ps, 1)
    signal.tp2_pips = round(abs(signal.tp2 - entry) / ps, 1)
    signal.tp3_pips = round(abs(signal.tp3 - entry) / ps, 1)

    # --- Risk-reward ratio (use TP2 = fib 100% as the reference target) -----
    reward = abs(signal.tp2 - entry)
    signal.rrr = round(reward / sl_distance, 2) if sl_distance else 0.0

    # Enforce the minimum 1:2 RRR — reject anything that doesn't clear it.
    if signal.rrr < MIN_RRR:
        return None

    # --- Position-size formula (filled with the live numbers) --------------
    risk_amount = account_balance * RISK_PER_TRADE
    pip_value_each = 10.0 if mtype == "forex" else 1.0   # indicative pip value
    # Guard against a stop that rounds to 0 pips (would divide by zero). Such a
    # setup has a stop tighter than one pip — too tight to size, so reject it.
    if signal.sl_pips <= 0:
        return None
    size = risk_amount / (signal.sl_pips * pip_value_each)
    signal.position_size_formula = (
        f"(Account {account_balance:.2f} x {RISK_PER_TRADE:.2f}) / "
        f"({signal.sl_pips} pips x pip value) = "
        f"{risk_amount:.2f} / ({signal.sl_pips} x {pip_value_each}) = "
        f"{size:.2f} lots/units"
    )
    signal.pip_value_note = (
        f"Risk {RISK_PER_TRADE*100:.0f}% of account "
        f"(= {risk_amount:.2f}). SL is {signal.sl_pips} pips beyond the zone. "
        f"Book 50% at TP1, move SL to breakeven, let the rest run to TP2/TP3. "
        f"Time-exit: close if no progress after {TIME_EXIT_CANDLES} "
        f"{signal.entry_tf} candles."
    )
    return signal
