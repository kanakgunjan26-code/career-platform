import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.hr import FORMS                               # noqa: E402
from bot.publish import Publisher                      # noqa: E402
from core import jobs as J                             # noqa: E402
from tests.test_all import make_bot, msg, cb, all_text  # noqa: E402

ADMIN = 900


def adult(bot, chat):
    """Run the age + consent step for a chat."""
    bot.handle_update(cb(chat, "age:adult"))
    bot.handle_update(cb(chat, "cons:yes"))


def fill(bot, chat, answers: dict):
    """Drive the active form. Choice answers are option keys; text answers are strings; None skips."""
    guard = 0
    while bot.sessions[chat].get("flow") and guard < 40:
        guard += 1
        fl = bot.sessions[chat]["flow"]
        step = bot.hr._step(bot.sessions[chat])
        if step is None:
            break
        ans = answers[step["key"]]
        bot._clock["t"] += 3
        if step["kind"] == "choice":
            keys = [k for k, _ in fl["opts"]]
            bot.handle_update(cb(chat, f"fc:{fl['i']}:{keys.index(ans)}"))
        elif ans is None:
            bot.handle_update(cb(chat, f"fs:{fl['i']}"))
        else:
            bot.handle_update(msg(chat, ans))


ORG = {"name": "Acme Robotics", "website": "https://www.acme.com", "work_email": "hr@acme.com", "role_title": "HR Manager"}
JOB = {"title": "Senior Python Developer", "category": "it", "emp_type": "permanent", "work_mode": "hybrid", "location": "Pune, India",
       "exp_level": "mid", "skills": "python, sql, django", "salary": "900000-1400000 INR year", "intl": "india_only",
       "apply": "https://acme.com/careers/py-dev", "description": "Build and maintain internal tooling for our robotics fleet with a small team.",
       "confirm": "yes"}
CAND = {"titles": "Python Developer, Data Analyst", "category": "it", "skills": "python, sql, excel", "exp_level": "mid",
        "location": "Pune, India", "work_mode": "any", "availability": "30d"}


def setup_employer(bot, api, chat=10, approve=True):
    bot.handle_update(msg(chat, "/recruiter"))
    adult(bot, chat)                                  # consent flow resumes /recruiter automatically
    bot.handle_update(cb(chat, "hr:org"))
    fill(bot, chat, ORG)
    oid = bot.db.hr.org_by_chat(chat)["id"]
    if approve:
        bot.handle_update(cb(ADMIN, f"ad:ook:{oid}"))
    return oid


def post_job(bot, chat, **override):
    bot.handle_update(cb(chat, "hr:post"))
    fill(bot, chat, {**JOB, **override})


class TestJobCore(unittest.TestCase):
    def test_titles_scam_salary_query(self):
        self.assertEqual(J.canonical_title("Sr. Python Developer"), "Software Engineer")
        self.assertEqual(J.canonical_title("Wireman needed"), "Electrician")
        self.assertIsNone(J.canonical_title("Chief Wizard"))
        self.assertTrue(J.scan("pay Rs 500 registration fee")["block"])
        self.assertTrue(J.scan("security deposit required")["block"])
        self.assertTrue(J.scan("Guaranteed job after training")["block"])
        self.assertEqual(J.scan("Backend developer. Apply on our careers page.")["block"], [])
        self.assertEqual(J.parse_salary("400000-600000 INR year")["max"], 600000)
        self.assertIsNone(J.parse_salary("600000-400000"))
        self.assertEqual(J.parse_query("remote python fresher internship pune"),
                         {"work_mode": "remote", "exp_level": "fresher", "emp_type": "internship", "q": "python pune"})

    def test_filters(self):
        base = dict(id="a", title="Python Developer", role="Software Engineer", company="Acme", category="it", emp_type="permanent",
                    work_mode="onsite", location="Pune, India", exp_level="junior", skills=["python"], salary=None, intl="india_only",
                    support="none", apply="https://x.com", description="", posted="2026-12-10", expires="2027-01-10", source="s",
                    verified_org=True, status="approved")
        jobs = [base, {**base, "id": "b", "title": "Electrician", "role": "Electrician", "category": "electrical", "work_mode": "remote",
                       "location": "Delhi", "emp_type": "contract", "skills": ["wiring"], "salary": {"min": 1, "max": 2, "currency": "INR", "period": "year"}},
                {**base, "id": "c", "expires": "2026-12-01"}, {**base, "id": "d", "status": "closed"}]
        ids = lambda f: [j["id"] for j in J.filter_jobs(jobs, f, "2026-12-15")]
        self.assertEqual(sorted(ids({})), ["a", "b"])                      # expired and closed are hidden
        self.assertEqual(ids({"role": "Electrician"}), ["b"])
        self.assertEqual(ids({"category": "it"}), ["a"])
        self.assertEqual(ids({"emp_type": "contract"}), ["b"])
        self.assertEqual(sorted(ids({"location": "pune"})), ["a", "b"])    # remote jobs match any location
        self.assertEqual(ids({"has_salary": True}), ["b"])
        self.assertEqual(ids({"q": "pyth"}), ["a"])
        self.assertEqual(ids({"exp_level": "fresher"}), [])
        self.assertEqual(ids({"posted_days": 3}), [])

    def test_match_explains_itself(self):
        job = J.normalise_public({"id": "x", "title": "Data Analyst", "company": "A", "category": "it", "skills": ["sql", "excel"],
                                  "exp_level": "mid", "location": "Pune", "work_mode": "onsite", "status": "approved"})
        score, why = J.match_score(job, {"titles": ["Data Analyst"], "skills": ["sql"], "exp_level": "mid", "location": "Pune", "category": "it"})
        self.assertGreater(score, 5)
        self.assertTrue(any("skills" in w for w in why))


