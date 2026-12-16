import json
import subprocess
import sys
import unittest
from pathlib import Path

from core import ads as AD
from tests.test_all import make_bot, msg, cb, all_text
from tests.test_hr import ADMIN, setup_employer, post_job

ROOT = Path(__file__).resolve().parent.parent
AD1 = {"id": "a1", "advertiser": "Acme Institute", "title": "Free AutoCAD demo class", "text": "Weekend batches in Pune.",
       "url": "https://acme.example.com/demo", "placements": ["bot_latest", "bot_jobs", "site_jobs", "site_resume"],
       "starts": "2026-12-01", "ends": "2026-12-31", "reviewed": True}


class TestAds(unittest.TestCase):
    def test_valid_ad_is_shown_only_inside_its_dates_and_placement(self):
        self.assertEqual(AD.problems(AD1), [])
        self.assertEqual(len(AD.active("bot_latest", "2026-12-16", [AD1])), 1)
        self.assertEqual(AD.active("bot_latest", "2027-01-02", [AD1]), [])
        self.assertEqual(AD.active("site_home", "2026-12-16", [AD1]), [])

    def test_unreviewed_scammy_or_unsafe_ads_never_show(self):
        for bad in [{**AD1, "reviewed": False}, {**AD1, "text": "Pay a registration fee and get guaranteed placement"},
                    {**AD1, "url": "http://insecure.example.com"}, {**AD1, "title": "x" * 100},
                    {**AD1, "placements": ["everywhere"]}, {**AD1, "starts": "2027-01-01", "ends": "2026-01-01"}]:
            self.assertTrue(AD.problems(bad), bad)
            self.assertEqual(AD.active("bot_latest", "2026-12-16", [bad]), [])

    def test_rotation_shares_the_slot_between_advertisers(self):
        two = [AD1, {**AD1, "id": "a2", "advertiser": "Beta Academy"}]
        shown = {AD.active("bot_latest", f"2026-12-{d:02d}", two)[0]["id"] for d in (10, 11)}
        self.assertEqual(shown, {"a1", "a2"})

    def test_bot_latest_lists_apply_contacts_and_labels_sponsor(self):
        bot, api = make_bot(admin=ADMIN)
        bot._ads = [AD1]
        oid = setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(oid)[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        bot.handle_update(msg(40, "/latest"))
        text = all_text(api)
        self.assertIn("Latest openings", text)
        self.assertIn("Apply: https://acme.com/careers/py-dev", text)
        self.assertIn("Sponsored", text)
        self.assertIn("Never pay anyone", text)
        self.assertGreaterEqual(bot.db.counters(7).get("ad_view:a1", 0), 1)

    def test_no_ad_means_no_sponsored_text(self):
        bot, api = make_bot()
        bot._ads = []
        bot.handle_update(msg(40, "/latest"))
        self.assertNotIn("Sponsored", all_text(api))

    def test_approved_job_is_posted_to_channel_and_failures_do_not_block(self):
        bot, api = make_bot(admin=ADMIN)
        bot.channel_id = "@jobs_channel"
        oid = setup_employer(bot, api)
        post_job(bot, 10)
        jid = bot.db.hr.jobs_of_org(oid)[0]["id"]
        bot.handle_update(cb(ADMIN, f"ad:jok:{jid}"))
        posts = [s for s in api.sent if s[0] == "@jobs_channel"]
        self.assertEqual(len(posts), 1)
        self.assertIn("Apply: https://acme.com/careers/py-dev", posts[0][1])
        self.assertNotIn("hr@acme.com", posts[0][1])      # the employer's private work email is never posted
        self.assertNotIn("HR Manager", posts[0][1])
        # a broken channel must not stop the approval
        bot2, api2 = make_bot(admin=ADMIN)
        bot2.channel_id = "@broken"
        orig = api2.send
        api2.send = lambda cid, *a, **k: (_ for _ in ()).throw(RuntimeError("blocked")) if cid == "@broken" else orig(cid, *a, **k)
        oid2 = setup_employer(bot2, api2)
        post_job(bot2, 10)
        jid2 = bot2.db.hr.jobs_of_org(oid2)[0]["id"]
        bot2.handle_update(cb(ADMIN, f"ad:jok:{jid2}"))
        self.assertEqual(bot2.db.hr.job(jid2)["status"], "approved")

    def test_site_shows_labelled_sponsor_and_validator_rejects_private_fields(self):
        sp = ROOT / "data/sponsors.json"
        orig = sp.read_text()
        try:
            live = {**AD1, "starts": "2000-01-01", "ends": "2099-12-31"}
            sp.write_text(json.dumps([live]))
            out = Path("/tmp/_ads_site_test")
            subprocess.run([sys.executable, str(ROOT / "site/build.py"), "--out", str(out)], check=True, capture_output=True, cwd=ROOT)
            html = (out / "jobs.html").read_text(encoding="utf-8")
            self.assertIn('class="sponsor"', html)
            self.assertIn('rel="sponsored noopener noreferrer"', html)
            sp.write_text(json.dumps([{**live, "price_paid": "5000"}]))
            r = subprocess.run([sys.executable, str(ROOT / "tools/validate_data.py")], capture_output=True, text=True, cwd=ROOT)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("unexpected fields", r.stdout + r.stderr)
        finally:
            sp.write_text(orig)


if __name__ == "__main__":
    unittest.main()
