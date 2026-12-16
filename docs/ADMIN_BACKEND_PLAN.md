# Web Admin Dashboard + Shared Backend: implementation plan

Status: PLAN ONLY. No code is written and nothing is deployed in this step.
Base: the current `career-platform.zip` (76 files, 87 passing tests, Python standard library only).

---
## 1. Why this is the next step

Today every admin action happens inside Telegram buttons (`bot/hr.py` `on_admin`, `cmd_pending`, `_notify_admin`).
That works for one person and a few items per day. It breaks down when you have:
- dozens of employers and jobs to review (no list, no search, no history, no reasons)
- reports, ads and verification to manage (`reports` has no status; ads live in a public JSON file; verification is a command line tool)
- more than one moderator, or a need to know "who approved what and when"

The business rules also live inside Telegram conversation code, so a website cannot reuse them without copying them.
The fix is one **shared backend** that both the bot and the dashboard call.

## 2. Principles (what must not change)
1. **Keep what works.** Bot flows, matching, resume tools, static site, publisher, tests stay. All 87 existing tests must pass after every phase.
2. **Zero cost, standard library only** (no pip or npm, network is off here). `http.server`, `sqlite3`, `hmac`, `secrets`, `hashlib`.
3. **The public website stays static** on GitHub Pages and must never depend on the backend being online.
4. **Privacy by design.** The dashboard shows what a moderator needs and no more. No candidate names exist; candidate profiles are not browsable by admins; resumes are never stored.
5. **No passwords.** Login goes through Telegram, which already identifies the admin.
6. **Everything an admin does is audited.**
7. **Deployment is out of scope now.** Everything must run and be tested locally.

## 3. Target architecture

```
                       +--------------------+
   Telegram users ---> |  bot/  (adapter)   |--+
                       +--------------------+  |      +----------------------------+
                                               +----> |  backend/  (services)      |
                       +--------------------+  |      |  moderation, jobs, reports |
   Admin browser ----> |  web/  (adapter)   |--+      |  ads, stats, auth, audit   |
   (127.0.0.1 only)    +--------------------+         |  notify (outbox), migrate  |
                                                      +--------------+-------------+
                                                                     |
                  core/ (pure logic: jobs, ads, resume, content)     v
                  data/ (public JSON)                  SQLite var/bot.sqlite3 (WAL)
                                                                     |
                                    bot/publish.py  ---> GitHub repo ---> Pages (static site)
```

Rules for the layers:
- `core/` has no I/O. Already true. It stays that way.
- `backend/` holds business operations ("approve job", "suspend employer", "resolve report"). It knows the database and the notification outbox. It does **not** know Telegram or HTTP.
- `bot/` and `web/` are thin adapters: parse input, call a service, render output.
- Side effects that must reach Telegram (tell the employer, post to the channel) go through the **outbox table**, not direct calls. The web process can write to it; the bot process sends. This works whether bot and web run in one process or two.

### Process model
Default: **one process, one service** (`python -m bot.main`): poller thread + outbox sender thread + web server thread. Simplest for a beginner.
Allowed: web and bot as two processes on the same machine sharing the SQLite file (WAL mode makes this safe).

### Why SQLite is still fine
A moderator dashboard is a few requests a minute. SQLite with WAL, `busy_timeout` and per-thread access handles that. Move to a server database only if you hit the limits in section 11.

## 4. Data model changes (migrations)

A tiny migration runner (`backend/migrate.py`) with a `schema_version` table. Version 1 = the schema as it exists now. Each migration is idempotent and tested on a copy of an old database.

| Table | Status | Columns (summary) | Purpose |
|---|---|---|---|
| `schema_version` | new | version, applied_ts | migration tracking |
| `admins` | new | chat_id PK, role (owner / moderator / viewer), added_ts, active | who may use the dashboard |
| `login_tokens` | new | token_hash PK, chat_id, expires_ts, used | one-time login links sent by the bot |
| `web_sessions` | new | sid_hash PK, chat_id, csrf, created_ts, last_ts, expires_ts | server-side sessions |
| `audit_log` | new | id, ts, actor_chat_id, source (bot / web / system), action, target_type, target_id, detail (short text) | who did what; no message text, no IPs |
| `outbox` | new | id, ts, kind (telegram / channel / publish), chat_id, payload, sent_ts, tries, last_error | reliable notifications and publish triggers |
| `org_notes` | new | org_id, ts, author, note | private moderator notes (never published) |
| `reports` | extend | + status (open / resolved / dismissed), ref_type, ref_id, resolved_by, resolved_ts, resolution | reports become a workable queue; still anonymous |
| `sponsors` | new | id, advertiser, title, text, url, placements, starts, ends, reviewed, **private**: price, contact, notes, paid | ads move to the database so prices stay private |
| `kv` | new | key, value | small state: last poll time, last publish result |
| existing | unchanged | subscribers, saved, counters, orgs, jobs, candidates, requests, blocks | no data loss |

