"""Scheduled ingestion and publishing for configured public employer job-board feeds.

Only sources explicitly listed in data/job_sources.json are queried. The collector
currently supports Greenhouse and Lever public APIs; it does not scrape job sites.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from tools import ingest_jobs

log = logging.getLogger("job_feeds")
ROOT = Path(__file__).resolve().parent.parent


class JobFeedAutomation:
    def __init__(self, api=None, channel_id=None, env=None, clock=time.time, interval=None):
        self.api = api
        self.channel_id = channel_id
        self.env = env if env is not None else os.environ
        self.clock = clock
        self.interval = max(300, int(interval or self.env.get("JOB_SYNC_INTERVAL_SECONDS", "1800")))
        self.state_path = ROOT / "var" / "job_feed_state.json"
        self.last_run = 0.0
        self.last_digest = None

    def _state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def _github_put(self, content: str) -> bool:
        token = self.env.get("GITHUB_TOKEN", "")
        repo = self.env.get("GITHUB_REPO", "")
        if not token or not repo:
            return False
        branch = self.env.get("GITHUB_BRANCH", "main")
        path = "data/jobs.json"
        url = f"https://api.github.com/repos/{repo}/contents/{path}"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                   "User-Agent": "career-platform-job-feed", "X-GitHub-Api-Version": "2022-11-28"}
        sha = None
        try:
            req = urllib.request.Request(url + "?ref=" + branch, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                sha = json.load(resp).get("sha")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
        body = {"message": "Update automatically collected job listings", "content":
                base64.b64encode(content.encode()).decode(), "branch": branch}
        if sha:
            body["sha"] = sha
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",
                                     headers={**headers, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            json.load(resp)
        return True

    def _post_new(self, jobs: list[dict], state: dict) -> None:
        if not self.api or not self.channel_id:
            return
        sent = set(state.get("channel_posted_ids", []))
        changed = False
        for job in jobs:
            jid = job.get("id")
            if not jid or jid in sent or job.get("status") not in ("link_checked", "employer_confirmed"):
                continue
            title = html.escape(str(job.get("title", "Job opening"))[:120])
            company = html.escape(str(job.get("company", "Employer"))[:100])
            location = html.escape(str(job.get("location", "Location not stated"))[:100])
            url = html.escape(str(job.get("apply_url", "")), quote=True)
            if not url.startswith("https://"):
                continue
            message = (f"<b>{title}</b>\n{company} · {location}\n\n"
                       f"<a href=\"{url}\">View official job / Apply</a>\n\n"
                       "<i>Source: employer job board. Check the original listing before applying. Never pay to apply.</i>")
            try:
                self.api.send(self.channel_id, message)
            except Exception as exc:  # a channel outage must not stop job collection
                log.warning("could not post collected job %s: %s", jid, str(exc)[:180])
                continue
            sent.add(jid)
            changed = True
        if changed:
            state["channel_posted_ids"] = sorted(sent)[-10000:]
            self._save_state(state)

    def run_once(self) -> dict:
        source_path = ROOT / "data" / "job_sources.json"
        if not source_path.exists():
            log.warning("job feed automation is not configured: create data/job_sources.json from the example and add approved sources")
            return {"status": "not_configured", "jobs": 0, "new": 0}
        sources = json.loads(source_path.read_text(encoding="utf-8"))
        jobs_path = ROOT / "data" / "jobs.json"
        existing = json.loads(jobs_path.read_text(encoding="utf-8"))
        jobs, events = ingest_jobs.run(sources, existing, date.today().isoformat())
        content = json.dumps(jobs, indent=1, ensure_ascii=False) + "\n"
        digest = hashlib.sha256(content.encode()).hexdigest()
        jobs_path.write_text(content, encoding="utf-8")
        audit_path = ROOT / "data" / "jobs_audit.jsonl"
        with audit_path.open("a", encoding="utf-8") as stream:
            for event in events:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        state = self._state()
        added_ids = {event["id"] for event in events if event.get("event") == "added"}
        new_jobs = [job for job in jobs if job.get("id") in added_ids]
        self._post_new(new_jobs, state)
        if digest != state.get("github_jobs_digest"):
            try:
                if self._github_put(content):
                    state["github_jobs_digest"] = digest
                    self._save_state(state)
            except Exception as exc:  # noqa: BLE001
                log.warning("website job feed publish failed: %s", str(exc)[:200])
        log.info("job feed sync complete: %d stored, %d new, %d changes", len(jobs), len(new_jobs), len(events))
        return {"status": "ok", "jobs": len(jobs), "new": len(new_jobs), "changes": len(events)}

    def tick(self) -> None:
        now = self.clock()
        if now - self.last_run < self.interval:
            return
        self.last_run = now
        try:
            self.run_once()
        except Exception:  # keep the Telegram bot alive if a source/config fails
            log.exception("scheduled job feed sync failed")
