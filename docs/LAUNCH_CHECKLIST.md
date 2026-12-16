# Launch checklist

## Configure
- [ ] `config.json`: site name, `site_url`, `bot_username`, `contact_email`, `grievance_email`, `operator_name`
- [ ] Create the bot with @BotFather. Set name, about text, description, profile picture
- [ ] BotFather → `/setcommands` → paste `docs/botfather_commands.txt`
- [ ] BotFather → `/setprivacy` → keep default; the bot only serves private chats anyway
- [ ] Set `BOT_TOKEN`, `ADMIN_CHAT_ID` (find it by messaging @userinfobot), `BOT_USERNAME` on the host
- [ ] Turn on two-step verification on the admin Telegram account

## Content honesty
- [ ] Open the official page for the 10 most important exams and 3 country pages. Fix anything wrong. Run `tools/mark_verified.py`
- [ ] Decide which unverified records to hide until checked (delete from JSON or leave with the "not yet verified" label)
- [ ] Add your own local counsellor or school links where useful

## Legal and safety (get a lawyer for the first three)
- [ ] Review the privacy notice and terms text. Then set `"legal_reviewed": true` in `config.json` to remove the draft banner
- [ ] India's DPDP Act and Rules: confirm obligations (notice, consent, children's data, grievance officer, breach process) and their current commencement dates
- [ ] Decide whether the age self-declaration for opt-in features is acceptable. If not, disable saving and alerts entirely (`_request_save` in `bot/app.py`)
- [ ] Name a grievance contact and respond within a defined time
- [ ] Before any future job-matching of overseas roles: check recruitment-agent registration rules (Emigration Act)
- [ ] Before any tutor marketplace: child-safety policy, verification process, reporting and moderation capacity

## Technical
- [ ] `python3 tools/validate_data.py` and `python3 -m unittest tests.test_all` pass
- [ ] `python3 site/build.py` and `python3 tools/check_links.py --site dist` pass
- [ ] `python3 tools/check_links.py --external` reviewed; fix dead links
- [ ] Deploy site; open it on a phone; test search, quiz and budget planner
- [ ] Deploy bot; test `/start`, a deep link, `/quiz`, saving as an adult, `/mydata`, `/deleteme`, `/report`
- [ ] Set up the weekly SQLite backup
- [ ] Submit sitemap to Search Console and Bing

## Employers and jobs
- [ ] `ADMIN_CHAT_ID` is set (employer features stay off without it)
- [ ] You have read `docs/GO_LIVE.md` Part 6 and agreed who reviews employers and jobs, and within what time
- [ ] Test with a second Telegram account: register an employer, approve it, post a job, approve it, then check the website
- [ ] Test the scam blocker: try posting "registration fee" and confirm it is refused
- [ ] Test as a candidate: create a profile, make it discoverable, receive a request, accept, block
- [ ] GitHub token created with Contents read/write on one repo only, with an expiry date in your calendar
- [ ] Legal review covers: employer terms, candidate consent text, overseas-job rules, and whether anything you do counts as recruitment under local law

## After launch
- [ ] Check reports daily for the first two weeks
- [ ] Re-verify the 10 most viewed records every month
