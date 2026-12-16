"""Employer, recruiter, candidate and job-browsing flows for the Telegram bot.

Design rules (see docs/THREAT_MODEL.md):
  * Adults only. Every flow needs the same age + consent step as saving items.
  * Employers are manually approved by the admin before they can post or search.
  * Every job is screened for fee scams and approved by the admin before it is public.
  * Recruiters see anonymous candidate cards only. A candidate decides whether to respond,
    and what (if anything) to share. Candidates can block a recruiter.
  * Nothing is auto-rejected by a score. Scores only order suggestions and always show reasons.
"""
from __future__ import annotations

from core import jobs as J
from core.jobs import clean, label
from bot import render as R
from bot.hrdb import MAX_ACTIVE_JOBS_PER_ORG
from bot.tg import TelegramError

CANCEL_ROW = [("Cancel", "fx")]


def _cat_opts(_ctx=None):
    return [(c["id"], c["name"]) for c in J.TAX["categories"]]


def _with_any(kind):
    return lambda _ctx=None: [("any", "Any")] + [tuple(x) for x in J.OPTS[kind]]


def _opts(kind):
    return lambda _ctx=None: [tuple(x) for x in J.OPTS[kind]]


# ----------------------------------------------------------------------------- validators
def v_text(maxlen, minlen=1, scan=False):
    def check(text, data):
        t = clean(text, maxlen + 1)
        if len(t) < minlen:
            return None, "That looks too short. Please try again."
        if len(t) > maxlen:
            return None, f"Please keep it under {maxlen} characters."
        if scan:
            b = J.scan(t)["block"]
            if b:
                return None, "This text cannot be accepted because it " + "; ".join(b) + ". Genuine jobs never charge candidates."
        return t, None
    return check


def v_skills(text, data):
    items = [clean(x, 30) for x in text.replace(";", ",").split(",") if clean(x, 30)]
    if not 1 <= len(items) <= 10:
        return None, "Give 1 to 10 skills separated by commas, for example: python, sql, excel."
    return items, None


def v_titles(text, data):
    items = [clean(x, 40) for x in text.split(",") if clean(x, 40)]
    if not 1 <= len(items) <= 4:
        return None, "Give 1 to 4 job titles separated by commas."
    return items, None


def v_url(text, data):
    t = clean(text, 300)
    return (t, None) if J.valid_https_url(t) else (None, "Please send a full https:// web address.")


def v_email(text, data):
    t = clean(text, 120)
    return (t, None) if J.valid_email(t) else (None, "Please send a valid email address.")


def v_apply(text, data):
    t = clean(text, 300)
    if not (J.valid_https_url(t) or J.valid_email(t)):
        return None, "Send the official application link (https://...) or an email address."
    return t, None


def v_salary(text, data):
    s = J.parse_salary(text)
    return (s, None) if s else (None, "Use the form 400000-600000 INR year (or month). Tap Skip to leave it out.")


