"""
scanner.py
==========
The heart of the bot — orchestrates the THREE confluence layers, applies the
triple-confluence entry rule (Section 2), scores the setup, attaches risk and
dispatches alerts.

Flow per pair:
  1. Fetch the confluence (higher) timeframe and the entry (lower) timeframe.
  2. Layer 1 — detect valid S&R zones + break/retest/flip on both TFs.
  3. Layer 2 — Plutonic Codes -> macro trend (MANDATORY) + proximity bias.
  4. Layer 3 — Fibonacci grid + entry-zone + multi-TF S&R alignment.
  5. Require a candlestick confirmation at the zone.
  6. Score the layers, enforce the Black-Code mandatory filter, size risk,
     respect the cooldown + correlation rules, then send.
"""

import os
import json
from datetime import datetime, timedelta

from config import (SCORE_HIGH, SCORE_MEDIUM, MIN_SCORE_TO_ALERT,
                    ALERT_COOLDOWN_HOURS, CORRELATED_GROUPS, PRIMARY_TFS,
                    REQUIRE_HIGH_CONFIDENCE, REQUIRE_MTF_TREND_AGREEMENT,
                    FLIP_ZONE_ONLY)
from models import Signal
from data_feed import get_ohlcv
from layers.plutonic import analyze_plutonic, codes_confirm_direction
from layers.sr_zones import (detect_zones, approaching_zone, nearest_zone,
                             detect_break_and_retest)
from layers.fibonacci import calculate_fib, fib_aligns_with_zone
from layers.patterns import confirmation_for
from risk import build_risk
from logger import log_alert, log_error, log
from alerts.telegram_alert import send_telegram
from alerts.email_alert import send_email

# In-memory state: last alert time per (pair, direction) and open directions
# per correlation group (reset each process run).
_last_alert = {}
_open_directions = {}     # pair -> "BUY"/"SELL" most recently alerted


# ---------------------------------------------------------------------------
# DE-DUP + CORRELATION GUARDS
# ---------------------------------------------------------------------------
def _on_cooldown(pair: str, direction: str) -> bool:
    """True if we alerted this pair+direction within the cooldown window."""
    key = (pair, direction)
    last = _last_alert.get(key)
    if last is None:
        return False
    return datetime.utcnow() - last < timedelta(hours=ALERT_COOLDOWN_HOURS)


def _correlated_conflict(pair: str, direction: str) -> bool:
    """
    True if another pair in the same correlated basket already has a live
    same-direction alert (avoids doubled exposure, e.g. EURUSD + GBPUSD long).
    """
    for group in CORRELATED_GROUPS:
        if pair in group:
            for other in group:
                if other != pair and _open_directions.get(other) == direction:
                    return True
    return False


def _register_alert(pair: str, direction: str):
    _last_alert[(pair, direction)] = datetime.utcnow()
    _open_directions[pair] = direction


# ---------------------------------------------------------------------------
# COOLDOWN STATE PERSISTENCE (for stateless/serverless runs e.g. GitHub Actions)
# ---------------------------------------------------------------------------
# The dedup guards above live in memory, which is fine for the always-on bot but
# is wiped every time a fresh `--once` run starts on a CI runner. Persisting the
# last-alert times to a tiny JSON file (and reloading it next run) makes the 4h
# cooldown and the correlation guard survive across independent invocations, so
# a setup that lingers for several candles is alerted ONCE, not every run.
def load_state(path: str):
    """Seed the in-memory cooldown guards from a previously saved state file."""
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("Could not read state file %s (%s) — starting fresh.", path, exc)
        return

    for key, iso in data.get("last_alert", {}).items():
        pair, _, direction = key.partition("|")
        try:
            _last_alert[(pair, direction)] = datetime.fromisoformat(iso)
        except ValueError:
            continue

    # Rebuild the correlation guard from alerts still inside the cooldown window
    # (an alert is treated as "live exposure" for the cooldown duration).
    cutoff = datetime.utcnow() - timedelta(hours=ALERT_COOLDOWN_HOURS)
    for (pair, direction), when in _last_alert.items():
        if when >= cutoff:
            _open_directions[pair] = direction
    log.info("Loaded cooldown state: %d recent alert(s) from %s.",
             len(_last_alert), path)


def save_state(path: str):
    """Write the cooldown guards to disk, pruned to the cooldown window so the
    file stays tiny and bounded no matter how long the bot runs."""
    if not path:
        return
    cutoff = datetime.utcnow() - timedelta(hours=ALERT_COOLDOWN_HOURS)
    fresh = {f"{p}|{d}": when.isoformat()
             for (p, d), when in _last_alert.items() if when >= cutoff}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"last_alert": fresh}, f, indent=2)
    except OSError as exc:
        log.warning("Could not write state file %s (%s).", path, exc)