Pragmas on every connection: `journal_mode=WAL`, `busy_timeout=5000`, `foreign_keys=ON`, `synchronous=NORMAL`.

Public/private split for ads: the dashboard writes the full row to `sponsors`; the export step writes only the public fields to `data/sponsors.json` (the file the website reads). `core/ads.py` keeps validating the public shape.

## 5. Authentication and authorisation

**Login flow (no passwords, no email service)**
1. Admin sends `/weblogin` to the bot (the bot checks the chat id is in `admins`).
2. Bot creates a random 32-byte token, stores only its SHA-256 hash with a 5 minute expiry, and DMs a link like `http://127.0.0.1:8081/login?t=<token>`.
3. Opening the link exchanges the token (single use) for a session cookie.
4. Session: random id (hash stored), `HttpOnly`, `SameSite=Strict`, `Secure` when served over HTTPS, 8 hour absolute and 30 minute idle expiry, CSRF token bound to the session.
5. `/weblogout` or the Logout button deletes the session. Suspending an admin deletes their sessions.

**Roles**
| Role | Can do |
|---|---|
| owner | everything, including adding admins, ads with prices, broadcast, backups |
| moderator | approve/reject/suspend employers and jobs, resolve reports, add notes |
| viewer | read-only dashboards and the audit log |

**Controls:** login attempts rate limited; constant-time comparisons; all forms carry CSRF tokens; role checked on every route in one place (`web/security.py`), not per page.

**Reaching the dashboard safely (matters at deployment time):** bind to `127.0.0.1` only. Reach it from your phone or laptop through an SSH tunnel, or a free tunnel/VPN product you trust. Do not open the port to the internet. If you later want a public address, put a TLS front (for example Caddy) in front and set `Secure` cookies. The code will refuse to start on a non-local address unless `WEB_ALLOW_REMOTE=1` and HTTPS settings are present.

## 6. Dashboard pages and features

| # | Page | What it does | Notes |
|---|---|---|---|
| 1 | Overview | pending employers/jobs, open reports, live jobs, bot starts and jobs viewed (7 days), ad views, channel posts, outbox backlog, last poll, last publish | health at a glance |
| 2 | Moderation queue | employers and jobs awaiting review with the same flags the bot shows (free-mail, domain mismatch, scam hints), checklist from `GO_LIVE.md` Part 6, **approve / reject with a reason template** | reason is sent to the employer through the outbox |
| 3 | Employers | search, status filter, their jobs, suspend / reinstate, private notes, history | suspension closes their jobs and triggers a publish |
| 4 | Jobs | all jobs by status, filters (field, type, date), close, renew, unpublish, "why was this flagged" | no editing of employer text; reject and ask to repost instead |
| 5 | Reports | queue with status; link to the job or record; resolve with action (close job, suspend employer, fix data, dismiss) | reports stay anonymous |
| 6 | Ads and sponsors | create/edit/pause ads, dates, placements, validation using `core/ads.py`, private price and payer fields, view counts, export public JSON | replaces hand-editing JSON |
| 7 | Verification | list of exam, country and career records with "Not yet verified" or the date; mark verified with source URL and note | replaces `tools/mark_verified.py`; writes `data/verification.json` through the publisher |
| 8 | Requests and safety | counts of recruiter requests, blocks, declines per employer (anonymous codes only); abuse patterns | no browsing of candidate profiles |
| 9 | Broadcast | compose, preview, send test to yourself, confirm, send to opted-in adults at a safe rate | reuses the bot's rules and limits |
| 10 | Audit log | filter by admin, action, target, date | read-only |
| 11 | System | config view (secrets hidden), DB size, last backup, trigger backup, trigger publish, outbox retry | owner only |

Later (not in the first build): employer self-service web portal (same Telegram login pattern), CSV export of anonymous statistics, Hindi interface.

## 7. Web stack (standard library only)

- `http.server.ThreadingHTTPServer` with a small router. Fine for a handful of admins, not for public traffic.
- Server-rendered HTML. A tiny template helper where **every value is HTML-escaped by default** (`web/render.py`).
- No JavaScript frameworks. Optional small vanilla JS file for confirm dialogs and filters.
- Security headers on every response: `Content-Security-Policy: default-src 'self'`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on dashboard pages.
- Request size limit, form parsing with strict content types, path normalisation for static files, no directory listing.
- POST/redirect/GET after every action; flash messages stored in the session.

