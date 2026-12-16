"""Entry point. Run from the project root:  python -m bot.main

Environment variables
  BOT_TOKEN        required. From @BotFather.
  ADMIN_CHAT_ID    optional. Your own chat id. Enables /stats, /broadcast and report forwarding.
  BOT_USERNAME     optional. Used for share links. Falls back to config.json.
  DB_PATH          optional. Default var/bot.sqlite3
  BOT_MODE         polling (default) or webhook
  WEBHOOK_URL      required in webhook mode. Public https URL of this service.
  WEBHOOK_SECRET   required in webhook mode. Random string, 16+ chars.
  PORT             webhook mode port. Default 8080.
  GITHUB_TOKEN     optional. Fine-grained token (Contents: read/write on ONE repo) to auto-publish jobs to the website.
  GITHUB_REPO      optional. owner/repo, e.g. alice/career-platform
  GITHUB_BRANCH    optional. Default main.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from bot.app import Bot
from bot.db import DB
from bot.publish import Publisher
from bot.job_feeds import JobFeedAutomation
from bot.tg import TelegramAPI, TelegramError
from core.content import Content, load_config

log = logging.getLogger("bot")
ALLOWED = ["message", "callback_query"]


def build_bot() -> Bot:
    cfg = load_config()
    token = os.environ.get("BOT_TOKEN", "")
    api = TelegramAPI(token)
    admin = os.environ.get("ADMIN_CHAT_ID")
    db = DB(os.environ.get("DB_PATH", "var/bot.sqlite3"))
    pub = None
    if os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPO"):
        pub = Publisher(db, os.environ["GITHUB_REPO"], os.environ["GITHUB_TOKEN"], os.environ.get("GITHUB_BRANCH", "main"))
    bot = Bot(api, Content(), db, bot_username=os.environ.get("BOT_USERNAME", cfg["bot_username"]),
              admin_chat_id=int(admin) if admin and admin.lstrip("-").isdigit() else None, publisher=pub,
              channel_id=os.environ.get("CHANNEL_ID") or None)
    bot.job_feeds = JobFeedAutomation(api=api, channel_id=os.environ.get("CHANNEL_ID") or None)
    return bot


def safe_handle(bot: Bot, update: dict) -> None:
    try:
        bot.handle_update(update)
    except TelegramError as e:
        log.warning("telegram error while handling update: %s", e)
    except Exception:                                    # never crash the loop, never log message text
        log.exception("handler error (update id %s)", update.get("update_id"))


def _tick(bot: Bot) -> None:
    """Housekeeping between polls: sync feeds, expire jobs and publish website changes."""
    if getattr(bot, "job_feeds", None):
        bot.job_feeds.tick()
    if bot.publisher:
        try:
            bot.publisher.maybe_publish()
        except Exception:                                # noqa: BLE001
            log.exception("publisher error")


def run_polling(bot: Bot) -> None:
    try:
        bot.api.call("deleteWebhook")
    except TelegramError as e:
        log.warning("deleteWebhook failed: %s", e)
    offset, backoff = None, 1
    log.info("polling started")
    while True:
        try:
            updates = bot.api.call("getUpdates", _timeout=45, timeout=30, offset=offset,
                                   allowed_updates=ALLOWED)
            backoff = 1
        except TelegramError as e:
            log.warning("getUpdates failed: %s (retry in %ss)", e, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            safe_handle(bot, u)
        _tick(bot)


def make_handler(bot: Bot, secret: str):
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, body: bytes = b"ok"):
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):                                # health check for free hosts
            self._reply(200 if self.path == "/healthz" else 404)

        def do_POST(self):
            got = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if not hmac.compare_digest(got, secret):
                return self._reply(403, b"forbidden")
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._reply(400)
            if n <= 0 or n > 1_000_000:
                return self._reply(413)
            try:
                update = json.loads(self.rfile.read(n))
            except ValueError:
                return self._reply(400)
            safe_handle(bot, update)
            self._reply(200)

        def log_message(self, *a):                       # keep request lines (and IPs) out of logs
            pass
    return Handler


def run_webhook(bot: Bot) -> None:
    url, secret = os.environ.get("WEBHOOK_URL", ""), os.environ.get("WEBHOOK_SECRET", "")
    if not url.startswith("https://") or len(secret) < 16:
        sys.exit("Webhook mode needs WEBHOOK_URL (https) and WEBHOOK_SECRET (16+ chars).")
    bot.api.call("setWebhook", url=url, secret_token=secret, allowed_updates=ALLOWED,
                 drop_pending_updates=False)

    import threading

    def loop():
        while True:
            _tick(bot)
            time.sleep(60)
    threading.Thread(target=loop, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    log.info("webhook server listening on :%s", port)
    HTTPServer(("0.0.0.0", port), make_handler(bot, secret)).serve_forever()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        bot = build_bot()
    except ValueError as e:
        sys.exit(str(e))
    (run_webhook if os.environ.get("BOT_MODE", "polling") == "webhook" else run_polling)(bot)


if __name__ == "__main__":
    main()
