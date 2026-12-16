"""Storage for the recruiter / employer / candidate features.

Privacy rules enforced here (not just in the UI):
  * Candidate rows hold NO name, phone, email or resume. Only role, skills, level, city, availability.
  * Recruiters only ever receive an anonymous code, never a chat id.
  * Public exports never include chat ids or recruiter contact details.
"""
from __future__ import annotations

import json
import secrets
import time
from datetime import date, datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL, website TEXT NOT NULL, work_email TEXT NOT NULL, role_title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | approved | rejected | suspended
    domain_match INTEGER NOT NULL DEFAULT 0,
    created_ts INTEGER NOT NULL, decided_ts INTEGER
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL,
    title TEXT NOT NULL, role TEXT, category TEXT, emp_type TEXT, work_mode TEXT, location TEXT,
    exp_level TEXT, skills TEXT, salary TEXT, intl TEXT, support TEXT, apply TEXT, description TEXT,
    flags TEXT,
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | approved | rejected | closed | expired
    created_ts INTEGER NOT NULL, approved_ts INTEGER, expires_ts INTEGER
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS candidates (
    chat_id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    titles TEXT, category TEXT, skills TEXT, exp_level TEXT, location TEXT, work_mode TEXT, availability TEXT,
    discoverable INTEGER NOT NULL DEFAULT 0,
    updated_ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL, cand_chat_id INTEGER NOT NULL, job_id INTEGER,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | interested | declined
    created_ts INTEGER NOT NULL, responded_ts INTEGER
);
CREATE TABLE IF NOT EXISTS blocks (cand_chat_id INTEGER NOT NULL, org_id INTEGER NOT NULL, PRIMARY KEY (cand_chat_id, org_id));
"""

RECRUITER_REQUESTS_PER_DAY = 10
CANDIDATE_REQUESTS_PER_WEEK = 3
REPEAT_COOLDOWN_DAYS = 30
MAX_ACTIVE_JOBS_PER_ORG = 20
MAX_SEARCH_RESULTS = 8


def _csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


class HRStore:
    def __init__(self, db):
        self.db = db
        self.conn, self.lock = db.conn, db._lock
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def _q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.conn.execute(sql, args)
            rows = cur.fetchone() if one else cur.fetchall()
            self.conn.commit()
        return rows

    # ----------------------------------------------------------------- organisations
    def org_create(self, chat_id, name, website, work_email, role_title, domain_match, now=None):
        self._q("INSERT OR REPLACE INTO orgs(chat_id,name,website,work_email,role_title,status,domain_match,created_ts) "
                "VALUES (?,?,?,?,?, 'pending', ?, ?)", (chat_id, name, website, work_email, role_title, int(domain_match), now or int(time.time())))
        return self.org_by_chat(chat_id)["id"]

    def _org(self, r):
        if not r:
            return None
        k = ["id", "chat_id", "name", "website", "work_email", "role_title", "status", "domain_match", "created_ts", "decided_ts"]
        return dict(zip(k, r))

    def org_by_chat(self, chat_id):
        return self._org(self._q("SELECT id,chat_id,name,website,work_email,role_title,status,domain_match,created_ts,decided_ts FROM orgs WHERE chat_id=?", (chat_id,), True))

    def org(self, org_id):
        return self._org(self._q("SELECT id,chat_id,name,website,work_email,role_title,status,domain_match,created_ts,decided_ts FROM orgs WHERE id=?", (org_id,), True))

    def org_set_status(self, org_id, status):
        self._q("UPDATE orgs SET status=?, decided_ts=? WHERE id=?", (status, int(time.time()), org_id))
        if status in ("suspended", "rejected"):
            self._q("UPDATE jobs SET status='closed' WHERE org_id=? AND status IN ('pending','approved')", (org_id,))

    # ----------------------------------------------------------------- jobs
    def job_create(self, org_id, d: dict, now=None):
        now = now or int(time.time())
        cur = self.conn.cursor()
        with self.lock:
            cur.execute("INSERT INTO jobs(org_id,title,role,category,emp_type,work_mode,location,exp_level,skills,salary,intl,support,apply,description,flags,status,created_ts) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?)",
                        (org_id, d["title"], d.get("role"), d["category"], d["emp_type"], d["work_mode"], d["location"], d["exp_level"],
                         ",".join(d["skills"]), json.dumps(d.get("salary")) if d.get("salary") else None, d["intl"], d.get("support", "none"),
                         d["apply"], d["description"], json.dumps(d.get("flags", [])), now))
            self.conn.commit()
            return cur.lastrowid

    COLS = "id,org_id,title,role,category,emp_type,work_mode,location,exp_level,skills,salary,intl,support,apply,description,flags,status,created_ts,approved_ts,expires_ts"

    def _job(self, r):
        if not r:
            return None
        k = self.COLS.split(",")
        j = dict(zip(k, r))
        j["skills"] = _csv(j["skills"])
        j["salary"] = json.loads(j["salary"]) if j["salary"] else None
        j["flags"] = json.loads(j["flags"] or "[]")
        return j

    def job(self, job_id):
        return self._job(self._q(f"SELECT {self.COLS} FROM jobs WHERE id=?", (job_id,), True))

    def jobs_of_org(self, org_id, statuses=("pending", "approved")):
        qs = ",".join("?" * len(statuses))
        return [self._job(r) for r in self._q(f"SELECT {self.COLS} FROM jobs WHERE org_id=? AND status IN ({qs}) ORDER BY id DESC", (org_id, *statuses))]

    def active_job_count(self, org_id):
        return self._q("SELECT COUNT(*) FROM jobs WHERE org_id=? AND status IN ('pending','approved')", (org_id,), True)[0]

    def job_decide(self, job_id, approve: bool, now=None):
        now = now or int(time.time())
        if approve:
            self._q("UPDATE jobs SET status='approved', approved_ts=?, expires_ts=? WHERE id=? AND status='pending'",
                    (now, now + 30 * 86400, job_id))
        else:
            self._q("UPDATE jobs SET status='rejected' WHERE id=? AND status='pending'", (job_id,))

    def job_close(self, job_id, org_id):
        self._q("UPDATE jobs SET status='closed' WHERE id=? AND org_id=? AND status IN ('pending','approved')", (job_id, org_id))

    def job_renew(self, job_id, org_id, now=None):
        now = now or int(time.time())
        self._q("UPDATE jobs SET status='approved', expires_ts=? WHERE id=? AND org_id=? AND status IN ('approved','expired')",
                (now + 30 * 86400, job_id, org_id))

    def expire_old(self, now=None):
        now = now or int(time.time())
        with self.lock:
            cur = self.conn.execute("UPDATE jobs SET status='expired' WHERE status='approved' AND expires_ts < ?", (now,))
            self.conn.commit()
            return cur.rowcount

    def public_jobs(self, now=None):
        """Live approved jobs from approved orgs, in the public shape. No chat ids, no recruiter emails."""
        now = now or int(time.time())
        rows = self._q(f"SELECT j.{self.COLS.replace(',', ',j.')}, o.name FROM jobs j JOIN orgs o ON o.id=j.org_id "
                       "WHERE j.status='approved' AND o.status='approved' AND j.expires_ts >= ? ORDER BY j.approved_ts DESC", (now,))
        out = []
        for r in rows:
            j = self._job(r[:-1])
            out.append({"id": f"emp-{j['id']}", "title": j["title"], "role": j["role"] or "", "company": r[-1], "category": j["category"],
                        "emp_type": j["emp_type"], "work_mode": j["work_mode"], "location": j["location"], "exp_level": j["exp_level"],
                        "skills": j["skills"], "salary": j["salary"], "intl": j["intl"], "support": j["support"], "apply": j["apply"],
                        "description": j["description"], "posted": _d(j["approved_ts"]), "expires": _d(j["expires_ts"]),
                        "source": "Posted by a reviewed employer", "verified_org": True, "status": "approved"})
        return out

    def pending(self):
        orgs = [self._org(r) for r in self._q("SELECT id,chat_id,name,website,work_email,role_title,status,domain_match,created_ts,decided_ts FROM orgs WHERE status='pending'")]
        jobs = [self._job(r) for r in self._q(f"SELECT {self.COLS} FROM jobs WHERE status='pending' ORDER BY id")]
        return orgs, jobs

    # ----------------------------------------------------------------- candidates
    def cand_upsert(self, chat_id, d: dict, now=None):
        now = now or int(time.time())
        old = self.cand(chat_id)
        code = old["code"] if old else self._new_code()
        self._q("INSERT INTO candidates(chat_id,code,titles,category,skills,exp_level,location,work_mode,availability,discoverable,updated_ts) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET titles=excluded.titles, category=excluded.category, "
                "skills=excluded.skills, exp_level=excluded.exp_level, location=excluded.location, work_mode=excluded.work_mode, "
                "availability=excluded.availability, updated_ts=excluded.updated_ts",
                (chat_id, code, ",".join(d["titles"]), d["category"], ",".join(d["skills"]), d["exp_level"], d["location"],
                 d["work_mode"], d["availability"], 1 if (old and old["discoverable"]) else 0, now))

    def _new_code(self):
        while True:
            code = secrets.token_hex(3).upper()
            if not self._q("SELECT 1 FROM candidates WHERE code=?", (code,), True):
                return code

    def _cand(self, r):
        if not r:
            return None
        k = ["chat_id", "code", "titles", "category", "skills", "exp_level", "location", "work_mode", "availability", "discoverable", "updated_ts"]
        c = dict(zip(k, r))
        c["titles"], c["skills"] = _csv(c["titles"]), _csv(c["skills"])
        return c

    CC = "chat_id,code,titles,category,skills,exp_level,location,work_mode,availability,discoverable,updated_ts"

    def cand(self, chat_id):
        return self._cand(self._q(f"SELECT {self.CC} FROM candidates WHERE chat_id=?", (chat_id,), True))

    def cand_by_code(self, code):
        return self._cand(self._q(f"SELECT {self.CC} FROM candidates WHERE code=?", (code.upper(),), True))

    def cand_set_discoverable(self, chat_id, on: bool):
        self._q("UPDATE candidates SET discoverable=? WHERE chat_id=?", (1 if on else 0, chat_id))

    def cand_search(self, f: dict, org_id: int, limit=MAX_SEARCH_RESULTS):
        """Anonymous structured search over opted-in candidates. Blocked recruiters and over-contacted candidates are skipped."""
        from core.jobs import tokens
        rows = [self._cand(r) for r in self._q(f"SELECT {self.CC} FROM candidates WHERE discoverable=1 ORDER BY updated_ts DESC")]
        blocked = {r[0] for r in self._q("SELECT cand_chat_id FROM blocks WHERE org_id=?", (org_id,))}
        qt = tokens(f.get("q", ""))
        out = []
        for c in rows:
            if c["chat_id"] in blocked:
                continue
            if f.get("exp_level") and f["exp_level"] != "any" and c["exp_level"] != f["exp_level"]:
                continue
            if f.get("availability") and f["availability"] != "any" and c["availability"] != f["availability"]:
                continue
            if f.get("location") and f["location"].lower() not in (c["location"] or "").lower() and c["work_mode"] != "remote":
                continue
            if f.get("category") and c["category"] != f["category"]:
                continue
            if qt:
                hay = set(tokens(" ".join(c["titles"] + c["skills"])))
                if not all(any(h.startswith(t) for h in hay) for t in qt):
                    continue
            out.append(c)
        return out[:limit]

    # ----------------------------------------------------------------- requests
    def can_request(self, org_id, cand_chat_id, now=None):
        """Returns (ok, reason). Protects candidates from spam and recruiters from themselves."""
        now = now or int(time.time())
        if self._q("SELECT 1 FROM blocks WHERE cand_chat_id=? AND org_id=?", (cand_chat_id, org_id), True):
            return False, "This candidate is not accepting requests from you."
        if self._q("SELECT COUNT(*) FROM requests WHERE org_id=? AND created_ts > ?", (org_id, now - 86400), True)[0] >= RECRUITER_REQUESTS_PER_DAY:
            return False, f"Daily limit reached ({RECRUITER_REQUESTS_PER_DAY} requests). Try again tomorrow."
        if self._q("SELECT 1 FROM requests WHERE org_id=? AND cand_chat_id=? AND created_ts > ?", (org_id, cand_chat_id, now - REPEAT_COOLDOWN_DAYS * 86400), True):
            return False, "You already contacted this candidate recently."
        if self._q("SELECT COUNT(*) FROM requests WHERE cand_chat_id=? AND created_ts > ?", (cand_chat_id, now - 7 * 86400), True)[0] >= CANDIDATE_REQUESTS_PER_WEEK:
            return False, "This candidate has reached their weekly request limit."
        return True, ""

    def request_create(self, org_id, cand_chat_id, job_id, message, now=None):
        now = now or int(time.time())
        with self.lock:
            cur = self.conn.execute("INSERT INTO requests(org_id,cand_chat_id,job_id,message,created_ts) VALUES (?,?,?,?,?)",
                                    (org_id, cand_chat_id, job_id, message, now))
            self.conn.commit()
            return cur.lastrowid

    def request(self, rid):
        r = self._q("SELECT id,org_id,cand_chat_id,job_id,message,status,created_ts FROM requests WHERE id=?", (rid,), True)
        return dict(zip(["id", "org_id", "cand_chat_id", "job_id", "message", "status", "created_ts"], r)) if r else None

    def request_respond(self, rid, status):
        self._q("UPDATE requests SET status=?, responded_ts=? WHERE id=? AND status='pending'", (status, int(time.time()), rid))

    def block(self, cand_chat_id, org_id):
        self._q("INSERT OR IGNORE INTO blocks(cand_chat_id, org_id) VALUES (?,?)", (cand_chat_id, org_id))

    # ----------------------------------------------------------------- data rights
    def export_user(self, chat_id):
        c, o = self.cand(chat_id), self.org_by_chat(chat_id)
        out = {}
        if c:
            out["candidate_profile"] = {k: c[k] for k in ("titles", "category", "skills", "exp_level", "location", "work_mode", "availability", "discoverable")}
        if o:
            out["employer"] = {k: o[k] for k in ("name", "website", "work_email", "role_title", "status")}
        return out

    def delete_all(self, chat_id):
        o = self.org_by_chat(chat_id)
        with self.lock:
            self.conn.execute("DELETE FROM requests WHERE cand_chat_id=?", (chat_id,))
            self.conn.execute("DELETE FROM blocks WHERE cand_chat_id=?", (chat_id,))
            self.conn.execute("DELETE FROM candidates WHERE chat_id=?", (chat_id,))
            if o:
                self.conn.execute("DELETE FROM jobs WHERE org_id=?", (o["id"],))
                self.conn.execute("DELETE FROM requests WHERE org_id=?", (o["id"],))
                self.conn.execute("DELETE FROM blocks WHERE org_id=?", (o["id"],))
                self.conn.execute("DELETE FROM orgs WHERE id=?", (o["id"],))
            self.conn.commit()


def _d(ts):
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else ""
