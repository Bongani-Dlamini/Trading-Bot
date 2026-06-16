"""
test_alerts.py
==============
One-off sanity check for your alert channels.

It builds a realistic SAMPLE Blue Code Reversal signal (no live market data
needed) and tries to deliver it to BOTH Telegram and Gmail using the
credentials in your .env file. It then prints a clear PASS / FAIL summary so
you can confirm everything works before leaving main.py running.

Run it with:  python test_alerts.py
"""

import sys

# Force UTF-8 console so the emoji in the preview never crash on Windows.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from dotenv import load_dotenv

# Load credentials from .env before importing the senders.
load_dotenv()

from models import Signal, Zone, FibResult
from risk import build_risk
from alerts.formatter import format_plain
from alerts.telegram_alert import send_telegram
from alerts.email_alert import send_email


def build_sample_signal() -> Signal:
    """Create a fully-formed example BUY signal, sized through the risk engine."""
    sig = Signal(
        pair="EURUSD", market_type="forex", direction="BUY",
        setup_type="Flip Zone", entry_tf="H1", confluence_tf="1d",
        entry=1.08750, stop_loss=0.0, tp1=0.0, tp2=0.0, tp3=0.0,
        score=3, confidence="HIGH",
        reasons=[
            "Price entering valid support zone 1.08600-1.08720, respected 3 "
            "times historically. Old resistance flipped to support after "
            "break & retest.",
            "Price is above the Black Code SMA 300 (1.08100) — macro uptrend "
            "confirmed. Green Code SMA 200 is closest to price — buyer "
            "dominance active.",
            "Price retraced into the 23.6%-38.2% Fibonacci entry zone drawn "
            "from swing low 1.08000 to swing high 1.09230. H1 entry zone "
            "aligns with the 1d S&R zone — triple confluence confirmed.",
        ],
    )
    zone = Zone(kind="support", top=1.08720, bottom=1.08600, touches=3, is_flip=True)
    fib = FibResult(
        direction="up", swing_low=1.08000, swing_high=1.09230,
        levels={0.0: 1.09230, 0.236: 1.08940, 0.382: 1.08760,
                0.618: 1.09990, 1.0: 1.10460, 1.618: 1.11220},
        in_entry_zone=True, nearest_level=0.382,
    )
    # Run it through the real risk engine so SL/TP/RRR/size are populated.
    return build_risk(sig, zone, fib, 1000.0)


def main():
    print("=" * 60)
    print(" Blue Code Reversal — Alert Channel Test")
    print("=" * 60)

    signal = build_sample_signal()

    # Show exactly what will be sent.
    print("\nThis SAMPLE alert will be delivered:\n")
    print(format_plain(signal))
    print("\n" + "=" * 60)

    # --- Telegram ----------------------------------------------------------
    print("\n[1/2] Sending to Telegram...")
    tg_ok = send_telegram(signal)
    print("   Telegram:", "✅ PASS — check your Telegram chat"
          if tg_ok else "❌ FAIL — see the error above")

    # --- Email -------------------------------------------------------------
    print("\n[2/2] Sending to Email...")
    em_ok = send_email(signal)
    print("   Email:   ", "✅ PASS — check your inbox (and spam folder)"
          if em_ok else "❌ FAIL — see the error above")

    # --- Summary -----------------------------------------------------------
    print("\n" + "=" * 60)
    if tg_ok and em_ok:
        print(" 🎉 ALL CHANNELS WORKING — you're ready to run python main.py")
    elif tg_ok or em_ok:
        print(" ⚠️  ONE channel worked. Fix the failing one in your .env.")
    else:
        print(" ❌ BOTH failed. Double-check the credentials in your .env.")
    print("=" * 60)

    # Quick troubleshooting hints.
    if not tg_ok:
        print("\nTelegram tips:")
        print("  • Did you send your bot a message first? (required)")
        print("  • Is TELEGRAM_CHAT_ID a number with no quotes?")
        print("  • Is the full token (with the colon) in TELEGRAM_BOT_TOKEN?")
    if not em_ok:
        print("\nEmail tips:")
        print("  • EMAIL_PASSWORD must be the 16-char Gmail App Password "
              "(no spaces), NOT your normal password.")
        print("  • 2-Step Verification must be ON for App Passwords to exist.")


if __name__ == "__main__":
    main()
