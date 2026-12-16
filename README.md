# Global Career & Education Platform: Telegram bot + website (zero cost)

A working starter that follows the *Master Product Blueprint* and the narrowing advice from the review: a
**Telegram bot** and a **static website** that share one set of verified-source content.

| Part | What it is | Cost |
|---|---|---|
| Website (`site/`) | Static HTML/CSS/JS, ~90 SEO pages, client-side search, quiz and budget planner. No cookies, no trackers, no third-party scripts. | Free on GitHub Pages / Cloudflare Pages / Netlify |
| Bot (`bot/`) | Pure standard-library Python (no pip installs). SQLite. Polling or webhook mode. | Free on your own PC, a Raspberry Pi/old phone, or a free-tier VM/host |
| Content (`data/`) | JSON: 38 exam records, 10 skill paths, 9 career fields, 11 destinations, official portals, safety guide, funding guide | Free |
| Tools (`tools/`) | Data validator, verification ledger, link checker, job-feed ingestion | Free |

> **Read this first.** All content is a *seed*. Every record is shown as **"Not yet verified"** until a person
> compares it with the official source and runs `tools/mark_verified.py`. Dates, fees and eligibility are
> deliberately *not* included, because they change every cycle and a wrong date is worse than no date.

## Quick start (about 20 minutes)

1. **Python 3.10+** is the only requirement. Check: `python3 --version`.
2. **Edit `config.json`**: site name, your `site_url`, bot username, contact and grievance emails, operator name.
3. **Run the tests**: `python3 -m unittest discover -s tests -t .` (87 tests) and `python3 tools/validate_data.py`.
4. **Build and preview the site**: `python3 site/build.py` then open `dist/index.html`
   (or `python3 -m http.server -d dist 8000`).
5. **Create the bot**: in Telegram open **@BotFather** → `/newbot` → copy the token. Then run:

   ```bash
   export BOT_TOKEN="123456:ABC..."          # never commit this
   export ADMIN_CHAT_ID="your numeric chat id"   # optional: message @userinfobot to find it
   python3 -m bot.main
   ```

6. Message your bot `/start`. Try: `CUET`, `learn german`, `/quiz`, `/exams`.

See **`docs/GO_LIVE.md`** for the full step-by-step to put the website, bot and jobs live, `.env.example` for all settings, and `docs/LAUNCH_CHECKLIST.md` before telling anyone about it.

## Free deployment

*Next development plan: `docs/ADMIN_BACKEND_PLAN.md`. Full walkthrough: `docs/GO_LIVE.md`. How to grow and earn: `docs/EARNING_AND_CROWD_PLAN.md`.*

**Website (recommended: GitHub Pages)**
1. Create a public GitHub repo and push this folder.
2. Settings → Pages → Source: **GitHub Actions**. The workflow `.github/workflows/pages.yml` validates, tests,
   builds and deploys on every push.
3. Set `site_url` in `config.json` to your Pages address (or your custom domain) so canonical links and the sitemap are correct.
4. Submit `sitemap.xml` in Google Search Console and Bing Webmaster Tools (both free).

**Bot: pick one**
- *Your own computer, Raspberry Pi or spare Android phone (Termux):* run `python3 -m bot.main` (polling mode). Simplest, truly free, but must stay on.
- *Always-free cloud VM* (for example Oracle Cloud "Always Free", subject to availability in your region): copy this folder, set the environment in `/etc/career-bot.env`, install `deploy/career-bot.service`, `systemctl enable --now career-bot`.
- *Free web-service hosts* (Render, Koyeb, Fly and similar): use **webhook mode** (`BOT_MODE=webhook`, `WEBHOOK_URL`, `WEBHOOK_SECRET`). Free tiers change often and may sleep or wipe disk. Check current terms, and back up `var/bot.sqlite3` if the disk is not persistent.

Free-tier terms change. Treat any hosting claim here as "check before you rely on it".

