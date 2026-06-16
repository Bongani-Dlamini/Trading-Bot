"""
backtest.py
===========
Historical backtester for the Blue Code Reversal strategy.

It walks forward through history one candle at a time, feeding each slice
through the EXACT same scanner.analyze() the live bot uses (so results are
faithful, not a re-implementation). Whenever a signal fires it simulates the
trade outcome using your real risk rules:

  - 50% booked at TP1 (fib 61.8%), stop moved to breakeven
  - remaining 50% runs to TP2 (fib 100%)
  - full stop loss = -1R
  - time-based exit if no progress within 3 candles
  - 1R = the initial stop-loss distance

Then it prints win rate, profit factor, expectancy (avg R) and the equity
curve drawdown — the numbers that actually tell you if the edge is real.

Usage:
  python backtest.py --pair EURUSD --tf H1
  python backtest.py --pair XAUUSD --tf H4 --bars 1500
  python backtest.py --pair BTCUSDT --tf H1 --show 20
"""

import sys
import argparse

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from dotenv import load_dotenv
load_dotenv()

from config import TIME_EXIT_CANDLES, FULL_EXIT_AT_TP1
from data_feed import get_ohlcv
from scanner import analyze
from logger import log

# How many candles forward we allow a single trade to resolve before we give
# up and close it at market (prevents a trade hanging open forever).
MAX_HOLD = 80


# ---------------------------------------------------------------------------
# TRADE OUTCOME SIMULATION
# ---------------------------------------------------------------------------
def simulate(df, entry_idx, signal):
    """
    Simulate one trade forward from entry_idx using the partial-profit rules.
    Returns (r_multiple, bars_held, exit_reason, exit_idx).
    """
    entry, sl = signal.entry, signal.stop_loss
    tp1, tp2 = signal.tp1, signal.tp2
    is_buy = signal.direction == "BUY"
    risk = abs(entry - sl)
    if risk == 0:
        return None

    half_booked = False
    realized = 0.0          # R already locked in from the TP1 partial
    cur_sl = sl             # moves to breakeven after TP1
    n = len(df)

    for j in range(entry_idx + 1, min(entry_idx + 1 + MAX_HOLD, n)):
        c = df.iloc[j]
        hi, lo, cl = float(c["high"]), float(c["low"]), float(c["close"])
        bars = j - entry_idx

        # Fraction taken at TP1: 1.0 = bank the whole position there (high
        # win-rate mode), 0.5 = book half and let the rest run to TP2.
        tp1_frac = 1.0 if FULL_EXIT_AT_TP1 else 0.5

        if is_buy:
            # Stop check first (conservative: assume the adverse level fills).
            if lo <= cur_sl:
                r = realized + (0.5 if half_booked else 1.0) * (cur_sl - entry) / risk
                return r, bars, ("BE stop" if half_booked else "Stop loss"), j
            if not half_booked and hi >= tp1:
                realized += tp1_frac * (tp1 - entry) / risk    # book at TP1
                if FULL_EXIT_AT_TP1:                            # whole position out
                    return realized, bars, "TP1 (full exit)", j
                half_booked = True
                cur_sl = entry                                 # move stop to breakeven
                continue
            if half_booked and hi >= tp2:
                r = realized + 0.5 * (tp2 - entry) / risk      # rest exits at TP2
                return r, bars, "TP2 (full target)", j
        else:  # SELL — mirror image
            if hi >= cur_sl:
                r = realized + (0.5 if half_booked else 1.0) * (entry - cur_sl) / risk
                return r, bars, ("BE stop" if half_booked else "Stop loss"), j
            if not half_booked and lo <= tp1:
                realized += tp1_frac * (entry - tp1) / risk
                if FULL_EXIT_AT_TP1:
                    return realized, bars, "TP1 (full exit)", j
                half_booked = True
                cur_sl = entry
                continue
            if half_booked and lo <= tp2:
                r = realized + 0.5 * (entry - tp2) / risk
                return r, bars, "TP2 (full target)", j

        # Time-based exit: no progress to TP1 within N candles -> close at market.
        if not half_booked and bars >= TIME_EXIT_CANDLES:
            r = (cl - entry) / risk if is_buy else (entry - cl) / risk
            return r, bars, "Time exit", j

    # Ran out of data / max hold -> close at the last available close.
    last = df.iloc[min(entry_idx + MAX_HOLD, n - 1)]
    cl = float(last["close"])
    r = realized + (0.5 if half_booked else 1.0) * (
        (cl - entry) / risk if is_buy else (entry - cl) / risk)
    return r, min(MAX_HOLD, n - 1 - entry_idx), "Max hold", min(entry_idx + MAX_HOLD, n - 1)


# ---------------------------------------------------------------------------
# DATA ALIGNMENT
# ---------------------------------------------------------------------------
def _naive(df):
    """Strip timezone info so entry/confluence timestamps compare cleanly."""
    if df is not None and getattr(df.index, "tz", None) is not None:
        df = df.copy()
        df.index = df.index.tz_localize(None)
    return df


