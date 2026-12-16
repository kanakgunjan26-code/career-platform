"""Static site generator. Standard library only.

    python site/build.py            # writes ./dist
    python site/build.py --out out  # custom folder

Output is plain HTML/CSS/JS that any free static host can serve (GitHub Pages, Cloudflare Pages,
Netlify). Pages use relative links, so the site works under any sub-path.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.content import Content, load_config, verified_label  # noqa: E402
from core import jobs as JB  # noqa: E402
from core import ads as AD  # noqa: E402
import re  # noqa: E402

E = escape
CFG = load_config()
C = Content()
TODAY = date.today().isoformat()

NAV = [("Pathways", "pathways/index.html"), ("Exams", "exams/index.html"), ("Careers", "careers/index.html"),
       ("Skills", "skills/index.html"), ("Study abroad", "study-abroad/index.html"), ("Funding", "funding.html"),
       ("Jobs", "jobs.html"), ("Resume tools", "resume.html"), ("Employers", "employers.html"), ("Safety", "safety.html")]

DIST = ROOT / "dist"
def ld_script(obj) -> str:
    """JSON-LD block. '</' is escaped so user-supplied text can never close the script tag."""
    return '<script type="application/ld+json">' + json.dumps(obj).replace("</", "<\\/") + "</script>"


PAGES: list[dict] = []
BUILT_JOBS: list[dict] = []        # for sitemap and search index


def a(href: str, text: str, ext: bool = False) -> str:
    rel = ' rel="noopener noreferrer" target="_blank"' if ext else ""
    return f'<a href="{E(href, quote=True)}"{rel}>{E(text)}</a>'


def ul(items) -> str:
    return "<ul class=\"clean\">" + "".join(f"<li>{E(i)}</li>" for i in items) + "</ul>"


def bot_url(payload: str = "") -> str:
    u = f"https://t.me/{CFG['bot_username']}"
    return f"{u}?start={payload}" if payload else u


def verified_html(rec: dict) -> str:
    if rec.get("last_verified"):
        return f'<p class="ok">Checked against the official source on <strong>{E(rec["last_verified"])}</strong>.</p>'
    return ('<p class="notice"><strong>Not yet verified by a person.</strong> Treat this as a starting point and '
            'confirm every date, fee and rule on the official site.</p>')


def sponsor_html(placement: str) -> str:
    """One clearly labelled sponsored card. rel=sponsored. No tracking."""
    ad = (AD.active(placement, TODAY) or [None])[0]
    if not ad:
        return ""
    return (f'<aside class="sponsor" aria-label="Sponsored"><span class="tag">Sponsored</span> <strong>{E(ad["title"])}</strong> '
            f'<span>{E(ad["text"])}</span> <a href="{E(ad["url"], quote=True)}" rel="sponsored noopener noreferrer">{E(ad["advertiser"])}</a></aside>')


def page(path: str, title: str, desc: str, body: str, ptype: str = "Page", keywords: str = "",
         crumbs: list[tuple[str, str]] | None = None, index: bool = True, extra_ld: list | None = None) -> None:
    depth = path.count("/")
    prefix = "../" * depth
    canonical = f"{CFG['site_url'].rstrip('/')}/{'' if path == 'index.html' else path}"
    nav = "".join(f'<a href="@@/{p}">{E(n)}</a>' for n, p in NAV)
    crumb_html = ""
    if crumbs:
        crumb_html = '<nav class="crumbs" aria-label="Breadcrumb"><a href="@@/index.html">Home</a>' + "".join(
            f' / <a href="@@/{p}">{E(n)}</a>' for n, p in crumbs) + "</nav>"
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": CFG["site_name"], "url": CFG["site_url"]} \
        if path == "index.html" else {"@context": "https://schema.org", "@type": "WebPage", "name": title,
                                      "description": desc, "url": canonical}
    banner = ""
    html = f"""<!doctype html>
<html lang="{E(CFG['default_language'])}" data-root="{prefix}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)} | {E(CFG['site_name'])}</title>
<meta name="description" content="{E(desc, quote=True)}">
<link rel="canonical" href="{E(canonical, quote=True)}">
<meta property="og:title" content="{E(title, quote=True)}">
<meta property="og:description" content="{E(desc, quote=True)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{E(canonical, quote=True)}">
<meta name="robots" content="{'index,follow' if index else 'noindex'}">
<link rel="alternate" type="application/rss+xml" title="Updates" href="@@/feed.xml">
<link rel="stylesheet" href="@@/assets/style.css">
{ld_script(ld)}
{"".join(ld_script(x) for x in (extra_ld or []))}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site"><div class="wrap"><div class="bar">
<a class="brand" href="@@/index.html">{E(CFG['site_name'])}</a>
<nav class="main" aria-label="Main">{nav}</nav>
<form class="search" role="search" action="@@/search.html" method="get">
<label class="sr" for="hq" style="position:absolute;left:-999px">Search</label>
<input id="hq" type="search" name="q" placeholder="Search exams, skills, countries" autocomplete="off">
<button class="btn" type="submit">Search</button></form>
</div></div></header>
<main id="main"><div class="wrap">
{crumb_html}
{body}
</div></main>
<footer class="site"><div class="wrap">
<p><strong>Guidance, not guarantees.</strong> This site cannot promise admission, a scholarship, a visa, a loan or a job.
Always confirm details on the official source.</p>
<p><a href="@@/about.html">How we work</a> · <a href="@@/privacy.html">Privacy</a> · <a href="@@/terms.html">Terms</a> ·
<a href="@@/report.html">Report a problem</a> · <a href="{E(bot_url(), quote=True)}">Telegram bot</a> ·
<a href="@@/feed.xml">Updates feed</a></p>
<p>&copy; {date.today().year} {E(CFG['operator_name'])}</p>
</div></footer>
{CFG.get('analytics_snippet', '')}
<script src="@@/assets/app.js" defer></script>
</body></html>"""
    html = html.replace("@@/", prefix)
    out = DIST / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    if index:
        PAGES.append({"path": path, "title": title, "desc": desc, "type": ptype, "kw": keywords})


def cards(items: list[tuple[str, str, str, str]]) -> str:
    """items: (href, title, tag, text)"""
    return '<div class="grid">' + "".join(
        f'<div class="card"><a class="stretch" href="@@/{h}"><h3>{E(t)}</h3>'
        f'{f"<span class=tag>{E(tag)}</span>" if tag else ""}<p>{E(txt)}</p></a></div>'
        for h, t, tag, txt in items) + "</div>"


# --------------------------------------------------------------------------- pages
def build_home():
    body = f"""<section class="hero">
