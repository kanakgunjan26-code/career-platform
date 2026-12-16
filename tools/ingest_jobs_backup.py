"""Job ingestion from employer-published public job-board APIs (Greenhouse and Lever).

    python tools/ingest_jobs.py            # reads data/job_sources.json, updates data/jobs.json

Rules built in (from the blueprint's job-quality lifecycle):
  * Only sources you list in data/job_sources.json are read. Each needs "permission" text saying why
    you may show it (e.g. "public job board intended for embedding" or "employer emailed consent").
  * The original application URL is preserved and must be https on the expected host.
  * Jobs are normalised, de-duplicated, stamped with first_seen / last_checked and a status.
  * Jobs that vanish from the source become "expired" and are dropped after RETAIN_DAYS.
  * Every change is appended to data/jobs_audit.jsonl.
Nothing is scraped from HTML pages, and nothing private is touched.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RETAIN_DAYS = 14
UA = "CareerPlatformJobIngest/1.0 (+contact in config.json)"

HOSTS = {"greenhouse": ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io"),
         "lever": ("jobs.lever.co", "jobs.eu.lever.co")}
ENDPOINT = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
            "lever": "https://api.lever.co/v0/postings/{token}?mode=json"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _host_ok(ats: str, url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "") in HOSTS[ats]


def normalise(ats: str, raw, src: dict, today: str) -> list[dict]:
    """Turn one API response into job records. Invalid rows are skipped, not guessed."""
    out = []
    rows = raw.get("jobs", []) if ats == "greenhouse" and isinstance(raw, dict) else raw
    for r in rows if isinstance(rows, list) else []:
        if ats == "greenhouse":
            jid, title, url = r.get("id"), r.get("title"), r.get("absolute_url")
            loc = (r.get("location") or {}).get("name", "")
        else:
            jid, title, url = r.get("id"), r.get("text"), r.get("hostedUrl")
            loc = (r.get("categories") or {}).get("location", "")
        if not (jid and title and url and _host_ok(ats, url)):
            continue
        out.append({"id": f"{ats}:{src['token']}:{jid}", "title": str(title)[:120], "company": src["company"],
                    "location": str(loc or "")[:80], "apply_url": url, "source": f"{src['company']} careers ({ats})",
                    "first_seen": today, "last_checked": today,
                    "status": "employer_confirmed" if src.get("employer_confirmed") else "link_checked"})
    return out


def merge(existing: list[dict], fresh: list[dict], today: str) -> tuple[list[dict], list[dict]]:
    """Return (new_list, audit_events)."""
    events: list[dict] = []
    by_id = {j["id"]: j for j in existing}
    seen_keys: set[tuple] = set()
    result: list[dict] = []
    fresh_ids = {j["id"] for j in fresh}
    for j in fresh:
        key = (_norm(j["company"]), _norm(j["title"]), _norm(j["location"]))
        if key in seen_keys:                       # duplicate posting of the same role
            continue
        seen_keys.add(key)
        old = by_id.get(j["id"])
        if old:
            j["first_seen"] = old["first_seen"]
        else:
            events.append({"date": today, "event": "added", "id": j["id"]})
        result.append(j)
    cutoff = date.fromisoformat(today) - timedelta(days=RETAIN_DAYS)
    for old in existing:
        if old["id"] in fresh_ids:
            continue
        if old["status"] != "expired":
            old = {**old, "status": "expired", "last_checked": today}
            events.append({"date": today, "event": "expired", "id": old["id"]})
        if date.fromisoformat(old["last_checked"]) >= cutoff:
            result.append(old)
        else:
            events.append({"date": today, "event": "removed", "id": old["id"]})
    return result, events


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def run(sources: list[dict], existing: list[dict], today: str, fetcher=fetch_json) -> tuple[list[dict], list[dict]]:
    fresh: list[dict] = []
    ok_sources = set()
    for src in sources:
        if src.get("ats") not in ENDPOINT or not src.get("token") or not src.get("company"):
            print(f"skip invalid source: {src}", file=sys.stderr)
            continue
        if not src.get("permission"):
            print(f"skip {src['company']}: no 'permission' text recorded", file=sys.stderr)
            continue
        try:
            raw = fetcher(ENDPOINT[src["ats"]].format(token=src["token"]))
        except Exception as e:                                       # noqa: BLE001
            print(f"fetch failed for {src['company']}: {e}", file=sys.stderr)
            continue
        fresh += normalise(src["ats"], raw, src, today)
        ok_sources.add(src["company"])
    # Keep jobs of sources that failed to fetch today, so a network blip does not expire everything.
    keep = [j for j in existing if j["company"] not in ok_sources]
    merged, events = merge([j for j in existing if j["company"] in ok_sources], fresh, today)
    return keep + merged, events


def main() -> int:
    src_path = DATA / "job_sources.json"
    if not src_path.exists():
        print("No data/job_sources.json. Copy data/job_sources.example.json and fill it in.")
        return 0
    sources = json.loads(src_path.read_text(encoding="utf-8"))
    existing = json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))
    jobs, events = run(sources, existing, date.today().isoformat())
    (DATA / "jobs.json").write_text(json.dumps(jobs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(DATA / "jobs_audit.jsonl", "a", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    print(f"{len(jobs)} job(s) stored, {len(events)} change(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
