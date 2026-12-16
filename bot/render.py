"""Pure functions that turn content records into Telegram HTML messages.

Every dynamic string is escaped. Official links are shown as plain links, never rewritten.
"""
from __future__ import annotations

from html import escape

from core.content import Content, verified_label
from core import quiz as quizmod


def h(s) -> str:
    return escape(str(s), quote=False)


def link(name: str, url: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{h(name)}</a>'


def bullets(items) -> str:
    return "\n".join(f"• {h(i)}" for i in items)


def exam(e: dict, bot_username: str) -> str:
    lines = [f"<b>{h(e['name'])}</b>", f"<i>{h(e['area'])} · {h(e['level'])}</i>", "",
             h(e["summary"]), "", f"<b>Conducted by:</b> {h(e['owner'])}",
             f"<b>Covers:</b> {h(e['covers'])}", "", "<b>Check before applying</b>", bullets(e["check"]), ""]
    if e.get("official_url"):
        lines.append(f"<b>Official site:</b> {link(e['official_url'], e['official_url'])}")
    else:
        lines.append(f"<b>Official site:</b> {h(e.get('url_note', 'Check the official authority.'))}")
    lines += [f"<b>Dates:</b> {h(e['dates_note'])}", f"<i>{h(verified_label(e))}</i>",
              "", "Dates, eligibility and fees change every cycle. Always confirm on the official site."]
    return "\n".join(lines)


def skill(s: dict) -> str:
    lines = [f"<b>{h(s['name'])}</b>", f"<i>{h(s['category'])}</i>", "", h(s["summary"]), "",
             f"<b>Prerequisites:</b> {h(s['prerequisites'])}", f"<b>Effort:</b> {h(s['effort'])}", "",
             "<b>Learning path</b>"]
    for i, st in enumerate(s["steps"], 1):
        lines.append(f"{i}. <b>{h(st['title'])}</b>: {h(st['detail'])}")
    lines += ["", "<b>Resources</b>"]
    for r in s["resources"]:
        name = link(r["name"], r["url"]) if r.get("url") else h(r["name"])
        lines.append(f"• {name} — {h(r['cost'])} ({h(r['type'])}, {h(r['language'])}). {h(r['note'])}")
    lines += ["", "<b>Project ideas</b>", bullets(s["projects"]), "",
              f"<b>About certificates:</b> {h(s['certificate_note'])}", f"<i>{h(verified_label(s))}</i>"]
    return "\n".join(lines)


def country(c: dict) -> str:
    lines = [f"<b>Study in {h(c['name'])}</b>", "", "<b>Typical things to check</b>", bullets(c["checklist"]), "",
             f"<b>Official study portal:</b> {link(c['study_portal'], c['study_portal'])}"]
    for o in c.get("other_links", []):
        lines.append(f"• {link(o['name'], o['url'])}")
    if c.get("visa_url"):
        lines.append(f"<b>Official visa information:</b> {link(c['visa_url'], c['visa_url'])}")
    else:
        lines.append("<b>Visa:</b> use only the official embassy, consulate or immigration pages.")
    lines += ["", f"<b>Note:</b> {h(c['warning'])}", f"<i>{h(verified_label(c))}</i>", "",
              "No platform can promise admission, a visa, work rights or professional recognition."]
    return "\n".join(lines)


def cluster(c: dict) -> str:
    return "\n".join([
        f"<b>{h(c['name'])}</b>", h(c["blurb"]), "",
        "<b>Example roles</b>", bullets(c["roles"]), "",
        f"<b>A typical day:</b> {h(c['day'])}", "",
        "<b>Skills that help</b>", bullets(c["skills"]), "",
        "<b>Routes in</b>", bullets(c["routes"]), "",
        "<b>Ways to try it</b>", bullets(c["try"]), "",
        "<b>Costs to investigate</b>", bullets(c["costs"])])


def pathway(content: Content, key: str) -> str:
    p = content.pathways[key]
    if key in ("after10",):
        out = [f"<b>{h(p['title'])}</b>", h(p["intro"]), ""]
        for r in p["routes"]:
            out += [f"<b>{h(r['name'])}</b>", h(r["who"]), f"Leads to: {h(r['leads_to'])}",
                    "Check: " + h("; ".join(r["check"])), ""]
        return "\n".join(out)
    if key == "after12":
        out = [f"<b>{h(p['title'])}</b>", h(p["intro"]), ""]
        for r in p["routes"]:
            out += [f"<b>{h(r['name'])}</b>", f"e.g. {h(r['examples'])}", h(r["note"]), ""]
        out.append("See the Exams menu for entrance tests beyond JEE and NEET.")
        return "\n".join(out)
    if key == "homeschool":
        out = [f"<b>{h(p['title'])}</b>", ""] + [h(x) + "\n" for x in p["body"]]
        out += [link(l["name"], l["url"]) for l in p["official_links"]]
        return "\n".join(out)
    out = [f"<b>{h(p['title'])}</b>", "", bullets(p["points"])]
    return "\n".join(out)


def jobs(content: Content) -> str:
    out = ["<b>Jobs, internships and apprenticeships</b>", "",
           "Start with official sources. Genuine employers never charge candidates a fee.", ""]
    for p in content.portals["jobs"]:
        out.append(f"• {link(p['name'], p['url'])}: {h(p['what'])}")
    live = [j for j in content.jobs if j.get("status") in ("link_checked", "employer_confirmed")][:5]
    if live:
        out += ["", "<b>Listings from employer career pages</b>"]
        for j in live:
            out.append(f"• {link(j['title'] + ' at ' + j['company'], j['apply_url'])} "
                       f"({h(j.get('location', ''))}) — source: {h(j['source'])}, "
                       f"first seen {h(j['first_seen'])}, checked {h(j['last_checked'])}")
    else:
        out += ["", "No employer listings yet. The platform only shows listings from sources it is allowed to use."]
    out += ["", "Found a suspicious listing? Use /report."]
    return "\n".join(out)


def funding(content: Content) -> str:
    f = content.finance
    out = ["<b>Funding a degree: costs, loans and scholarships</b>", "",
           "<b>Cost items to estimate separately</b>", bullets(f["cost_items"]), "",
           "<b>Education-loan terms</b>"]
    for g in f["glossary"]:
        out.append(f"• <b>{h(g['term'])}</b>: {h(g['meaning'])}")
    out += ["", "<b>Official sources</b>"]
    out += [f"• {link(l['name'], l['url'])}: {h(l['what'])}" for l in f["links"]]
    out += ["", f"<i>{h(f['disclaimer'])}</i>"]
    return "\n".join(out)


def safety(content: Content) -> str:
    s = content.safety
    js, cs = s["job_scams"], s["child_safety"]
    return "\n".join([f"<b>{h(js['title'])}</b>", "", "<b>Red flags</b>", bullets(js["red_flags"]), "",
                      "<b>What to do</b>", bullets(js["do"]), "", h(js["report"]), "",
                      f"<b>{h(cs['title'])}</b>", bullets(cs["points"]), "", f"<i>{h(s['verification_note'])}</i>"])


def privacy() -> str:
    return "\n".join([
        "<b>Your privacy</b>", "",
        "<b>By default this bot stores nothing about you.</b> Quiz answers stay in memory only while you take the quiz, then are discarded.", "",
        "<b>If you choose Save or Alerts</b> (adults and parents only), it stores your Telegram chat ID, what you saved and your alert choice. It uses them only to show your list and send exam and deadline alerts you asked for. It never sells data and shows no ads.", "",
        "<b>Candidate profile (optional, adults):</b> job titles, skills, level, city and availability. No name, phone, email or resume. Hidden by default. If you make it discoverable, reviewed employers see only an anonymous code and can send a request. You choose whether to reply and what to share.", "",
        "<b>Resume and cover letter tools:</b> the text you paste is processed in memory for that chat only (up to 2 hours), is never saved to the database or logs, and is wiped when you finish, send /cancel or tap Wipe. Only anonymous counters (how many checks were run) are kept.", "",
        "<b>Employers (optional, adults):</b> organisation name, website, work email and role, used only for review and to contact you. Job listings you post are public once approved.", "",
        "<b>Reports</b> you send with /report are stored without your ID.", "",
        "<b>Counters:</b> anonymous totals such as how many people finished the quiz. No message text is logged.", "",
        "<b>Under 18?</b> You can use the guidance. Saving and alerts are switched off for you. Ask a parent or guardian to use them.", "",
        "<b>Your controls:</b> /mydata shows what is stored. /deleteme erases it. Telegram also processes your messages under its own privacy policy."])


def quiz_question(content: Content, stage: str, qi: int) -> str:
    qs = quizmod.question_set(content.quiz, stage)
    q = qs[qi]
    letters = "ABCD"
    opts = "\n".join(f"<b>{letters[i]}.</b> {h(o[0])}" for i, o in enumerate(q["o"]))
    return f"<b>Question {qi + 1} of {len(qs)}</b>\n\n{h(q['q'])}\n\n{opts}"


def quiz_result(content: Content, ranked: list[tuple[str, int]]) -> str:
    out = ["<b>Fields worth exploring</b>", "", h(content.quiz["disclaimer"]), ""]
    for cid, _ in ranked:
        c = content.get("career", cid)
        out += [f"<b>{h(c['name'])}</b>", h(c["blurb"]), "Example roles: " + h(", ".join(c["roles"][:4])),
                "Try: " + h(c["try"][0]), ""]
    out.append("Open any field below for routes, skills and costs. Try small experiments before deciding. "
               "For big decisions, talk to a qualified counsellor.")
    return "\n".join(out)
