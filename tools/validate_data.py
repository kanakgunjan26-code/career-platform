"""Validate every data file. Run before each deploy:  python tools/validate_data.py
Exit code 1 means something is wrong. Standard library only."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
D = ROOT / "data"
errors: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def load(name):
    try:
        return json.loads((D / name).read_text(encoding="utf-8"))
    except Exception as e:                       # noqa: BLE001
        err(f"{name}: cannot parse: {e}")
        return None


def check_url(where: str, url):
    if url is None:
        return
    if not isinstance(url, str) or not re.match(r"^https://[^\s/]+\.[^\s/]+", url):
        err(f"{where}: URL must start with https:// ({url!r})")


def check_ids(name: str, rows, required):
    seen = set()
    for r in rows or []:
        for k in required:
            if k not in r or r[k] in ("", None, []):
                err(f"{name}:{r.get('id', '?')}: missing '{k}'")
        i = r.get("id", "")
        if not re.fullmatch(r"[a-z0-9_-]+", i):
            err(f"{name}: bad id {i!r} (use lowercase letters, digits, hyphens, underscores)")
        if i in seen:
            err(f"{name}: duplicate id {i}")
        seen.add(i)
        if len(i) > 40:
            err(f"{name}:{i}: id too long for Telegram callback data")


def main() -> int:
    exams = load("exams.json"); skills = load("skills.json"); careers = load("careers.json")
    countries = load("countries.json"); quiz = load("quiz.json"); ledger = load("verification.json")
    pathways = load("pathways.json"); portals = load("portals.json"); finance = load("finance.json")
    jobs = load("jobs.json"); load("safety.json")
    if None in (exams, skills, careers, countries, quiz, ledger, pathways, portals, finance, jobs):
        return report()

    check_ids("exams", exams, ["id", "name", "area", "level", "owner", "covers", "summary", "check", "dates_note"])
    for e in exams:
        check_url(f"exam:{e['id']}", e.get("official_url"))
        if e.get("official_url") is None and not e.get("url_note"):
            err(f"exam:{e['id']}: official_url is null so url_note is required")
        if len(e["name"]) > 55:
            err(f"exam:{e['id']}: name too long for a button")
    check_ids("skills", skills, ["id", "name", "category", "summary", "steps", "resources", "certificate_note"])
    for s in skills:
        for r in s["resources"]:
            check_url(f"skill:{s['id']}:{r['name']}", r.get("url"))
    check_ids("careers", careers, ["id", "name", "blurb", "roles", "skills", "routes", "try", "costs"])
    check_ids("countries", countries, ["id", "name", "study_portal", "checklist", "warning"])
    for c in countries:
        check_url(f"country:{c['id']}", c["study_portal"]); check_url(f"country:{c['id']}", c.get("visa_url"))
        for o in c.get("other_links", []):
            check_url(f"country:{c['id']}", o["url"])
    for sect in ("jobs", "reporting"):
        for p in portals[sect]:
            check_url(f"portal:{p['name']}", p["url"])
    for l in finance["links"]:
        check_url(f"finance:{l['name']}", l["url"])
    for l in pathways["homeschool"]["official_links"]:
        check_url("homeschool", l["url"])

    cluster_ids = {c["id"] for c in careers}
    for set_name, qs in quiz["sets"].items():
        if len(qs) < 6:
            err(f"quiz:{set_name}: needs at least 6 questions")
        for qi, q in enumerate(qs):
            if not 2 <= len(q["o"]) <= 4:
                err(f"quiz:{set_name}:q{qi + 1}: needs 2 to 4 options")
            for text, spec in q["o"]:
                for part in spec.split(","):
                    m = re.fullmatch(r"\s*([a-z_]+):(\d)\s*", part)
                    if not m or m.group(1) not in cluster_ids:
                        err(f"quiz:{set_name}:q{qi + 1}: bad weight {part!r}")
    for stage, setname in quiz["stage_map"].items():
        if setname not in quiz["sets"]:
            err(f"quiz: stage {stage} maps to missing set {setname}")
        if stage not in quiz["stages"]:
            err(f"quiz: stage {stage} has no label")

    ids = {"exam": {e["id"] for e in exams}, "skill": {s["id"] for s in skills},
           "career": cluster_ids, "country": {c["id"] for c in countries}}
    for key, v in ledger.items():
        kind, _, rid = key.partition(":")
        if rid not in ids.get(kind, set()):
            err(f"verification: {key} does not match any record")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v.get("date", ""))):
            err(f"verification: {key} needs a date as YYYY-MM-DD")
    for j in jobs:
        for k in ("id", "title", "company", "apply_url", "source", "first_seen", "last_checked", "status"):
            if k not in j:
                err(f"jobs: {j.get('id', '?')} missing {k}")
        check_url(f"job:{j.get('id')}", j.get("apply_url"))
    check_jobs_files()
    check_resume_rules()
    check_sponsors()
    return report()


def check_sponsors() -> None:
    from core import ads
    seen = set()
    for ad in ads.load():
        for pr in ads.problems(ad):
            err(f"sponsors.json {ad.get('id', '?')}: {pr}")
        if ad.get("id") in seen:
            err(f"sponsors.json duplicate id {ad.get('id')}")
        seen.add(ad.get("id"))
        extra = set(ad) - {"id", "advertiser", "title", "text", "url", "placements", "starts", "ends", "reviewed"}
        if extra:
            err(f"sponsors.json {ad.get('id')}: unexpected fields {sorted(extra)} (this file is public: no prices or contracts)")


def check_resume_rules() -> None:
    r = json.loads((ROOT / "data" / "resume_rules.json").read_text(encoding="utf-8"))
    for k in ("limits", "sections", "strong_verbs", "weak_phrases", "weak_starts", "cliches", "unneeded_personal", "gerunds", "stopwords"):
        if k not in r:
            err(f"resume_rules.json: missing {k}")
    for g, v in r.get("gerunds", {}).items():
        if not g.endswith("ing") or not v[:1].isupper():
            err(f"resume_rules.json: bad gerund entry {g}")


def check_jobs_files() -> None:
    from core import jobs as J
    tax = load("job_titles.json")
    if not tax:
        return
    seen = set()
    for c in tax["categories"]:
        for t in c["titles"]:
            if t["title"] in seen:
                err(f"job_titles: duplicate title {t['title']}")
            seen.add(t["title"])
    cats = {c["id"] for c in tax["categories"]}
    ok = {k: {x[0] for x in tax[k]} for k in ("emp_types", "work_modes", "exp_levels", "intl", "support")}
    rows = load("employer_jobs.json") or []
    for j in rows:
        for k in ("id", "title", "company", "category", "emp_type", "work_mode", "location", "exp_level", "apply", "posted", "expires", "status"):
            if k not in j:
                err(f"employer_jobs: {j.get('id', '?')} missing {k}")
        if j.get("category") not in cats:
            err(f"employer_jobs:{j.get('id')}: unknown category")
        for k, field in (("emp_types", "emp_type"), ("work_modes", "work_mode"), ("exp_levels", "exp_level")):
            if j.get(field) not in ok[k]:
                err(f"employer_jobs:{j.get('id')}: bad {field}")
        blob = " ".join(str(j.get(k, "")) for k in ("title", "description", "apply"))
        if J.scan(blob)["block"]:
            err(f"employer_jobs:{j.get('id')}: fee/guarantee language found")
        for k in ("chat_id", "work_email"):
            if k in j:
                err(f"employer_jobs:{j.get('id')}: private field {k} must not be published")


def report() -> int:
    if errors:
        print(f"{len(errors)} problem(s):")
        for e in errors:
            print(" -", e)
        return 1
    print("Data OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
