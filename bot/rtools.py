"""Resume checker, bullet fixer and cover-letter maker for the Telegram bot.

Privacy: the text lives only in this process's memory for the chat session (max 2 hours) and is
wiped on finish, /cancel or the wipe button. It is never written to the database or logs.
Only anonymous counters are bumped.
"""
from __future__ import annotations

from core import resume as RS
from bot import render as R

MAX_RESUME = 12000
MAX_JD = 3500
CL_STEPS = [("role", "Which <b>job title</b> are you applying for? (example: Trainee Mechanical Engineer)"),
            ("company", "Which <b>company</b>?"),
            ("skills", "List up to 4 <b>skills</b> that fit this job, separated by commas. Only real ones."),
            ("achievement", "Write <b>one sentence</b> about a project, internship or result that proves those skills. "
                            "Add a real number if you have one. Or send - to skip."),
            ("why", "Optional: <b>one sentence</b> on why you like this company or role. Or send - to skip."),
            ("name", "Last one: the <b>name</b> to sign with. (It is only used in this letter and is not stored.)")]
INTRO = ("<b>Resume checker</b>\n"
         "Paste your resume as <b>text</b> (copy from your file). You can send it in 1 to 3 messages, then tap <b>Done</b>.\n\n"
         "Before you paste: you may remove your phone number, address and ID numbers. They are not needed for this check.\n"
         "I do not save your resume. It stays in memory only for this chat, and you can wipe it any time. "
         "This is a checklist, not AI, and it cannot promise any result with employers. Send /cancel to stop.")


def _kb_done():
    return [[("Done, check it", "rs:done")], [("Cancel", "rs:x")]]