<h1>{E(CFG['tagline'])}</h1>
<p class="lead">Free, plain-language guidance on education pathways, entrance exams beyond JEE and NEET, study abroad,
skills and languages, funding, and safer job searching. Every record links to its official source.</p>
<div class="cta"><a class="btn" href="@@/explore.html">Explore careers (quiz)</a>
<a class="btn alt" href="{E(bot_url(), quote=True)}" rel="noopener noreferrer">Open the Telegram bot</a></div>
</section>
<div class="notice"><strong>Honest by design.</strong> The career quiz is exploratory, not a scientific test. Records show a
"last verified" date, or say plainly that they have not been verified yet.</div>
<h2>Start here</h2>
{cards([
        ("pathways/after-10.html", "After Class 10", "India", "Streams, polytechnic, ITI, skill and specialised routes."),
        ("pathways/after-12.html", "After Class 12", "India", "Degrees, diplomas, regulated programmes and portfolio routes."),
        ("exams/index.html", "Entrance exams", f"{len(C.exams)} listed", "CUET, design, law, management, science, language tests and more."),
        ("skills/index.html", "Skills and languages", f"{len(C.skills)} paths", "Step-by-step paths with free and paid resources."),
        ("study-abroad/index.html", "Study abroad", f"{len(C.countries)} destinations", "Official-source checklists and a budget planner."),
        ("safety.html", "Scam and safety guide", "Read first", "Spot fake job offers and unsafe agents.")])}
<h2>Search</h2>
<form class="search" action="@@/search.html" method="get" role="search">
<label for="q0" style="position:absolute;left:-999px">Search</label>
<input id="q0" type="search" name="q" placeholder="Try: CUET, python, german, Japan" style="flex:1">
<button class="btn" type="submit">Search</button></form>"""
    page("index.html", CFG["site_name"], "Free guidance on school and college pathways, entrance exams, study abroad, "
         "skills, languages, funding and safer job searching, with official links.", body, "Home")


def build_exams():
    areas = sorted({e["area"] for e in C.exams})
    body = '<h1>Entrance exams and admission routes</h1><p class="lead">JEE and NEET are important, but they are not the only routes. ' \
           "Pick an area, then open a record for what to check and the official link.</p>"
    for ar in areas:
        body += f"<h2>{E(ar)}</h2>" + cards([(f"exams/{e['id']}.html", e["name"], e["level"], e["summary"])
                                            for e in C.exams if e["area"] == ar])
    body += '<div class="notice">Dates, eligibility and fees change every cycle. This list is indicative. It is not a promise that ' \
            "every exam is open to every student or every institution.</div>"
    page("exams/index.html", "Entrance exams and admission routes in India and abroad",
         "Searchable list of entrance exams beyond JEE and NEET with eligibility checks and official links.",
         body, "Index", crumbs=[])
    for e in C.exams:
        official = (f"<p><strong>Official site:</strong> {a(e['official_url'], e['official_url'], True)}</p>"
                    if e.get("official_url") else f"<p><strong>Official site:</strong> {E(e.get('url_note', 'Check the official authority.'))}</p>")
        body = f"""<h1>{E(e['name'])}</h1>