FORMS = {
    "cand": [
        {"key": "titles", "kind": "text", "prompt": "Which job titles are you looking for? Up to 4, separated by commas. Example: <i>Data Analyst, Business Analyst</i>", "validate": v_titles},
        {"key": "category", "kind": "choice", "prompt": "Which field fits best?", "options": _cat_opts},
        {"key": "skills", "kind": "text", "prompt": "List your main skills, separated by commas. Example: <i>python, sql, excel</i>", "validate": v_skills},
        {"key": "exp_level", "kind": "choice", "prompt": "How much experience do you have?", "options": _opts("exp_levels")},
        {"key": "location", "kind": "text", "prompt": "Which city or country do you prefer? Example: <i>Pune, India</i>", "validate": v_text(60)},
        {"key": "work_mode", "kind": "choice", "prompt": "Preferred work mode?", "options": lambda c=None: [("any", "Any")] + [tuple(x) for x in J.OPTS["work_modes"]]},
        {"key": "availability", "kind": "choice", "prompt": "When could you start?", "options": _opts("availability")},
    ],
    "org": [
        {"key": "name", "kind": "text", "prompt": "<b>Employer registration.</b> What is your organisation's name?", "validate": v_text(80)},
        {"key": "website", "kind": "text", "prompt": "Official website (https://...)", "validate": v_url},
        {"key": "work_email", "kind": "text", "prompt": "Your work email at that organisation. A reviewer uses it to confirm you. It is never shown to candidates unless you contact them.", "validate": v_email},
        {"key": "role_title", "kind": "text", "prompt": "Your role there? Example: <i>HR Manager</i>", "validate": v_text(60)},
    ],
    "job": [
        {"key": "title", "kind": "text", "prompt": "<b>New job.</b> Job title?", "validate": v_text(80, 3, scan=True)},
        {"key": "category", "kind": "choice", "prompt": "Which field is it in?", "options": _cat_opts},
        {"key": "emp_type", "kind": "choice", "prompt": "Employment type?", "options": _opts("emp_types")},
        {"key": "work_mode", "kind": "choice", "prompt": "Work mode?", "options": _opts("work_modes")},
        {"key": "location", "kind": "text", "prompt": "Location. Example: <i>Pune, India</i> or <i>Remote, India</i>", "validate": v_text(80)},
        {"key": "exp_level", "kind": "choice", "prompt": "Experience level?", "options": _opts("exp_levels")},
        {"key": "skills", "kind": "text", "prompt": "Key skills, separated by commas (max 10).", "validate": v_skills},
        {"key": "salary", "kind": "optional", "prompt": "Pay range? Showing it gets more applicants. Example: <i>400000-600000 INR year</i>", "validate": v_salary},
        {"key": "intl", "kind": "choice", "prompt": "Who can apply?", "options": _opts("intl")},
        {"key": "support", "kind": "choice", "prompt": "Any visa or relocation support?", "options": _opts("support"),
         "when": lambda d: d.get("intl") != "india_only"},
        {"key": "apply", "kind": "text", "prompt": "How should candidates apply? Send your official application link (https://...) or an email address. It will be public.", "validate": v_apply},
        {"key": "description", "kind": "text", "prompt": "Short description (up to 600 characters): what the person will do and what you need.", "validate": v_text(600, 20, scan=True)},
        {"key": "confirm", "kind": "choice", "prompt": "<b>Declaration.</b> This job charges candidates <b>no fee of any kind</b> (no registration, training, deposit or kit), and the details are accurate.",
         "options": lambda c=None: [("yes", "I confirm")]},
    ],
    "search": [
        {"key": "q", "kind": "optional", "prompt": "<b>Find candidates.</b> Job title or skills to look for? Example: <i>python sql</i>", "validate": v_text(60)},
        {"key": "exp_level", "kind": "choice", "prompt": "Experience level?", "options": _with_any("exp_levels")},
        {"key": "location", "kind": "optional", "prompt": "Location? Example: <i>Pune</i>", "validate": v_text(60)},
        {"key": "availability", "kind": "choice", "prompt": "Availability?", "options": _with_any("availability")},
    ],
    "interest": [
        {"key": "job_id", "kind": "choice", "prompt": "Which job is this about?", "options": "dynamic_jobs"},
        {"key": "message", "kind": "text", "prompt": "Write a short, honest message (up to 300 characters). Say who you are and why you are reaching out. Do not ask for money, documents or personal IDs.", "validate": v_text(300, 10, scan=True)},
    ],
}


