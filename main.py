"""
main.py
=======
Entry point and scheduler for the Blue Code Reversal Bot.

  - Loads credentials from .env
  - Builds the full market universe (forex / crypto / indices / commodities)
  - Schedules scans per timeframe at the intervals from config
    (M15 every 15m, H1 hourly, H4 every 4h, Daily once a day)
  - Survives connectivity drops (pauses and retries every 60s)

Run it with:
  python main.py                      # full scheduled bot (all markets)
  python main.py --once               # run one full scan of every market, exit
  python main.py --pair EURUSD        # evaluate ONE pair once and print result
  python main.py --pair EURUSD --tf H1 --send   # ...and actually send the alert
"""

import sys
import time
import socket
import argparse

import schedule
from dotenv import load_dotenv

# Force UTF-8 stdout so emoji in log lines never crash a Windows (cp1252)
# console. Safe no-op on platforms that already use UTF-8.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from config import (FOREX_MAJORS, FOREX_MINORS, FOREX_EXOTICS, CRYPTO,
                    INDICES, COMMODITIES, SCAN_INTERVAL_MINUTES,
                    ENTRY_TFS, PRIMARY_TFS, NO_INTERNET_RETRY_SECONDS)
from scanner import scan_pair, evaluate_pair, process_signal
from alerts.formatter import format_plain
from logger import log

# Load .env so os.getenv(...) works everywhere downstream.
load_dotenv()


# ---------------------------------------------------------------------------
# BUILD THE MARKET UNIVERSE: list of (pair, market_type)
# ---------------------------------------------------------------------------
def build_universe():
    universe = []
    for p in FOREX_MAJORS + FOREX_MINORS + FOREX_EXOTICS:
        universe.append((p, "forex"))
    for p in CRYPTO:
        universe.append((p, "crypto"))
    for p in INDICES:
        universe.append((p, "index"))
    for p in COMMODITIES:
        universe.append((p, "commodity"))
    return universe


UNIVERSE = build_universe()


def market_type_of(pair: str):
    """Look up the market type for a pair name from the universe."""
    for p, mtype in UNIVERSE:
        if p.upper() == pair.upper():
            return mtype
    return None


# ---------------------------------------------------------------------------
# SINGLE-PAIR TEST MODE
# ---------------------------------------------------------------------------
def run_single_pair(pair: str, entry_tf: str, send: bool):
    """
    Evaluate ONE pair on ONE entry timeframe and print the result. With
    --send it also dispatches the alert (and applies cooldown/correlation
    guards); without it, the result is print-only so you can dry-run safely.
    """
    mtype = market_type_of(pair)
    if mtype is None:
        log.error("Unknown pair '%s'. Check the spelling / market lists in config.py.", pair)
        return
    confluence_tf = "1d" if entry_tf in ("H1", "H4") else "H4"
    if entry_tf == "1d":
        confluence_tf = "1d"

    log.info("Evaluating %s (%s) on %s entry / %s confluence...",
             pair, mtype, entry_tf, confluence_tf)
    signal = evaluate_pair(pair, mtype, entry_tf, confluence_tf)

    if signal is None:
        print(f"\nNo qualifying setup for {pair} on {entry_tf} right now.")
        print("(All three layers must align, Black Code trend is mandatory, "
              "TPs must be coherent and RRR >= 1:2.)")
        return

    print("\n" + format_plain(signal) + "\n")
    if send:
        process_signal(signal)
        log.info("Alert dispatched (subject to cooldown/correlation guards).")
    else:
        print(">>> Dry-run only. Re-run with --send to actually deliver this alert.")


# ---------------------------------------------------------------------------
# CONNECTIVITY GUARD
# ---------------------------------------------------------------------------
def have_internet(host="8.8.8.8", port=53, timeout=3) -> bool:
    """Quick check for an active internet connection."""
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
        return True
    except OSError:
        return False


def wait_for_internet():
    """Block until connectivity returns, retrying every 60 seconds."""
    while not have_internet():
        log.warning("No internet connection — retrying in %ds.",
                    NO_INTERNET_RETRY_SECONDS)
        time.sleep(NO_INTERNET_RETRY_SECONDS)


# ---------------------------------------------------------------------------
# SCAN JOBS — one per timeframe
# ---------------------------------------------------------------------------
def run_scan(timeframe: str):
    """Scan the entire universe on a single timeframe."""
    wait_for_internet()
    log.info("=== Starting %s scan across %d markets ===",
             timeframe, len(UNIVERSE))
    for pair, market_type in UNIVERSE:
        scan_pair(pair, market_type, timeframe)
    log.info("=== Finished %s scan ===", timeframe)


def schedule_jobs():
    """Register each timeframe scan at its configured interval."""
    # Entry-refinement timeframes (M15, H1) and primary timeframes (H4, Daily).
    for tf in ENTRY_TFS + PRIMARY_TFS:
        minutes = SCAN_INTERVAL_MINUTES[tf]
        if tf == "1d":
            # Daily scan once per day at market open (08:00 local).
            schedule.every().day.at("08:00").do(run_scan, timeframe=tf)
        else:
            schedule.every(minutes).minutes.do(run_scan, timeframe=tf)
        log.info("Scheduled %s scan every %d minute(s).", tf, minutes)


def parse_args():
    """Command-line options for the different run modes."""
    p = argparse.ArgumentParser(description="Blue Code Reversal Bot")
    p.add_argument("--pair", help="Evaluate a single pair once (e.g. EURUSD) and exit.")
    p.add_argument("--tf", default="H1", choices=["M15", "H1", "H4", "1d"],
                   help="Entry timeframe for --pair / --once (default H1).")
    p.add_argument("--send", action="store_true",
                   help="With --pair, actually deliver the alert (default: dry-run).")
    p.add_argument("--once", action="store_true",
                   help="Run one full scan of every market, then exit.")
    p.add_argument("--tfs",
                   help="Comma-separated timeframes to scan in --once mode "
                        "(e.g. H1,H4). Overrides --tf. Default: just --tf.")
    p.add_argument("--state",
                   help="Path to a JSON cooldown-state file. Loaded before and "
                        "saved after a --once scan so alert de-duplication "
                        "survives across stateless runs (e.g. GitHub Actions).")
    return p.parse_args()


def main():
    args = parse_args()

    # --- Single-pair test mode --------------------------------------------
    if args.pair:
        run_single_pair(args.pair, args.tf, args.send)
        return

    # --- One-shot full scan (used by the GitHub Actions cron) --------------
    if args.once:
        from scanner import load_state, save_state
        timeframes = [t.strip() for t in args.tfs.split(",")] if args.tfs else [args.tf]
        load_state(args.state)          # restore cooldowns from the last run
        for tf in timeframes:
            run_scan(tf)
        save_state(args.state)          # persist cooldowns for the next run
        return

    # --- Full scheduled bot ------------------------------------------------
    log.info("🔵 Blue Code Reversal Bot starting up...")
    log.info("Universe: %d instruments | Timeframes: %s",
             len(UNIVERSE), ENTRY_TFS + PRIMARY_TFS)

    schedule_jobs()

    # Run an immediate H1 pass on startup so you don't wait for the first tick.
    run_scan("H1")

    # Main loop — keep the scheduler ticking forever.
    while True:
        try:
            schedule.run_pending()
            time.sleep(1)
        except KeyboardInterrupt:
            log.info("Shutdown requested — goodbye.")
            sys.exit(0)
        except Exception as exc:                   # never die on a transient error
            log.error("Scheduler loop error: %s", exc)
            time.sleep(5)


if __name__ == "__main__":
    main()
