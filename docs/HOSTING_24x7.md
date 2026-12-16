# Keeping the bot running 24 hours a day

Honest summary: **a bot is a program that must stay switched on.** A truly free, always-on, reliable place exists, but it is not guaranteed and may need a card for identity checks. Pick from the list in order.

| Option | Cost | 24/7? | Notes |
|---|---|---|---|
| 1. Oracle Cloud "Always Free" VM | Free | Yes | Try this first. Sign-up can be rejected, capacity varies by region, and terms change: read the current page before you start. Follow `GO_LIVE.md` Option B |
| 2. A small paid VPS | A few hundred rupees a month (check current prices) | Yes | The reliable fallback. Use it if option 1 fails. This may be the first money you spend, so wait until the bot has real users |
| 3. Spare Android phone with Termux, always charging, on Wi-Fi | Free | Mostly | Good for early testing. Phones restart, sleep and lose Wi-Fi |
| 4. Your own computer | Free | Only while on | Fine for testing only |
| 5. Free web hosts (webhook mode) | Free | Partly | They may sleep or wipe the disk, so the database can be lost. Back it up daily |

## Make it restart itself
- The included `deploy/career-bot.service` uses systemd, which restarts the bot after a crash or a reboot. Check with `sudo systemctl status career-bot`.
- Test it once: `sudo systemctl restart career-bot`, then send `/start` to the bot.
- Webhook mode has a `/healthz` page. A free monitor such as UptimeRobot can ping it and email you when it stops.
- In polling mode (the default) there is no web page to ping. Instead, send `/start` from your phone each morning for the first two weeks, or add a monitor later.

## Backups (do this before you promote anything)
```bash
# daily at 3am, keep 14 copies
(crontab -l 2>/dev/null; echo '0 3 * * * cd /opt/career-platform && mkdir -p backups && sqlite3 var/bot.sqlite3 ".backup backups/bot-$(date +\%F).db" && ls -t backups/*.db | tail -n +15 | xargs -r rm') | crontab -
```
Copy the `backups` folder to another place (Google Drive, another computer) once a week. The database holds employers and candidates, so keep the copies private.

## Updating
`cd /opt/career-platform && git pull && sudo systemctl restart career-bot`. New ads in `data/sponsors.json` need only the `git pull`.
