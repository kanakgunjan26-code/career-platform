# Go live: website + bot + jobs, step by step (zero cost)

Time needed: about 60 to 90 minutes the first time. You need a free **GitHub** account and a **Telegram** account.
No credit card is needed for anything below. (A custom domain name is the only optional paid item. You can use the free GitHub address.)

---
## Part 1. Put the project on GitHub

1. Go to github.com → **New repository**. Name it `career-platform`. Choose **Public** (free Pages and Actions are simplest on public repos). Do not add a README.
2. Unzip `career-platform.zip` on your computer.
3. Upload it. Easiest with git:
   ```bash
   cd career-platform
   git init -b main
   git add .
   git commit -m "First version"
   git remote add origin https://github.com/YOUR-USERNAME/career-platform.git
   git push -u origin main
   ```
   (No git? On the repo page choose **Add file → Upload files** and drag the folder contents in. Keep the `.github` folder.)
4. Make sure `.env` and `var/` were **not** uploaded (`.gitignore` already excludes them).

## Part 2. Make the website live (GitHub Pages)

1. Edit `config.json` and set:
   - `site_name`, `operator_name`, `contact_email`, `grievance_email`
   - `site_url` to `https://YOUR-USERNAME.github.io/career-platform`
   - `bot_username` to your bot's username (Part 3). You can come back and change it.
2. Commit and push the change.
3. In the repo: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. Open the **Actions** tab. The workflow "Build and deploy website" runs by itself (validate data → all 87 tests → build → check links → deploy). Wait for the green tick (1 to 3 minutes).
5. Your site is at `https://YOUR-USERNAME.github.io/career-platform/`. Open it on your phone and test search, the quiz, the budget planner and the jobs page.
6. If a step is red, click it and read the message. The usual cause is a typo in a JSON file; `python3 tools/validate_data.py` tells you where.

**Optional:** custom domain (paid) → Settings → Pages → Custom domain. Then update `site_url`.
**Search engines (free):** add your site to Google Search Console and Bing Webmaster Tools and submit `…/sitemap.xml`.

## Part 3. Create the Telegram bot

1. In Telegram open **@BotFather** → `/newbot` → choose a name and a username ending in `bot` → copy the **token**. Treat it like a password.
2. Still in BotFather: `/setcommands` → choose your bot → paste the contents of `docs/botfather_commands.txt`.
   Also set `/setdescription` and `/setabouttext` (one honest sentence, and your website address).
3. Find your own numeric ID: open **@userinfobot**, press Start, copy the number. This is your `ADMIN_CHAT_ID`. Turn on Telegram two-step verification for this account.
4. Put the username into `config.json` (`bot_username`) and push, so website buttons point at the bot.

## Part 4. Run the bot (choose ONE hosting option)

The bot must be running somewhere that stays on. All options are free.

### Option A. Your own computer, Raspberry Pi, or a spare Android phone (simplest, good for testing)
```bash
cd career-platform
export BOT_TOKEN="123456:ABC..."
export ADMIN_CHAT_ID="123456789"
export BOT_USERNAME="your_bot_username"
python3 -m bot.main
```
Keep it running with `tmux` or `nohup python3 -m bot.main &`. When the computer sleeps, the bot sleeps. (Android: install Termux, `pkg install python git`, then the same steps.)

### Option B. Always-free cloud VM (recommended for real use)
Oracle Cloud "Always Free" or a similar provider's free VM (availability and terms change; check them, and note some need a card for identity checks only).
```bash
sudo apt update && sudo apt install -y python3 git
sudo useradd -r -m careerbot
sudo git clone https://github.com/YOUR-USERNAME/career-platform /opt/career-platform
sudo mkdir -p /opt/career-platform/var && sudo chown -R careerbot /opt/career-platform/var
sudo tee /etc/career-bot.env >/dev/null <<'ENV'
BOT_TOKEN=123456:ABC...
ADMIN_CHAT_ID=123456789
BOT_USERNAME=your_bot_username
ENV
sudo chmod 600 /etc/career-bot.env
sudo cp /opt/career-platform/deploy/career-bot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now career-bot
sudo systemctl status career-bot        # should say active (running)
journalctl -u career-bot -f             # live logs (no message text is logged)
```
Update later with `cd /opt/career-platform && sudo git pull && sudo systemctl restart career-bot`.

### Option C. Free web-service hosts (Render, Koyeb, Fly and similar)
Use **webhook mode**: set `BOT_MODE=webhook`, `WEBHOOK_URL=https://your-service-url/`, `WEBHOOK_SECRET=<a long random string>`, plus the other variables. Start command: `python -m bot.main`. Free tiers may sleep or reset disk, so the SQLite file can be lost. Back it up, or prefer Option B.

### Test
Message your bot: `/start`, `CUET`, `/quiz`, `/exams`, `/jobs`, `/resume`, `/privacy`. If nothing answers, check the logs and that `BOT_TOKEN` is correct and only one copy of the bot is running.

