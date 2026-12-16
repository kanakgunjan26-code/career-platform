"""Conversation logic for the Telegram bot. No network code lives here, so it is fully testable."""
from __future__ import annotations

import time
from collections import deque

from core.content import Content
from core import quiz as quizmod
from bot import render as R
from bot.db import DB
from bot.tg import MAX_LEN, TelegramError
from bot.hr import HR
from bot.rtools import ResumeTools
from core import ads as AD
from core import jobs as JB

SESSION_TTL = 2 * 3600
MAX_SESSIONS = 5000
RATE_LIMIT = 20          # messages per window per chat
RATE_WINDOW = 60
MAX_TEXT = 500
MAX_REPORT = 1000
REPORTS_PER_DAY = 5

HOME_KB = [
    [("Explore careers (quiz)", "m:quiz"), ("After Class 10 / 12", "m:paths")],
    [("Entrance exams", "m:exams"), ("Study abroad", "m:countries")],
    [("Skills and languages", "m:skills"), ("Funding and loans", "m:funding")],
    [("Browse jobs", "m:jobs"), ("Resume and cover letter", "m:resume")],
    [("Employers and candidates", "m:hr")],
    [("Scam and safety guide", "m:safety")],
    [("My saved items", "m:saved"), ("Privacy", "m:privacy")],
]

WELCOME = (
    "<b>Welcome.</b> I help with career and education guidance: pathways after Class 10 and 12, "
    "entrance exams beyond JEE and NEET, study abroad, skills and languages, funding, and safer job searching.\n\n"
    "I give guidance, not guarantees. I cannot promise admission, a visa, a loan, a scholarship or a job. "
    "Always confirm details on the official site I link to.\n\n"
    "I store nothing about you unless you choose to save items. Type a topic such as <i>CUET</i> or "
    "<i>learn German</i>, or pick from the menu."
)


PREFIX = {"exam": "ex", "skill": "sk", "career": "cl", "country": "co"}


def _btn(label: str, data: str | None = None, url: str | None = None) -> dict:
    return {"text": label, **({"url": url} if url else {"callback_data": data})}


def kb(rows: list[list[tuple]]) -> list[list[dict]]:
    out = []
    for row in rows:
        out.append([_btn(*b) if len(b) == 2 and not str(b[1]).startswith("http") else _btn(b[0], url=b[1])
                    for b in row])
    return out