<p><span class="tag">{E(e['area'])}</span><span class="tag">{E(e['level'])}</span></p>
<p class="lead">{E(e['summary'])}</p>
{verified_html(e)}
<table><tbody>
<tr><th scope="row">Conducted by</th><td>{E(e['owner'])}</td></tr>
<tr><th scope="row">Covers</th><td>{E(e['covers'])}</td></tr>
<tr><th scope="row">Dates</th><td>{E(e['dates_note'])}</td></tr></tbody></table>
<h2>Check before you apply</h2>{ul(e['check'])}
{official}
<div class="cta"><a class="btn" href="{E(bot_url('exam_' + e['id']), quote=True)}" rel="noopener noreferrer">Get this in Telegram</a>
<a class="btn alt" href="@@/report.html">Report wrong information</a></div>
<p class="muted">{E(verified_label(e))}</p>"""
        page(f"exams/{e['id']}.html", f"{e['name']}: eligibility checks and official link",
             f"{e['name']} ({e['area']}). {e['summary']}", body, "Exam", f"{e['owner']} {e['covers']}",
             crumbs=[("Exams", "exams/index.html")])


def build_pathways():
    p10, p12, hs, par = (C.pathways[k] for k in ("after10", "after12", "homeschool", "parents"))
    body = f'<h1>{E(p10["title"])}</h1><p class="lead">{E(p10["intro"])}</p>'
    for r in p10["routes"]:
        body += f'<h2>{E(r["name"])}</h2><p>{E(r["who"])}</p><p><strong>Leads to:</strong> {E(r["leads_to"])}</p><h3>Check</h3>{ul(r["check"])}'
    page("pathways/after-10.html", "After Class 10: streams, diplomas, ITI and skill routes",
         "Compare your options after Class 10 in India: Science, Commerce, Humanities, polytechnic, ITI and skill routes.",
         body, "Guide", crumbs=[("Pathways", "pathways/index.html")])
    body = f'<h1>{E(p12["title"])}</h1><p class="lead">{E(p12["intro"])}</p>'
    for r in p12["routes"]:
        body += f'<h2>{E(r["name"])}</h2><p><strong>Examples:</strong> {E(r["examples"])}</p><p>{E(r["note"])}</p>'
    body += '<p>See <a href="@@/exams/index.html">entrance exams beyond JEE and NEET</a>.</p>'
    page("pathways/after-12.html", "After Class 12: degrees, diplomas and professional routes",
         "Options after Class 12 in India across engineering, health, commerce, humanities, design, management, science and vocational routes.",
         body, "Guide", crumbs=[("Pathways", "pathways/index.html")])
    body = f'<h1>{E(hs["title"])}</h1>' + "".join(f"<p>{E(x)}</p>" for x in hs["body"]) + \
           "<ul>" + "".join(f"<li>{a(l['url'], l['name'], True)}</li>" for l in hs["official_links"]) + "</ul>"
    page("pathways/homeschooling.html", "Homeschooling and open schooling in India",
         "What homeschooling means in India, how it differs from board certification, and open schooling routes such as NIOS.",
         body, "Guide", crumbs=[("Pathways", "pathways/index.html")])
    body = f'<h1>{E(par["title"])}</h1>{ul(par["points"])}<p>Read the <a href="@@/pathways/after-10.html">After Class 10</a> and ' \
           '<a href="@@/pathways/after-12.html">After Class 12</a> guides together.</p>'
    page("pathways/parents.html", "Guidance for parents and families",
         "How parents can support a child's learning and career exploration without forcing an early choice.",
         body, "Guide", crumbs=[("Pathways", "pathways/index.html")])
    body = "<h1>Pathways</h1>" + cards([
        ("pathways/after-10.html", "After Class 10", "", "Streams, polytechnic, ITI, skill routes."),
        ("pathways/after-12.html", "After Class 12", "", "Degrees, diplomas and professional routes."),
        ("pathways/homeschooling.html", "Homeschooling and NIOS", "", "Open schooling and records."),
        ("pathways/parents.html", "For parents", "", "Supporting without pushing.")])
    page("pathways/index.html", "Education pathways in India", "Guides to education pathways after Class 10 and 12, homeschooling and parent guidance.",
         body, "Index")


def build_careers():
    page("careers/index.html", "Career fields to explore",
         "Nine broad career fields with example roles, routes in, costs to investigate and ways to try them.",
         "<h1>Career fields to explore</h1><p class=\"lead\">These are broad clusters, not labels. Try small experiments before you decide.</p>" +
         cards([(f"careers/{c['id']}.html", c["name"], "", c["blurb"]) for c in C.careers]) +
         '<p><a class="btn" href="@@/explore.html">Take the exploratory quiz</a></p>', "Index")
    for c in C.careers:
        body = f"""<h1>{E(c['name'])}</h1><p class="lead">{E(c['blurb'])}</p>
<h2>Example roles</h2>{ul(c['roles'])}<h2>A typical day</h2><p>{E(c['day'])}</p>
<h2>Skills that help</h2>{ul(c['skills'])}<h2>Routes in</h2>{ul(c['routes'])}
<h2>Ways to try it</h2>{ul(c['try'])}<h2>Costs to investigate</h2>{ul(c['costs'])}
<div class="notice">Fields are broad guides. For complex decisions or additional support needs, speak to a qualified counsellor.</div>"""
        page(f"careers/{c['id']}.html", f"{c['name']}: roles, routes and ways to try",
             c["blurb"], body, "Career field", " ".join(c["roles"]), crumbs=[("Careers", "careers/index.html")])


def build_explore():
    body = f"""<h1>Explore careers</h1>
<p class="lead">An exploratory activity to suggest fields worth a closer look. It runs in your browser. Nothing is saved or sent.</p>
<div id="quiz" aria-live="polite"><p>Loading... This page needs JavaScript.</p></div>"""
    page("explore.html", "Explore careers: exploratory quiz", "A short, age-aware exploratory quiz that suggests several career fields to explore. Not a scientific test.",
         body, "Tool")


def build_skills():
    page("skills/index.html", "Skills and language learning paths",
         "Step-by-step learning paths for Python, SQL, Excel, web development, skilled trades and languages, with free and paid resources.",
         "<h1>Skills and languages</h1>" + cards([(f"skills/{s['id']}.html", s["name"], s["category"], s["summary"]) for s in C.skills]),
         "Index")
    for s in C.skills:
        steps = "<ol>" + "".join(f"<li><strong>{E(x['title'])}.</strong> {E(x['detail'])}</li>" for x in s["steps"]) + "</ol>"
        rows = "".join(
            f"<tr><td>{a(r['url'], r['name'], True) if r.get('url') else E(r['name'])}</td><td>{E(r['cost'])}</td>"
            f"<td>{E(r['type'])}</td><td>{E(r['language'])}</td><td>{E(r['note'])}</td></tr>" for r in s["resources"])
        body = f"""<h1>{E(s['name'])}</h1><p class="lead">{E(s['summary'])}</p>{verified_html(s)}