class TestEmployerFlow(unittest.TestCase):
    def test_disabled_without_admin(self):
        bot, api = make_bot(admin=None)
        bot.handle_update(msg(10, "/recruiter"))
        self.assertIn("not enabled", all_text(api))

    def test_minor_cannot_register(self):
        bot, api = make_bot(admin=ADMIN)
        bot.handle_update(msg(10, "/recruiter"))
        bot.handle_update(cb(10, "age:minor"))
        bot.handle_update(cb(10, "hr:org"))
        self.assertIsNone(bot.db.hr.org_by_chat(10))
        self.assertIsNone(bot.sessions[10].get("flow"))

    def test_registration_needs_admin_approval(self):
        bot, api = make_bot(admin=ADMIN)
        oid = setup_employer(bot, api, approve=False)
        self.assertEqual(bot.db.hr.org_by_chat(10)["status"], "pending")
        self.assertTrue(any(s[0] == ADMIN and "Employer #" in s[1] and "Email domain matches" in s[1] for s in api.sent))
        # a pending employer cannot post
        bot.handle_update(cb(10, "hr:post"))
        self.assertIsNone(bot.sessions[10].get("flow"))
        # random user cannot approve
        bot.handle_update(cb(55, f"ad:ook:{oid}"))
        self.assertEqual(bot.db.hr.org_by_chat(10)["status"], "pending")
        bot.handle_update(cb(ADMIN, f"ad:ook:{oid}"))
        self.assertEqual(bot.db.hr.org_by_chat(10)["status"], "approved")
        self.assertTrue(any(s[0] == 10 and "approved" in s[1] for s in api.sent))

    def test_free_mail_and_mismatch_are_flagged(self):
        bot, api = make_bot(admin=ADMIN)
        bot.handle_update(msg(11, "/recruiter")); adult(bot, 11); bot.handle_update(cb(11, "hr:org"))
        fill(bot, 11, {**ORG, "work_email": "boss@gmail.com"})
        self.assertTrue(any("FREE-MAIL" in s[1] for s in api.sent if s[0] == ADMIN))

    def test_form_validation_reasks(self):
        bot, api = make_bot(admin=ADMIN)
        bot.handle_update(msg(12, "/recruiter")); adult(bot, 12); bot.handle_update(cb(12, "hr:org"))
        bot.handle_update(msg(12, "Acme"))
        bot.handle_update(msg(12, "http://insecure.com"))
        self.assertIn("https://", all_text(api))
        self.assertEqual(bot.sessions[12]["flow"]["i"], 1)               # still on the website step
        bot.handle_update(msg(12, "/cancel"))
        self.assertIsNone(bot.sessions[12]["flow"])

    def test_job_posting_review_publish_and_filter(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api)
        post_job(bot, 10)
        job = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]
        self.assertEqual(job["status"], "pending")
        self.assertEqual(job["role"], "Software Engineer")
        self.assertEqual(bot.db.hr.public_jobs(int(bot.clock())), [])          # not public before approval
        bot.handle_update(cb(ADMIN, f"ad:jok:{job['id']}"))
        pub = bot.db.hr.public_jobs(int(bot.clock()))
        self.assertEqual(len(pub), 1)
        text = json.dumps(pub)
        for secret in ("chat_id", "hr@acme.com", "work_email"):
            self.assertNotIn(secret, text)
        # browsing
        bot.handle_update(msg(20, "/jobs python"))
        self.assertIn("Senior Python Developer", all_text(api))
        bot.handle_update(cb(20, "jd:0"))
        last = api.edits[-1]
        self.assertIn("Never pay anyone", last[2])
        self.assertIn("900,000 - 1,400,000", last[2])
        self.assertTrue(any(b.get("url") == "https://acme.com/careers/py-dev" for row in last[3] for b in row))
        # filters that exclude it
        bot.handle_update(msg(20, "/jobs internship python"))
        self.assertIn("No jobs match", api.sent[-1][1])
        bot.handle_update(msg(20, "/jobs hybrid"))
        self.assertIn("1 job", api.sent[-1][1])

    def test_scam_job_is_blocked_before_review(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api)
        bot.handle_update(cb(10, "hr:post"))
        fill_partial = {**JOB, "description": "Great role. Pay Rs 1000 registration fee to confirm your seat."}
        fill(bot, 10, fill_partial)
        self.assertIn("cannot be accepted", all_text(api))
        self.assertEqual(bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"]), [])
        bot.handle_update(msg(10, "/cancel"))

    def test_rejected_and_closed_jobs_are_not_public(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jno:{jid}"))
        self.assertEqual(bot.db.hr.public_jobs(int(bot.clock())), [])
        post_job(bot, 10)
        jid2 = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid2}"))
        bot.handle_update(cb(10, f"hj:c:{jid2}"))
        self.assertEqual(bot.db.hr.public_jobs(int(bot.clock())), [])

    def test_jobs_expire_after_30_days(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        self.assertEqual(len(bot.db.hr.public_jobs(int(bot.clock()))), 1)
        bot._clock["t"] += 31 * 86400
        self.assertEqual(bot.db.hr.expire_old(int(bot.clock())), 1)
        self.assertEqual(bot.db.hr.public_jobs(int(bot.clock())), [])

    def test_suspended_org_jobs_disappear(self):
        bot, api = make_bot(admin=ADMIN)
        oid = setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(oid)[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        bot.handle_update(cb(ADMIN, f"ad:osus:{oid}"))
        self.assertEqual(bot.db.hr.public_jobs(int(bot.clock())), [])

    def test_admin_suspend_command(self):
        bot, api = make_bot(admin=ADMIN)
        oid = setup_employer(bot, api)
        bot.handle_update(msg(55, f"/suspend {oid}"))
        self.assertEqual(bot.db.hr.org_by_chat(10)["status"], "approved")      # non-admin ignored
        bot.handle_update(msg(ADMIN, f"/suspend {oid}"))
        self.assertEqual(bot.db.hr.org_by_chat(10)["status"], "suspended")

    def test_deleteme_removes_employer_and_jobs(self):
        bot, api = make_bot(admin=ADMIN)
        oid = setup_employer(bot, api)
        post_job(bot, 10)
        bot.handle_update(cb(10, "del:yes"))
        self.assertIsNone(bot.db.hr.org_by_chat(10))
        self.assertEqual(bot.db.hr.jobs_of_org(oid, ("pending", "approved", "closed")), [])


class TestCandidateFlow(unittest.TestCase):
    def make(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api, chat=10)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        bot.handle_update(msg(30, "/profile")); adult(bot, 30)
        bot.handle_update(cb(30, "hr:cand"))
        fill(bot, 30, CAND)
        return bot, api

    def test_profile_is_hidden_by_default_and_has_no_identity(self):
        bot, api = self.make()
        c = bot.db.hr.cand(30)
        self.assertEqual(c["discoverable"], 0)
        self.assertEqual(bot.db.hr.cand_search({"q": "python"}, 1), [])
        cols = [r[1] for r in bot.db.conn.execute("PRAGMA table_info(candidates)")]
        for banned in ("name", "phone", "email", "resume"):
            self.assertFalse(any(banned in c_ for c_ in cols), cols)

    def test_matches_are_explained(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:matches"))
        out = api.edits[-1][2]
        self.assertIn("Senior Python Developer", out)
        self.assertIn("matching skills", out)

    def test_discovery_request_accept_share(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:show"))
        org_id = bot.db.hr.org_by_chat(10)["id"]
        bot.handle_update(cb(10, "hr:find"))
        fill(bot, 10, {"q": "python", "exp_level": "any", "location": None, "availability": "any"})
        found = api.edits[-1][2]
        code = bot.db.hr.cand(30)["code"]
        self.assertIn(code, found)
        self.assertNotIn("chat_id", found)               # the recruiter's view carries no identity
        bot.handle_update(cb(10, f"ci:{code}"))
        fill(bot, 10, {"job_id": "0", "message": "Hi, we are hiring a Python developer in Pune. Would you like to talk?"})
        got = [s for s in api.sent if s[0] == 30 and "reviewed employer is interested" in s[1]]
        self.assertEqual(len(got), 1)
        self.assertNotIn("hr@acme.com", got[0][1])        # contact is withheld until the candidate accepts
        rid = bot.db.conn.execute("SELECT id FROM requests").fetchone()[0]
        bot.handle_update(cb(30, f"rq:y:{rid}"))
        self.assertIn("hr@acme.com", api.edits[-1][2])
        self.assertTrue(any(s[0] == 10 and "interested" in s[1] for s in api.sent))
        bot.handle_update(msg(30, "my email is me@example.org"))
        self.assertTrue(any(s[0] == 10 and "me@example.org" in s[1] for s in api.sent))

    def test_decline_and_block(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:show"))
        code = bot.db.hr.cand(30)["code"]
        bot.handle_update(cb(10, f"ci:{code}"))
        fill(bot, 10, {"job_id": "0", "message": "We would like to talk about a role."})
        rid = bot.db.conn.execute("SELECT id FROM requests").fetchone()[0]
        bot.handle_update(cb(30, f"rq:b:{rid}"))
        self.assertEqual(bot.db.conn.execute("SELECT status FROM requests").fetchone()[0], "declined")
        msgs = [s[1] for s in api.sent if s[0] == 10]
        self.assertFalse(any("block" in m.lower() for m in msgs))     # recruiter is not told they were blocked
        bot.handle_update(cb(10, "hr:find"))
        fill(bot, 10, {"q": None, "exp_level": "any", "location": None, "availability": "any"})
        self.assertNotIn(code, api.edits[-1][2])

    def test_limits_and_cooldown(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:show"))
        org_id = bot.db.hr.org_by_chat(10)["id"]
        cand_id = 30
        now = int(bot.clock())
        self.assertTrue(bot.db.hr.can_request(org_id, cand_id, now)[0])
        bot.db.hr.request_create(org_id, cand_id, None, "hello there friend", now)
        self.assertIn("recently", bot.db.hr.can_request(org_id, cand_id, now + 5)[1])
        for i in range(3):
            bot.db.hr.request_create(100 + i, cand_id, None, "hello there friend", now)
        self.assertIn("weekly", bot.db.hr.can_request(999, cand_id, now + 5)[1])

    def test_hide_and_delete(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:show"))
        self.assertEqual(len(bot.db.hr.cand_search({}, 1)), 1)
        bot.handle_update(cb(30, "hr:hide"))
        self.assertEqual(bot.db.hr.cand_search({}, 1), [])
        bot.handle_update(cb(30, "del:yes"))
        self.assertIsNone(bot.db.hr.cand(30))

    def test_request_buttons_cannot_be_used_by_someone_else(self):
        bot, api = self.make()
        bot.handle_update(cb(30, "hr:show"))
        code = bot.db.hr.cand(30)["code"]
        bot.handle_update(cb(10, f"ci:{code}"))
        fill(bot, 10, {"job_id": "0", "message": "We would like to talk about a role."})
        rid = bot.db.conn.execute("SELECT id FROM requests").fetchone()[0]
        bot.handle_update(cb(77, f"rq:y:{rid}"))
        self.assertEqual(bot.db.conn.execute("SELECT status FROM requests").fetchone()[0], "pending")


class TestPublisher(unittest.TestCase):
    def test_publish_to_fake_github(self):
        bot, api = make_bot(admin=ADMIN)
        setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(bot.db.hr.org_by_chat(10)["id"])[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        log = []
        state = {"sha": None}

        class H(BaseHTTPRequestHandler):
            def _send(self, code, obj):
                d = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)

            def do_GET(self):
                log.append(("GET", self.path, self.headers.get("Authorization")))
                self._send(404 if not state["sha"] else 200, {"sha": state["sha"]} if state["sha"] else {"message": "Not Found"})

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                log.append(("PUT", self.path, body))
                state["sha"] = "abc123"
                self._send(201, {"content": {}})

            def log_message(self, *a): pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            pub = Publisher(bot.db, "me/site", "ghp_secret_token_value", api=f"http://127.0.0.1:{srv.server_port}", clock=bot.clock, min_interval=0)
            self.assertTrue(pub.maybe_publish())
            put = [x for x in log if x[0] == "PUT"][0]
            import base64
            content = base64.b64decode(put[2]["content"]).decode()
            data = json.loads(content)
            self.assertEqual(data[0]["company"], "Acme Robotics")
            for secret in ("hr@acme.com", "chat_id"):
                self.assertNotIn(secret, content)
            self.assertEqual(put[2]["branch"], "main")
            self.assertFalse(pub.maybe_publish())                       # nothing changed: no new commit
            pub.mark_dirty()
            self.assertFalse(pub.maybe_publish())                       # same content hash: still no commit
            bot.handle_update(cb(10, f"hj:c:{jid}"))
            pub.mark_dirty()
            self.assertTrue(pub.maybe_publish())
            self.assertEqual(json.loads(base64.b64decode([x for x in log if x[0] == 'PUT'][-1][2]["content"])), [])
            self.assertEqual(put[2].get("sha"), None)
            self.assertEqual([x for x in log if x[0] == "PUT"][-1][2]["sha"], "abc123")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_failure_does_not_leak_token(self):
        bot, api = make_bot(admin=ADMIN)
        pub = Publisher(bot.db, "me/site", "ghp_secret_token_value", api="http://127.0.0.1:9", clock=bot.clock, min_interval=0)
        with self.assertLogs("publish", level="WARNING") as cm:
            self.assertFalse(pub.publish())
        self.assertNotIn("ghp_secret_token_value", "\n".join(cm.output))
        self.assertTrue(pub.dirty)                                   # stays dirty so it retries later


class TestJobSite(unittest.TestCase):
    def test_job_pages_ld_and_board(self):
        with tempfile.TemporaryDirectory() as d:
            data = ROOT / "data" / "employer_jobs.json"
            old = data.read_text()
            sample = [{"id": "emp-1", "title": "Senior Python Developer", "role": "Software Engineer", "company": "Acme <Robotics>", "category": "it",
                       "emp_type": "permanent", "work_mode": "hybrid", "location": "Pune, India", "exp_level": "mid", "skills": ["python", "sql"],
                       "salary": {"min": 900000, "max": 1400000, "currency": "INR", "period": "year"}, "intl": "india_only", "support": "none",
                       "apply": "https://acme.com/careers/1", "description": "Build tooling for our robotics fleet </script><b>x</b> with a small team.",
                       "posted": "2026-12-10", "expires": "2099-01-01", "source": "Posted by a reviewed employer", "verified_org": True, "status": "approved"}]
            try:
                data.write_text(json.dumps(sample))
                r = subprocess.run([sys.executable, str(ROOT / "site/build.py"), "--out", d], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                page = (Path(d) / "jobs/emp-1.html").read_text()
                self.assertIn('"@type": "JobPosting"', page)
                self.assertIn("validThrough", page)
                self.assertNotIn("</script><b>", page)                       # injected markup is neutralised
                self.assertIn("&lt;Robotics&gt;", page)
                board = json.loads((Path(d) / "assets/data/jobs.json").read_text())
                self.assertEqual(board[0]["url"], "jobs/emp-1.html")
                self.assertIn("Acme", (Path(d) / "jobs/category-it.html").read_text())
                self.assertIn('id="role"', (Path(d) / "jobs.html").read_text())
                self.assertTrue((Path(d) / "employers.html").exists())
                from tools import check_links
                self.assertEqual(check_links.check_site(Path(d)), [])
            finally:
                data.write_text(old)


if __name__ == "__main__":
    unittest.main()