# ---------------------------------------------------------------------------
# CORE EVALUATION FOR ONE PAIR
# ---------------------------------------------------------------------------
def evaluate_pair(pair: str, market_type: str, entry_tf: str, confluence_tf: str):
    """
    Run the full three-layer analysis for one pair and return a ready-to-send
    Signal, or None if confluence / risk filters are not met.
    """
    # --- Fetch data for both timeframes ------------------------------------
    df_entry = get_ohlcv(pair, market_type, entry_tf)
    df_conf = get_ohlcv(pair, market_type, confluence_tf)
    account_balance = float(os.getenv("ACCOUNT_BALANCE", "1000"))
    # Delegate to the pure analysis function (shared with the backtester).
    return analyze(pair, market_type, entry_tf, confluence_tf,
                   df_entry, df_conf, account_balance)


def analyze(pair, market_type, entry_tf, confluence_tf,
            df_entry, df_conf, account_balance):
    """
    Pure three-layer analysis on already-fetched data. Returns a fully
    risk-sized Signal or None. This is the single source of truth used by
    BOTH the live scanner and the backtester — no network access here, so a
    backtest reproduces live behaviour exactly.
    """
    if df_entry is None or df_conf is None or len(df_entry) < 320:
        return None   # not enough history for the 300-period codes

    price = float(df_entry["close"].iloc[-1])

    # --- LAYER 2: Plutonic Codes (macro trend is MANDATORY) ----------------
    plut = analyze_plutonic(df_entry)
    if plut.macro_trend == "flat":
        return None   # no clean trend -> Black Code filter rejects everything

    direction = "BUY" if plut.macro_trend == "up" else "SELL"

    # --- Optional multi-timeframe trend agreement --------------------------
    # Require the higher confluence timeframe to be on the SAME side of its
    # Black Code as the entry timeframe (e.g. Daily AND H4 both bullish).
    if REQUIRE_MTF_TREND_AGREEMENT:
        conf_plut = analyze_plutonic(df_conf)
        if conf_plut.macro_trend != plut.macro_trend:
            return None

    # --- LAYER 1: S&R zones on the higher (confluence) timeframe ------------
    supports_c, resistances_c = detect_zones(df_conf, confluence_tf)
    supports_e, resistances_e = detect_zones(df_entry, entry_tf)

    # Choose the relevant zone set for the trade direction.
    higher_zones = supports_c if direction == "BUY" else resistances_c
    entry_zones = supports_e if direction == "BUY" else resistances_e
    all_dir_zones = higher_zones + entry_zones
    if not all_dir_zones:
        return None

    # Highest-priority setup: break & retest / flip on the confluence TF.
    flip = detect_break_and_retest(df_conf, supports_c + resistances_c)
    setup_type = "Bounce"
    target_zone = nearest_zone(price, all_dir_zones)

    if flip and flip["direction"] == direction:
        setup_type = "Flip Zone"
        target_zone = flip["zone"]
    if target_zone is None:
        return None

    # Optional: only trade the highest-priority break-&-retest flip setups.
    if FLIP_ZONE_ONLY and setup_type != "Flip Zone":
        return None

    layer1_ok = approaching_zone(price, target_zone) and target_zone.is_valid

    # --- LAYER 3: Fibonacci grid + multi-TF alignment ----------------------
    fib = calculate_fib(df_entry, entry_tf, plut.macro_trend)
    if fib is None:
        return None
    layer3_ok = fib.in_entry_zone and fib_aligns_with_zone(fib, target_zone)

    # --- Candlestick confirmation at the zone ------------------------------
    confirmation = confirmation_for(direction, df_entry)

    # --- LAYER 2 directional confirmation (proximity principle) ------------
    layer2_strong = codes_confirm_direction(plut, direction)

    # ----------------------------------------------------------------------
    # SCORING (Section 2)
    #   Layer 1 aligned  -> +1
    #   Layer 2 aligned  -> +1  (macro trend already confirmed; proximity adds strength)
    #   Layer 3 aligned  -> +1
    #   Black Code trend is MANDATORY (already enforced above).
    # ----------------------------------------------------------------------
    score = 0
    reasons = []

    if layer1_ok:
        score += 1
        reasons.append(_reason_layer1(target_zone, setup_type, flip))
    if True:   # Layer 2 macro trend confirmed is the mandatory baseline (+1)
        score += 1
        reasons.append(_reason_layer2(plut, direction, layer2_strong))
    if layer3_ok:
        score += 1
        reasons.append(_reason_layer3(fib, entry_tf, confluence_tf))

    # Confirmation candle is required for a tradable trigger.
    if confirmation is None:
        return None
    reasons.append(f"Confirmation candle at zone: {confirmation}.")

    # Enforce the minimum threshold (>=2 layers, Black Code mandatory).
    if score < MIN_SCORE_TO_ALERT:
        return None

    # Optional high-win-rate filter: only take full 3/3 setups.
    if REQUIRE_HIGH_CONFIDENCE and score < SCORE_HIGH:
        return None

    confidence = "HIGH" if score >= SCORE_HIGH else "MEDIUM"

    # --- Assemble the signal ------------------------------------------------
    signal = Signal(
        pair=pair, market_type=market_type, direction=direction,
        setup_type=setup_type, entry_tf=entry_tf, confluence_tf=confluence_tf,
        entry=price, stop_loss=0.0, tp1=0.0, tp2=0.0, tp3=0.0,
        score=score, confidence=confidence, reasons=reasons,
    )

    # --- Risk sizing (rejects anything below 1:2 RRR) ----------------------
    signal = build_risk(signal, target_zone, fib, account_balance)
    if signal is None:
        return None
    return signal


