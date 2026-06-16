"""
walkforward.py
==============
Walk-forward validation harness for the Blue Code Reversal strategy.

WHY THIS EXISTS
---------------
A plain backtest (and even the multi-pair sweep) optimises and measures on the
SAME data. That is exactly how you fool yourself: SOLUSDT looked like +7.81R on
a 30-day window and evaporated to a marginal +2.86R over 2.7 years; NZDUSD was
the #1 forex pair on one sweep and negative on the next. Small samples reward
noise. Walk-forward is the standard cure:

    1. Split history into ordered folds (oldest -> newest).
    2. TRAIN: on the older data, pick the best knob combination.
    3. TEST:  measure that combination on the NEXT, unseen fold only.
    4. Roll forward and repeat, then stitch all the out-of-sample (OOS) test
       folds together.

If the strategy has a real edge, the knobs chosen on the past keep working on
the future. If the OOS result collapses versus the in-sample sweep, the "edge"
was curve-fitting — and you just found out for free instead of with money.

We use an ANCHORED (expanding) training window: each test fold is validated
against everything that came before it. The first fold is training-only.

HOW IT REUSES THE REAL BOT
--------------------------
Signals come from the exact same scanner.analyze() the live bot uses, and trades
are resolved by the same backtest.simulate(). A signal at candle i only ever
sees data up to candle i (no look-ahead) and only depends on which knobs are
active — never on where a fold boundary falls. So we walk the FULL history once
per knob combo, tag every trade with its entry index, then slice those trades
into folds by index. Cheap and faithful.

KNOBS OPTIMISED (config.py)
---------------------------
    REQUIRE_MTF_TREND_AGREEMENT   REQUIRE_HIGH_CONFIDENCE
    FLIP_ZONE_ONLY                FULL_EXIT_AT_TP1

Usage:
  python walkforward.py --pair XAUUSD --tf H4
  python walkforward.py --pair EURUSD --tf H1 --bars 2000 --folds 5
  python walkforward.py --group forex --tf H4
  python walkforward.py --pair BTCUSDT --tf H4   # crypto auto-uses deep history
"""

import sys
import argparse

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from dotenv import load_dotenv
load_dotenv()

import config
import scanner
import backtest as bt
from backtest import simulate, compute_stats, _naive
from scanner import analyze
from data_feed import get_ohlcv
from logger import log


# ---------------------------------------------------------------------------
# KNOB GRID
# ---------------------------------------------------------------------------
# The four tunable booleans the optimiser is allowed to flip. Every combo below
# names one candidate "strategy variant". The optimiser scores each on the train
# fold and carries the winner into the unseen test fold.
ALL_KNOBS = [
    "REQUIRE_MTF_TREND_AGREEMENT",
    "REQUIRE_HIGH_CONFIDENCE",
    "FLIP_ZONE_ONLY",
    "FULL_EXIT_AT_TP1",
]

# Short, readable variants rather than the full 2^4 grid — these are the
# combinations the backtests said were worth distinguishing (see project notes).
PARAM_GRID = {
    #            MTF    HC     FLIP   TP1
    "baseline":  (False, False, False, False),  # original "let winners run"
    "mtf":       (True,  False, False, False),  # current shipped default
    "mtf+hc":    (True,  True,  False, False),  # only full 3/3 setups
    "mtf+flip":  (True,  False, True,  False),  # only break-&-retest flips
    "mtf+tp1":   (True,  False, False, True),   # bank everything at TP1
    "hc":        (False, True,  False, False),  # high-confidence, no MTF filter
}

# The combo the bot currently ships with — the honest baseline the optimiser
# must BEAT out-of-sample to justify any per-fold tuning.
DEFAULT_VARIANT = "mtf"

# Minimum trades a train fold must produce for us to trust its ranking. Below
# this we refuse to "optimise" on noise and fall back to the default variant.
MIN_TRAIN_TRADES = 8


def _combo_dict(name):
    vals = PARAM_GRID[name]
    return dict(zip(ALL_KNOBS, vals))


def apply_knobs(name):
    """
    Activate a variant by name. The knobs are imported into module namespaces at
    load time (scanner reads three of them; backtest.simulate reads
    FULL_EXIT_AT_TP1), so we set the live attribute on every module that holds a
    copy — not just on config.
    """
    combo = _combo_dict(name)
    for knob, value in combo.items():
        setattr(config, knob, value)
        if hasattr(scanner, knob):
            setattr(scanner, knob, value)
        if hasattr(bt, knob):
            setattr(bt, knob, value)


