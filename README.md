# 🔵 Blue Code Reversal Bot

A professional Python trading-alert bot that scans the forex, crypto, indices
and commodities markets in real time and sends **Telegram + Email** alerts —
but only when **all three confluence layers agree**.

> This bot does **not** chase an 85% win rate. It chases a **consistent edge**
> with strict risk management. A 60–65% win rate at 1:2+ RRR makes money
> long-term; gambling on accuracy does not.

---

## 🧠 The Strategy — Three Confluence Layers

An alert only fires when these align (Layer 2 macro trend is **mandatory**):

| Layer | Name | Role |
|------|------|------|
| **1** | Support & Resistance Zones | The structural map (swing-based rectangles, break/retest/flip detection) |
| **2** | Plutonic Codes (5 MAs) | Real-time trend & sentiment (the Black Code SMA 300 is the macro filter) |
| **3** | Fibonacci | Precise entry (23.6%–38.2%) and exit (61.8% / 100% / 161.8%) coordinates |

**The Plutonic Codes**

| Code | Type | Period | Role |
|------|------|--------|------|
| ⚫ Black | SMA | 300 | Institutional baseline / macro trend (mandatory filter) |
| 🔵 Blue | LWMA | 100 | Change of character |
| 🟤 Brown | LWMA | 50 | Early warning / trend weakening |
| 🟢 Green | SMA | 200 | Buyer aggression (closest = bullish bias) |
| 🔴 Red | LWMA | 300 | Seller aggression (closest = bearish bias) |

**Scoring:** each aligned layer = 1 point. 3/3 = **HIGH**, 2/3 = **MEDIUM**,
1/3 = no alert. Minimum to fire = 2 layers **and** the Black Code trend.

---

## 📁 Project Structure

```
Trading-Alert-Bot/
├── main.py              # entry point + scheduler
├── scanner.py           # ties the 3 layers together, scores, dispatches
├── data_feed.py         # yfinance + ccxt OHLCV fetch (with retries)
├── risk.py              # SL / TP / RRR / position-size formula
├── logger.py            # CSV + console logging
├── config.py            # ALL tunable constants live here
├── models.py            # dataclasses (Zone, Signal, FibResult, ...)
├── indicators.py        # SMA / LWMA (pandas_ta with safe fallback)
├── layers/
│   ├── sr_zones.py      # Layer 1 — S&R zone detection
│   ├── plutonic.py      # Layer 2 — the 5 MA codes
│   ├── fibonacci.py     # Layer 3 — fib auto-drawing
│   └── patterns.py      # candlestick confirmations
├── alerts/
│   ├── telegram_alert.py
│   ├── email_alert.py
│   └── formatter.py     # the exact alert layout (text / MarkdownV2 / HTML)
├── .env                 # your credentials (git-ignored, never commit)
├── .env.example         # template to copy from
├── .gitignore           # excludes .env
├── requirements.txt
├── alerts_log.csv       # auto-created on first alert
└── README.md
```

---

## 🚀 Setup — Step by Step

### 1. Install Python 3.11+
Check your version:
```powershell
python --version
```

### 2. Create a virtual environment & install dependencies
From the project folder (`C:\Users\ASUS\Trading-Alert-Bot`):
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> **Note on `pandas_ta`:** if it fails to install or import on your numpy
> version, the bot automatically falls back to a built-in SMA/LWMA
> implementation — the numbers are identical, nothing breaks.

### 3. Configure your credentials
Copy the template and edit it:
```powershell
Copy-Item .env.example .env
notepad .env
```

---

### 4. Create your Telegram bot
1. Open Telegram and message **@BotFather**.
2. Send `/newbot`, choose a name and username.
3. BotFather replies with a **token** like `123456:ABC-DEF...` →
   paste it into `TELEGRAM_BOT_TOKEN` in `.env`.
4. Message **@userinfobot** (or **@getidsbot**) to get your numeric
   **chat id** → paste it into `TELEGRAM_CHAT_ID`.
5. Send any message to your new bot first, so it is allowed to message you.

### 5. Set up Gmail SMTP (email alerts)
1. Enable **2-Step Verification** on your Google account.
2. Go to **Google Account → Security → App passwords**.
3. Generate an app password for "Mail" → you get a 16-character code.
4. Put your address in `EMAIL_SENDER` / `EMAIL_RECEIVER` and the 16-char
   app password (no spaces) in `EMAIL_PASSWORD`.

> You can send to multiple recipients by comma-separating them in
> `EMAIL_RECEIVER`.

### 6. Set your account balance
`ACCOUNT_BALANCE` drives the position-size formula in every alert.

---

## ▶️ Run the bot

```powershell
python main.py
```

On startup it runs an immediate H1 pass, then schedules:

| Timeframe | Scan frequency |
|-----------|----------------|
| M15 | every 15 minutes |
| H1  | every hour |
| H4  | every 4 hours |
| Daily | once per day at 08:00 |

Stop it any time with **Ctrl+C**.

---

## 📨 Example Alert

```
🔵 BLUE CODE REVERSAL — BUY ALERT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 Pair:         EURUSD
📊 Timeframe:    H1 entry, 1d confluence
🎯 Setup Type:   Flip Zone
⚡ Confidence:   HIGH — 3/3 layers
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📈 ENTRY:        1.08750
🛑 STOP LOSS:    1.08600 (15 pips)
✅ TP1:          1.09050 — Fib 61.8%
✅ TP2:          1.09350 — Fib 100%
✅ TP3:          1.09900 — Fib 161.8%
⚖️  RRR:          1:3
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🧠 STRATEGY REASONS:
• Price entering valid support zone ... respected 3 times ...
• Price is above the Black Code SMA 300 — macro uptrend confirmed ...
• Price retraced into the 23.6%-38.2% Fibonacci entry zone ...
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⚡ Powered by Blue Code Reversal System
```

---

## 🧪 Test modes & backtesting

**Evaluate a single pair right now** (dry-run — prints the alert but does NOT send):
```powershell
python main.py --pair EURUSD --tf H1
python main.py --pair XAUUSD --tf H4 --send   # --send actually delivers it
```

**Run one full scan of every market, then exit** (no scheduler loop):
```powershell
python main.py --once --tf H1
```

**Backtest the strategy on history** — replays candles through the exact live
logic, simulates trades with your real risk rules (50% at TP1 → breakeven →
TP2, 3-candle time exit) and reports the edge in R-multiples:
```powershell
python backtest.py --pair EURUSD --tf H1
python backtest.py --pair XAUUSD --tf H4 --bars 2000 --show 20
```
Output includes win rate, **profit factor**, **expectancy per trade (R)**, max
drawdown and the longest losing streak. A profit factor > 1.3 with positive
expectancy = a real edge. Remember: a sub-50% win rate can still be very
profitable if the average win is bigger than the average loss.

> 1R = your initial stop-loss distance. All backtest results are in R, so they
> are independent of account size and position sizing.

---

## ⚙️ Tuning

Open **`config.py`** — every period, level, risk %, interval, market list and
zone parameter is a named constant. You never have to touch the core logic to
adjust the strategy.

---

## ⚠️ Disclaimer

This software is for **educational and informational purposes only**. It is
not financial advice. Trading leveraged instruments carries a high risk of
loss. Test thoroughly on a demo account before risking real capital, and
never risk money you cannot afford to lose. The 10%-per-trade default is
aggressive — lower `RISK_PER_TRADE` in `config.py` to suit your own risk
tolerance.