## 8. File-by-file plan

Legend: **NEW** = create, **MOD** = change, **same** = untouched. Sizes are rough.

### 8.1 New package `backend/`
| File | Purpose | Key contents |
|---|---|---|
| `backend/__init__.py` | package | |
| `backend/db.py` | connection factory | per-thread connections, pragmas, `transaction()` context manager |
| `backend/migrate.py` | migrations | `MIGRATIONS` list, `migrate(conn)`, idempotent, tested on an old DB copy |
| `backend/audit.py` | audit log | `log(actor, action, target_type, target_id, detail, source)`, `recent(filters)` |
| `backend/notify.py` | outbox | `enqueue_telegram`, `enqueue_channel`, `enqueue_publish`, `drain(sender)` with retry and backoff |
| `backend/moderation.py` | approvals | `org_decide(id, status, actor, reason)`, `job_decide(id, approve, actor, reason)`, `suspend_org`, `reinstate_org`; enforces rules once (approved org required, etc.); writes audit and outbox |
| `backend/jobs_service.py` | job lifecycle | list/filter for admins, `close`, `renew`, `unpublish`, `expire_old` wrapper |
| `backend/reports.py` | reports | `add` (anonymous), `list`, `resolve(id, action, actor, note)` |
| `backend/sponsors.py` | ads in DB | CRUD, `validate` via `core.ads.problems`, `export_public()` to `data/sponsors.json` shape |
| `backend/verification.py` | ledger | read ledger, `mark_verified(record, source_url, note, actor)` |
| `backend/stats.py` | numbers | overview counters from `counters`, `orgs`, `jobs`, `reports`, outbox, `kv` |
| `backend/auth.py` | admin auth | `issue_login_token`, `redeem`, `create_session`, `check_session`, `destroy_session`, role checks, rate limits |
| `backend/health.py` | status | last poll, last publish, DB size, outbox backlog |
| `backend/backup.py` | backups | SQLite `.backup` to `var/backups/`, retention |

### 8.2 New package `web/`
| File | Purpose |
|---|---|
| `web/__init__.py` | package |
| `web/server.py` | `ThreadingHTTPServer`, start/stop, binding rules, graceful shutdown |
| `web/router.py` | route table, method checks, role requirement per route, error pages |
| `web/security.py` | cookies, CSRF, headers, login rate limit, request limits |
| `web/render.py` | escaped templating helpers, layout, flash messages, tables, forms |
| `web/pages_overview.py` | page 1 and 11 |
| `web/pages_moderation.py` | pages 2, 3, 4 |
| `web/pages_reports.py` | pages 5 and 8 |
| `web/pages_ads.py` | page 6 |
| `web/pages_content.py` | pages 7 and 9 |
| `web/pages_audit.py` | page 10 |
| `web/static/admin.css` | dashboard styling (reuse tokens from the site CSS) |
| `web/static/admin.js` | confirm prompts and filters only |

### 8.3 Existing files that change (small, careful edits)
| File | Change | Behaviour impact |
|---|---|---|
| `bot/db.py` | open connection through `backend/db.py`; run `migrate()` on start; keep every public method | none visible |
| `bot/hrdb.py` | stay as the HR store; add `list_orgs`, `list_jobs(filters)`, `org_set_status` reasons; keep signatures | none visible |
| `bot/hr.py` | `on_admin`, `cmd_pending`, `_notify_admin` call `backend.moderation`; announce and publish happen through the outbox | same messages, same buttons |
| `bot/app.py` | `/weblogin`, `/weblogout`, `/admins` (owner) commands; `announce_job` and `publisher_dirty` become outbox events; reports go through `backend.reports.add` | additive |
| `bot/main.py` | start web thread and outbox drainer; env `WEB_ENABLED`, `WEB_HOST`, `WEB_PORT`; `/healthz` also reports outbox and poll age | additive |
| `bot/publish.py` | read the `publish` outbox events; store last result in `kv`; also publish `sponsors.json` and `verification.json` | additive |
| `core/ads.py` | keep validators; add `from_row()` helper | none |
| `tools/mark_verified.py`, `tools/export_jobs.py` | keep working; now thin wrappers around `backend` | none |
| `.env.example`, `deploy/career-bot.service`, `docs/*` | new variables and guides | docs only |
| `.github/workflows/pages.yml` | already runs `discover`; add a step that fails if any new file imports a non-standard-library module | CI only |

