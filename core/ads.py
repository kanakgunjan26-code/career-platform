"""Sponsored placements (ads). Always labelled "Sponsored". No tracking, no personal data.

data/sponsors.json is PUBLIC (it is published with the site), so keep only public ad text there.
Never put prices, invoices or contracts in it. Each ad must be reviewed by you ("reviewed": true),
must not look like a job listing, and must pass the same scam-language screen as jobs.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from core import jobs as J

PLACEMENTS = ("site_jobs", "site_resume", "bot_latest", "bot_jobs")
MAX_TITLE, MAX_TEXT = 60, 140
FILE = Path(__file__).resolve().parent.parent / "data" / "sponsors.json"


def load(path: Path | None = None) -> list[dict]:
    p = path or FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def problems(ad: dict) -> list[str]:
    out = []
    for k in ("id", "advertiser", "title", "text", "url", "placements", "starts", "ends"):
        if not ad.get(k):
            out.append(f"missing {k}")
    if out:
        return out
    if len(ad["title"]) > MAX_TITLE:
        out.append(f"title over {MAX_TITLE} characters")
    if len(ad["text"]) > MAX_TEXT:
        out.append(f"text over {MAX_TEXT} characters")
    if not J.valid_https_url(ad["url"]):
        out.append("url must be https")
    bad = [p for p in ad["placements"] if p not in PLACEMENTS]
    if bad:
        out.append(f"unknown placement {bad}")
    try:
        if date.fromisoformat(ad["starts"]) > date.fromisoformat(ad["ends"]):
            out.append("starts is after ends")
    except ValueError:
        out.append("starts/ends must be YYYY-MM-DD")
    if J.scan(" ".join([ad["title"], ad["text"]]))["block"]:
        out.append("contains fee or guaranteed-income language")
    if ad.get("reviewed") is not True:
        out.append("not reviewed")
    return out


def active(placement: str, today: str | None = None, ads: list[dict] | None = None, limit: int = 1) -> list[dict]:
    """Ads valid today for a placement. Invalid ads are never shown. Rotates by day so advertisers share the slot."""
    t = today or date.today().isoformat()
    pool = [a for a in (ads if ads is not None else load())
            if not problems(a) and placement in a["placements"] and a["starts"] <= t <= a["ends"]]
    if not pool:
        return []
    pool.sort(key=lambda a: a["id"])
    shift = date.fromisoformat(t).toordinal() % len(pool)
    pool = pool[shift:] + pool[:shift]
    return pool[:limit]