class Bot:
    def __init__(self, api, content: Content, db: DB, bot_username: str = "", admin_chat_id: int | None = None,
                 clock=time.time, sleep=time.sleep, publisher=None, channel_id=None, ads=None):
        self.api, self.c, self.db = api, content, db
        self.bot_username = bot_username
        self.admin = admin_chat_id
        self.clock, self.sleep = clock, sleep
        self.sessions: dict[int, dict] = {}
        self._hits: dict[int, deque] = {}
        self._reports_today: dict[tuple[int, str], int] = {}
        self.areas = sorted({e["area"] for e in content.exams})
        self.publisher = publisher
        self.channel_id = channel_id
        self._ads = ads
        self.hr = HR(self)
        self.rt = ResumeTools(self)

    # ------------------------------------------------------------------ plumbing
    def _session(self, chat_id: int) -> dict:
        now = self.clock()
        if len(self.sessions) > MAX_SESSIONS:
            for k in sorted(self.sessions, key=lambda k: self.sessions[k]["t"])[: MAX_SESSIONS // 5]:
                del self.sessions[k]
        s = self.sessions.get(chat_id)
        if s is None or now - s["t"] > SESSION_TTL:
            s = {"t": now, "band": None, "quiz": None, "await": None, "pending": None, "flow": None, "jf": {}, "jres": [], "rs": None}
            self.sessions[chat_id] = s
        s["t"] = now
        return s

    def _allow(self, chat_id: int) -> bool:
        now = self.clock()
        q = self._hits.setdefault(chat_id, deque())
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return False
        q.append(now)
        if len(self._hits) > MAX_SESSIONS:
            self._hits = {k: v for k, v in self._hits.items() if v}
        return True

    def _out(self, ctx: dict, text: str, rows: list | None = None):
        keyboard = kb(rows) if rows else None
        if ctx.get("message_id") and len(text) <= MAX_LEN - 100:
            try:
                self.api.edit(ctx["chat_id"], ctx["message_id"], text, keyboard)
                return
            except TelegramError as e:
                if "not modified" in str(e).lower():
                    return
        self.api.send(ctx["chat_id"], text, keyboard)

    # ---- sponsored placements and channel posting ---------------------------------
    def ads_for(self, placement: str) -> list[dict]:
        t = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        return AD.active(placement, t, self._ads if self._ads is not None else AD.load())

    def sponsor_line(self, placement: str) -> tuple[str, list]:
        """(text, button rows) for one clearly labelled sponsored slot, or ('', [])."""
        ad = (self.ads_for(placement) or [None])[0]
        if not ad:
            return "", []
        self.db.bump("ad_view:" + ad["id"][:40])
        return (f"\n\n<i>Sponsored</i> · <b>{R.h(ad['title'])}</b>\n{R.h(ad['text'])}",
                [[(("Sponsored: " + ad["advertiser"])[:40], ad["url"])]])

    def announce_job(self, j: dict) -> None:
        """Post a newly approved job to the public channel, if one is configured. Never raises."""
        if not self.channel_id:
            return
        pay = JB.salary_text(j.get("salary")) if j.get("salary") else ""
        apply_ = j["apply"]
        text = "\n".join(filter(None, [
            f"<b>{R.h(j['title'])}</b>", f"{R.h(j['company'])}" + (f" · {R.h(j['location'])}" if j.get("location") else ""),
            f"Pay: {R.h(pay)}" if pay else "", f"Apply: {R.h(apply_)}", "",
            "<i>Reviewed employer. Never pay anyone to apply or to get a job.</i>",
            (f"More jobs and free resume check: @{self.bot_username}" if self.bot_username else "")]))
        try:
            self.api.send(self.channel_id, text)
            self.db.bump("channel_post")
        except Exception:                          # a channel problem must never block approvals
            self.db.bump("channel_post_failed")

    def publisher_dirty(self) -> None:
        if self.publisher:
            self.publisher.mark_dirty()

    def _is_admin(self, chat_id: int) -> bool:
        return self.admin is not None and chat_id == self.admin

    # ------------------------------------------------------------------ entry point
    def handle_update(self, update: dict) -> None:
        if "callback_query" in update:
            cq = update["callback_query"]
            msg = cq.get("message") or {}
            chat_id = (msg.get("chat") or {}).get("id")
            if chat_id is None:
                return
            self.api.answer_callback(cq["id"])
            if not self._allow(chat_id):
                return
            ctx = {"chat_id": chat_id, "message_id": msg.get("message_id")}
            self._callback(ctx, str(cq.get("data", ""))[:64])
            return
        msg = update.get("message")
        if not msg or "text" not in msg:
            return
        chat = msg.get("chat") or {}
        if chat.get("type") != "private":
            return          # private chats only: groups are not supported
        chat_id = chat["id"]
        if not self._allow(chat_id):
            return
        self._text({"chat_id": chat_id, "message_id": None}, msg["text"][:4096].strip())

    # ------------------------------------------------------------------ text and commands
    def _text(self, ctx: dict, text: str) -> None:
        cid = ctx["chat_id"]
        s = self._session(cid)
        if not str(s["await"] or "").startswith(("rs:", "cl:")):
            text = text[:MAX_TEXT].strip()
        if text.startswith("/"):
            cmd, _, args = text.partition(" ")
            cmd = cmd.split("@")[0].lower()
            args = args.strip()
            if cmd != "/report":
                s["await"] = None
            s["flow"] = None
            s["rs"] = None
            self._command(ctx, s, cmd, args)
            return
        if str(s["await"] or "").startswith(("rs:", "cl:")):
            return self.rt.on_text(ctx, s, text)
        if s.get("flow"):
            return self.hr.on_text(ctx, s, text)
        if s["await"] == "report":
            self._take_report(ctx, s, text)
            return
        if str(s["await"] or "").startswith("share:"):
            return self.hr.on_share_text(ctx, s, text)
        self._search(ctx, text)

    def _command(self, ctx, s, cmd, args):
        cid = ctx["chat_id"]
        simple = {"/menu": self._home, "/help": self._help, "/quiz": self._quiz_start,
                  "/exams": self._exam_areas, "/skills": self._skill_list, "/countries": self._country_list,
                  "/portals": self._jobs, "/safety": self._safety, "/funding": self._funding, "/loan": self._funding,
                  "/privacy": self._privacy, "/pathways": self._paths}
        hrcmds = {"/profile": self.hr.cmd_profile, "/matches": self.hr.cmd_matches, "/recruiter": self.hr.cmd_recruiter,
                  "/postjob": self.hr.start_post, "/myjobs": self.hr.cmd_myjobs}
        if cmd in hrcmds:
            if cmd in ("/matches",) or self.hr.enabled() or cmd == "/profile":
                return hrcmds[cmd](ctx, s)
            return self.hr.cmd_recruiter(ctx, s)
        if cmd == "/jobs":
            return self.hr.cmd_jobs(ctx, s, args)
        if cmd == "/latest":
            return self.hr.cmd_latest(ctx, s)
        if cmd == "/resume":
            return self.rt.start_resume(ctx, s)
        if cmd == "/coverletter":
            return self.rt.start_cover(ctx, s)
        if cmd == "/suspend" and self._is_admin(cid):
            return self.hr.on_admin(ctx, f"osus:{args}")
        if cmd == "/pending" and self._is_admin(cid):
            return self.hr.cmd_pending(ctx)
        if cmd == "/start":
            self.db.bump("start")
            return self._start(ctx, args)
        if cmd in simple:
            return simple[cmd](ctx)
        if cmd in ("/exam", "/skill", "/country"):
            kind = cmd[1:]
            return self._search(ctx, args, kinds=(kind,)) if args else \
                {"exam": self._exam_areas, "skill": self._skill_list, "country": self._country_list}[kind](ctx)
        if cmd == "/cancel":
            s["flow"] = None
            s["quiz"] = None
            s["await"] = None
            s["pending"] = None
            return self._out(ctx, "Cancelled.", HOME_KB)
        if cmd == "/report":
            s["await"] = "report"
            return self._out(ctx, "Describe the suspicious listing or the wrong information. "
                                  "<b>Do not include personal details.</b> Send /cancel to stop.")
        if cmd == "/saved":
            return self._saved(ctx)
        if cmd == "/alerts":
            return self._alerts_toggle(ctx)
        if cmd == "/mydata":
            return self._mydata(ctx)
        if cmd == "/deleteme":
            return self._out(ctx, "This will erase everything stored about you: your saved items and alert choice. Continue?",
                             [[("Yes, delete everything", "del:yes"), ("No", "del:no")]])
        if cmd == "/stats" and self._is_admin(cid):
            c = self.db.counters(7)
            body = "\n".join(f"{k}: {n}" for k, n in c.items()) or "No data yet."
            return self._out(ctx, f"<b>Last 7 days</b>\n{R.h(body)}\nMembers: {self.db.member_count()}")
        if cmd == "/broadcast" and self._is_admin(cid):
            return self._broadcast(ctx, args)
        self._help(ctx)

    # ------------------------------------------------------------------ screens
    def _start(self, ctx, payload: str):
        if payload:
            kind, _, rid = payload.partition("_")
            if kind == "exam" and self.c.get("exam", rid):
                return self._show_exam(ctx, rid)
            if kind == "skill" and self.c.get("skill", rid):
                return self._show_skill(ctx, rid)
            if kind == "country" and self.c.get("country", rid):
                return self._show_country(ctx, rid)
            if kind == "career" and self.c.get("career", rid):
                return self._show_cluster(ctx, rid)
            if payload == "quiz":
                return self._quiz_start(ctx)
        self._out(ctx, WELCOME, HOME_KB)

    def _home(self, ctx):
        self._out(ctx, "<b>Main menu</b>\nChoose a topic or type what you are looking for.", HOME_KB)

    def _help(self, ctx):
        self._out(ctx, "<b>Commands</b>\n/menu · /quiz · /pathways · /exams · /skills · /countries · /jobs · "
                       "/funding · /safety · /privacy\n/latest · /jobs [words] · /resume · /coverletter · /profile · /matches · /recruiter · /postjob · /myjobs\n"
                       "/saved · /alerts · /mydata · /deleteme · /report · /cancel\n\n"
                       "You can also just type a topic, such as <i>CLAT</i>, <i>python</i> or <i>Germany</i>.", HOME_KB)

    def _hr_menu(self, ctx):
        self._out(ctx, "<b>Employers and candidates</b>\nAdults only. Employers are reviewed. Candidates stay anonymous and decide who can contact them.",
                  [[("I'm hiring (employer / recruiter)", "hr:home")], [("My candidate profile", "hr:cand")],
                   [("Jobs for me", "hr:matches"), ("Menu", "m:home")]])

    def _paths(self, ctx):
        self._out(ctx, "<b>Pathways</b>\nWhat would you like to explore?",
                  [[("After Class 10", "pw:after10"), ("After Class 12", "pw:after12")],
                   [("Homeschooling and NIOS", "pw:homeschool"), ("For parents", "pw:parents")],
                   [("Main menu", "m:home")]])

    def _exam_areas(self, ctx):
        rows = [[(a, f"ea:{i}")] for i, a in enumerate(self.areas)]
        self._out(ctx, "<b>Entrance exams and admission routes</b>\nChoose an area. JEE and NEET are not the only routes.",
                  rows + [[("Main menu", "m:home")]])

    def _exam_list(self, ctx, idx: int):
        if not 0 <= idx < len(self.areas):
            return self._exam_areas(ctx)
        area = self.areas[idx]
        rows = [[(e["name"], f"ex:{e['id']}")] for e in self.c.exams if e["area"] == area]
        self._out(ctx, f"<b>{R.h(area)}</b>", rows + [[("All areas", "m:exams"), ("Main menu", "m:home")]])

    def _show_exam(self, ctx, rid: str):
        e = self.c.get("exam", rid)
        self.db.bump("exam_view")
        text = R.exam(e, self.bot_username)
        if self.bot_username:
            text += f"\n\nShare: https://t.me/{R.h(self.bot_username)}?start=exam_{R.h(rid)}"
        rows = []
        if e.get("official_url"):
            rows.append([("Open official site", e["official_url"])])
        rows.append([("Save", f"sv:exam:{rid}"), ("Back", "m:exams"), ("Menu", "m:home")])
        self._out(ctx, text, rows)

    def _skill_list(self, ctx):
        rows = [[(s["name"], f"sk:{s['id']}")] for s in self.c.skills]
        self._out(ctx, "<b>Skills and languages</b>\nPick one for a step-by-step path with free and paid resources.",
                  rows + [[("Main menu", "m:home")]])

    def _show_skill(self, ctx, rid):
        s = self.c.get("skill", rid)
        self.db.bump("skill_view")
        self._out(ctx, R.skill(s), [[("Save", f"sv:skill:{rid}"), ("Back", "m:skills"), ("Menu", "m:home")]])

    def _country_list(self, ctx):
        rows = [[(c["name"], f"co:{c['id']}")] for c in self.c.countries]
        self._out(ctx, "<b>Study destinations</b>\nPick a country for an official-source checklist.",
                  rows + [[("Cost planning and loans", "m:funding")], [("Main menu", "m:home")]])

    def _show_country(self, ctx, rid):
        c = self.c.get("country", rid)
        self.db.bump("country_view")
        self._out(ctx, R.country(c), [[("Save", f"sv:country:{rid}"), ("Back", "m:countries"), ("Menu", "m:home")]])

    def _show_cluster(self, ctx, rid):
        c = self.c.get("career", rid)
        self._out(ctx, R.cluster(c), [[("Take the quiz", "m:quiz"), ("Menu", "m:home")]])

    def _jobs(self, ctx):
        self.db.bump("jobs_view")
        self._out(ctx, R.jobs(self.c), [[("Scam and safety guide", "m:safety"), ("Menu", "m:home")]])

    def _safety(self, ctx):
        self._out(ctx, R.safety(self.c), [[("Report a listing", "m:report"), ("Menu", "m:home")]])

    def _funding(self, ctx):
        self._out(ctx, R.funding(self.c), [[("Study destinations", "m:countries"), ("Menu", "m:home")]])

    def _privacy(self, ctx):
        self._out(ctx, R.privacy(), [[("Show my data", "m:mydata"), ("Delete my data", "m:delete")], [("Menu", "m:home")]])

    # ------------------------------------------------------------------ search
    def _search(self, ctx, query: str, kinds: tuple[str, ...] | None = None):
        scored = [(sc, r) for sc, r in self.c.search_scored(query) if not kinds or r["kind"] in kinds]
        results = [r for _, r in scored]
        self.db.bump("search")
        if not results:
            return self._out(ctx, "I could not find that. Try a name like <i>CUET</i>, <i>python</i> or <i>Japan</i>, "
                                  "or use the menu.", HOME_KB)
        # open directly when one record is a clear name match
        if len(results) == 1 or (scored[0][0] >= 10 and scored[1][0] < 10):
            return self._open(ctx, results[0])
        tag = {"exam": "Exam", "skill": "Skill", "career": "Field", "country": "Country"}
        rows = [[(f"{tag[r['kind']]}: {r['name']}", f"{PREFIX[r['kind']]}:{r['id']}")] for r in results]
        self._out(ctx, f"Results for <b>{R.h(query)}</b>:", rows + [[("Main menu", "m:home")]])

    def _open(self, ctx, rec):
        {"exam": self._show_exam, "skill": self._show_skill, "career": self._show_cluster,
         "country": self._show_country}[rec["kind"]](ctx, rec["id"])

    # ------------------------------------------------------------------ quiz
    def _quiz_start(self, ctx):
        s = self._session(ctx["chat_id"])
        s["quiz"] = None
        stages = self.c.quiz["stages"]
        rows = [[(label, f"qs:{key}")] for key, label in stages.items()]
        self._out(ctx, "<b>Explore careers</b>\n" + R.h(self.c.quiz["disclaimer"]) +
                  "\n\nI don't store your answers. Which stage are you at?", rows + [[("Main menu", "m:home")]])

    def _quiz_ask(self, ctx, s):
        qz = s["quiz"]
        qi = len(qz["answers"])
        qs = quizmod.question_set(self.c.quiz, qz["stage"])
        n = len(qs[qi]["o"])
        row = [("ABCD"[i], f"qa:{qi}:{i}") for i in range(n)]
        self._out(ctx, R.quiz_question(self.c, qz["stage"], qi), [row, [("Cancel", "m:home")]])

    def _quiz_answer(self, ctx, s, qi: int, opt: int):
        qz = s["quiz"]
        if not qz or qi != len(qz["answers"]):
            return self._out(ctx, "That quiz has expired. Start again.", [[("Start quiz", "m:quiz")]])
        qz["answers"].append(opt)
        qs = quizmod.question_set(self.c.quiz, qz["stage"])
        if len(qz["answers"]) < len(qs):
            return self._quiz_ask(ctx, s)
        totals = quizmod.score(self.c.quiz, qz["stage"], qz["answers"])
        ranked = quizmod.top_clusters(totals, 3)
        s["quiz"] = None
        self.db.bump("quiz_completed")
        rows = [[(self.c.get("career", cid)["name"], f"cl:{cid}")] for cid, _ in ranked]
        self._out(ctx, R.quiz_result(self.c, ranked), rows + [[("Main menu", "m:home")]])

    # ------------------------------------------------------------------ callbacks
    def _callback(self, ctx, data: str):
        s = self._session(ctx["chat_id"])
        kind, _, arg = data.partition(":")
        menus = {"home": self._home, "quiz": self._quiz_start, "paths": self._paths, "exams": self._exam_areas,
                 "countries": self._country_list, "skills": self._skill_list, "funding": self._funding,
                 "jobs": lambda c: self.hr.cmd_jobs(c, s), "resume": lambda c: self.rt.start_resume(c, s), "hr": self._hr_menu, "safety": self._safety, "privacy": self._privacy,
                 "saved": self._saved, "mydata": self._mydata,
                 "report": lambda c: self._command(c, s, "/report", ""),
                 "delete": lambda c: self._command(c, s, "/deleteme", "")}
        if kind == "m" and arg in menus:
            return menus[arg](ctx)
        if kind == "rs":
            return self.rt.on_cb(ctx, s, arg)
        if kind == "fc":
            return self.hr.on_choice(ctx, s, arg)
        if kind == "fs":
            return self.hr.on_skip(ctx, s, arg)
        if kind == "fx":
            s["flow"] = None
            return self._out(ctx, "Cancelled.", HOME_KB)
        if kind == "hr":
            return self.hr.on_hr(ctx, s, arg)
        if kind == "hj":
            return self.hr.on_myjob(ctx, s, arg)
        if kind == "jf":
            return self.hr.on_filter(ctx, s, arg)
        if kind == "jd":
            return self.hr.job_detail(ctx, s, arg)
        if kind == "jr":
            return self.hr.report_job(ctx, s, arg)
        if kind == "ci":
            return self.hr.start_interest(ctx, s, arg)
        if kind == "rq":
            return self.hr.on_request_reply(ctx, s, arg)
        if kind == "ad":
            return self.hr.on_admin(ctx, arg)
        if kind == "ea" and arg.isdigit():
            return self._exam_list(ctx, int(arg))
        if kind == "ex" and self.c.get("exam", arg):
            return self._show_exam(ctx, arg)
        if kind == "sk" and self.c.get("skill", arg):
            return self._show_skill(ctx, arg)
        if kind == "co" and self.c.get("country", arg):
            return self._show_country(ctx, arg)
        if kind == "cl" and self.c.get("career", arg):
            return self._show_cluster(ctx, arg)
        if kind == "pw" and arg in self.c.pathways:
            return self._out(ctx, R.pathway(self.c, arg), [[("Back", "m:paths"), ("Menu", "m:home")]])
        if kind == "qs" and arg in self.c.quiz["stages"]:
            s["quiz"] = {"stage": arg, "answers": []}
            return self._quiz_ask(ctx, s)
        if kind == "qa":
            parts = arg.split(":")
            if len(parts) == 2 and all(p.isdigit() for p in parts):
                return self._quiz_answer(ctx, s, int(parts[0]), int(parts[1]))
        if kind == "sv":
            k, _, rid = arg.partition(":")
            if self.c.get(k, rid):
                return self._request_save(ctx, s, ("save", k, rid))
        if kind == "age":
            return self._age_answer(ctx, s, arg)
        if kind == "cons":
            return self._consent_answer(ctx, s, arg == "yes")
        if kind == "del":
            if arg == "yes":
                had_org = self.db.hr.org_by_chat(ctx["chat_id"]) is not None
                self.db.delete_user(ctx["chat_id"])
                if had_org:
                    self.publisher_dirty()
                return self._out(ctx, "Done. Everything stored about you has been erased.", HOME_KB)
            return self._out(ctx, "Nothing was deleted.", HOME_KB)
        if kind == "al":
            if arg == "toggle":
                return self._alerts_toggle(ctx)
            return self._alerts_set(ctx, arg == "on")
        self._home(ctx)

    # ------------------------------------------------------------------ saving, consent, alerts
    def _request_save(self, ctx, s, pending: tuple):
        cid = ctx["chat_id"]
        if self.db.is_member(cid):
            return self._do_pending(ctx, pending)
        s["pending"] = pending
        if s["band"] == "minor":
            return self._out(ctx, "Saving is switched off for users under 18. You can still read everything. "
                                  "A parent or guardian can use saving and alerts on their own account.", HOME_KB)
        if s["band"] == "adult":
            return self._ask_consent(ctx)
        self._out(ctx, "To save items or get alerts I need to store your chat ID. This is only for adults. "
                       "Are you 18 or older, or a parent or guardian?",
                  [[("Yes", "age:adult"), ("No, I'm under 18", "age:minor")]])

    def _age_answer(self, ctx, s, arg: str):
        s["band"] = "minor" if arg == "minor" else "adult"
        if s["band"] == "minor":
            s["pending"] = None
            return self._out(ctx, "Thanks. Saving and alerts stay off for you, and I store nothing. "
                                  "Everything else works as normal.", HOME_KB)
        self._ask_consent(ctx)

    def _ask_consent(self, ctx):
        self._out(ctx, "If you agree, I will store your Telegram chat ID, the items you save and your alert choice. "
                       "I use them only to show your list and send alerts you ask for. See /mydata and /deleteme "
                       "any time. Do you agree?", [[("I agree", "cons:yes"), ("No thanks", "cons:no")]])

    def _consent_answer(self, ctx, s, yes: bool):
        if not yes:
            s["pending"] = None
            return self._out(ctx, "No problem. Nothing is stored.", HOME_KB)
        if s["band"] != "adult":
            return self._out(ctx, "Please confirm your age first.", [[("Start again", "m:saved")]])
        self.db.add_member(ctx["chat_id"])
        pending, s["pending"] = s["pending"], None
        if pending:
            return self._do_pending(ctx, pending)
        self._out(ctx, "Saved your choice. You can use /saved and /alerts now.", HOME_KB)

    def _do_pending(self, ctx, pending: tuple):
        if pending[0] == "save":
            ok = self.db.save_item(ctx["chat_id"], pending[1], pending[2])
            msg = "Saved. See it with /saved." if ok else "Your saved list is full. Delete some data with /deleteme."
            return self._out(ctx, msg, HOME_KB)
        if pending[0] == "alerts":
            return self._alerts_set(ctx, True)
        if pending[0] == "cmd":
            return self._command(ctx, self._session(ctx["chat_id"]), pending[1], "")
        return self._saved(ctx)

    def _saved(self, ctx):
        cid = ctx["chat_id"]
        if not self.db.is_member(cid):
            return self._request_save(ctx, self._session(cid), ("none",))
        items = self.db.saved_items(cid)
        rows = []
        for kind, rid in items:
            rec = self.c.get(kind, rid)
            if rec:
                rows.append([(rec["name"], f"{PREFIX[kind]}:{rid}")])
        text = "<b>Your saved items</b>" if rows else "You have not saved anything yet."
        self._out(ctx, text, rows + [[("Alerts on/off", "al:toggle"), ("Menu", "m:home")]])

    def _alerts_toggle(self, ctx):
        cid = ctx["chat_id"]
        if not self.db.is_member(cid):
            return self._request_save(ctx, self._session(cid), ("alerts",))
        self._out(ctx, "Exam and deadline alerts are sent only when an admin publishes one, and only if you opt in. "
                       "Turn them on?", [[("Turn on", "al:on"), ("Turn off", "al:off")]])

    def _alerts_set(self, ctx, on: bool):
        cid = ctx["chat_id"]
        if not self.db.is_member(cid):
            return self._request_save(ctx, self._session(cid), ("alerts",))
        self.db.set_alerts(cid, on)
        self._out(ctx, "Alerts are on." if on else "Alerts are off.", HOME_KB)

    def _mydata(self, ctx):
        d = self.db.export_user(ctx["chat_id"])
        if not d["subscribed"]:
            body = "Nothing. You have not opted in to saving or alerts."
        else:
            items = ", ".join(f"{i['type']}:{i['id']}" for i in d["saved_items"]) or "none"
            body = f"Opted in: yes\nAlerts: {'on' if d['alerts'] else 'off'}\nSaved items: {R.h(items)}"
        self._out(ctx, f"<b>What is stored about you</b>\n{body}",
                  [[("Delete my data", "m:delete"), ("Menu", "m:home")]])

    # ------------------------------------------------------------------ reports and admin
    def _take_report(self, ctx, s, text: str):
        day = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        key = (ctx["chat_id"], day)
        if self._reports_today.get(key, 0) >= REPORTS_PER_DAY:
            s["await"] = None
            return self._out(ctx, "You have reached today's report limit. Please try again tomorrow.", HOME_KB)
        self._reports_today[key] = self._reports_today.get(key, 0) + 1
        text = (s.pop("report_ctx", "") + text)
        rid = self.db.add_report(text[:MAX_REPORT])
        s["await"] = None
        self.db.bump("report")
        if self.admin is not None:
            try:
                self.api.send(self.admin, f"<b>Report #{rid}</b>\n{R.h(text[:MAX_REPORT])}")
            except TelegramError:
                pass
        self._out(ctx, "Thank you. Your report was recorded without your Telegram ID.", HOME_KB)

    def _broadcast(self, ctx, text: str):
        if not text:
            return self._out(ctx, "Usage: /broadcast your message")
        sent = failed = 0
        for chat_id in self.db.alert_recipients():
            try:
                self.api.send(chat_id, R.h(text) + "\n\n<i>Send /alerts to turn these off.</i>")
                sent += 1
            except TelegramError:
                failed += 1
            self.sleep(0.05)
        self._out(ctx, f"Broadcast finished. Sent: {sent}. Failed: {failed}.")
