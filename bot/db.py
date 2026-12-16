"""Privacy-first SQLite storage.

By default the bot stores NOTHING about a user. Rows exist only after an adult explicitly
opts in to saving items or alerts. The only other tables hold anonymous reports (no user id)
and aggregate counters (no user id).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscribers (
    chat_id     INTEGER PRIMARY KEY,
    consent_ts  INTEGER NOT NULL,
    alerts      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS saved (
    chat_id INTEGER NOT NULL,
    kind    TEXT NOT NULL,
    rec_id  TEXT NOT NULL,
    ts      INTEGER NOT NULL,
    PRIMARY KEY (chat_id, kind, rec_id)
);
CREATE TABLE IF NOT EXISTS reports (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       INTEGER NOT NULL,
    text     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS counters (
    day TEXT NOT NULL,
    key TEXT NOT NULL,
    n   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, key)
);
"""

MAX_SAVED_PER_USER = 100


class DB:
    def __init__(self, path: str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        from bot.hrdb import HRStore          # recruiter / candidate tables
        self.hr = HRStore(self)

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def __del__(self):
        self.close()

    # --- consent / subscribers --------------------------------------------------
    def is_member(self, chat_id: int) -> bool:
        with self._lock:
            r = self.conn.execute("SELECT 1 FROM subscribers WHERE chat_id=?", (chat_id,)).fetchone()
        return r is not None

    def add_member(self, chat_id: int) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO subscribers(chat_id, consent_ts, alerts) VALUES (?,?,0)",
                (chat_id, int(time.time())))
            self.conn.commit()

    def set_alerts(self, chat_id: int, on: bool) -> None:
        with self._lock:
            self.conn.execute("UPDATE subscribers SET alerts=? WHERE chat_id=?", (1 if on else 0, chat_id))
            self.conn.commit()

    def alert_recipients(self) -> list[int]:
        with self._lock:
            rows = self.conn.execute("SELECT chat_id FROM subscribers WHERE alerts=1").fetchall()
        return [r[0] for r in rows]

    # --- saved items --------------------------------------------------------------
    def save_item(self, chat_id: int, kind: str, rec_id: str) -> bool:
        with self._lock:
            n = self.conn.execute("SELECT COUNT(*) FROM saved WHERE chat_id=?", (chat_id,)).fetchone()[0]
            if n >= MAX_SAVED_PER_USER:
                return False
            self.conn.execute(
                "INSERT OR IGNORE INTO saved(chat_id, kind, rec_id, ts) VALUES (?,?,?,?)",
                (chat_id, kind, rec_id, int(time.time())))
            self.conn.commit()
        return True

    def saved_items(self, chat_id: int) -> list[tuple[str, str]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT kind, rec_id FROM saved WHERE chat_id=? ORDER BY ts", (chat_id,)).fetchall()
        return [(r[0], r[1]) for r in rows]

    # --- data rights ---------------------------------------------------------------
    def export_user(self, chat_id: int) -> dict:
        with self._lock:
            sub = self.conn.execute(
                "SELECT consent_ts, alerts FROM subscribers WHERE chat_id=?", (chat_id,)).fetchone()
        return {**self.hr.export_user(chat_id), "subscribed": sub is not None,
                "consent_unix_time": sub[0] if sub else None,
                "alerts": bool(sub[1]) if sub else False,
                "saved_items": [{"type": k, "id": i} for k, i in self.saved_items(chat_id)]}

    def delete_user(self, chat_id: int) -> None:
        self.hr.delete_all(chat_id)
        with self._lock:
            self.conn.execute("DELETE FROM saved WHERE chat_id=?", (chat_id,))
            self.conn.execute("DELETE FROM subscribers WHERE chat_id=?", (chat_id,))
            self.conn.commit()

    # --- anonymous reports ----------------------------------------------------------
    def add_report(self, text: str) -> int:
        with self._lock:
            cur = self.conn.execute("INSERT INTO reports(ts, text) VALUES (?,?)", (int(time.time()), text))
            self.conn.commit()
            return int(cur.lastrowid)

    # --- aggregate counters (no user ids) --------------------------------------------
    def bump(self, key: str) -> None:
        day = date.today().isoformat()
        with self._lock:
            self.conn.execute(
                "INSERT INTO counters(day, key, n) VALUES (?,?,1) "
                "ON CONFLICT(day, key) DO UPDATE SET n = n + 1", (day, key))
            self.conn.commit()

    def counters(self, days: int = 7) -> dict[str, int]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT key, SUM(n) FROM counters WHERE day >= date('now', ?) GROUP BY key ORDER BY 2 DESC",
                (f"-{days} day",)).fetchall()
        return {k: int(n) for k, n in rows}

    def member_count(self) -> int:
        with self._lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0])