<p><strong>Prerequisites:</strong> {E(s['prerequisites'])}<br><strong>Effort:</strong> {E(s['effort'])}</p>
<h2>Learning path</h2>{steps}
<h2>Resources</h2><div class="table-wrap"><table><thead><tr><th>Resource</th><th>Cost</th><th>Type</th><th>Language</th><th>Note</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2>Project ideas</h2>{ul(s['projects'])}
<div class="notice"><strong>About certificates.</strong> {E(s['certificate_note'])}</div>
<p>We link to the original provider and never copy paid course content.</p>"""
        page(f"skills/{s['id']}.html", f"Learn {s['name']}: path, resources and projects", s["summary"], body, "Skill",
             s["category"], crumbs=[("Skills", "skills/index.html")])


def build_study_abroad():
    journey = ["Choose a goal: subject, degree level, countries, language and career outcome.",
               "Build a realistic shortlist using eligibility, academic profile, budget and programme fit.",
               "Check official entry requirements, deadlines, intakes and required tests.",
               "Prepare documents: passport, transcripts, certificates, CV, statement, references, portfolio and language scores.",
               "Apply through the university or its authorised system and track each application.",
               "Compare offers: tuition, deposits, conditions, refund rules and scholarships.",
               "Plan funding without assuming future income will cover costs.",
               "After admission, follow the destination government's official visa process and prepare financial evidence.",
               "Arrange accommodation, insurance, travel, local registration and enrolment."]
    body = f"""<h1>Study abroad</h1><p class="lead">Use official sources and check each country's rules before you apply.</p>
{cards([(f"study-abroad/{c['id']}.html", c['name'], "", "Checklist and official links.") for c in C.countries])}
<p><a class="btn" href="@@/study-abroad/budget.html">Budget planner</a></p>
<h2>The journey, step by step</h2><ol>{''.join(f'<li>{E(j)}</li>' for j in journey)}</ol>
<div class="notice">Recognition, professional licensing and degree equivalence vary by country and profession. This site never promises admission, a visa, work rights or professional recognition.</div>"""
    page("study-abroad/index.html", "Study abroad: country checklists and official links",
         "Country-by-country checklists for studying abroad with links to official study and visa pages.", body, "Index")
    for c in C.countries:
        links = "".join(f"<li>{a(o['url'], o['name'], True)}</li>" for o in c.get("other_links", []))
        visa = (f"<p><strong>Official visa information:</strong> {a(c['visa_url'], c['visa_url'], True)}</p>" if c.get("visa_url")
                else "<p><strong>Visa:</strong> use only official embassy, consulate or immigration pages.</p>")
        body = f"""<h1>Study in {E(c['name'])}</h1>{verified_html(c)}
<h2>Typical things to check</h2>{ul(c['checklist'])}
<p><strong>Official study portal:</strong> {a(c['study_portal'], c['study_portal'], True)}</p>
{f'<ul>{links}</ul>' if links else ''}{visa}
<div class="notice">{E(c['warning'])}</div>
<p><a href="@@/study-abroad/budget.html">Plan the budget</a> · <a href="@@/funding.html">Loans and scholarships</a></p>"""
        page(f"study-abroad/{c['id']}.html", f"Study in {c['name']}: checklist and official links",
             f"Checklist for studying in {c['name']} with official study and visa links.", body, "Country",
             crumbs=[("Study abroad", "study-abroad/index.html")])
    items = [("Tuition", "yearly"), ("Accommodation", "yearly"), ("Food", "yearly"), ("Transport", "yearly"),
             ("Health insurance", "yearly"), ("Books and materials", "yearly"),
             ("Deposits and application fees", "once"), ("Visa and test fees", "once"), ("Travel", "once"),
             ("Emergency fund", "once")]
    fields = "".join(f'<div class="field"><label for="c{i}">{E(n)} ({"per year" if k == "yearly" else "one-off"})</label>'
                     f'<input id="c{i}" type="number" min="0" step="any" inputmode="decimal" data-cost="{k}"></div>'
                     for i, (n, k) in enumerate(items))
    body = f"""<h1>Study-abroad budget planner</h1>
<p class="lead">Show each cost separately, add a buffer for currency changes and surprises, and write down the source and date of every estimate.</p>
<div class="notice">Estimates only. Use figures from the official university and government pages. Nothing here is saved or sent.</div>
<form id="budget" onsubmit="return false">
<div class="row"><div class="field"><label for="currency">Currency of your estimates</label><input id="currency" type="text" value="EUR"></div>
<div class="field"><label for="rate">Exchange rate (INR per 1 unit)</label><input id="rate" type="number" min="0" step="any" inputmode="decimal"></div>
<div class="field"><label for="years">Programme length (years)</label><input id="years" type="number" min="1" value="3"></div>
<div class="field"><label for="buffer">Safety buffer (%)</label><input id="buffer" type="number" min="0" value="15"></div></div>
<div class="row">{fields}</div>
<h2>Result</h2>
<p>Yearly costs: <span id="out-year" class="total">0</span></p>
<p>Programme total before buffer: <span id="out-base" class="total">0</span></p>
<p>Programme total with buffer: <span id="out-total" class="total">0</span></p>
<p id="out-inr"></p>
</form>"""
    page("study-abroad/budget.html", "Study-abroad budget planner",
         "Free planner that separates tuition, living costs and one-off costs and adds a currency buffer.", body, "Tool",
         crumbs=[("Study abroad", "study-abroad/index.html")])


def build_funding():
    f = C.finance
    gl = "".join(f"<dt><strong>{E(g['term'])}</strong></dt><dd>{E(g['meaning'])}</dd>" for g in f["glossary"])
    links = "".join(f"<li>{a(l['url'], l['name'], True)}: {E(l['what'])}</li>" for l in f["links"])
    body = f"""<h1>Funding a degree: costs, loans and scholarships</h1>
