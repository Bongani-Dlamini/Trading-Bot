"""
sweep.py
========
Multi-pair backtest sweep.

Runs the backtester across the ENTIRE market universe (or a chosen subset)
on a given entry timeframe, then prints a single league table ranked by
expectancy (R per trade) so you can instantly see which instruments the
strategy actually likes — and which to avoid.

Usage:
  python sweep.py --tf H4                 # sweep every market on H4
  python sweep.py --tf H1 --bars 1500     # H1, deeper history
  python sweep.py --tf H4 --group forex   # only forex
  python sweep.py --tf H4 --min-trades 5  # hide pairs with too few samples
"""

import sys
import argparse

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from dotenv import load_dotenv
load_dotenv()

from backtest import collect_trades, compute_stats
from logger import log


def build_subset(group: str):
    """Return the list of (pair, market_type) to sweep for the chosen group."""
    from main import UNIVERSE
    if group == "all":
        return UNIVERSE
    return [(p, m) for p, m in UNIVERSE if m == group]


def run_sweep(entry_tf, bars, group, min_trades):
    pairs = build_subset(group)
    log.info("Sweeping %d instruments on %s (this takes a while)...",
             len(pairs), entry_tf)

    rows = []
    skipped = []
    for idx, (pair, mtype) in enumerate(pairs, 1):
        log.info("[%d/%d] backtesting %s...", idx, len(pairs), pair)
        try:
            trades = collect_trades(pair, mtype, entry_tf, bars, quiet=True)
        except Exception as exc:                 # never let one pair kill the sweep
            log.warning("%s failed: %s", pair, exc)
            skipped.append((pair, "error"))
            continue
        if not trades:
            skipped.append((pair, "no data/trades"))
            continue
        stats = compute_stats(trades)
        stats["pair"] = pair
        stats["market"] = mtype
        rows.append(stats)

    print_table(entry_tf, rows, skipped, min_trades)


def print_table(entry_tf, rows, skipped, min_trades):
    # Split into pairs with enough samples vs. too-few-trades (shown separately).
    ranked = [r for r in rows if r["trades"] >= min_trades]
    thin = [r for r in rows if r["trades"] < min_trades]

    # Rank by expectancy (R/trade) — the cleanest single measure of edge.
    ranked.sort(key=lambda r: r["expectancy"], reverse=True)

    print("\n" + "=" * 78)
    print(f" MULTI-PAIR SWEEP — {entry_tf}   (ranked by expectancy, R/trade)")
    print("=" * 78)
    header = (f" {'pair':<9}{'mkt':<11}{'trades':>7}{'win%':>7}"
              f"{'exp(R)':>9}{'PF':>7}{'totR':>8}{'maxDD':>8}")
    print(header)
    print(" " + "-" * 76)

    if not ranked:
        print(f" (No pair reached the --min-trades {min_trades} threshold.)")
    for r in ranked:
        pf = "inf" if r["profit_factor"] == float("inf") else f"{r['profit_factor']:.2f}"
        flag = "✅" if (r["profit_factor"] >= 1.3 and r["expectancy"] > 0) else \
               ("⚠️" if r["expectancy"] > 0 else "❌")
        print(f" {r['pair']:<9}{r['market']:<11}{r['trades']:>7}{r['win_rate']:>6.0f}%"
              f"{r['expectancy']:>+9.3f}{pf:>7}{r['total_r']:>+8.2f}{r['max_dd']:>8.2f}  {flag}")

    # Portfolio-level summary across the qualifying pairs.
    if ranked:
        all_total = sum(r["total_r"] for r in ranked)
        all_trades = sum(r["trades"] for r in ranked)
        all_wins = sum(r["wins"] for r in ranked)
        print(" " + "-" * 76)
        print(f" PORTFOLIO: {len(ranked)} pairs | {all_trades} trades | "
              f"win {all_wins/all_trades*100:.1f}% | total {all_total:+.2f}R | "
              f"avg expectancy {all_total/all_trades:+.3f}R/trade")
        winners = [r['pair'] for r in ranked
                   if r['profit_factor'] >= 1.3 and r['expectancy'] > 0]
        if winners:
            print(f" Best edges (PF>1.3, +exp): {', '.join(winners)}")

    if thin:
        print(" " + "-" * 76)
        print(f" Too few trades (<{min_trades}, not ranked): "
              + ", ".join(f"{r['pair']}({r['trades']})" for r in thin))
    if skipped:
        print(f" Skipped (no data/trades): " + ", ".join(p for p, _ in skipped))
    print("=" * 78)
    print(" Legend: exp = expectancy R/trade | PF = profit factor | "
          "totR = total R | maxDD = max drawdown (R)")
    print(" ✅ real edge   ⚠️ marginal   ❌ no edge")


def main():
    p = argparse.ArgumentParser(description="Blue Code Reversal multi-pair sweep")
    p.add_argument("--tf", default="H4", choices=["M15", "H1", "H4", "1d"],
                   help="Entry timeframe (default H4)")
    p.add_argument("--bars", type=int, default=1500,
                   help="Recent entry candles to test per pair (default 1500)")
    p.add_argument("--group", default="all",
                   choices=["all", "forex", "crypto", "index", "commodity"],
                   help="Limit the sweep to one market group (default all)")
    p.add_argument("--min-trades", type=int, default=4,
                   help="Min trades for a pair to be ranked (default 4)")
    args = p.parse_args()
    run_sweep(args.tf, args.bars, args.group, args.min_trades)


if __name__ == "__main__":
    main()