## How content and verification work

```
data/*.json  ──►  core/content.py  ──►  bot (Telegram messages)
                        └──────────►  site/build.py (HTML pages, sitemap, search index)
data/verification.json  = ledger of "a person checked this record on this date"
```

- Add or fix a record in `data/*.json`, run `python3 tools/validate_data.py`.
- After checking the official page: `python3 tools/mark_verified.py exam cuet-ug`. The date then appears on the site and in the bot.
- Weekly: `python3 tools/check_links.py --external` (also runs on a schedule in GitHub Actions).
- Jobs: add permitted Greenhouse/Lever employer boards to `data/job_sources.json`. When the bot is running, it checks those configured sources automatically every 30 minutes (configurable with `JOB_SYNC_INTERVAL_SECONDS`), updates `data/jobs.json`, and can publish the feed to GitHub Pages and new jobs to a configured Telegram channel. You can also run `python3 tools/ingest_jobs.py` manually for a one-off test.

## Bot commands

`/start` `/menu` `/quiz` `/pathways` `/exams` `/exam <name>` `/skills` `/skill <name>` `/countries` `/country <name>`
`/jobs [words]` `/funding` `/safety` `/privacy` `/saved` `/alerts` `/mydata` `/deleteme` `/report` `/cancel`.
Newest jobs with apply details: `/latest`. Resume tools (private, nothing saved): `/resume` `/coverletter`. Candidates: `/profile` `/matches`. Employers: `/recruiter` `/postjob` `/myjobs`.
Admin only: `/stats`, `/pending` (employers and jobs to approve) and `/broadcast <text>` (opted-in adults only).
Or just type a topic. Share links look like `https://t.me/<bot>?start=exam_cuet-ug`.

Paste `docs/botfather_commands.txt` into BotFather's `/setcommands`.

## What is built and what is deliberately not

| Blueprint stage | Status |
|---|---|
| 1 Foundation: bot, backend, DB, privacy, monitoring basics | **Built** (privacy-first SQLite, consent, `/mydata`, `/deleteme`, aggregate counters) |
| 2 Job discovery | **Partly built**: official portals, scam guide, ingestion tool for employer-published boards with freshness lifecycle and audit log |
| 3 Candidate and recruiter | **Built (lean, consent-first)**: employer registration with manual approval, job posting with admin review and fee-scam blocking, filters by title/field/type/mode/experience/location/who-can-apply, anonymous opt-in candidate profiles, request-and-reply contact (the candidate decides), limits, auto-publish to the website. Resume storage and recruiter pipelines are **not** built |
| 4 Student and parent | **Built**: age-aware exploratory quiz, After-10/12 guides, homeschooling/NIOS, parent guidance, skill paths. Tutor marketplace **not built** (child safety and verification) |
| 5 Education discovery | **Built as guidance**: exam directory, country checklists, budget planner, loan/scholarship explainer. A full university/programme database is not included |
| 6-7 International expansion, apps | Country guidance is link-out only; web and bot are the apps |

Why SQLite and plain Python instead of FastAPI + PostgreSQL? Zero installs, zero cost, nothing to patch, and enough for
thousands of users. The schema and the content model migrate cleanly to PostgreSQL later.

## Project layout

```
config.json  .env.example  README.md
data/        content JSON + verification ledger + jobs
core/        content loader, search, quiz scoring
bot/         tg.py (Telegram client)  app.py (conversation)  render.py  db.py  main.py
site/        build.py  static/style.css  static/app.js
tools/       validate_data  mark_verified  check_links  ingest_jobs
tests/       65 tests (data, search, quiz, bot flows, privacy, HTTP client, ingest, site build, recruiter/candidate flows, publisher)
docs/        THREAT_MODEL  DATA_SOURCES  GROWTH_PLAN  LAUNCH_CHECKLIST  botfather_commands.txt
deploy/      systemd unit
.github/     Pages deploy + weekly link check
```