<h2>Cost items to estimate separately</h2>{ul(f['cost_items'])}
<p><a href="@@/study-abroad/budget.html">Use the budget planner</a></p>
<h2>Education-loan terms explained</h2><dl>{gl}</dl>
<h2>Official sources</h2><ul>{links}</ul>
<div class="notice">{E(f['disclaimer'])}</div>"""
    page("funding.html", "Education loans and scholarships explained", "Plain-language guide to education-loan terms, scholarship portals and cost planning.",
         body, "Guide")


def slug(job_id: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", job_id.lower()).strip("-")


def load_public_jobs() -> list[dict]:
    rows = []
    for name in ("jobs.json", "employer_jobs.json"):
        path = ROOT / "data" / name
        if path.exists():
            rows += json.loads(path.read_text(encoding="utf-8"))
    out = [JB.normalise_public(j) for j in rows]
    out = JB.filter_jobs(out, {}, TODAY)                  # drops expired and non-live
    for j in out:
        j["url"] = f"jobs/{slug(j['id'])}.html"
    return out


EMP_LD = {"permanent": "FULL_TIME", "part_time": "PART_TIME", "contract": "CONTRACTOR", "contract_to_hire": "CONTRACTOR",
          "temporary": "TEMPORARY", "internship": "INTERN", "apprenticeship": "OTHER", "freelance": "CONTRACTOR"}


def job_ld(j: dict) -> dict | None:
    if len(j["description"]) < 20 or not j["posted"]:
        return None
    ld = {"@context": "https://schema.org", "@type": "JobPosting", "title": j["title"], "description": j["description"],
          "datePosted": j["posted"], "employmentType": EMP_LD.get(j["emp_type"], "OTHER"),
          "hiringOrganization": {"@type": "Organization", "name": j["company"]}, "directApply": False,
          "identifier": {"@type": "PropertyValue", "name": j["company"], "value": j["id"]}}
    if j["expires"]:
        ld["validThrough"] = j["expires"] + "T23:59:59Z"
    if j["work_mode"] == "remote":
        ld["jobLocationType"] = "TELECOMMUTE"
        ld["applicantLocationRequirements"] = {"@type": "Country", "name": j["location"].split(",")[-1].strip() or "India"}
    else:
        ld["jobLocation"] = {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": j["location"]}}
    if j["salary"]:
        s_ = j["salary"]
        ld["baseSalary"] = {"@type": "MonetaryAmount", "currency": s_["currency"], "value": {
            "@type": "QuantitativeValue", "minValue": s_["min"], "maxValue": s_["max"], "unitText": s_["period"].upper()}}
    return ld


def job_card(j: dict) -> str:
    meta = " · ".join(x for x in [j["location"], JB.label("emp_types", j["emp_type"]), JB.label("work_modes", j["work_mode"])] if x)
    return (f'<div class="card"><a class="stretch" href="@@/{j["url"]}"><h3>{E(j["title"])}</h3>'
            f'<p><strong>{E(j["company"])}</strong></p><p>{E(meta)}</p></a></div>')


def build_jobs():
    jobs = load_public_jobs()
    BUILT_JOBS.extend(jobs)
    portals = "".join(f"<li>{a(x['url'], x['name'], True)}: {E(x['what'])}</li>" for x in C.portals["jobs"])
    cat_opts = "".join(f'<option value="{c["id"]}">{E(c["name"])}</option>' for c in JB.TAX["categories"])
    role_opts = "".join(f'<optgroup label="{E(c["name"])}">' + "".join(f'<option value="{E(t["title"])}">{E(t["title"])}</option>' for t in c["titles"]) + "</optgroup>"
                        for c in JB.TAX["categories"])
    def sel(name, key, any_label):
        return f'<select id="{name}" name="{name}"><option value="">{any_label}</option>' + "".join(f'<option value="{k}">{E(l)}</option>' for k, l in JB.OPTS[key]) + "</select>"
    body = f"""<h1>Jobs, internships and apprenticeships</h1>
<p class="lead">Filter by job title, field, type, work mode, experience and location. Genuine employers never charge candidates a fee.</p>
<div class="notice"><strong>Never pay to get a job.</strong> Read the <a href="@@/safety.html">scam guide</a>. Hiring? See <a href="@@/employers.html">for employers</a>.</div>
{sponsor_html("site_jobs")}
<form id="jobfilters" class="card" onsubmit="return false" aria-label="Job filters">
<div class="row">
<div class="field"><label for="q">Search title, company, skill</label><input id="q" type="search" name="q" placeholder="e.g. python, electrician"></div>
<div class="field"><label for="category">Field</label><select id="category" name="category"><option value="">All fields</option>{cat_opts}</select></div>
<div class="field"><label for="role">Job title</label><select id="role" name="role"><option value="">All titles</option>{role_opts}</select></div>
<div class="field"><label for="emp_type">Employment type</label>{sel('emp_type', 'emp_types', 'All types')}</div>
<div class="field"><label for="work_mode">Work mode</label>{sel('work_mode', 'work_modes', 'Any')}</div>
<div class="field"><label for="exp_level">Experience</label>{sel('exp_level', 'exp_levels', 'Any')}</div>
<div class="field"><label for="location">Location</label><input id="location" type="text" name="location" placeholder="e.g. Pune"></div>
<div class="field"><label for="intl">Who can apply</label>{sel('intl', 'intl', 'Any')}</div>
<div class="field"><label for="posted_days">Posted</label><select id="posted_days" name="posted_days"><option value="">Any time</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option></select></div>
<div class="field"><label><input id="has_salary" type="checkbox" name="has_salary"> Pay is shown</label></div>
</div><button class="btn alt" type="reset" id="jobreset">Clear filters</button></form>
<p id="jobcount" aria-live="polite"></p>
<div id="joblist" class="grid"></div>
<noscript><div class="grid">{''.join(job_card(j) for j in jobs[:60])}</div></noscript>
<h2>Official portals</h2><ul>{portals}</ul>
<div class="notice">No platform can guarantee a job, internship, sponsorship, visa or relocation. Applying creates no promise.</div>
<h2>Browse by field</h2><ul>{''.join(f'<li><a href="@@/jobs/category-{c["id"]}.html">{E(c["name"])}</a></li>' for c in JB.TAX["categories"])}</ul>"""
    page("jobs.html", "Jobs, internships and apprenticeships with filters",
         "Filter jobs by title, field, type, work mode, experience and location. Official portals and reviewed employers only.",
         body, "Guide", "jobs internships apprenticeships")
    for j in jobs:
        sal = JB.salary_text(j["salary"])
        apply_html = (f'<p><a class="btn" href="{E(j["apply"], quote=True)}" rel="noopener noreferrer nofollow" target="_blank">Apply on the official page</a></p>'
                      if JB.valid_https_url(j["apply"]) else (f"<p><strong>Apply by email:</strong> {E(j['apply'])}</p>" if j["apply"] else ""))
        skills = f"<h2>Skills</h2>{ul(j['skills'])}" if j["skills"] else ""
        body = f"""<h1>{E(j['title'])}</h1><p class="lead">{E(j['company'])}{' · ' + E(j['location']) if j['location'] else ''}</p>
