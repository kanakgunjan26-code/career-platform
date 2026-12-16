# Threat model and safeguards

Design rule: **collect almost nothing, so there is almost nothing to lose.** The bot is stateless by default.
Only adults who opt in create a row (chat ID, saved items, alert choice). Reports and counters hold no user ID.

| # | Threat | What the code does | What you must still do |
|---|---|---|---|
| 1 | **Bot token leaked** (anyone can then impersonate the bot) | Token only from environment; never logged; errors are sanitised; `.env` is git-ignored; token format validated | Never paste it in chats or commits. If leaked: BotFather → `/revoke` immediately |
| 2 | **Flooding / spam** | Private chats only; 20 messages per minute per chat; input capped at 500 chars; session cap and TTL | Watch `/stats`; block abusive IDs at host level if needed |
| 3 | **HTML or markup injection** into messages | Every dynamic string is HTML-escaped; callback data is validated against known IDs | Keep escaping when you add features |
| 4 | **SQL injection** | Only parameterised queries; a test saves a malicious string safely | Same rule for new queries |
| 5 | **Children's data** (India's DPDP Act sets stricter rules for under-18s) | Under-18 users cannot save or subscribe; nothing is stored for them; forged "consent" callbacks are rejected; no tracking, no ads, no behavioural profiling; quiz answers live in memory only | Telegram cannot *verify* age or parental consent. Get a lawyer's view on whether this self-declaration design is enough before promoting to schools |
| 6 | **Wrong information** (a bad date or fee harms someone) | No dates or fees stored; every record links to the official source; "Not yet verified" shown until a person signs off; verification ledger; weekly link check | Verify the 10 most-viewed records before launch; fix reports within days; keep the "confirm on the official site" wording |
| 7 | **Link rot / hijacked domains** | `check_links.py` (weekly in CI); URL allow-shape check (https only) in the validator | Review failing links, and re-check any domain that changes owner |
| 8 | **Fake jobs, fee-charging agents, admission scams** | Only official portals and employer-published boards are listed; ingestion needs a recorded permission and an allow-listed host; scam guide; anonymous `/report`; stale listings expire | Remove any reported listing at once. Never list a job that charges candidates |
| 9 | **Scraping and copyright** | No scraping. No copied course content, only links. Ingestion uses public job-board APIs meant for embedding | Read each source's terms before adding it; record why in `permission` |
| 10 | **Webhook forgery** | Secret token header compared in constant time; body size limit; GET `/healthz` only | Use a long random `WEBHOOK_SECRET` |
| 11 | **Admin takeover** | Admin commands only for one numeric chat ID; broadcast only to opted-in adults, rate-paced | Turn on Telegram two-step verification on the admin account |
| 12 | **Broadcast abuse** (spam, scams in alerts) | Opt-in only; one-tap `/alerts` off; messages escaped; only the admin can send | Keep alerts factual: exam notices and deadlines, never ads |
| 13 | **Data breach** | Minimal data; no names, phones, emails, resumes or documents are collected; `/mydata` and `/deleteme` | Back up and protect `var/bot.sqlite3` (file permissions 600; encrypted disk if possible) |
| 14 | **Supply-chain attack** | Zero third-party Python packages; website has zero third-party scripts, fonts or trackers | Keep it that way. Pin GitHub Action versions |
| 15 | **Fake clone bots / phishing** | Share links always point to your bot username | Publish the real bot link on the website; report clones to Telegram |
| 16 | **XSS on the website** | Static pages; all text escaped at build time; quiz and search render with `textContent` | Escape in any new template code |
| 17 | **Platform dependency** (Telegram rules or outage) | Content and logic live outside Telegram; the website is the primary home | Keep the website useful alone; mirror to WhatsApp later via the same core |
| 18 | **Data loss** (free hosts may wipe disks) | SQLite file only holds opt-in data and reports | Copy `var/bot.sqlite3` weekly (`sqlite3 var/bot.sqlite3 ".backup backup.db"`) |
| 19 | **Legal over-reach** | No candidate database, recruiter search, tutor marketplace, payments, loan or visa handling, so most licensing questions never arise | Before adding any of those, get legal advice (overseas-recruitment registration, payment rules, child safety, hiring-AI rules) |
| 20 | **Misleading the user** | Quiz always shows several fields plus an "exploratory, not scientific" label; no guarantees language; test checks content for banned promises | Never add "guaranteed" claims, rankings for pay, or one-answer career verdicts |

