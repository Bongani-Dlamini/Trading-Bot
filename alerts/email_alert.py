"""
alerts/email_alert.py
====================
Sends the formatted alert as an HTML email via Gmail SMTP (smtplib).

Credentials are read from the .env file. For Gmail you must use an App
Password (not your normal password) — see the README for the steps.
"""

import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from alerts.formatter import format_html, format_plain, email_subject
from logger import log
from models import Signal

# Gmail SMTP over SSL. Swap host/port here if you use a different provider.
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465


def send_email(signal: Signal) -> bool:
    """Send one alert as an HTML email. Returns True on success."""
    sender = os.getenv("EMAIL_SENDER")
    password = os.getenv("EMAIL_PASSWORD")
    receiver = os.getenv("EMAIL_RECEIVER")
    if not (sender and password and receiver):
        log.warning("Email credentials missing in .env — skipping email send.")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = email_subject(signal)
    msg["From"] = sender
    msg["To"] = receiver
    # Provide both a plain-text and an HTML part for maximum compatibility.
    msg.attach(MIMEText(format_plain(signal), "plain", "utf-8"))
    msg.attach(MIMEText(format_html(signal), "html", "utf-8"))

    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as server:
            server.login(sender, password)
            server.sendmail(sender, receiver.split(","), msg.as_string())
        log.info("Email alert sent: %s %s", signal.direction, signal.pair)
        return True
    except Exception as exc:                       # auth / network failure
        log.error("Email send failed: %s", exc)
        return False