<p>{''.join(f'<span class="tag">{E(x)}</span>' for x in [JB.label('emp_types', j['emp_type']), JB.label('work_modes', j['work_mode']), JB.label('exp_levels', j['exp_level']), JB.label('category', j['category'])] if x)}</p>
<table><tbody><tr><th scope="row">Pay</th><td>{E(sal)}</td></tr>
<tr><th scope="row">Who can apply</th><td>{E(JB.label('intl', j['intl'])) or 'Not stated'}</td></tr>
<tr><th scope="row">Visa / relocation</th><td>{E(JB.label('support', j['support'])) or 'Not stated'}</td></tr>
<tr><th scope="row">Posted</th><td>{E(j['posted'])}</td></tr><tr><th scope="row">Closes</th><td>{E(j['expires']) or 'Not stated'}</td></tr></tbody></table>
{f"<h2>About the role</h2><p>{E(j['description'])}</p>" if j['description'] else ''}{skills}{apply_html}
<div class="notice"><strong>Stay safe.</strong> Never pay anyone to apply or to get a job. Applying does not guarantee an interview, a visa or relocation.
Source: {E(j['source'])}. Review does not guarantee quality. <a href="@@/report.html">Report this listing</a> · <a href="@@/safety.html">Scam guide</a></div>"""
        ld = job_ld(j)
        page(j["url"], f"{j['title']} at {j['company']}", f"{j['title']} at {j['company']}, {j['location']}. {j['description'][:120]}", body,
             "Job", j["company"], crumbs=[("Jobs", "jobs.html")], extra_ld=[ld] if ld else None)
    for c in JB.TAX["categories"]:
        in_cat = [j for j in jobs if j["category"] == c["id"]]
        roles = "".join(f"<li>{E(t['title'])}</li>" for t in c["titles"])
        body = (f"<h1>{E(c['name'])} jobs</h1>" + (f'<div class="grid">{"".join(job_card(j) for j in in_cat)}</div>' if in_cat else
                "<p>No listings in this field right now. Check back soon, or see the official portals on the <a href=\"@@/jobs.html\">jobs page</a>.</p>") +
                f"<h2>Common job titles in this field</h2><ul>{roles}</ul>")
        page(f"jobs/category-{c['id']}.html", f"{c['name']} jobs and common titles", f"Jobs and common job titles in {c['name']}.", body, "Guide",
             " ".join(t["title"] for t in c["titles"]), crumbs=[("Jobs", "jobs.html")])


def build_employers():
    body = f"""<h1>For employers and recruiters</h1>
<p class="lead">Post jobs for free, and reach candidates who chose to be discoverable. Candidates stay anonymous until they decide to reply.</p>
<h2>How it works</h2><ol>
<li>Open the <a href="{E(bot_url(), quote=True)}" rel="noopener noreferrer">Telegram bot</a> and send <code>/recruiter</code>.</li>
<li>Register your organisation: name, official website, work email and your role. A person reviews it. We check that the website is real and that you can be reached at your work email.</li>
<li>Once approved, send <code>/postjob</code>. Add title, field, type, work mode, location, experience, skills, pay (optional), who can apply, and an official application link or email.</li>
<li>A person reviews each job. Approved jobs appear here within minutes and stay for 30 days. You can close or renew them any time.</li>
<li>Use <code>Find candidates</code> to search anonymous, opted-in profiles and send a short request. The candidate chooses whether to reply.</li></ol>
<h2>Rules</h2>{ul(["Never charge candidates any fee: no registration, training, deposit, kit or security money. Jobs that do are rejected and the account can be suspended.",
 "No guaranteed-placement or income-per-day claims.", "Use an official application link or a company email address.", "Do not ask candidates for passport, bank or ID details in a first message.",
 "Be accurate about pay, location, experience and visa or relocation support.", "Contact candidates only through approved requests. Limits apply: 10 requests per day, and candidates receive at most 3 per week."])}