# ---------------------------------------------------------------------------
# BACKTEST DRIVER
# ---------------------------------------------------------------------------
def collect_trades(pair, market_type, entry_tf, bars, quiet=False):
    """
    Walk history and return the list of simulated trades (or None if the pair
    can't be backtested). Shared by the single-pair report and the sweep.
    """
    confluence_tf = "1d" if entry_tf in ("H1", "H4") else "H4"
    if entry_tf == "1d":
        confluence_tf = "1d"

    if not quiet:
        log.info("Fetching history for %s (%s entry / %s confluence)...",
                 pair, entry_tf, confluence_tf)
    # Crypto needs paginated DEEP history (Kraken/live feeds are capped ~720).
    deep = (market_type == "crypto")
    full_entry = _naive(get_ohlcv(pair, market_type, entry_tf, deep=deep))
    full_conf = _naive(get_ohlcv(pair, market_type, confluence_tf, deep=deep))

    if full_entry is None or full_conf is None or len(full_entry) < 360:
        if not quiet:
            log.error("Not enough history to backtest %s.", pair)
        return None

    n = len(full_entry)
    start = max(320, n - bars)
    if not quiet:
        log.info("Walking %d entry candles (index %d -> %d)...",
                 n - start, start, n - 1)

    trades = []
    i = start
    while i < n - 1:
        # Slice the trailing window so each analyze() call is constant-time and
        # only ever sees data up to candle i (no look-ahead bias).
        e_slice = full_entry.iloc[max(0, i - 399): i + 1]
        t = full_entry.index[i]
        c_slice = full_conf[full_conf.index <= t].iloc[-400:]

        signal = analyze(pair, market_type, entry_tf, confluence_tf,
                         e_slice, c_slice, 1000.0)
        if signal is not None:
            outcome = simulate(full_entry, i, signal)
            if outcome is not None:
                r, held, reason, exit_idx = outcome
                trades.append({
                    "time": str(t), "dir": signal.direction,
                    "conf": signal.confidence, "score": signal.score,
                    "entry": signal.entry, "r": r, "held": held, "reason": reason,
                })
                # Jump past the trade close so we don't re-enter the same setup.
                i = exit_idx + 1
                continue
        i += 1
    return trades


def compute_stats(trades):
    """Turn a list of trades into a dict of performance metrics (R-based)."""
    if not trades:
        return None
    rs = [t["r"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))

    # Equity curve max drawdown (in R).
    equity, peak, max_dd = 0.0, 0.0, 0.0
    for r in rs:
        equity += r
        peak = max(peak, equity)
        max_dd = min(max_dd, equity - peak)

    # Longest losing streak.
    streak = worst_streak = 0
    for r in rs:
        streak = streak + 1 if r <= 0 else 0
        worst_streak = max(worst_streak, streak)

    return {
        "trades": len(rs),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": len(wins) / len(rs) * 100,
        "total_r": sum(rs),
        "expectancy": sum(rs) / len(rs),
        "profit_factor": (gross_win / gross_loss) if gross_loss else float("inf"),
        "avg_win": (gross_win / len(wins)) if wins else 0.0,
        "avg_loss": -(gross_loss / len(losses)) if losses else 0.0,
        "max_dd": max_dd,
        "worst_streak": worst_streak,
    }


def run_backtest(pair, market_type, entry_tf, bars, show):
    trades = collect_trades(pair, market_type, entry_tf, bars)
    if trades is None:
        return
    report(pair, entry_tf, trades, show)


# ---------------------------------------------------------------------------
# REPORTING
# ---------------------------------------------------------------------------
def report(pair, entry_tf, trades, show):
    print("\n" + "=" * 64)
    print(f" BACKTEST RESULTS — {pair} {entry_tf}")
    print("=" * 64)

    if not trades:
        print(" No trades were generated over this history.")
        print(" The strategy is very selective — try a longer --bars window,")
        print(" a different pair, or a higher timeframe (H4).")
        return

    s = compute_stats(trades)
    print(f" Trades taken:        {s['trades']}")
    print(f" Win rate:            {s['win_rate']:.1f}%  ({s['wins']}W / {s['losses']}L)")
    print(f" Total return:        {s['total_r']:+.2f} R")
    print(f" Expectancy / trade:  {s['expectancy']:+.3f} R")
    print(f" Profit factor:       {s['profit_factor']:.2f}")
    print(f" Avg win:             {s['avg_win']:+.2f} R")
    print(f" Avg loss:            {s['avg_loss']:+.2f} R")
    print(f" Max drawdown:        {s['max_dd']:.2f} R")
    print(f" Longest losing run:  {s['worst_streak']}")
    print("-" * 64)

    # Interpretation hint.
    if s['profit_factor'] >= 1.3 and s['expectancy'] > 0:
        print(" ✅ Positive edge: profit factor > 1.3 and positive expectancy.")
    elif s['expectancy'] > 0:
        print(" ⚠️  Marginal edge: positive but thin — needs more samples.")
    else:
        print(" ❌ No edge on this data: negative expectancy. Re-tune or skip this market.")
    print("-" * 64)

    # Show the most recent trades.
    show = min(show, len(trades))
    if show:
        print(f" Last {show} trades:")
        print(f" {'time':<20} {'dir':<4} {'conf':<7} {'R':>7}  {'held':>4}  reason")
        for t in trades[-show:]:
            print(f" {t['time']:<20} {t['dir']:<4} {t['conf']:<7} "
                  f"{t['r']:>+7.2f}  {t['held']:>4}  {t['reason']}")
    print("=" * 64)


def main():
    from main import market_type_of   # reuse the universe lookup
    p = argparse.ArgumentParser(description="Blue Code Reversal backtester")
    p.add_argument("--pair", required=True, help="Pair to backtest, e.g. EURUSD")
    p.add_argument("--tf", default="H1", choices=["M15", "H1", "H4", "1d"],
                   help="Entry timeframe (default H1)")
    p.add_argument("--bars", type=int, default=1200,
                   help="How many recent entry candles to test (default 1200)")
    p.add_argument("--show", type=int, default=12,
                   help="How many recent trades to list (default 12)")
    args = p.parse_args()

    mtype = market_type_of(args.pair)
    if mtype is None:
        log.error("Unknown pair '%s' — check config.py market lists.", args.pair)
        return
    run_backtest(args.pair, mtype, args.tf, args.bars, args.show)


if __name__ == "__main__":
    main()
