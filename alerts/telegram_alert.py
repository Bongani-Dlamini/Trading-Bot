"""
alerts/telegram_alert.py
=======================
Sends the formatted alert to Telegram using the Bot API.

Token and chat id are read from the .env file (never hardcoded). We use a
direct HTTPS call to the Bot API so the module works whether you have the
async python-telegram-bot v20+ installed or not — it has no event-loop
requirements and is trivial to reason about.
"""

import os
import requests

from alerts.formatter import format_markdown_v2
from logger import log
from models import Signal

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def send_telegram(signal: Signal) -> bool:
    """Send one alert to Telegram. Returns True on success."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.warning("Telegram credentials missing in .env — skipping Telegram send.")
        return False

    payload = {
        "chat_id": chat_id,
        "text": format_markdown_v2(signal),
        "parse_mode": "MarkdownV2",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(TELEGRAM_API.format(token=token),
                             json=payload, timeout=20)
        if resp.status_code == 200 and resp.json().get("ok"):
            log.info("Telegram alert sent: %s %s", signal.direction, signal.pair)
            return True
        log.error("Telegram API error %s: %s", resp.status_code, resp.text)
        return False
    except Exception as exc:                       # network / API failure
        log.error("Telegram send failed: %s", exc)
        return False