class HR:
    def __init__(self, bot):
        self.b = bot

    # ---------------------------------------------------------------- helpers
    @property
    def db(self):
        return self.b.db

    @property
    def store(self):
        return self.b.db.hr

    def out(self, ctx, text, rows=None):
        self.b._out(ctx, text, rows)

    def enabled(self) -> bool:
        return self.b.admin is not None

    def need_member(self, ctx, s, cmd: str) -> bool:
        """True if the user may continue. Otherwise starts the age + consent flow and returns False."""
        if self.db.is_member(ctx["chat_id"]):
            return True
        self.b._request_save(ctx, s, ("cmd", cmd))
        return False

    def public_jobs(self) -> list[dict]:
        rows = self.store.public_jobs()
        ingested = [j for j in self.b.c.jobs if j.get("status") in ("link_checked", "employer_confirmed")]
        return [J.normalise_public(j) for j in rows + ingested]

    # ---------------------------------------------------------------- form engine
    def start_form(self, ctx, s, name: str, extra: dict | None = None):
        s["flow"] = {"name": name, "i": 0, "data": {}, "extra": extra or {}}
        s["await"] = None
        self.ask(ctx, s)

    def _step(self, s):
        fl = s["flow"]
        steps = FORMS[fl["name"]]
        while fl["i"] < len(steps) and steps[fl["i"]].get("when") and not steps[fl["i"]]["when"](fl["data"]):
            fl["i"] += 1
        return steps[fl["i"]] if fl["i"] < len(steps) else None

    def _options(self, ctx, s, step):
        o = step["options"]
        if o == "dynamic_jobs":
            org = self.store.org_by_chat(ctx["chat_id"])
            js = self.store.jobs_of_org(org["id"], ("approved",)) if org else []
            return [("0", "No specific job")] + [(str(j["id"]), j["title"][:40]) for j in js[:8]]
        return o(ctx)

    def ask(self, ctx, s, error: str | None = None):
        step = self._step(s)
        if step is None:
            return self.finish(ctx, s)
        fl = s["flow"]
        text = (f"<i>{R.h(error)}</i>\n\n" if error else "") + step["prompt"]
        rows = []
        if step["kind"] == "choice":
            opts = self._options(ctx, s, step)
            fl["opts"] = opts
            btns = [(lab, f"fc:{fl['i']}:{k}") for k, (_, lab) in enumerate(opts)]
            rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
        elif step["kind"] == "optional":
            rows = [[("Skip", f"fs:{fl['i']}")]]
        rows.append(CANCEL_ROW)
        self.out(ctx, f"{text}\n\n<i>Step {fl['i'] + 1} of {len(FORMS[fl['name']])}</i>", rows)

    def on_choice(self, ctx, s, arg: str):
        fl = s.get("flow")
        parts = arg.split(":")
        if not fl or len(parts) != 2 or not all(p.isdigit() for p in parts) or int(parts[0]) != fl["i"]:
            return self.b._out(ctx, "That form has expired. Start again from the menu.", None)
        step, opts = FORMS[fl["name"]][fl["i"]], fl.get("opts", [])
        k = int(parts[1])
        if step["kind"] != "choice" or not 0 <= k < len(opts):
            return
        fl["data"][step["key"]] = opts[k][0]
        fl["i"] += 1
        self.ask(ctx, s)

    def on_skip(self, ctx, s, arg: str):
        fl = s.get("flow")
        if not fl or not arg.isdigit() or int(arg) != fl["i"]:
            return
        step = FORMS[fl["name"]][fl["i"]]
        if step["kind"] == "optional":
            fl["data"][step["key"]] = None
            fl["i"] += 1
            self.ask(ctx, s)

    def on_text(self, ctx, s, text: str):
        fl = s["flow"]
        step = self._step(s)
        if step is None or step["kind"] == "choice":
            return self.ask(ctx, s, "Please use the buttons.")
        value, err = step["validate"](text, fl["data"])
        if err:
            return self.ask(ctx, s, err)
        fl["data"][step["key"]] = value
        fl["i"] += 1
        self.ask(ctx, s)

    def cancel(self, ctx, s):
        s["flow"] = None

    def finish(self, ctx, s):
        fl, s["flow"] = s["flow"], None
        {"cand": self._done_cand, "org": self._done_org, "job": self._done_job,
         "search": self._done_search, "interest": self._done_interest}[fl["name"]](ctx, s, fl["data"], fl["extra"])

    # ---------------------------------------------------------------- candidate profile
    def cmd_profile(self, ctx, s):
        if not self.need_member(ctx, s, "/profile"):
            return
        c = self.store.cand(ctx["chat_id"])
        if not c:
            return self.out(ctx, "<b>Create a candidate profile</b>\nIt has no name, phone, email or resume: only the job titles you want, "
                                 "skills, experience level, city and availability. It stays private until you choose to make it "
                                 "discoverable to employers who have been reviewed. Recruiters never see who you are. They can only send a request, "
                                 "and you decide whether to reply.", [[("Create profile", "hr:cand"), ("Cancel", "m:home")]])
        self._show_profile(ctx, c)

    def _show_profile(self, ctx, c):
        txt = (f"<b>Your profile</b> (code {R.h(c['code'])})\nTitles: {R.h(', '.join(c['titles']))}\nField: {R.h(label('category', c['category']))}\n"
               f"Skills: {R.h(', '.join(c['skills']))}\nExperience: {R.h(label('exp_levels', c['exp_level']))}\nLocation: {R.h(c['location'])}\n"
               f"Work mode: {R.h(label('work_modes', c['work_mode']) if c['work_mode'] != 'any' else 'Any')}\nAvailability: {R.h(label('availability', c['availability']))}\n\n"
               f"<b>Visible to reviewed employers:</b> {'YES' if c['discoverable'] else 'no'}")
        toggle = ("Hide my profile", "hr:hide") if c["discoverable"] else ("Make me discoverable", "hr:show")
        self.out(ctx, txt, [[toggle], [("Edit profile", "hr:cand"), ("Jobs for me", "hr:matches")], [("Delete profile", "hr:delprof"), ("Menu", "m:home")]])

    def _done_cand(self, ctx, s, d, extra):
        self.store.cand_upsert(ctx["chat_id"], d)
        self.out(ctx, "Profile saved. It is <b>not visible</b> to anyone yet.\n\nIf you want reviewed employers to find you, you can turn "
                      "discoverability on. They will see only your code, titles, skills, level, city and availability.",
                 [[("Make me discoverable", "hr:show"), ("Jobs for me", "hr:matches")], [("Not now", "m:home")]])

    def cmd_matches(self, ctx, s):
        c = self.store.cand(ctx["chat_id"])
        if not c:
            return self.out(ctx, "Create a profile first.", [[("Create profile", "hr:cand")]])
        scored = []
        for j in self.public_jobs():
            sc, why = J.match_score(j, c)
            if sc >= 3:
                scored.append((sc, j, why))
        scored.sort(key=lambda x: -x[0])
        top = scored[:5]
        if not top:
            return self.out(ctx, "No listings match yet. New jobs are added often. Try /jobs to browse everything.", [[("Browse jobs", "jf:go")]])
        s["jres"] = [j for _, j, _ in top]
        lines = ["<b>Suggestions for you</b>", "These are ordered by fit, with reasons. They are suggestions only: you decide.", ""]
        for n, (_, j, why) in enumerate(top, 1):
            lines.append(f"{n}. <b>{R.h(j['title'])}</b>, {R.h(j['company'])}\n   {R.h('; '.join(why))}")
        rows = [[(f"{n}. {j['title'][:30]}", f"jd:{n - 1}")] for n, (_, j, _) in enumerate(top, 1)]
        self.out(ctx, "\n".join(lines), rows + [[("Menu", "m:home")]])

    # ---------------------------------------------------------------- recruiter: registration
    def cmd_recruiter(self, ctx, s):
        if not self.enabled():
            return self.out(ctx, "Employer features are not enabled on this service yet.", [[("Menu", "m:home")]])
        if not self.need_member(ctx, s, "/recruiter"):
            return
        o = self.store.org_by_chat(ctx["chat_id"])
        if not o:
            return self.out(ctx, "<b>For employers and recruiters</b>\nPost jobs and find candidates who chose to be discoverable.\n"
                                 "• Every employer is reviewed by a person before posting.\n• Every job is reviewed before it goes public.\n"
                                 "• Jobs must never charge candidates a fee.\n• Candidates are anonymous until they choose to reply.\n\nIt is free.",
                            [[("Register my organisation", "hr:org"), ("Cancel", "m:home")]])
        st = o["status"]
        if st == "pending":
            return self.out(ctx, f"<b>{R.h(o['name'])}</b>: your registration is being reviewed. You will get a message here when it is decided.", [[("Menu", "m:home")]])
        if st in ("rejected", "suspended"):
            return self.out(ctx, f"Your employer account is <b>{st}</b>. Contact the platform operator if you think this is a mistake.", [[("Menu", "m:home")]])
        self.out(ctx, f"<b>{R.h(o['name'])}</b> (verified employer)", [[("Post a job", "hr:post"), ("My jobs", "hr:jobs")],
                                                                      [("Find candidates", "hr:find"), ("My requests", "hr:reqs")], [("Menu", "m:home")]])

    def _approved_org(self, ctx, s):
        o = self.store.org_by_chat(ctx["chat_id"])
        if not self.enabled() or not o or o["status"] != "approved":
            self.cmd_recruiter(ctx, s)
            return None
        return o

    def _done_org(self, ctx, s, d, extra):
        dm = J.domain_matches(d["work_email"], d["website"]) and J.email_domain(d["work_email"]) not in J.FREE_MAIL
        oid = self.store.org_create(ctx["chat_id"], d["name"], d["website"], d["work_email"], d["role_title"], dm, int(self.b.clock()))
        self.db.bump("org_registered")
        flags = []
        if J.email_domain(d["work_email"]) in J.FREE_MAIL:
            flags.append("FREE-MAIL address")
        elif not dm:
            flags.append("email domain does not match website")
        note = ("\nFlags: " + ", ".join(flags)) if flags else "\nEmail domain matches website."
        self._notify_admin(f"<b>Employer #{oid} awaiting review</b>\n{R.h(d['name'])}\n{R.h(d['website'])}\n{R.h(d['work_email'])}\n"
                           f"{R.h(d['role_title'])}{note}\nCheck the website and confirm the contact before approving.",
                           [[("Approve", f"ad:ook:{oid}"), ("Reject", f"ad:ono:{oid}")]])
        self.out(ctx, "Thanks. Your registration was sent for review. This usually involves checking your website and contacting you at your work email.", [[("Menu", "m:home")]])

    # ---------------------------------------------------------------- recruiter: jobs
    def cmd_myjobs(self, ctx, s):
        o = self._approved_org(ctx, s)
        if not o:
            return
        js = self.store.jobs_of_org(o["id"])
        if not js:
            return self.out(ctx, "You have no active jobs.", [[("Post a job", "hr:post"), ("Back", "hr:home")]])
        rows = []
        lines = ["<b>Your jobs</b>"]
        for j in js:
            lines.append(f"#{j['id']} {R.h(j['title'])}: {j['status']}")
            rows.append([(f"Close #{j['id']}", f"hj:c:{j['id']}")] + ([(f"Renew #{j['id']}", f"hj:r:{j['id']}")] if j["status"] == "approved" else []))
        self.out(ctx, "\n".join(lines), rows + [[("Back", "hr:home")]])

    def on_myjob(self, ctx, s, arg: str):
        o = self._approved_org(ctx, s)
        act, _, jid = arg.partition(":")
        if not o or not jid.isdigit():
            return
        if act == "c":
            self.store.job_close(int(jid), o["id"])
        elif act == "r":
            self.store.job_renew(int(jid), o["id"], int(self.b.clock()))
        self.b.publisher_dirty()
        self.cmd_myjobs(ctx, s)

    def start_post(self, ctx, s):
        o = self._approved_org(ctx, s)
        if not o:
            return
        if self.store.active_job_count(o["id"]) >= MAX_ACTIVE_JOBS_PER_ORG:
            return self.out(ctx, f"You have {MAX_ACTIVE_JOBS_PER_ORG} active jobs. Close one first.", [[("My jobs", "hr:jobs")]])
        self.start_form(ctx, s, "job")

    def _done_job(self, ctx, s, d, extra):
        o = self._approved_org(ctx, s)
        if not o:
            return
        text = " ".join([d["title"], d["description"], d["apply"], " ".join(d["skills"])])
        sc = J.scan(text)
        if sc["block"]:
            return self.out(ctx, "This job was not accepted: it " + "; ".join(sc["block"]) + ".", [[("Menu", "m:home")]])
        flags = list(sc["flag"])
        if "@" in d["apply"] and J.email_domain(d["apply"]) in J.FREE_MAIL:
            flags.append("apply email is a free-mail address")
        if "@" in d["apply"] and not J.domain_matches(d["apply"], o["website"]):
            flags.append("apply email domain differs from employer website")
        if J.valid_https_url(d["apply"]) and J.host_of(d["apply"]) != J.host_of(o["website"]) and not J.host_of(d["apply"]).endswith("." + J.host_of(o["website"])):
            flags.append("apply link is on a different domain")
        d["role"] = J.canonical_title(d["title"], d["category"]) or ""
        d["flags"] = flags
        d["support"] = d.get("support", "none")
        jid = self.store.job_create(o["id"], d, int(self.b.clock()))
        self.db.bump("job_submitted")
        self._notify_admin(self._job_summary(jid, o["name"], d, flags), [[("Approve", f"ad:jok:{jid}"), ("Reject", f"ad:jno:{jid}")]])
        self.out(ctx, f"Submitted for review (job #{jid}). It goes live after approval and stays up for 30 days. You can close or renew it any time.",
                 [[("My jobs", "hr:jobs"), ("Post another", "hr:post")]])

    def _job_summary(self, jid, org_name, d, flags):
        return (f"<b>Job #{jid} awaiting review</b>\nOrg: {R.h(org_name)}\n<b>{R.h(d['title'])}</b> ({R.h(label('category', d['category']))}, "
                f"{R.h(label('emp_types', d['emp_type']))}, {R.h(label('work_modes', d['work_mode']))})\n{R.h(d['location'])}\n"
                f"Pay: {R.h(J.salary_text(d.get('salary')))}\nApply: {R.h(d['apply'])}\n{R.h(d['description'])}\n"
                + (f"\n<b>Flags:</b> {R.h('; '.join(flags))}" if flags else "\nNo automatic flags."))

    # ---------------------------------------------------------------- recruiter: find candidates
    def start_find(self, ctx, s):
        if self._approved_org(ctx, s):
            self.start_form(ctx, s, "search")

    def _done_search(self, ctx, s, d, extra):
        o = self._approved_org(ctx, s)
        if not o:
            return
        f = {"q": d.get("q") or "", "exp_level": d["exp_level"], "location": d.get("location") or "", "availability": d["availability"]}
        res = self.store.cand_search(f, o["id"])
        self.db.bump("candidate_search")
        if not res:
            return self.out(ctx, "No discoverable candidates match right now. Try broader filters.", [[("Search again", "hr:find"), ("Back", "hr:home")]])
        lines = ["<b>Candidates who chose to be discoverable</b>", "Anonymous. You can send a request. They decide whether to respond.", ""]
        rows = []
        for c in res:
            lines.append(f"<b>{R.h(c['code'])}</b>: {R.h(', '.join(c['titles']))}\n   {R.h(label('exp_levels', c['exp_level']))} · {R.h(c['location'])} · "
                         f"{R.h(label('availability', c['availability']))}\n   Skills: {R.h(', '.join(c['skills'][:6]))}")
            rows.append([(f"Contact {c['code']}", f"ci:{c['code']}")])
        self.out(ctx, "\n".join(lines), rows + [[("Search again", "hr:find"), ("Back", "hr:home")]])

    def start_interest(self, ctx, s, code: str):
        o = self._approved_org(ctx, s)
        c = self.store.cand_by_code(code) if code.isalnum() else None
        if not o or not c or not c["discoverable"]:
            return self.out(ctx, "That candidate is not available.", [[("Back", "hr:home")]])
        ok, why = self.store.can_request(o["id"], c["chat_id"], int(self.b.clock()))
        if not ok:
            return self.out(ctx, why, [[("Back", "hr:home")]])
        self.start_form(ctx, s, "interest", {"code": code.upper()})

    def _done_interest(self, ctx, s, d, extra):
        o = self._approved_org(ctx, s)
        c = self.store.cand_by_code(extra["code"])
        if not o or not c or not c["discoverable"]:
            return self.out(ctx, "That candidate is no longer available.", [[("Back", "hr:home")]])
        ok, why = self.store.can_request(o["id"], c["chat_id"], int(self.b.clock()))
        if not ok:
            return self.out(ctx, why, [[("Back", "hr:home")]])
        jid = int(d["job_id"]) or None
        job = self.store.job(jid) if jid else None
        if job and job["org_id"] != o["id"]:
            job, jid = None, None
        rid = self.store.request_create(o["id"], c["chat_id"], jid, d["message"], int(self.b.clock()))
        self.db.bump("interest_request")
        try:
            self.b.api.send(c["chat_id"],
                            f"<b>A reviewed employer is interested in your profile</b>\n\n<b>{R.h(o['name'])}</b>\n"
                            + (f"Job: {R.h(job['title'])}\n" if job else "") + f"\n“{R.h(d['message'])}”\n\n"
                            "They do not know who you are. If you reply with interest, you will get their contact details, and you can choose to share yours.",
                            kb=self.b_kb([[("I'm interested", f"rq:y:{rid}"), ("Not now", f"rq:n:{rid}")], [("Block this employer", f"rq:b:{rid}")]]))
        except TelegramError:
            pass
        self.out(ctx, f"Request sent to candidate {R.h(c['code'])}. You will be notified if they respond.", [[("Find more", "hr:find"), ("Back", "hr:home")]])

    def b_kb(self, rows):
        from bot.app import kb
        return kb(rows)

    def on_request_reply(self, ctx, s, arg: str):
        act, _, rid = arg.partition(":")
        r = self.store.request(int(rid)) if rid.isdigit() else None
        if not r or r["cand_chat_id"] != ctx["chat_id"] or r["status"] != "pending":
            return self.out(ctx, "That request is no longer open.", [[("Menu", "m:home")]])
        o = self.store.org(r["org_id"])
        cand = self.store.cand(ctx["chat_id"])
        code = cand["code"] if cand else "?"
        if act == "n":
            self.store.request_respond(r["id"], "declined")
            self._tell(o, f"Candidate {code} is not available right now.")
            return self.out(ctx, "Okay. Nothing was shared.", [[("Menu", "m:home")]])
        if act == "b":
            self.store.request_respond(r["id"], "declined")
            self.store.block(ctx["chat_id"], r["org_id"])
            self._tell(o, f"Candidate {code} is not available right now.")
            return self.out(ctx, "Blocked. That employer cannot contact you again.", [[("Menu", "m:home")]])
        if act == "y":
            self.store.request_respond(r["id"], "interested")
            self.db.bump("interest_accepted")
            s["await"] = f"share:{r['id']}"
            self._tell(o, f"Candidate {code} is interested in your request. They have your contact details and may reach out.")
            return self.out(ctx, f"Their contact: <b>{R.h(o['name'])}</b>, {R.h(o['website'])}, {R.h(o['work_email'])}.\n\n"
                                 "Reply with a contact you are happy to share with them (for example an email), or tap Skip and contact them yourself.",
                            [[("Skip", "rq:s:0")]])
        if act == "s":
            s["await"] = None
            self.out(ctx, "Okay. You can contact them using the details above.", [[("Menu", "m:home")]])

    def on_share_text(self, ctx, s, text: str):
        rid = s["await"].split(":")[1]
        s["await"] = None
        r = self.store.request(int(rid)) if rid.isdigit() else None
        if not r or r["cand_chat_id"] != ctx["chat_id"] or r["status"] != "interested":
            return self.out(ctx, "That request is closed.", [[("Menu", "m:home")]])
        shared = clean(text, 200)
        self._tell(self.store.org(r["org_id"]), f"The candidate chose to share: {R.h(shared)}", raw_ok=True)
        self.out(ctx, "Shared with the employer. Be careful: only share what you are comfortable with, and never pay anyone.", [[("Menu", "m:home")]])

    def cmd_reqs(self, ctx, s):
        o = self._approved_org(ctx, s)
        if not o:
            return
        rows = self.db.conn.execute("SELECT id, status, created_ts FROM requests WHERE org_id=? ORDER BY id DESC LIMIT 10", (o["id"],)).fetchall()
        body = "\n".join(f"#{i}: {st}" for i, st, _ in rows) or "No requests sent yet."
        self.out(ctx, f"<b>Your requests</b>\n{R.h(body)}", [[("Back", "hr:home")]])

    def _tell(self, org, text, raw_ok=False):
        if org:
            try:
                self.b.api.send(org["chat_id"], text if raw_ok else R.h(text))
            except TelegramError:
                pass

    # ---------------------------------------------------------------- admin
    def _notify_admin(self, text, rows):
        if self.b.admin is not None:
            try:
                self.b.api.send(self.b.admin, text, self.b_kb(rows))
            except TelegramError:
                pass

    def cmd_pending(self, ctx):
        orgs, jobs = self.store.pending()
        if not orgs and not jobs:
            return self.out(ctx, "Nothing pending.")
        for o in orgs:
            self._notify_admin(f"<b>Employer #{o['id']}</b> {R.h(o['name'])}\n{R.h(o['website'])}\n{R.h(o['work_email'])}", [[("Approve", f"ad:ook:{o['id']}"), ("Reject", f"ad:ono:{o['id']}")]])
        for j in jobs:
            org = self.store.org(j["org_id"])
            self._notify_admin(self._job_summary(j["id"], org["name"] if org else "?", j, j["flags"]), [[("Approve", f"ad:jok:{j['id']}"), ("Reject", f"ad:jno:{j['id']}")]])

    def on_admin(self, ctx, arg: str):
        if not self.b._is_admin(ctx["chat_id"]):
            return
        act, _, ident = arg.partition(":")
        if not ident.isdigit():
            return
        i = int(ident)
        if act in ("ook", "ono", "osus"):
            o = self.store.org(i)
            if not o:
                return
            status = {"ook": "approved", "ono": "rejected", "osus": "suspended"}[act]
            self.store.org_set_status(i, status)
            self._tell(o, {"approved": "Your employer account was approved. Use /recruiter to post jobs and find candidates.",
                           "rejected": "Your employer registration was not approved.", "suspended": "Your employer account was suspended."}[status])
            self.b.publisher_dirty()
            return self.out(ctx, f"Employer #{i}: {status}.")
        if act in ("jok", "jno"):
            j = self.store.job(i)
            if not j:
                return
            org = self.store.org(j["org_id"])
            if act == "jok" and (not org or org["status"] != "approved"):
                return self.out(ctx, "Employer is not approved. Job left pending.")
            self.store.job_decide(i, act == "jok", int(self.b.clock()))
            self._tell(org, f"Your job “{j['title']}” was " + ("approved and is now live." if act == "jok" else "not approved. Check that it follows the rules, then post again."))
            self.b.publisher_dirty()
            if act == "jok":
                fresh = self.store.job(i)
                org2 = self.store.org(fresh["org_id"])
                self.b.announce_job(J.normalise_public({**fresh, "company": org2["name"], "status": "approved"}))
            return self.out(ctx, f"Job #{i}: {'approved' if act == 'jok' else 'rejected'}.")

    # ---------------------------------------------------------------- callbacks routed from Bot
    def on_hr(self, ctx, s, arg: str):
        c = ctx["chat_id"]
        if arg == "home":
            return self.cmd_recruiter(ctx, s)
        if arg == "cand":
            if self.need_member(ctx, s, "/profile"):
                return self.start_form(ctx, s, "cand")
            return
        if arg == "org":
            if self.enabled() and self.need_member(ctx, s, "/recruiter"):
                return self.start_form(ctx, s, "org")
            return
        if arg == "post":
            return self.start_post(ctx, s)
        if arg == "jobs":
            return self.cmd_myjobs(ctx, s)
        if arg == "find":
            return self.start_find(ctx, s)
        if arg == "reqs":
            return self.cmd_reqs(ctx, s)
        if arg == "matches":
            return self.cmd_matches(ctx, s)
        if arg in ("show", "hide"):
            if not self.store.cand(c):
                return self.cmd_profile(ctx, s)
            self.store.cand_set_discoverable(c, arg == "show")
            self.db.bump("discoverable_on" if arg == "show" else "discoverable_off")
            return self._show_profile(ctx, self.store.cand(c))
        if arg == "delprof":
            self.store.delete_all(c) if not self.store.org_by_chat(c) else None
            self.db.hr.conn.execute("DELETE FROM candidates WHERE chat_id=?", (c,)); self.db.hr.conn.commit()
            return self.out(ctx, "Your candidate profile was deleted.", [[("Menu", "m:home")]])

    # ---------------------------------------------------------------- job browsing (everyone)
    FILTERS = [("category", "Field", "category"), ("emp_type", "Type", "emp_types"), ("work_mode", "Mode", "work_modes"),
               ("exp_level", "Experience", "exp_levels"), ("intl", "Who can apply", "intl")]

    def _opts_for(self, field):
        if field == "category":
            return [(c["id"], c["name"]) for c in J.TAX["categories"]]
        kind = {f: k for f, _, k in self.FILTERS}[field]
        return [tuple(x) for x in J.OPTS[kind]]

    def cmd_jobs(self, ctx, s, args: str = ""):
        s["jf"] = J.parse_query(args) if args else s.get("jf", {})
        if args:
            return self.show_results(ctx, s)
        self.filter_screen(ctx, s)

    def filter_screen(self, ctx, s):
        f = s.setdefault("jf", {})
        desc = ", ".join(f"{lab}: {label({'category': 'category', 'emp_type': 'emp_types', 'work_mode': 'work_modes', 'exp_level': 'exp_levels', 'intl': 'intl'}[k], f[k])}"
                         for k, lab, _ in self.FILTERS if f.get(k)) or "none"
        if f.get("q"):
            desc += f"; text: {f['q']}"
        rows = [[(lab, f"jf:p:{k}")] for k, lab, _ in self.FILTERS]
        rows = [rows[i][0:1] + (rows[i + 1][0:1] if i + 1 < len(rows) else []) for i in range(0, len(rows), 2)]
        rows += [[("Show jobs", "jf:go"), ("Clear filters", "jf:clr")], [("Official portals", "jf:portals"), ("Menu", "m:home")]]
        self.out(ctx, f"<b>Browse jobs</b>\nFilters: {R.h(desc)}\n\nTip: type e.g. <i>/jobs remote python fresher</i>.", rows)

    def on_filter(self, ctx, s, arg: str):
        f = s.setdefault("jf", {})
        parts = arg.split(":")
        if parts[0] == "go":
            return self.show_results(ctx, s)
        if parts[0] == "clr":
            s["jf"] = {}
            return self.filter_screen(ctx, s)
        if parts[0] == "portals":
            return self.b._jobs(ctx)
        if parts[0] == "p" and len(parts) == 2 and parts[1] in {k for k, _, _ in self.FILTERS}:
            opts = self._opts_for(parts[1])
            rows = [[(lab, f"jf:s:{parts[1]}:{k}")] for k, (_, lab) in enumerate(opts)]
            return self.out(ctx, "Choose:", rows + [[("Any", f"jf:s:{parts[1]}:x"), ("Back", "jf:b")]])
        if parts[0] == "s" and len(parts) == 3 and parts[1] in {k for k, _, _ in self.FILTERS}:
            if parts[2] == "x":
                f.pop(parts[1], None)
            elif parts[2].isdigit() and int(parts[2]) < len(self._opts_for(parts[1])):
                f[parts[1]] = self._opts_for(parts[1])[int(parts[2])][0]
            return self.filter_screen(ctx, s)
        if parts[0] == "b":
            return self.filter_screen(ctx, s)

    def cmd_latest(self, ctx, s):
        """Newest openings first, with the apply link or email shown right in the list."""
        self.store.expire_old(int(self.b.clock()))
        today = _today(self.b.clock)
        jobs = J.filter_jobs(self.public_jobs(), {}, today)
        jobs.sort(key=lambda j: (j.get("posted") or "", j["id"]), reverse=True)
        jobs = jobs[:10]
        self.db.bump("job_latest")
        if not jobs:
            return self.out(ctx, "No openings are listed yet. Check the official portals with /portals, or come back soon.",
                            [[("Official portals", "m:jobs"), ("Menu", "m:home")]])
        lines = ["<b>Latest openings</b>"]
        for j in jobs:
            lines.append(f"\n<b>{R.h(j['title'])}</b>, {R.h(j['company'])}" + (f" ({R.h(j['location'])})" if j["location"] else "")
                         + f"\nApply: {R.h(j['apply'])}")
        lines.append("\n<i>Never pay anyone to apply or to get a job.</i>")
        sp, rows = self.b.sponsor_line("bot_latest")
        self.out(ctx, "\n".join(lines) + sp, rows + [[("Filter jobs", "m:jobs"), ("Menu", "m:home")]])

    def show_results(self, ctx, s):
        self.store.expire_old(int(self.b.clock()))
        today = _today(self.b.clock)
        res = J.filter_jobs(self.public_jobs(), s.get("jf", {}), today)[:8]
        self.db.bump("job_browse")
        s["jres"] = res
        if not res:
            return self.out(ctx, "No jobs match these filters yet. Try fewer filters, or check the official portals.",
                            [[("Change filters", "jf:b"), ("Official portals", "jf:portals")]])
        lines = [f"<b>{len(res)} job(s)</b>"]
        rows = []
        for n, j in enumerate(res):
            lines.append(f"{n + 1}. <b>{R.h(j['title'])}</b>, {R.h(j['company'])}" + (f" ({R.h(j['location'])})" if j["location"] else ""))
            rows.append([(f"{n + 1}. {j['title'][:34]}", f"jd:{n}")])
        sp, srows = self.b.sponsor_line("bot_jobs")
        self.out(ctx, "\n".join(lines) + sp, rows + srows + [[("Change filters", "jf:b"), ("Menu", "m:home")]])

    def job_detail(self, ctx, s, arg: str):
        res = s.get("jres") or []
        if not arg.isdigit() or int(arg) >= len(res):
            return self.out(ctx, "That list has expired.", [[("Browse jobs", "jf:b")]])
        j = res[int(arg)]
        lines = [f"<b>{R.h(j['title'])}</b>", f"{R.h(j['company'])}" + (" (reviewed employer)" if j["verified_org"] else ""),
                 R.h(" · ".join(x for x in [j["location"], label("emp_types", j["emp_type"]), label("work_modes", j["work_mode"]),
                                           label("exp_levels", j["exp_level"])] if x)), ""]
        if j["salary"]:
            lines.append(f"<b>Pay:</b> {R.h(J.salary_text(j['salary']))}")
        if j["skills"]:
            lines.append(f"<b>Skills:</b> {R.h(', '.join(j['skills']))}")
        if j["intl"]:
            lines.append(f"<b>Who can apply:</b> {R.h(label('intl', j['intl']))}. Support: {R.h(label('support', j['support']))}")
        if j["description"]:
            lines += ["", R.h(j["description"])]
        lines += ["", f"<i>Source: {R.h(j['source'])}. Posted {R.h(j['posted'])}.</i>"]
        rows = []
        if J.valid_https_url(j["apply"]):
            rows.append([("Apply on the official page", j["apply"])])
        else:
            lines.append(f"<b>Apply by email:</b> {R.h(j['apply'])}")
        lines.append("\nNever pay anyone to apply or to get a job. Genuine employers do not charge candidates.")
        rows.append([("Report this listing", f"jr:{arg}"), ("Back", "jf:go")])
        self.out(ctx, "\n".join(lines), rows)

    def report_job(self, ctx, s, arg: str):
        res = s.get("jres") or []
        if arg.isdigit() and int(arg) < len(res):
            s["await"] = "report"
            s["report_ctx"] = f"[job {res[int(arg)]['id']}] "
            self.out(ctx, "What is wrong with this listing? Do not include personal details. Send /cancel to stop.")


def _today(clock) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(clock(), timezone.utc).date().isoformat()