class ResumeTools:
    def __init__(self, bot):
        self.b = bot

    def out(self, ctx, text, rows=None):
        self.b._out(ctx, text, rows)

    # ---------------------------------------------------------------- entry points
    def start_resume(self, ctx, s):
        s["rs"] = {"parts": [], "len": 0, "text": "", "cl": {}}
        s["await"] = "rs:collect"
        self.out(ctx, INTRO, [[("Cancel", "rs:x")]])

    def start_cover(self, ctx, s):
        rs = s.get("rs") or {"parts": [], "len": 0, "text": "", "cl": {}}
        rs["cl"] = {}
        s["rs"] = rs
        s["await"] = None
        self.out(ctx, "<b>Cover letter maker</b>\nI fill a simple template with what you tell me. I never invent facts, "
                      "and you should edit the final letter in your own words.\n\nAre you a fresher or experienced?",
                 [[("Fresher / student", "rs:lvf"), ("Experienced", "rs:lvx")], [("Cancel", "rs:x")]])

    def wipe(self, s):
        s["rs"] = None
        if str(s.get("await") or "").startswith(("rs:", "cl:")):
            s["await"] = None

    # ---------------------------------------------------------------- text input
    def on_text(self, ctx, s, text: str):
        st = str(s["await"])
        rs = s.get("rs")
        if rs is None:
            s["await"] = None
            return self.start_resume(ctx, s)
        if st == "rs:collect":
            room = MAX_RESUME - rs["len"]
            part = text[:room]
            rs["parts"].append(part)
            rs["len"] += len(part)
            n = len(RS._words(" ".join(rs["parts"])))
            note = "\nThat is the maximum I can take." if rs["len"] >= MAX_RESUME else ""
            return self.out(ctx, f"Got it ({n} words so far).{note} Send more, or tap Done.", _kb_done())
        if st == "rs:jd":
            s["await"] = None
            return self.report(ctx, s, jd=text[:MAX_JD])
        if st.startswith("cl:"):
            return self.cover_step(ctx, s, st[3:], text)
        s["await"] = None

    # ---------------------------------------------------------------- callbacks
    def on_cb(self, ctx, s, arg: str):
        rs = s.get("rs")
        if arg == "x":
            self.wipe(s)
            return self.out(ctx, "Cancelled. Nothing was saved.", [[("Main menu", "m:home")]])
        if arg == "wipe":
            self.wipe(s)
            return self.out(ctx, "Done. Your resume text and letter details are wiped from memory.", [[("Main menu", "m:home")]])
        if arg in ("lvf", "lvx"):
            if rs is None:
                return self.start_cover(ctx, s)
            rs["cl"] = {"level": "fresher" if arg == "lvf" else "experienced"}
            return self.cover_step(ctx, s, None, None)
        if arg == "cl":
            return self.start_cover(ctx, s)
        if rs is None:
            return self.start_resume(ctx, s)
        if arg == "done":
            rs["text"] = "\n".join(rs["parts"])
            rs["parts"], s["await"] = [], None
            if len(RS._words(rs["text"])) < 20:
                s["await"] = "rs:collect"
                return self.out(ctx, "That looks too short to check. Paste more of your resume text.", [[("Cancel", "rs:x")]])
            return self.report(ctx, s)
        if not rs.get("text"):
            return self.start_resume(ctx, s)
        if arg == "jd":
            s["await"] = "rs:jd"
            return self.out(ctx, "Paste the <b>job description</b> (one message). I will check which of its keywords your resume is missing.",
                            [[("Cancel", "rs:x")]])
        if arg == "imp":
            return self.improve(ctx, s)

    # ---------------------------------------------------------------- outputs
    def report(self, ctx, s, jd: str = ""):
        rs = s["rs"]
        a = RS.analyse(rs["text"], jd)
        self.b.db.bump("resume_check")
        lines = [f"<b>Resume check: {a['score']} / 100</b>",
                 "<i>A checklist score from simple rules. It is not what any employer's software computes.</i>", ""]
        for c in a["checks"]:
            lines.append(("OK  " if c["ok"] else "FIX ") + R.h(c["label"]))
            if not c["ok"] and c["tip"]:
                lines.append("    " + R.h(c["tip"]))
        if a["missing"]:
            lines += ["", "<b>Words in the job description not found in your resume:</b>", R.h(", ".join(a["missing"])),
                      "<i>Add one only if it is true for you.</i>"]
        rows = [[("Fix weak lines", "rs:imp"), ("Match a job description", "rs:jd")],
                [("Make a cover letter", "rs:cl")], [("Wipe my resume text", "rs:wipe"), ("Main menu", "m:home")]]
        self.out(ctx, "\n".join(lines), rows)

    def improve(self, ctx, s):
        items = RS.improve_lines(s["rs"]["text"])
        if not items:
            return self.out(ctx, "I did not find weak lines to fix. Good.", [[("Make a cover letter", "rs:cl"), ("Main menu", "m:home")]])
        parts = ["<b>Lines to improve</b>", "<i>These are starting points. Check every word is true.</i>"]
        for i, it in enumerate(items, 1):
            parts.append(f"\n<b>{i}.</b> {R.h(it['original'])}")
            if it["rewrite"]:
                parts.append("Try: " + R.h(it["rewrite"]))
            for n in it["notes"]:
                parts.append("- " + R.h(n))
        parts.append("\nGood bullet pattern: <b>action verb + what you did + how + result</b>. "
                     "Example: Reduced report time by 40% by writing a Python script.")
        self.out(ctx, "\n".join(parts), [[("Make a cover letter", "rs:cl"), ("Wipe my resume text", "rs:wipe")]])

    def cover_step(self, ctx, s, current: str | None, text: str | None):
        rs = s["rs"]
        d = rs["cl"]
        if current is not None:
            val = (text or "").strip()
            if val == "-" and current in ("achievement", "why"):
                val = ""
            if current == "skills":
                d["skills"] = [x.strip() for x in val.replace("\n", ",").split(",") if x.strip()][:4]
            elif not val and current not in ("achievement", "why"):
                return self.out(ctx, "Please type something, or send /cancel.")
            else:
                d[current] = val[:300]
        for key, question in CL_STEPS:
            if key not in d:
                s["await"] = "cl:" + key
                return self.out(ctx, question, [[("Cancel", "rs:x")]])
        s["await"] = None
        letter = RS.cover_letter(d)
        self.b.db.bump("cover_letter")
        rs["cl"] = {}
        self.out(ctx, "<b>Your cover letter draft</b>\n<i>Edit it in your own words. Fill any [brackets].</i>\n\n" + R.h(letter),
                 [[("Make another", "rs:cl"), ("Wipe details", "rs:wipe")], [("Main menu", "m:home")]])
