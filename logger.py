"""
logger.py
=========
CSV + console logging for every alert and error.

Each fired alert is appended to alerts_log.csv with a timestamp, the pair,
direction, confidence score and all three layer reasons. Errors are logged
too so a failing pair never goes unnoticed (or crashes the scan).
"""

import csv
import os
import logging
from datetime import datetime

from config import LOG_CSV
from models import Signal

# --- Standard console / file logger ----------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()],
)
log = logging.getLogger("BCR")

_CSV_HEADER = [
    "timestamp", "pair", "market_type", "direction", "setup_type",
    "confidence", "score", "entry", "stop_loss", "tp1", "tp2", "tp3",
    "rrr", "layer1_reason", "layer2_reason", "layer3_reason",
]


def _ensure_csv():
    """Create the CSV with a header row if it doesn't exist yet."""
    if not os.path.exists(LOG_CSV):
        with open(LOG_CSV, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(_CSV_HEADER)


def log_alert(signal: Signal):
    """Append one fired alert to the CSV log."""
    _ensure_csv()
    # Pad reasons to exactly three slots (one per confluence layer).
    reasons = (signal.reasons + ["", "", ""])[:3]
    row = [
        datetime.utcnow().isoformat(timespec="seconds"),
        signal.pair, signal.market_type, signal.direction, signal.setup_type,
        signal.confidence, f"{signal.score}/3",
        signal.entry, signal.stop_loss, signal.tp1, signal.tp2, signal.tp3,
        signal.rrr, *reasons,
    ]
    with open(LOG_CSV, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(row)
    log.info("Logged alert: %s %s (%s, %s/3)",
             signal.direction, signal.pair, signal.confidence, signal.score)


def log_error(pair: str, message: str):
    """Record a non-fatal error against a pair without stopping the scan."""
    log.error("[%s] %s", pair, message)