<h2>What you can and cannot see</h2>
<p>Candidates appear as an anonymous code with job titles, skills, experience level, city and availability. There is no name, phone, email or resume. If a candidate replies with interest, they receive your contact details and may choose to share theirs.</p>
<h2>For candidates</h2>
<p>Your profile is hidden by default. You can make it discoverable, hide it again, block an employer, or delete everything at any time with <code>/deleteme</code>. See the <a href="@@/privacy.html">privacy notice</a>.</p>
<div class="notice">Review of an employer or a job is not a guarantee of quality, pay or a hiring outcome. This platform is not a recruitment agency and does not arrange visas or relocation.</div>
<p><a class="btn" href="{E(bot_url(), quote=True)}" rel="noopener noreferrer">Register in Telegram</a></p>"""
    page("employers.html", "Post jobs and find candidates: for employers and recruiters",
         "Free job posting for reviewed employers, with anonymous, consent-based candidate discovery and no candidate fees.", body, "Guide")


def build_resume():
    body = f"""<h1>Free resume checker and cover letter maker</h1>
<p class="lead">Check your resume against a simple checklist, fix weak lines, and fill a cover letter template. Everything runs in your browser. Your text is never uploaded, saved or tracked.</p>
<div class="notice"><strong>Honest limits.</strong> This is a rule-based checklist, not AI. It cannot promise interviews or jobs, and it does not copy what any employer's software does. Add only things that are true for you.</div>
{sponsor_html("site_resume")}
<div id="rtool" class="card">
<h2>1. Resume checker</h2>
<label for="r_text">Paste your resume text</label>
<textarea id="r_text" rows="12" style="width:100%" placeholder="Paste text here. You may remove phone, address and ID numbers first. They are not needed."></textarea>
<label for="r_jd">Optional: paste the job description to see missing keywords</label>
<textarea id="r_jd" rows="5" style="width:100%"></textarea>
<p><button id="r_go" class="btn" type="button">Check my resume</button></p>
<div id="r_out" aria-live="polite"></div>
</div>
<div class="card"><h2>2. Cover letter maker</h2>
<form id="cform" onsubmit="return false">
<p><label>Level <select id="c_level"><option value="fresher">Fresher / student</option><option value="experienced">Experienced</option></select></label></p>
<p><label>Job title<br><input id="c_role" style="width:100%" maxlength="80"></label></p>
<p><label>Company<br><input id="c_company" style="width:100%" maxlength="80"></label></p>
<p><label>Up to 4 real skills, separated by commas<br><input id="c_skills" style="width:100%" maxlength="160"></label></p>
<p><label>One sentence proving them (a project or result, with a real number if you have one)<br><textarea id="c_ach" rows="2" style="width:100%" maxlength="300"></textarea></label></p>
<p><label>Optional: why this company or role<br><textarea id="c_why" rows="2" style="width:100%" maxlength="300"></textarea></label></p>
<p><label>Your name<br><input id="c_name" style="width:100%" maxlength="60"></label></p>
<p><button id="c_go" class="btn" type="button">Make cover letter</button></p></form>
<pre id="c_out" style="white-space:pre-wrap"></pre></div>
<h2>Use it in Telegram too</h2>
<p>Send <code>/resume</code> or <code>/coverletter</code> to the <a href="{E(bot_url(), quote=True)}" rel="noopener noreferrer">bot</a>. Same rules, same privacy: nothing is saved.</p>
<p>Never pay anyone to "fix" your resume or to promise a job. See the <a href="@@/safety.html">scam guide</a>.</p>
<script src="@@/assets/resume.js"></script>"""
    page("resume.html", "Free resume checker and cover letter maker (private, in your browser)",
         "Check your resume, fix weak lines and draft a cover letter. Runs in your browser: nothing is uploaded or stored.", body, "Tool")


def build_safety():
    s = C.safety
    js, cs = s["job_scams"], s["child_safety"]
    body = f"""<h1>{E(js['title'])}</h1><h2>Red flags</h2>{ul(js['red_flags'])}<h2>What to do</h2>{ul(js['do'])}
<div class="notice">{E(js['report'])}</div>
<h2>{E(cs['title'])}</h2>{ul(cs['points'])}<p><em>{E(s['verification_note'])}</em></p>"""
    page("safety.html", "Spot job, visa and admission scams", "Red flags for fake job offers, agents and admission scams, and what to do.", body, "Guide")


def build_static_pages():
    lr = not CFG.get("legal_reviewed", False)
    draft = ('<div class="notice"><strong>Draft pending legal review.</strong> This text is a plain-language template. '
             "It must be reviewed by a qualified lawyer before launch.</div>") if lr else ""
    page("about.html", "How we work: sources, verification and limits",
         "How records are sourced, verified and corrected, and what this site does not do.",
         f"""<h1>How we work</h1>
<h2>Sources</h2><p>We link to official authorities, universities, governments and original course providers. We do not copy paid course content, and we do not scrape private profiles, contacts or resumes.</p>
<h2>Verification</h2><p>A record shows a date only when a person has checked it against its official source. Otherwise it says it has not been verified. A date is not a guarantee. Rules change.</p>
<h2>Limits</h2><ul><li>We cannot promise admission, a scholarship, a visa, a loan or a job.</li><li>We are not a bank, lender, immigration adviser or recruitment agency.</li><li>The career quiz is exploratory and not a validated test.</li></ul>
<h2>Corrections</h2><p>Spot something wrong? <a href="@@/report.html">Tell us</a> and we will check it.</p>""", "Page")
    page("privacy.html", "Privacy notice", "What data this website and the Telegram bot collect, why, and how to control it.",
         f"""<h1>Privacy notice</h1>{draft}
