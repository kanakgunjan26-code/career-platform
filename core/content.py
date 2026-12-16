"""Shared content loader and search used by both the Telegram bot and the website.

All content lives in data/*.json. A separate ledger (data/verification.json) records
when a human last checked each record against its official source. Records without an
entry are shown as "not yet verified" everywhere, which is the honest default.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

_STOP = {"the", "a", "an", "of", "to", "for", "in", "and", "or", "how", "do", "i", "me", "my",
         "is", "are", "what", "about", "learn", "want", "exam", "test", "course"}


def _read(name: str):
    with open(DATA / name, encoding="utf-8") as f:
        return json.load(f)


def load_config() -> dict:
    with open(ROOT / "config.json", encoding="utf-8") as f:
        return json.load(f)


class Content:
    def __init__(self, data_dir: Path | None = None):
        global DATA
        if data_dir is not None:
            DATA = Path(data_dir)
        self.ledger = _read("verification.json")
        self.exams = self._stamp("exam", _read("exams.json"))
        self.skills = self._stamp("skill", _read("skills.json"))
        self.careers = self._stamp("career", _read("careers.json"))
        self.countries = self._stamp("country", _read("countries.json"))
        self.pathways = _read("pathways.json")
        self.quiz = _read("quiz.json")
        self.portals = _read("portals.json")
        self.safety = _read("safety.json")
        self.finance = _read("finance.json")
        self.jobs = _read("jobs.json")
        self._by_id = {
            "exam": {e["id"]: e for e in self.exams},
            "skill": {s["id"]: s for s in self.skills},
            "career": {c["id"]: c for c in self.careers},
            "country": {c["id"]: c for c in self.countries},
        }

    def _stamp(self, kind: str, rows: list[dict]) -> list[dict]:
        for r in rows:
            r["kind"] = kind
            v = self.ledger.get(f"{kind}:{r['id']}")
            r["last_verified"] = v["date"] if v else None
        return rows

    def get(self, kind: str, rec_id: str) -> dict | None:
        return self._by_id.get(kind, {}).get(rec_id)

    # ----- search -------------------------------------------------------------
    @staticmethod
    def _tokens(text: str) -> list[str]:
        return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]

    def search(self, query: str, limit: int = 8) -> list[dict]:
        return [r for _, r in self.search_scored(query, limit)]

    def search_scored(self, query: str, limit: int = 8) -> list[tuple[int, dict]]:
        toks = self._tokens(query)
        if not toks:
            return []
        scored: list[tuple[int, dict]] = []
        for rec in [*self.exams, *self.skills, *self.careers, *self.countries]:
            name = rec["name"].lower()
            name_toks = set(re.findall(r"[a-z0-9]+", name)) | {rec["id"].replace("-", "")}
            hay = " ".join(str(v) for v in rec.values() if isinstance(v, (str, list))).lower()
            score = 0
            for t in toks:
                if t in name_toks or t == rec["id"]:
                    score += 10
                elif t in name:
                    score += 6
                elif t in hay:
                    score += 1
            if score:
                scored.append((score, rec))
        scored.sort(key=lambda x: (-x[0], x[1]["name"]))
        return scored[:limit]


def verified_label(rec: dict) -> str:
    return f"Last verified: {rec['last_verified']}" if rec.get("last_verified") else \
        "Not yet verified by a person. Check the official source."
