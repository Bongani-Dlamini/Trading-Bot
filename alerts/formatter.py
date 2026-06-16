"""
alerts/formatter.py
==================
Builds the alert body in the exact Blue Code Reversal layout (Section 5).

Three renderers share one source of truth:
  - format_plain()      -> clean text (console / logs)
  - format_markdown_v2()-> Telegram MarkdownV2 (special chars escaped)
  - format_html()       -> HTML email body
"""

from models import Signal

DIVIDER = "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"


def _lines(s: Signal):
    """The ordered content lines, used by every renderer."""
    return [
        f"🔵 BLUE CODE REVERSAL — {s.direction} ALERT" if s.setup_type != "Break & Retest"
        else "🔵 BLUE CODE REVERSAL — BREAKOUT RETEST ALERT",
        DIVIDER,
        f"📌 Pair:         {s.pair}",
        f"📊 Timeframe:    {s.entry_tf} entry, {s.confluence_tf} confluence",
        f"🎯 Setup Type:   {s.setup_type}",
        f"⚡ Confidence:   {s.confidence} — {s.score}/3 layers",
        DIVIDER,
        f"📈 ENTRY:        {s.entry:.5f}",
        f"🛑 STOP LOSS:    {s.stop_loss:.5f} ({s.sl_pips} pips)",
        f"✅ TP1:          {s.tp1:.5f} ({s.tp1_pips} pips) — Fib 61.8%",
        f"✅ TP2:          {s.tp2:.5f} ({s.tp2_pips} pips) — Fib 100%",
        f"✅ TP3:          {s.tp3:.5f} ({s.tp3_pips} pips) — Fib 161.8%",
        f"⚖️  RRR:          1:{s.rrr}",
        DIVIDER,
        "🧠 STRATEGY REASONS:",
    ] + [f"• {r}" for r in s.reasons] + [
        DIVIDER,
        f"⚠️  RISK RULE:    {s.pip_value_note}",
        f"📐 POSITION SIZE: {s.position_size_formula}",
        f"⏱️  TIME EXIT:    Close trade if no movement after 3 {s.entry_tf} candles.",
        DIVIDER,
        "⚡ Powered by Blue Code Reversal System",
    ]


def format_plain(s: Signal) -> str:
    """Plain-text version (console, CSV preview)."""
    return "\n".join(_lines(s))


# Characters that MUST be escaped in Telegram MarkdownV2.
_MDV2_SPECIAL = r"_*[]()~`>#+-=|{}.!"


def _escape_mdv2(text: str) -> str:
    out = []
    for ch in text:
        if ch in _MDV2_SPECIAL:
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def format_markdown_v2(s: Signal) -> str:
    """Telegram MarkdownV2 — every reserved character escaped."""
    return "\n".join(_escape_mdv2(line) for line in _lines(s))


def format_html(s: Signal) -> str:
    """HTML email body — same content, monospace block for alignment."""
    body = "<br>".join(line.replace(" ", "&nbsp;") for line in _lines(s))
    return f"""\
<html><body style="font-family:Consolas,monospace;font-size:14px;color:#111;">
<div style="background:#0b1f3a;color:#4da3ff;padding:10px;border-radius:6px;">
{body}
</div>
</body></html>"""


def email_subject(s: Signal) -> str:
    """Subject line: 'BCR Alert: [BUY/SELL] [PAIR] — [Confidence]'."""
    return f"BCR Alert: {s.direction} {s.pair} — {s.confidence}"