# ---------------------------------------------------------------------------
# DATA + FULL-HISTORY WALK (once per variant)
# ---------------------------------------------------------------------------
def load_history(pair, market_type, entry_tf, bars):
    """Fetch and align the entry + confluence series once. Returns
    (full_entry, full_conf, confluence_tf, start_idx) or None."""
    confluence_tf = "1d" if entry_tf in ("H1", "H4") else "H4"
    if entry_tf == "1d":
        confluence_tf = "1d"

    deep = (market_type == "crypto")   # crypto live feeds cap ~720 candles
    full_entry = _naive(get_ohlcv(pair, market_type, entry_tf, deep=deep))
    full_conf = _naive(get_ohlcv(pair, market_type, confluence_tf, deep=deep))

    if full_entry is None or full_conf is None or len(full_entry) < 360:
        return None

    n = len(full_entry)
    start = max(320, n - bars)
    return full_entry, full_conf, confluence_tf, start


def walk_full(full_entry, full_conf, pair, market_type, entry_tf, confluence_tf, start):
    """
    Walk the full entry series under the CURRENTLY ACTIVE knobs and return every
    simulated trade, each tagged with its entry index `idx`. Identical mechanics
    to backtest.collect_trades, minus the fetch (data is preloaded) plus the idx
    tag we need to slice trades into folds later.
    """
    n = len(full_entry)
    trades = []
    i = start
    while i < n - 1:
        e_slice = full_entry.iloc[max(0, i - 399): i + 1]
        t = full_entry.index[i]
        c_slice = full_conf[full_conf.index <= t].iloc[-400:]

        signal = analyze(pair, market_type, entry_tf, confluence_tf,
                         e_slice, c_slice, 1000.0)
        if signal is not None:
            outcome = simulate(full_entry, i, signal)
            if outcome is not None:
                r, held, reason, exit_idx = outcome
                trades.append({"idx": i, "time": str(t), "dir": signal.direction,
                               "r": r, "held": held, "reason": reason})
                i = exit_idx + 1      # don't re-enter the same setup
                continue
        i += 1
    return trades


def _slice(trades, lo, hi):
    """Trades whose ENTRY index falls in [lo, hi). A trade belongs to the fold it
    opens in, even if it resolves a few candles past the boundary (realistic)."""
    return [t for t in trades if lo <= t["idx"] < hi]


# ---------------------------------------------------------------------------
# WALK-FORWARD ENGINE
# ---------------------------------------------------------------------------
def _fitness(stats):
    """Rank variants on a train fold. Expectancy is the cleanest edge measure;
    profit factor breaks ties. None if the fold has too few trades to trust."""
    if stats is None or stats["trades"] < MIN_TRAIN_TRADES:
        return None
    return (stats["expectancy"], stats["profit_factor"])


def walk_forward(pair, market_type, entry_tf, bars, folds):
    """Run anchored walk-forward for one pair. Returns a result dict or None."""
    loaded = load_history(pair, market_type, entry_tf, bars)
    if loaded is None:
        log.error("Not enough history to walk-forward %s.", pair)
        return None
    full_entry, full_conf, confluence_tf, start = loaded
    n = len(full_entry)

    # 1) Walk the full history ONCE per variant, caching its trade list.
    log.info("%s %s: walking %d candles under %d variants...",
             pair, entry_tf, n - start, len(PARAM_GRID))
    variant_trades = {}
    for name in PARAM_GRID:
        apply_knobs(name)
        variant_trades[name] = walk_full(full_entry, full_conf, pair,
                                         market_type, entry_tf, confluence_tf, start)

    # 2) Carve [start, n) into `folds` equal, ordered segments.
    bounds = [start + round((n - start) * k / folds) for k in range(folds + 1)]

    # 3) For each test fold (1..folds-1), optimise on everything before it.
    fold_rows = []
    opt_oos, def_oos = [], []     # stitched out-of-sample trades
    for k in range(1, folds):
        train_lo, train_hi = start, bounds[k]
        test_lo, test_hi = bounds[k], bounds[k + 1]

        # Pick the variant with the best train-fold fitness.
        best_name, best_fit = None, None
        for name in PARAM_GRID:
            fit = _fitness(compute_stats(_slice(variant_trades[name], train_lo, train_hi)))
            if fit is None:
                continue
            if best_fit is None or fit > best_fit:
                best_name, best_fit = name, fit
        # Too few train trades anywhere -> don't gamble, use the shipped default.
        chosen = best_name or DEFAULT_VARIANT

        test_trades = _slice(variant_trades[chosen], test_lo, test_hi)
        def_trades = _slice(variant_trades[DEFAULT_VARIANT], test_lo, test_hi)
        opt_oos += test_trades
        def_oos += def_trades

        fold_rows.append({
            "fold": k, "chosen": chosen,
            "fallback": best_name is None,
            "test_stats": compute_stats(test_trades),
            "n_test": len(test_trades),
        })

    return {
        "pair": pair, "market": market_type, "entry_tf": entry_tf,
        "folds": fold_rows,
        "opt_oos": compute_stats(opt_oos), "n_opt": len(opt_oos),
        "def_oos": compute_stats(def_oos), "n_def": len(def_oos),
    }