## Employer, recruiter and candidate features (added)
| # | Threat | What the code does | What you must still do |
|---|---|---|---|
| 21 | **Fake employers / impersonation** | Manual approval before anyone can post or search; the bot flags free-mail addresses and email-vs-website domain mismatches; the apply link or email domain is compared with the employer's site | Do the independent checks in `docs/GO_LIVE.md` Part 6 (company registry, call back using official contact details). Suspend on any complaint |
| 22 | **Fee-charging or "guaranteed placement" jobs** | Pattern screen blocks registration/training/deposit/kit fees, guaranteed-income and income-per-day claims before a job reaches review; soft flags (WhatsApp redirects, requests for IDs or OTPs) go to the moderator; mandatory no-fee declaration; every job manually approved; 30-day expiry | Reject anything suspicious. Remove reported listings the same day |
| 23 | **Candidate identity exposure** | Profiles have no name, phone, email or resume (verified by a test); recruiters see only an anonymous code; contact flows through request and reply; the candidate chooses what to share; the recruiter is never told when they are blocked | Never add fields that identify a candidate without a new consent step and legal review |
| 24 | **Recruiter spam and harassment** | 10 requests per day per employer; 3 per week per candidate; 30-day cooldown per pair; candidate can decline or block; message screened for fee language | Watch `/stats`; suspend repeat offenders |
| 25 | **Data exposed through the public jobs file** | The published file is built from an allow-list of fields; a validator and tests reject chat IDs and work emails | Keep the repo public data-only; never commit `.env` or the SQLite file |
| 26 | **Script injection through job text** | All job text is HTML-escaped; JSON-LD blocks escape `</`; the board renders with `textContent`; a test injects `</script>` | Keep escaping in any new template |
| 27 | **Stolen GitHub token** | Fine-grained token scoped to one repo and one permission; never logged; expiry recommended; publish errors are sanitised | Set a short expiry; revoke immediately if leaked |
| 28 | **Biased or opaque matching** | Matching only orders suggestions and always shows reasons; nothing is auto-rejected; recruiters search by explicit filters | If you ever automate shortlisting, add bias testing and human review first (hiring AI is regulated in several regions) |
| 29 | **Minors in hiring features** | Adult gate and consent before any profile or employer flow; forged callbacks cannot bypass it | Get legal advice on whether self-declared age is enough in your jurisdiction |
| 30 | **Overseas-job exploitation** | Listings need explicit "who can apply" and visa/relocation fields; scam guide points to the official emigration portal; no fees allowed | Before featuring overseas recruiters, check recruitment-agent registration rules (Emigration Act) |

## Resume and cover letter tools (added)
| # | Threat | What the code does | What you must still do |
|---|---|---|---|
| 31 | **Resume text (personal data) stored or leaked** | Text lives only in the in-memory chat session (max 2 hours), never in SQLite or logs; wiped on done, /cancel, wipe button; a test searches the full DB dump and exports for a marker; the website tool runs fully in the browser | Never add logging of message text. Do not add file upload or cloud AI without a new privacy review |
| 32 | **Users paste IDs, phone numbers, addresses** | Warning before paste; checker flags unneeded personal details; nothing echoed back | Tell users in posts to remove them |
| 33 | **Memory abuse** | 12,000 characters per chat, 5,000 sessions maximum, rate limit 20 messages/minute | Keep these limits when hosting on very small machines |
| 34 | **Over-promising** | Every output says it is a rule-based checklist, not AI or employer software; the bot never invents numbers in rewrites | Do not market it as "ATS score guaranteed" or similar |
| 35 | **Script injection in the web tool** | Output is built with `textContent` only | Keep it that way |

## Ads and channel posting (added)
| # | Threat | What the code does | What you must still do |
|---|---|---|---|
| 36 | **Scam or misleading ads** | Ads need `reviewed: true`, https link, length limits, and pass the same fee/guarantee screen as jobs; invalid ads are never shown; always labelled Sponsored; links use `rel="sponsored"` | Verify every advertiser yourself. Refuse anything that looks like a job offer or asks for money from students |
| 37 | **Ad file leaks business terms** | `sponsors.json` is public; the validator rejects any field except the public ones | Keep prices and contracts out of the repository |
| 38 | **Visitor tracking by advertisers** | Plain links, no scripts, no pixels, no click tracking | Do not add third-party ad scripts without updating the privacy notice |
| 39 | **Channel posting leaks data** | Only public job fields are posted; a test checks the employer's work email and role are absent; a channel failure never blocks approvals | Keep the bot a channel admin only; never post candidate information |
| 40 | **Apply emails harvested by spammers** | Only the employer-supplied apply address is shown, as the employer chose | Warn employers to use a role address like careers@ rather than a personal one |

## Not covered by this software
Terms and privacy text are **templates** (flagged as drafts on the site until you set `"legal_reviewed": true`).
They need review by a qualified lawyer in your jurisdiction. This is a safeguard checklist, not legal advice.
