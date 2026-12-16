"""Publish approved jobs to the website with no extra servers.

The bot writes data/employer_jobs.json into your GitHub repo through the GitHub Contents API.
That commit triggers the Pages workflow, which rebuilds the static site with job pages.
The file holds only public job information: no chat ids, no recruiter emails.

Needs a fine-grained token limited to this ONE repo with "Contents: read and write".
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import time
import urllib.error
import urllib.request

log = logging.getLogger("publish")


class Publisher:
    def __init__(self, db, repo: str, token: str, branch: str = "main", path: str = "data/employer_jobs.json",
                 api: str = "https://api.github.com", clock=time.time, min_interval: int = 300):
        self.db, self.repo, self._token, self.branch, self.path, self.api = db, repo, token, branch, path, api.rstrip("/")
        self.clock, self.min_interval = clock, min_interval
        self.dirty, self.last, self.last_hash = True, 0.0, None

    def mark_dirty(self) -> None:
        self.dirty = True

    def _req(self, method, url, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self._token}", "Accept": "application/vnd.github+json",
            "User-Agent": "career-platform-publisher", "X-GitHub-Api-Version": "2022-11-28"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def maybe_publish(self) -> bool:
        if self.db.hr.expire_old(int(self.clock())):
            self.dirty = True
        if not self.dirty or self.clock() - self.last < self.min_interval:
            return False
        return self.publish()

    def publish(self) -> bool:
        content = json.dumps(self.db.hr.public_jobs(int(self.clock())), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        digest = hashlib.sha256(content.encode()).hexdigest()
        self.last = self.clock()
        if digest == self.last_hash:
            self.dirty = False
            return False
        url = f"{self.api}/repos/{self.repo}/contents/{self.path}"
        try:
            sha = None
            try:
                sha = self._req("GET", f"{url}?ref={self.branch}").get("sha")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
            body = {"message": "Update employer job listings", "content": base64.b64encode(content.encode()).decode(), "branch": self.branch}
            if sha:
                body["sha"] = sha
            self._req("PUT", url, body)
        except Exception as e:                                   # noqa: BLE001  (never log the token)
            log.warning("publish failed: %s", str(e).replace(self._token, "<token>"))
            return False
        self.last_hash, self.dirty = digest, False
        log.info("published %d job(s)", content.count('"id"'))
        return True
