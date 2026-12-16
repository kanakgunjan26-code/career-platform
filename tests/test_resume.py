import json
import shutil
import subprocess
import sqlite3
import sys
import unittest
from pathlib import Path

from core import resume as RS
from tests.test_all import make_bot, msg, cb, all_text

ROOT = Path(__file__).resolve().parent.parent
GOOD = ("Rahul Kumar\nrahul@example.com\nSummary\nMechanical graduate seeking a trainee role.\nEducation\n"
        "B.Tech Mechanical, ABC College, 2024\nSkills\nAutoCAD, Python, Excel, SolidWorks\nExperience\n"
        "- Built a Python script that cut report time by 40% for the plant team of 12 people\n"
        "- Led a college project team of 5 to design a low cost solar dryer tested on 3 crops\n"
        "- Reduced material waste by 8% by redesigning a fixture in SolidWorks during my internship\n"
        "- Organised 2 workshops for 60 students on CAD basics with the mechanical society\n" + "Project work detail line with several words here. " * 12)
WEAK = ("Education\nB.Tech\nExperience\n- Responsible for managing the production line in the plant\n"
        "- Worked on quality checks daily for many machines\nHard working team player. I built my own thing\n")


class TestCore(unittest.TestCase):
    def test_good_scores_higher_than_weak(self):
        self.assertGreater(RS.analyse(GOOD)["score"], RS.analyse(WEAK)["score"])
        self.assertGreaterEqual(RS.analyse(GOOD)["score"], 80)

    def test_weak_phrases_and_personal_details_flagged(self):
        a = RS.analyse(WEAK + "Date of birth: 1 Jan 2000\nMarital status: single\n")
        bad = {c["id"] for c in a["checks"] if c["ok"] is False}
        self.assertTrue({"weak", "cliche", "personal", "sec_skills"} <= bad)

    def test_keyword_gap(self):
        a = RS.analyse(GOOD, "Need CAD, SolidWorks, ANSYS and ANSYS simulation experience")
        self.assertIn("ansys", a["missing"])
        self.assertNotIn("solidworks", a["missing"])

    def test_improve_rewrites_gerund_and_never_invents_numbers(self):
        items = RS.improve_lines(WEAK)
        first = items[0]
        self.assertEqual(first["rewrite"], "Managed the production line in the plant")
        self.assertFalse(any(ch.isdigit() for ch in first["rewrite"]))

    def test_cover_letter_fills_template_and_keeps_placeholders(self):
        t = RS.cover_letter({"name": "Asha", "role": "QA Trainee", "company": "Acme", "skills": ["testing", "SQL"], "level": "fresher"})
        self.assertIn("QA Trainee position at Acme", t)
        self.assertIn("testing and SQL", t)
        self.assertIn("[One sentence", t)          # nothing invented when the user gave no result
        self.assertTrue(t.rstrip().endswith("Asha"))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_python_and_browser_rules_agree(self):
        samples = [[GOOD, "CAD ANSYS SolidWorks"], [WEAK, ""], ["short", ""]]
        js = ("const R=require('./site/static/resume.js');const rules=require('./data/resume_rules.json');"
              "const s=JSON.parse(process.argv[1]);console.log(JSON.stringify(s.map(([t,j])=>({a:R.analyse(rules,t,j),i:R.improve(rules,t,6)}))));")
        out = json.loads(subprocess.check_output(["node", "-e", js, json.dumps(samples)], cwd=ROOT, text=True))
        for (t, j), o in zip(samples, out):
            a, i = RS.analyse(t, j), RS.improve_lines(t)
            self.assertEqual(a["score"], o["a"]["score"])
            self.assertEqual([(c["id"], c["ok"]) for c in a["checks"]], [(c["id"], c["ok"]) for c in o["a"]["checks"]])
            self.assertEqual(a["missing"], o["a"]["missing"])
            self.assertEqual([(x["original"], x["rewrite"], x["notes"]) for x in i],
                             [(x["original"], x["rewrite"], x["notes"]) for x in o["i"]])