# ---------------------------------------------------------------------------
# REASON BUILDERS — specific to the actual price levels (Section 7 rule 1)
# ---------------------------------------------------------------------------
def _reason_layer1(zone, setup_type, flip):
    base = (f"Price entering valid {zone.kind} zone {zone.bottom:.5f}-"
            f"{zone.top:.5f}, respected {zone.touches} times historically.")
    if setup_type == "Flip Zone" and flip:
        base += f" {flip['note']}."
    return base


def _reason_layer2(plut, direction, strong):
    trend = "above" if plut.macro_trend == "up" else "below"
    msg = (f"Price is {trend} the Black Code SMA 300 "
           f"({plut.values.get('black', 0):.5f}) — macro "
           f"{'uptrend' if direction == 'BUY' else 'downtrend'} confirmed.")
    if strong:
        code = "Green Code SMA 200" if direction == "BUY" else "Red Code LWMA 300"
        msg += f" {code} is closest to price — {'buyer' if direction=='BUY' else 'seller'} dominance active."
    if plut.aligned:
        msg += " Plutonic Codes stacked in clean trend order."
    if plut.recent_char_shift:
        msg += f" Recent close past the {plut.recent_char_shift.title()} Code (character shift)."
    return msg


def _reason_layer3(fib, entry_tf, confluence_tf):
    entry_lvl = fib.levels[0.382]
    return (f"Price retraced into the 23.6%-38.2% Fibonacci entry zone "
            f"(~{entry_lvl:.5f}) drawn from swing low {fib.swing_low:.5f} to "
            f"swing high {fib.swing_high:.5f}. {entry_tf} entry zone aligns "
            f"with the {confluence_tf} S&R zone — multi-timeframe confluence confirmed.")


# ---------------------------------------------------------------------------
# DISPATCH
# ---------------------------------------------------------------------------
def process_signal(signal: Signal):
    """Apply cooldown + correlation guards, then send and log the alert."""
    if signal is None:
        return
    if _on_cooldown(signal.pair, signal.direction):
        log.info("Skipping %s %s — within %dh cooldown.",
                 signal.direction, signal.pair, ALERT_COOLDOWN_HOURS)
        return
    if _correlated_conflict(signal.pair, signal.direction):
        log.info("Skipping %s %s — correlated same-direction exposure.",
                 signal.direction, signal.pair)
        return

    # Fire on every configured channel.
    send_telegram(signal)
    send_email(signal)
    log_alert(signal)
    _register_alert(signal.pair, signal.direction)


def scan_pair(pair: str, market_type: str, entry_tf: str):
    """
    Evaluate one pair on one entry timeframe, pairing it with the appropriate
    higher confluence timeframe. Never raises — logs and continues on error.
    """
    # Pair the entry TF with a higher confluence TF (Section 1 guidance).
    confluence_tf = "1d" if entry_tf in ("H1", "H4") else "H4"
    if entry_tf == "1d":
        confluence_tf = "1d"
    try:
        signal = evaluate_pair(pair, market_type, entry_tf, confluence_tf)
        process_signal(signal)
    except Exception as exc:                       # never crash the whole scan
        log_error(pair, f"evaluate failed on {entry_tf}: {exc}")