# ---------------------------------------------------------------------------
# REPORTING
# ---------------------------------------------------------------------------
def _fmt_stats(s):
    if not s:
        return "   no trades"
    pf = "inf" if s["profit_factor"] == float("inf") else f"{s['profit_factor']:.2f}"
    return (f"{s['trades']:>4}  win {s['win_rate']:>4.0f}%  "
            f"exp {s['expectancy']:>+6.3f}R  PF {pf:>5}  tot {s['total_r']:>+7.2f}R")


def report(res):
    print("\n" + "=" * 78)
    print(f" WALK-FORWARD — {res['pair']} {res['entry_tf']}   "
          f"({len(res['folds'])} out-of-sample folds, anchored training)")
    print("=" * 78)
    print(f" {'fold':<5}{'chosen variant':<16}{'OOS test result'}")
    print(" " + "-" * 76)
    for f in res["folds"]:
        tag = f["chosen"] + ("*" if f["fallback"] else "")
        print(f" {f['fold']:<5}{tag:<16}{_fmt_stats(f['test_stats'])}")
    print(" " + "-" * 76)
    print(" * = train fold too thin to optimise; fell back to shipped default "
          f"('{DEFAULT_VARIANT}')")

    print("\n" + "-" * 78)
    print(" STITCHED OUT-OF-SAMPLE (the number that actually matters)")
    print(" " + "-" * 76)
    print(f" optimised per-fold : {_fmt_stats(res['opt_oos'])}")
    print(f" fixed default ({DEFAULT_VARIANT}) : {_fmt_stats(res['def_oos'])}")
    print(" " + "-" * 76)

    opt, dft = res["opt_oos"], res["def_oos"]
    if opt and dft:
        d = opt["expectancy"] - dft["expectancy"]
        if d > 0.02:
            verdict = ("✅ Per-fold optimisation BEAT the fixed default out-of-sample "
                       "— the tuning generalised.")
        elif d < -0.02:
            verdict = ("❌ Per-fold optimisation LOST to the fixed default out-of-sample "
                       "— the tuning was curve-fitting. Ship the default.")
        else:
            verdict = ("➖ Optimisation ~= default out-of-sample. The knobs don't add "
                       "robust edge here; keep the simpler default.")
        print(" " + verdict)
        if opt["expectancy"] <= 0 and dft["expectancy"] <= 0:
            print("    Both are negative OOS — this instrument has NO real edge. Skip it.")
    print("=" * 78)


def report_portfolio(results):
    """Aggregate OOS across several pairs into one league table."""
    print("\n" + "#" * 78)
    print(" PORTFOLIO WALK-FORWARD SUMMARY — stitched out-of-sample per pair")
    print("#" * 78)
    print(f" {'pair':<9}{'mkt':<10}{'optimised OOS':<42}{'default OOS'}")
    print(" " + "-" * 76)
    for r in results:
        print(f" {r['pair']:<9}{r['market']:<10}{_fmt_stats(r['opt_oos']):<42}"
              f"{_fmt_stats(r['def_oos'])}")
    print("#" * 78)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    from main import market_type_of, UNIVERSE
    p = argparse.ArgumentParser(description="Blue Code Reversal walk-forward validation")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--pair", help="Single pair, e.g. XAUUSD")
    g.add_argument("--group", choices=["all", "forex", "crypto", "index", "commodity"],
                   help="Walk-forward a whole market group")
    p.add_argument("--tf", default="H4", choices=["M15", "H1", "H4", "1d"],
                   help="Entry timeframe (default H4)")
    p.add_argument("--bars", type=int, default=2000,
                   help="Recent entry candles to use (default 2000)")
    p.add_argument("--folds", type=int, default=5,
                   help="Number of ordered folds; folds-1 are tested OOS (default 5)")
    args = p.parse_args()

    if args.folds < 3:
        log.error("Need at least 3 folds (1 train + 2 tested). Use --folds 3 or more.")
        return

    if args.pair:
        mtype = market_type_of(args.pair)
        if mtype is None:
            log.error("Unknown pair '%s' — check config.py market lists.", args.pair)
            return
        res = walk_forward(args.pair, mtype, args.tf, args.bars, args.folds)
        if res:
            report(res)
        return

    # Group mode.
    pairs = UNIVERSE if args.group == "all" else [(p_, m) for p_, m in UNIVERSE if m == args.group]
    results = []
    for idx, (pair, mtype) in enumerate(pairs, 1):
        log.info("[%d/%d] walk-forward %s...", idx, len(pairs), pair)
        try:
            res = walk_forward(pair, mtype, args.tf, args.bars, args.folds)
        except Exception as exc:
            log.warning("%s failed: %s", pair, exc)
            continue
        if res:
            report(res)
            results.append(res)
    if results:
        report_portfolio(results)


if __name__ == "__main__":
    main()