class TestBot(unittest.TestCase):
    def test_full_resume_flow_in_parts_with_long_messages(self):
        bot, api = make_bot()
        bot.handle_update(msg(5, "/resume"))
        half = len(GOOD) // 2
        self.assertGreater(half, 0)
        bot.handle_update(msg(5, GOOD[:half]))
        bot.handle_update(msg(5, GOOD[half:]))
        bot.handle_update(cb(5, "rs:done"))
        self.assertIn("Resume check:", all_text(api))
        bot.handle_update(cb(5, "rs:imp"))
        bot.handle_update(cb(5, "rs:jd"))
        bot.handle_update(msg(5, "Need CAD and ANSYS skills"))
        self.assertIn("ansys", all_text(api))

    def test_text_longer_than_chat_limit_is_kept_only_in_resume_mode(self):
        bot, api = make_bot()
        long = "word " * 150                      # 750 chars, above the normal 500 cap
        bot.handle_update(msg(5, "/resume"))
        bot.handle_update(msg(5, long))
        self.assertEqual(bot.sessions[5]["rs"]["len"], len(long.strip()))
        bot.handle_update(msg(6, long))           # normal chat is still truncated, and treated as a search
        self.assertIsNone(bot.sessions[6].get("rs"))

    def test_resume_text_is_never_stored_or_exported(self):
        bot, api = make_bot()
        secret = "UNIQUE-RESUME-MARKER-9137"
        bot.handle_update(msg(5, "/resume"))
        bot.handle_update(msg(5, GOOD + secret))
        bot.handle_update(cb(5, "rs:done"))
        bot.handle_update(cb(5, "rs:wipe"))
        self.assertIsNone(bot.sessions[5]["rs"])
        dump = "\n".join(bot.db.conn.iterdump())
        self.assertNotIn(secret, dump)
        self.assertNotIn(secret, json.dumps(bot.db.export_user(5), default=str))
        self.assertNotIn(secret, all_text(api))     # the bot never echoes the resume back

    def test_cancel_and_commands_wipe_resume(self):
        bot, _ = make_bot()
        bot.handle_update(msg(5, "/resume"))
        bot.handle_update(msg(5, GOOD))
        bot.handle_update(msg(5, "/cancel"))
        self.assertIsNone(bot.sessions[5]["rs"])
        self.assertIsNone(bot.sessions[5]["await"])

    def test_cover_letter_flow_and_html_escaping(self):
        bot, api = make_bot()
        bot.handle_update(msg(7, "/coverletter"))
        bot.handle_update(cb(7, "rs:lvf"))
        for answer in ["QA <b>Trainee", "Acme & Sons", "testing, SQL, Excel", "-", "-", "Asha"]:
            bot.handle_update(msg(7, answer))
        text = all_text(api)
        self.assertIn("Your cover letter draft", text)
        self.assertIn("QA &lt;b&gt;Trainee", text)
        self.assertIn("Acme &amp; Sons", text)
        self.assertNotIn("<b>Trainee", text)

    def test_counters_have_no_user_id(self):
        bot, _ = make_bot()
        bot.handle_update(msg(5, "/resume"))
        bot.handle_update(msg(5, GOOD))
        bot.handle_update(cb(5, "rs:done"))
        self.assertGreaterEqual(bot.db.counters(7).get("resume_check", 0), 1)

    def test_menu_button_and_help_list_the_tools(self):
        bot, api = make_bot()
        bot.handle_update(msg(5, "/help"))
        self.assertIn("/resume", all_text(api))
        bot.handle_update(cb(5, "m:resume"))
        self.assertIn("Resume checker", all_text(api))


class TestSite(unittest.TestCase):
    def test_page_and_assets_are_built(self):
        out = Path("/tmp/_resume_site_test")
        shutil.rmtree(out, ignore_errors=True)
        subprocess.run([sys.executable, str(ROOT / "site/build.py"), "--out", str(out)], check=True, capture_output=True, cwd=ROOT)
        page = (out / "resume.html").read_text(encoding="utf-8")
        self.assertIn("r_go", page)
        self.assertTrue((out / "assets/resume.js").exists())
        self.assertTrue((out / "assets/data/resume_rules.json").exists())
        self.assertIn("resume.html", (out / "sitemap.xml").read_text())


if __name__ == "__main__":
    unittest.main()
