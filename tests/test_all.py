import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from bot.app import Bot, RATE_LIMIT                      # noqa: E402
from bot.db import DB                                    # noqa: E402
from bot.tg import TelegramAPI, TelegramError, chunk, MAX_LEN   # noqa: E402
from core import quiz as quizmod                         # noqa: E402
from core.content import Content                         # noqa: E402
import ingest_jobs                                       # noqa: E402
import check_links                                       # noqa: E402


class FakeAPI:
    def __init__(self):
        self.sent, self.edits, self.answers = [], [], []

    def send(self, chat_id, text, kb=None):
        self.sent.append((chat_id, text, kb))

    def edit(self, chat_id, message_id, text, kb=None):
        self.edits.append((chat_id, message_id, text, kb))

    def answer_callback(self, cid, text=None):
        self.answers.append(cid)


def make_bot(admin=None):
    api = FakeAPI()
    clock = {"t": 1797000000.0}
    bot = Bot(api, Content(), DB(":memory:"), bot_username="testbot", admin_chat_id=admin,
              clock=lambda: clock["t"], sleep=lambda s: None)
    bot._clock = clock
    return bot, api


def msg(chat, text, kind="private"):
    return {"update_id": 1, "message": {"chat": {"id": chat, "type": kind}, "text": text}}


def cb(chat, data, mid=7):
    return {"update_id": 2, "callback_query": {"id": "cbid", "data": data,
                                               "message": {"message_id": mid, "chat": {"id": chat}}}}


def all_text(api):
    return "\n".join([s[1] for s in api.sent] + [e[2] for e in api.edits])