<h2>This website</h2><p>The website sets no cookies and has no accounts. The quiz, the budget planner and the resume tools run in your browser and send nothing to us. {E(CFG['operator_name'])} operates it. Your host may keep standard server logs under its own policy.</p>
<h2>The Telegram bot</h2><ul><li>By default it stores nothing about you.</li><li>If you choose to save items or turn on alerts (adults and parents only), it stores your Telegram chat ID, the items you saved and your alert choice, to show your list and send alerts you asked for.</li><li>Candidate profile (optional, adults only): job titles, skills, experience level, city and availability. No name, phone, email or resume. Hidden by default. If you make it discoverable, reviewed employers see only an anonymous code and can send a request. You decide whether to reply and what to share. You can hide or delete it at any time.</li><li>Employers (optional, adults only): organisation name, website, work email and role, used for review and to contact you. Job listings you post are public once approved. Your chat ID and work email are never published.</li><li>Resume and cover letter tools: the text you paste is processed in memory for that chat only, is never saved to the database or logs, and is wiped when you finish, cancel or tap Wipe.</li><li>Reports are stored without your ID.</li><li>It keeps anonymous counters, and does not store message text or quiz answers.</li><li>Users under 18 cannot use saving or alerts.</li></ul>
<h2>Your controls</h2><p>In the bot, /mydata shows what is stored and /deleteme erases it. You can also write to {E(CFG['grievance_email'])}.</p>
<h2>We never</h2><ul><li>sell personal data</li><li>show targeted ads</li><li>track children or monitor their behaviour</li></ul>
<h2>Contact and grievances</h2><p>{E(CFG['grievance_email'])}</p>""", "Legal")
    page("terms.html", "Terms of use", "Terms for using this website and the Telegram bot.",
         f"""<h1>Terms of use</h1>{draft}
<ul><li>The service gives general information and guidance. It is not professional, legal, financial, immigration or medical advice.</li>
<li>We cannot promise admission, a scholarship, a visa, a loan, a job or any outcome.</li>
<li>Information may be out of date. Confirm everything on the official source.</li>
<li>Third-party sites that we link to are not under our control.</li>
<li>Do not misuse the service, send spam, or submit false reports.</li></ul>
<p>Operator: {E(CFG['operator_name'])}. Contact: {E(CFG['contact_email'])}.</p>""", "Legal")
    page("report.html", "Report a problem or a suspicious listing", "Report wrong information, a suspicious job listing or a broken link.",
         f"""<h1>Report a problem</h1><p>Please do not include personal details.</p>
<ul><li>Fastest: send <code>/report</code> to the {a(bot_url(), 'Telegram bot')}. Reports are stored without your Telegram ID.</li>
<li>Email: {E(CFG['contact_email'])}</li></ul>
<p>If you have lost money to online fraud, report at {a('https://cybercrime.gov.in', 'cybercrime.gov.in', True)} or call 1930.</p>""", "Page")
    page("search.html", "Search", "Search exams, skills, countries and career fields.",
         """<h1>Search</h1><form class="search" action="search.html" method="get" role="search">
<label for="q" style="position:absolute;left:-999px">Search</label>
<input id="q" type="search" name="q" style="flex:1" autocomplete="off"><button class="btn" type="submit">Search</button></form>
<div id="search-results" class="grid" aria-live="polite"></div>""", "Page", index=False)
    page("404.html", "Page not found", "That page does not exist.",
         '<h1>Page not found</h1><p>Try the <a href="@@/index.html">home page</a> or <a href="@@/search.html">search</a>.</p>', "Page", index=False)


def write_assets():
    (DIST / "assets" / "data").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "site/static/style.css", DIST / "assets/style.css")
    shutil.copy(ROOT / "site/static/app.js", DIST / "assets/app.js")
    shutil.copy(ROOT / "site/static/resume.js", DIST / "assets/resume.js")
    for n in ("quiz.json", "careers.json", "job_titles.json", "resume_rules.json"):
        shutil.copy(ROOT / "data" / n, DIST / "assets/data" / n)
    (DIST / "assets/data/jobs.json").write_text(json.dumps(BUILT_JOBS, ensure_ascii=False), encoding="utf-8")
    idx = [{"t": p["title"].split(":")[0], "u": p["path"], "d": p["desc"], "type": p["type"], "k": p["kw"]}
           for p in PAGES if p["type"] in ("Exam", "Skill", "Country", "Career field", "Guide", "Tool", "Job")]
    (DIST / "assets/data/search-index.json").write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    base = CFG["site_url"].rstrip("/")
    urls = "".join(f"<url><loc>{E(base + '/' + ('' if p['path'] == 'index.html' else p['path']))}</loc><lastmod>{TODAY}</lastmod></url>"
                   for p in PAGES)
    (DIST / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                      + urls + "</urlset>", encoding="utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    items = [(k, v) for k, v in C.ledger.items()][-20:]
    entries = "".join(f"<item><title>Verified {E(k)}</title><pubDate>{E(v['date'])}</pubDate><guid>{E(k)}-{E(v['date'])}</guid></item>"
                      for k, v in items) or f"<item><title>Site published</title><pubDate>{TODAY}</pubDate><guid>launch</guid></item>"
    (DIST / "feed.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{E(CFG["site_name"])} updates</title>'
                                   f"<link>{E(base)}</link><description>Newly verified records</description>{entries}</channel></rss>", encoding="utf-8")
    (DIST / ".nojekyll").write_text("")


def main():
    global DIST
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    DIST = Path(ap.parse_args().out)
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    for fn in (build_home, build_exams, build_pathways, build_careers, build_explore, build_skills,
               build_study_abroad, build_funding, build_jobs, build_resume, build_employers, build_safety, build_static_pages):
        fn()
    write_assets()
    print(f"Built {len(PAGES)} indexed pages into {DIST}")


if __name__ == "__main__":
    main()
