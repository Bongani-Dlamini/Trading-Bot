# Deploying the bot to GitHub Actions (free, runs while your laptop is off)

This runs the bot on GitHub's servers on a schedule. It scans the market, fires
Telegram + Gmail alerts to your phone, and remembers what it already alerted
(via `alert_state.json`) so it doesn't spam you. **Your laptop can be off.**

Your secrets are **never** committed — they live in GitHub *Secrets* and are
injected as environment variables at run time. `.env` stays git-ignored.

---

## One-time setup

### 1. Decide: public or private repo
- **Public repo** → Actions minutes are **unlimited & free**. Keep the default
  30-minute schedule. Downside: your code is publicly visible (your secrets are
  still safe — they're not in the code).
- **Private repo** → only **2000 free minutes/month**. A scan is ~3–4 min, so
  every-30-min would run out. Edit `.github/workflows/scan.yml` and change the
  cron to `0 */2 * * *` (every 2 hours) to stay within the free tier.

### 2. Create the repo and push the code
From `C:\Users\ASUS\Trading-Alert-Bot` in PowerShell:

```powershell
git init
git add .
git commit -m "Blue Code Reversal Bot"
```

Then create an EMPTY repo on github.com (no README), copy its URL, and:

```powershell
git branch -M main
git remote add origin https://github.com/<your-username>/<repo-name>.git
git push -u origin main
```

> Double-check before pushing: `git status` must NOT list `.env`. It's in
> `.gitignore`, so it won't be — but verify.

### 3. Add your secrets
On github.com: **your repo → Settings → Secrets and variables → Actions →
New repository secret**. Add each of these, copying the values from your local
`.env` file:

| Secret name          | Value (from your `.env`)            |
|----------------------|-------------------------------------|
| `TELEGRAM_BOT_TOKEN` | your BotFather token                |
| `TELEGRAM_CHAT_ID`   | your chat id                        |
| `EMAIL_SENDER`       | your Gmail address                  |
| `EMAIL_PASSWORD`     | your Gmail **App Password** (16 ch) |
| `EMAIL_RECEIVER`     | where alerts are emailed            |
| `ACCOUNT_BALANCE`    | e.g. `1000`                         |

### 4. Test it
- Go to the repo's **Actions** tab → **Blue Code Reversal scan** → **Run
  workflow** (the `workflow_dispatch` button). Watch the log.
- If a setup qualifies you'll get a Telegram/Gmail alert. If nothing qualifies,
  the log will simply show the scan finishing with no alerts — that's normal,
  the strategy is selective.

After that, it runs automatically on the schedule. Done — alerts now reach your
phone at school with your laptop closed.

---

## How it works (the moving parts)
- `python main.py --once --tfs H1,H4 --state alert_state.json` is what the
  workflow runs: one full scan of every instrument on H1 and H4.
- `--state alert_state.json` loads the cooldown memory at the start and saves it
  at the end. The workflow commits that file back to the repo, so the **next**
  run knows what was already alerted (the 4-hour per-pair cooldown survives).
- Change what's scanned by editing `--tfs` (e.g. add `,1d` for daily setups) or
  the cron in `.github/workflows/scan.yml`.

## Known trade-offs vs. the always-on bot
- **Timing is loose.** GitHub's cron can be delayed 5–15+ minutes under load and
  occasionally skips a tick. Fine for swing setups; not for second-precision.
- **Only H1/H4 by default.** Daily setups need `,1d` added to `--tfs`.