class TestData(unittest.TestCase):
    def test_validator_passes(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools/validate_data.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_callback_fits_telegram_limit(self):
        c = Content()
        for kind, rows in (("ex", c.exams), ("sk", c.skills), ("co", c.countries), ("cl", c.careers)):
            for r in rows:
                self.assertLessEqual(len(f"sv:{r['kind']}:{r['id']}".encode()), 64)
                self.assertLessEqual(len(f"{kind}:{r['id']}".encode()), 64)

    def test_nothing_is_marked_verified_by_default(self):
        c = Content()
        ledger = json.loads((ROOT / "data/verification.json").read_text())
        for e in c.exams:
            self.assertEqual(e["last_verified"] is None, f"exam:{e['id']}" not in ledger)

    def test_no_guarantee_language_in_content(self):
        text = " ".join(p.read_text(encoding="utf-8").lower() for p in (ROOT / "data").glob("*.json"))
        for bad in ("guaranteed job", "100% placement", "assured admission", "guaranteed admission is"):
            self.assertNotIn(bad, text)


class TestSearchAndQuiz(unittest.TestCase):
    def setUp(self):
        self.c = Content()

    def test_search_finds_exams_skills_countries(self):
        self.assertIn("cuet-ug", [r["id"] for r in self.c.search("cuet")[:2]])
        self.assertEqual(self.c.search("learn german")[0]["id"], "german")
        self.assertEqual(self.c.search("japan")[0]["id"], "japan")
        self.assertEqual(self.c.search("!!!"), [])

    def test_quiz_always_returns_multiple_clusters(self):
        import itertools
        for stage in self.c.quiz["stages"]:
            qs = quizmod.question_set(self.c.quiz, stage)
            for pick in range(4):
                answers = [min(pick, len(q["o"]) - 1) for q in qs]
                ranked = quizmod.top_clusters(quizmod.score(self.c.quiz, stage, answers))
                self.assertGreaterEqual(len(ranked), 2, (stage, pick))
                for cid, _ in ranked:
                    self.assertIsNotNone(self.c.get("career", cid))

    def test_quiz_ignores_bad_indexes(self):
        t = quizmod.score(self.c.quiz, "class10", [99, -1, 0])
        self.assertIsInstance(t, dict)

    def test_every_cluster_reachable(self):
        reach = set()
        for qs in self.c.quiz["sets"].values():
            for q in qs:
                for _, spec in q["o"]:
                    reach |= set(quizmod.parse_weights(spec))
        self.assertEqual(reach, {c["id"] for c in self.c.careers})


class TestBot(unittest.TestCase):
    def test_start_shows_welcome_and_menu(self):
        bot, api = make_bot()
        bot.handle_update(msg(1, "/start"))
        self.assertIn("I store nothing", api.sent[0][1])
        self.assertTrue(api.sent[0][2])

    def test_deep_link_opens_exam(self):
        bot, api = make_bot()
        bot.handle_update(msg(1, "/start exam_cuet-ug"))
        self.assertIn("CUET-UG", api.sent[0][1])
        self.assertIn("Not yet verified", api.sent[0][1])

    def test_groups_are_ignored(self):
        bot, api = make_bot()
        bot.handle_update(msg(1, "/start", kind="group"))
        self.assertEqual(api.sent, [])

    def test_free_text_search(self):
        bot, api = make_bot()
        bot.handle_update(msg(1, "clat"))
        self.assertIn("CLAT", api.sent[0][1])

    def test_unknown_search(self):
        bot, api = make_bot()
        bot.handle_update(msg(1, "zzzzqqq"))
        self.assertIn("could not find", api.sent[0][1])

    def test_quiz_flow_completes_without_storing(self):
        bot, api = make_bot()
        bot.handle_update(cb(1, "m:quiz"))
        bot.handle_update(cb(1, "qs:class10"))
        n = len(bot.c.quiz["sets"]["school"])
        for i in range(n):
            bot.handle_update(cb(1, f"qa:{i}:0"))
        self.assertIn("Fields worth exploring", api.edits[-1][2])
        self.assertIn("exploratory", api.edits[-1][2])
        self.assertIsNone(bot.sessions[1]["quiz"])
        self.assertEqual(bot.db.member_count(), 0)

    def test_quiz_rejects_stale_or_double_taps(self):
        bot, api = make_bot()
        bot.handle_update(cb(1, "qs:class10"))
        bot.handle_update(cb(1, "qa:0:0"))
        before = len(bot.sessions[1]["quiz"]["answers"])
        bot.handle_update(cb(1, "qa:0:1"))              # same question again
        self.assertEqual(len(bot.sessions[1]["quiz"]["answers"]), before)

    def test_minor_cannot_save_and_nothing_is_stored(self):
        bot, api = make_bot()
        bot.handle_update(cb(5, "sv:exam:cuet-ug"))
        self.assertIn("18 or older", api.edits[-1][2])
        bot.handle_update(cb(5, "age:minor"))
        bot.handle_update(cb(5, "sv:exam:cuet-ug"))
        self.assertIn("switched off", api.edits[-1][2])
        bot.handle_update(cb(5, "cons:yes"))            # forged consent must not work
        self.assertFalse(bot.db.is_member(5))
        self.assertEqual(bot.db.saved_items(5), [])

    def test_adult_consent_save_export_delete(self):
        bot, api = make_bot()
        bot.handle_update(cb(9, "sv:exam:cuet-ug"))
        bot.handle_update(cb(9, "age:adult"))
        self.assertFalse(bot.db.is_member(9))            # not stored until consent
        bot.handle_update(cb(9, "cons:yes"))
        self.assertEqual(bot.db.saved_items(9), [("exam", "cuet-ug")])
        bot.handle_update(msg(9, "/mydata"))
        self.assertIn("exam:cuet-ug", all_text(api))
        bot.handle_update(cb(9, "del:yes"))
        self.assertFalse(bot.db.is_member(9))
        self.assertEqual(bot.db.saved_items(9), [])
        self.assertEqual(bot.db.export_user(9)["subscribed"], False)

    def test_declining_consent_stores_nothing(self):
        bot, api = make_bot()
        bot.handle_update(cb(3, "sv:skill:python"))
        bot.handle_update(cb(3, "age:adult"))
        bot.handle_update(cb(3, "cons:no"))
        self.assertFalse(bot.db.is_member(3))

    def test_forged_callbacks_are_harmless(self):
        bot, api = make_bot()
        for bad in ("sv:exam:../../etc", "ex:nope", "qa:x:y", "ea:99999", "zz:1", "", "m:" + "a" * 200, "sv:exam"):
            bot.handle_update(cb(2, bad))
        self.assertEqual(bot.db.member_count(), 0)

    def test_html_in_user_text_is_escaped(self):
        bot, api = make_bot()
        bot.handle_update(msg(4, "<script>alert(1)</script>"))
        out = all_text(api)
        self.assertNotIn("<script>", out)
        bot.handle_update(msg(4, "/report"))
        bot.handle_update(msg(4, "<b>bad</b>"))
        self.assertEqual(bot.db.conn.execute("SELECT text FROM reports").fetchone()[0], "<b>bad</b>")

    def test_report_is_anonymous_and_rate_limited(self):
        bot, api = make_bot(admin=999)
        for i in range(7):
            bot.handle_update(msg(4, "/report"))
            bot.handle_update(msg(4, f"fake job {i}"))
        self.assertEqual(bot.db.conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 5)
        cols = [r[1] for r in bot.db.conn.execute("PRAGMA table_info(reports)")]
        self.assertNotIn("chat_id", cols)
        self.assertTrue(any(s[0] == 999 and "Report #" in s[1] for s in api.sent))

    def test_rate_limit(self):
        bot, api = make_bot()
        for _ in range(RATE_LIMIT + 10):
            bot.handle_update(msg(8, "/help"))
        self.assertEqual(len(api.sent), RATE_LIMIT)
        bot._clock["t"] += 120
        bot.handle_update(msg(8, "/help"))
        self.assertEqual(len(api.sent), RATE_LIMIT + 1)

    def test_admin_commands_are_admin_only(self):
        bot, api = make_bot(admin=100)
        bot.handle_update(msg(5, "/stats"))
        self.assertNotIn("Last 7 days", all_text(api))
        bot.handle_update(msg(100, "/stats"))
        self.assertIn("Last 7 days", all_text(api))
        bot.handle_update(msg(5, "/broadcast hello"))
        self.assertEqual([s for s in api.sent if "hello" in s[1]], [])

    def test_broadcast_reaches_only_opted_in(self):
        bot, api = make_bot(admin=100)
        bot.db.add_member(1); bot.db.set_alerts(1, True)
        bot.db.add_member(2)                              # opted in to saving, not alerts
        bot.handle_update(msg(100, "/broadcast Exam window open <b>now</b>"))
        got = [s for s in api.sent if s[0] == 1]
        self.assertEqual(len(got), 1)
        self.assertIn("&lt;b&gt;", got[0][1])
        self.assertEqual([s for s in api.sent if s[0] == 2], [])

    def test_every_menu_screen_renders_within_limits(self):
        bot, api = make_bot()
        c = bot.c
        calls = [f"ex:{e['id']}" for e in c.exams] + [f"sk:{s['id']}" for s in c.skills] + \
                [f"co:{x['id']}" for x in c.countries] + [f"cl:{x['id']}" for x in c.careers] + \
                [f"pw:{k}" for k in ("after10", "after12", "homeschool", "parents")] + \
                [f"m:{k}" for k in ("home", "quiz", "paths", "exams", "countries", "skills", "funding", "jobs", "safety", "privacy", "saved", "mydata")] + \
                [f"ea:{i}" for i in range(len(bot.areas))]
        for i, d in enumerate(calls):
            bot._clock["t"] += 10                         # stay under the rate limit
            bot.handle_update(cb(50 + i % 3, d))
        for chat, mid, text, kb in api.edits:
            self.assertLessEqual(len(text), MAX_LEN, text[:60])
        for chat, text, kb in api.sent:
            for part in chunk(text):
                self.assertLessEqual(len(part), MAX_LEN)
        # unbalanced tags would make Telegram reject the message
        for text in [e[2] for e in api.edits] + [s[1] for s in api.sent]:
            for tag in ("b", "i", "a"):
                self.assertEqual(len(re.findall(rf"<{tag}[ >]", text)), len(re.findall(rf"</{tag}>", text)), text[:80])

    def test_chunking(self):
        text = "\n\n".join(["x" * 900] * 12)
        parts = chunk(text)
        self.assertTrue(all(len(p) <= MAX_LEN for p in parts))
        self.assertEqual("".join(p.replace("\n", "") for p in parts), text.replace("\n", ""))

    def test_token_is_validated_and_never_leaks(self):
        with self.assertRaises(ValueError):
            TelegramAPI("not-a-token")
        tok = "123456789:" + "A" * 35
        api = TelegramAPI(tok)
        self.assertNotIn(tok, api._sanitise(f"boom {tok}"))


class TestTelegramHTTP(unittest.TestCase):
    """Exercises the real HTTP client against a local fake Telegram server."""

    def test_roundtrip_retry_and_errors(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import bot.tg as tg
        calls = []
        tok = "123456789:" + "B" * 35

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                method = self.path.split("/")[-1]
                calls.append((method, body))
                n = sum(1 for m, _ in calls if m == "sendMessage")
                if method == "sendMessage" and n == 1:
                    out, code = {"ok": False, "error_code": 429, "description": "slow down", "parameters": {"retry_after": 0}}, 429
                elif method == "editMessageText":
                    out, code = {"ok": False, "error_code": 400, "description": f"bad {tok}"}, 400
                else:
                    out, code = {"ok": True, "result": [{"update_id": 5}]}, 200
                data = json.dumps(out).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def log_message(self, *a): pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = tg.API
        tg.API = f"http://127.0.0.1:{srv.server_port}/bot{{token}}/{{method}}"
        try:
            api = TelegramAPI(tok)
            self.assertEqual(api.call("getUpdates", timeout=1)[0]["update_id"], 5)
            api.send(1, "hello", [[{"text": "a", "callback_data": "x"}]])      # first try 429 then retry succeeds
            sends = [b for m, b in calls if m == "sendMessage"]
            self.assertEqual(len(sends), 2)
            self.assertEqual(sends[0]["parse_mode"], "HTML")
            self.assertTrue(sends[0]["disable_web_page_preview"])
            with self.assertRaises(TelegramError) as cm:
                api.edit(1, 2, "x")
            self.assertNotIn(tok, str(cm.exception))
        finally:
            tg.API = old
            srv.shutdown()
            srv.server_close()


class TestWebhook(unittest.TestCase):
    def test_secret_size_and_health(self):
        import threading, urllib.request, urllib.error
        from http.server import HTTPServer
        from bot.main import make_handler
        bot, api = make_bot()
        srv = HTTPServer(("127.0.0.1", 0), make_handler(bot, "s" * 20))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        def post(body, secret):
            req = urllib.request.Request(base + "/", data=body, method="POST",
                                         headers={"X-Telegram-Bot-Api-Secret-Token": secret})
            try:
                return urllib.request.urlopen(req).status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            upd = json.dumps(msg(1, "/help")).encode()
            self.assertEqual(post(upd, "wrong"), 403)
            self.assertEqual(api.sent, [])
            self.assertEqual(post(upd, "s" * 20), 200)
            self.assertEqual(len(api.sent), 1)
            self.assertEqual(post(b"not json", "s" * 20), 400)
            self.assertEqual(urllib.request.urlopen(base + "/healthz").status, 200)
        finally:
            srv.shutdown()
            srv.server_close()


class TestDB(unittest.TestCase):
    def test_limits_and_counters(self):
        db = DB(":memory:")
        db.add_member(1)
        for i in range(120):
            db.save_item(1, "exam", f"e{i}")
        self.assertEqual(len(db.saved_items(1)), 100)
        db.bump("start"); db.bump("start")
        self.assertEqual(db.counters()["start"], 2)

    def test_sql_injection_is_inert(self):
        db = DB(":memory:")
        db.add_member(1)
        db.save_item(1, "exam", "x'); DROP TABLE saved;--")
        self.assertEqual(len(db.saved_items(1)), 1)


class TestIngest(unittest.TestCase):
    GH = {"jobs": [{"id": 1, "title": "Backend Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "location": {"name": "Pune"}},
                   {"id": 2, "title": "Evil", "absolute_url": "http://evil.example/x", "location": {"name": "X"}},
                   {"id": 3, "title": "Backend  engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/3", "location": {"name": "Pune"}}]}
    SRC = {"company": "Acme", "ats": "greenhouse", "token": "acme", "permission": "public board"}

    def test_normalise_rejects_bad_hosts(self):
        rows = ingest_jobs.normalise("greenhouse", self.GH, self.SRC, "2026-12-01")
        self.assertEqual([r["id"] for r in rows], ["greenhouse:acme:1", "greenhouse:acme:3"])

    def test_lifecycle(self):
        jobs, ev = ingest_jobs.run([self.SRC], [], "2026-12-01", fetcher=lambda u: self.GH)
        self.assertEqual(len(jobs), 1)                                  # duplicate role removed
        jobs2, ev2 = ingest_jobs.run([self.SRC], jobs, "2026-12-05", fetcher=lambda u: self.GH)
        self.assertEqual(jobs2[0]["first_seen"], "2026-12-01")
        self.assertEqual(jobs2[0]["last_checked"], "2026-12-05")
        gone, ev3 = ingest_jobs.run([self.SRC], jobs2, "2026-12-06", fetcher=lambda u: {"jobs": []})
        self.assertEqual(gone[0]["status"], "expired")
        dropped, ev4 = ingest_jobs.run([self.SRC], gone, "2027-01-20", fetcher=lambda u: {"jobs": []})
        self.assertEqual(dropped, [])

    def test_fetch_failure_does_not_expire_jobs(self):
        jobs, _ = ingest_jobs.run([self.SRC], [], "2026-12-01", fetcher=lambda u: self.GH)
        def boom(u): raise OSError("down")
        again, _ = ingest_jobs.run([self.SRC], jobs, "2026-12-02", fetcher=boom)
        self.assertEqual(again, jobs)

    def test_source_without_permission_is_skipped(self):
        src = {k: v for k, v in self.SRC.items() if k != "permission"}
        jobs, _ = ingest_jobs.run([src], [], "2026-12-01", fetcher=lambda u: self.GH)
        self.assertEqual(jobs, [])


class TestSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "dist"
        r = subprocess.run([sys.executable, str(ROOT / "site/build.py"), "--out", str(cls.out)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_internal_links_resolve(self):
        self.assertEqual(check_links.check_site(self.out), [])

    def test_each_record_has_a_page(self):
        c = Content()
        for e in c.exams:
            self.assertTrue((self.out / f"exams/{e['id']}.html").exists())
        for s in c.skills:
            self.assertTrue((self.out / f"skills/{s['id']}.html").exists())
        for x in c.countries:
            self.assertTrue((self.out / f"study-abroad/{x['id']}.html").exists())
        for x in c.careers:
            self.assertTrue((self.out / f"careers/{x['id']}.html").exists())

    def test_no_third_party_scripts_or_trackers(self):
        for p in self.out.rglob("*.html"):
            t = p.read_text(encoding="utf-8")
            self.assertNotRegex(t, r'<script[^>]+src="https?://')
            self.assertNotRegex(t, r'<link[^>]+href="https?://fonts')
            self.assertEqual(t.count("@@/"), 0, p)

    def test_seo_basics(self):
        for p in self.out.rglob("*.html"):
            t = p.read_text(encoding="utf-8")
            self.assertIn("<title>", t); self.assertIn('rel="canonical"', t); self.assertIn('name="description"', t)
        self.assertIn("<urlset", (self.out / "sitemap.xml").read_text())
        self.assertIn("Sitemap:", (self.out / "robots.txt").read_text())
        idx = json.loads((self.out / "assets/data/search-index.json").read_text())
        self.assertGreater(len(idx), 50)

    def test_unverified_records_say_so(self):
        t = (self.out / "exams/cuet-ug.html").read_text()
        self.assertIn("Not yet verified", t)

    def test_page_subdirectory_prefix(self):
        t = (self.out / "exams/cuet-ug.html").read_text()
        self.assertIn('href="../assets/style.css"', t)


if __name__ == "__main__":
    unittest.main()