## Part 5. Connect jobs to the website (automatic)

Approved jobs flow like this: **employer posts in bot → you approve in bot → bot commits `data/employer_jobs.json` to GitHub → GitHub rebuilds the site → job page + filter board update** (about 2 to 5 minutes).

1. GitHub → your profile → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate**.
   - Repository access: **Only select repositories** → `career-platform`.
   - Permissions → Repository permissions → **Contents: Read and write**. Nothing else.
   - Set an expiry (for example 90 days) and a calendar reminder to renew it.
2. Add to the bot's environment (`/etc/career-bot.env` or your shell): `GITHUB_TOKEN=…`, `GITHUB_REPO=YOUR-USERNAME/career-platform`, `GITHUB_BRANCH=main`. Restart the bot.
3. Test: register as an employer from a second Telegram account, approve it, post a job, approve the job. Watch the repo for a new commit "Update employer job listings", then the Actions run, then the job page.
4. No token? It still works: run `python3 tools/export_jobs.py`, then commit and push `data/employer_jobs.json` yourself.

## Part 5b. A public jobs channel (the bot posts jobs by itself)
1. Telegram → New Channel → Public → choose a username (see `TELEGRAM_NAMES.md`).
2. Channel settings → Administrators → add your bot, with permission to **Post messages**.
3. Add `CHANNEL_ID=@YourChannelName` to the bot's environment and restart it.
4. Now every job you approve is posted to the channel with its apply link or email. If the channel is misconfigured, approvals still work (the failure is only counted).
Keeping the bot running all day: `HOSTING_24x7.md`. Selling ad slots: `EARNING_AND_CROWD_PLAN.md`.

## Part 6. Running the employer and recruiter side

**You are the moderator.** Admin messages arrive in your bot chat with **Approve / Reject** buttons. `/pending` lists anything waiting.

Approve an **employer** only after you have:
- Opened their website and confirmed it is a real, working business site.
- Checked that the work email domain matches the website (the bot tells you if it does not, or if it is Gmail/Yahoo).
- Done one independent check: for Indian companies, search the company on the Ministry of Corporate Affairs and GST portals; for others, the official company registry; confirm the registered office or a public phone number; look for the person on the company's own site.
- Emailed or called them using details from the **official site**, not only the ones they gave you.

Approve a **job** only if:
- It charges candidates nothing (the bot blocks obvious fee language; you catch the rest).
- Pay, location and requirements look honest, and the apply link goes to the employer's own site or a company email.
- Read any **Flags** shown. When in doubt, reject, and ask the employer to fix it.

Respond to `/report` items quickly. Suspend an abusive employer with `/suspend <employer number>` (the number is shown in the approval message). Their jobs close and disappear from the site on the next publish.

Aim to decide within 24 hours. Slow review frustrates good employers.

## Part 7. After launch

- Daily for two weeks: read reports, review pending items.
- Weekly: back up `var/bot.sqlite3` (`sqlite3 var/bot.sqlite3 ".backup backup.db"`).
- Monthly: re-verify your 10 most viewed records (`tools/mark_verified.py`).
- Renew the GitHub token before it expires.
- Share the site and bot (see `docs/GROWTH_PLAN.md`).

## Troubleshooting
| Symptom | Likely cause and fix |
|---|---|
| Bot silent | Wrong or revoked `BOT_TOKEN`; two copies running (Telegram returns a conflict); a webhook is still set. Polling mode clears it on start |
| "Employer features are not enabled" | `ADMIN_CHAT_ID` is not set |
| Approved job not on the website | No `GITHUB_TOKEN`/`GITHUB_REPO`; token expired or lacks Contents write; check bot logs for "publish failed"; check the Actions tab |
| Actions run is red | Read the step. Often invalid JSON or a failing test after an edit |
| Site shows wrong links | `site_url` not set in `config.json` |
| Pages shows 404 | Pages source not set to GitHub Actions; wait for the first deploy |


## Scheduled job-feed automation

The bot process runs the configured public job-feed collector automatically every 30 minutes by default. Set `JOB_SYNC_INTERVAL_SECONDS` to change the interval (minimum 300 seconds). Configure `data/job_sources.json` with only employer-approved public Greenhouse or Lever boards and a truthful `permission` note for each source. The collector updates `data/jobs.json`; if `GITHUB_TOKEN`, `GITHUB_REPO` and `GITHUB_BRANCH` are configured, it commits that file so the Pages workflow rebuilds the website. If `CHANNEL_ID` is configured and the bot is a channel admin, newly discovered jobs are posted with the original employer application URL.

This is not a universal worldwide jobs API: the current connector supports Greenhouse and Lever only. Government portals and other job boards must be added only through permitted APIs/feeds or official link-out integrations. Do not scrape Naukri, LinkedIn, Indeed or private data. Keep the bot process running on an always-on host for scheduled collection.