### 8.4 New tests (target about 90 new, total about 180)
| File | Covers |
|---|---|
| `tests/test_migrate.py` | v1 database upgrades with data intact, running twice is harmless |
| `tests/test_backend_moderation.py` | every decision rule, audit entries, outbox events, no duplicate notifications |
| `tests/test_backend_auth.py` | token single-use and expiry, session expiry, role matrix, rate limits, suspended admin loses sessions |
| `tests/test_backend_misc.py` | reports, sponsors export public-only, verification ledger, stats, backup |
| `tests/test_web_security.py` | CSRF, cookie flags, headers, path traversal, oversized bodies, escaping of hostile job text, access without session |
| `tests/test_web_pages.py` | each page renders, actions change state, wrong role is refused |
| `tests/test_outbox.py` | retry, backoff, failure never blocks the admin action |
| `tests/test_bot_regression.py` | the existing bot flows behave identically after refactor (golden transcripts) |
| Browser check | a Playwright run over the main pages on a phone-sized and a desktop screen |

## 9. Build order (each phase ends with all tests green)

| Phase | Goal | Files | Done when |
|---|---|---|---|
| 0. Foundations | WAL, migrations, audit table, `kv`; no behaviour change | `backend/db.py`, `migrate.py`, `audit.py`, edits to `bot/db.py` | 87 old tests + migration tests pass; old DB file upgrades |
| 1. Service layer | move approval logic out of `bot/hr.py` into `backend/`; outbox | `backend/moderation.py`, `jobs_service.py`, `notify.py`, `reports.py`, `stats.py`; edits to `bot/hr.py`, `bot/app.py` | bot transcripts unchanged; approvals audited; channel/publish via outbox |
| 2. Auth | admins, login tokens, sessions, roles | `backend/auth.py`, bot commands | auth tests pass; `/weblogin` works against a fake Telegram |
| 3. Web core + moderation | server, router, security, render, pages 1 to 4 | `web/*` core and `pages_overview`, `pages_moderation` | you can approve a job in the browser and the employer is notified |
| 4. Reports, ads, verification | pages 5 to 8 and 10 | `backend/sponsors.py`, `verification.py`, `web/pages_*` | ads edited in the dashboard appear on the site build; verification marks write the ledger |
| 5. Orchestration and hardening | one process runs bot + outbox + web; graceful shutdown; health; backups; broadcast page | `bot/main.py`, `backend/health.py`, `backup.py`, `pages_content.py` | kill and restart loses nothing; security tests pass |
| 6. Docs and review | `ADMIN_GUIDE.md`, threat model update, launch checklist update, browser screenshots | docs | a beginner can follow the guide |

I would build one phase per working session and send you the zip after each, so you can check it before the next.

## 10. Risks and how the plan handles them
| Risk | Handling |
|---|---|
| Refactor breaks the bot | golden-transcript regression test before touching `bot/hr.py`; phases are small |
| Two writers on SQLite | WAL, busy timeout, short transactions, outbox instead of cross-calls |
| Dashboard exposed to the internet | binds to localhost by default; refuses remote binding without explicit HTTPS settings |
| Session theft or CSRF | HttpOnly, SameSite=Strict, CSRF tokens, short expiry, server-side session store |
| Admin account takeover | login only via Telegram; Telegram two-step verification on the admin account; audit of every action |
| Hostile job or employer text | escape-by-default templates, CSP with no inline script, tests with injection strings |
| Private business data leaks into the public repo | ads: private columns live only in the DB; export writes an allow-list of public fields; validator keeps rejecting extras |
| Candidate privacy | no candidate browsing; only anonymous codes and counts; deletion keeps working through `/deleteme` |
| Scope creep | employer web portal, Hindi UI and CSV export are listed as later |
| Token for GitHub publishing | stays scoped to one repo and one permission; the dashboard only shows publish status and a manual retry; the token is never shown |
| `http.server` limits | fine for admins; if you ever need public web apps, switch to a proper server behind a reverse proxy |

## 11. When to leave SQLite or this design
Consider a server database and a real web framework if: more than a handful of concurrent admins, or more than about 50,000 active bot users, or you need public employer logins at scale. Until then the design above is enough and costs nothing.

## 12. Decisions needed from you (defaults are what I will build unless you say otherwise)
1. **Admins:** just you, or also moderators? Default: owner plus optional moderators and viewers (the table supports it).
2. **Dashboard access:** local-only with a tunnel later. Default: yes, no public address now.
3. **Ads source of truth:** move to the database so prices stay private. Default: yes.
4. **Employer web portal:** later. Default: not in this build.
5. **Candidate data in the dashboard:** counts and anonymous codes only. Default: yes.
6. **Language of the dashboard:** English. Default: yes.
7. **Pace:** one phase at a time with a zip after each. Default: yes.

## 13. Out of scope for this build
Deployment, domain name, TLS setup, payments, an employer self-service portal, mobile app, AI features, email sending.
