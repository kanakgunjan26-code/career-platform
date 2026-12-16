"""Minimal Telegram Bot API client using only the standard library.

Keeps the bot dependency-free so it can run on any free host with plain Python.
The bot token is never logged; errors are sanitised before they are printed.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4096


class TelegramError(Exception):
    def __init__(self, message: str, code: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


class TelegramAPI:
    def __init__(self, token: str):
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", token or ""):
            raise ValueError("BOT_TOKEN looks invalid. Get one from @BotFather.")
        self._token = token

    def _sanitise(self, text: str) -> str:
        return text.replace(self._token, "<token>")

    def call(self, method: str, _timeout: int = 45, **params):
        url = API.format(token=self._token, method=method)
        body = json.dumps({k: v for k, v in params.items() if v is not None}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=_timeout) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as e:
            try:
                data = json.load(e)
            except Exception:
                raise TelegramError(self._sanitise(f"HTTP {e.code}"), code=e.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TelegramError(self._sanitise(f"network error: {e}")) from None
        if not data.get("ok"):
            raise TelegramError(self._sanitise(str(data.get("description"))),
                                code=data.get("error_code"),
                                retry_after=(data.get("parameters") or {}).get("retry_after"))
        return data["result"]

    # --- convenience wrappers -----------------------------------------------------
    def send(self, chat_id: int, text: str, kb: list | None = None):
        for i, part in enumerate(chunk(text)):
            markup = {"inline_keyboard": kb} if (kb and i == len(chunk(text)) - 1) else None
            self._with_retry("sendMessage", chat_id=chat_id, text=part, parse_mode="HTML",
                             disable_web_page_preview=True, reply_markup=markup)

    def edit(self, chat_id: int, message_id: int, text: str, kb: list | None = None):
        if len(text) > MAX_LEN:
            raise TelegramError("too long to edit")
        self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                  parse_mode="HTML", disable_web_page_preview=True,
                  reply_markup={"inline_keyboard": kb} if kb else None)

    def answer_callback(self, callback_id: str, text: str | None = None):
        try:
            self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)
        except TelegramError:
            pass

    def _with_retry(self, method: str, **params):
        for attempt in range(3):
            try:
                return self.call(method, **params)
            except TelegramError as e:
                if e.code == 429 and e.retry_after is not None and attempt < 2:
                    time.sleep(min(e.retry_after, 30))
                    continue
                raise


def chunk(text: str, limit: int = MAX_LEN - 200) -> list[str]:
    """Split long text on paragraph boundaries so each message fits Telegram's limit."""
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:
            cut = para.rfind("\n", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:cut])
            para = para[cut:].lstrip("\n")
        if len(cur) + len(para) + 2 > limit:
            if cur:
                parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        parts.append(cur)
    return parts
