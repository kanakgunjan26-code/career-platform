"""Rule-based resume checker, bullet helper and cover-letter template.

Runs entirely in memory. Nothing here stores, logs or sends the text anywhere.
It is a checklist, not AI and not what any employer's software computes. The same rules
(data/resume_rules.json) are used by the website tool in site/static/resume.js.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

RULES = json.loads((Path(__file__).resolve().parent.parent / "data" / "resume_rules.json").read_text(encoding="utf-8"))
L = RULES["limits"]
BULLET = re.compile(r"^[\s\-•·–●\*▪>]+")
WORD = re.compile(r"[A-Za-z0-9+#][A-Za-z0-9+#.'\-]*")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _strip_bullet(line: str) -> str:
    return BULLET.sub("", line).strip()


def _words(text: str) -> list[str]:
    return [w.rstrip(".'-") for w in WORD.findall(text)]


def _has_phrase(text_lower: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", text_lower) is not None


def _heading_set(text: str) -> set[str]:
    found = set()
    for raw in text.splitlines():
        line = _strip_bullet(raw).lower().strip(" :|-")
        if not line or len(line.split()) > 4:
            continue
        for sec, names in RULES["sections"].items():
            if line in names:
                found.add(sec)
    return found


def content_lines(text: str) -> list[str]:
    """Lines that look like achievement or description lines (5+ words, not contact lines)."""
    out = []
    for raw in text.splitlines():
        line = _strip_bullet(raw)
        if len(_words(line)) >= 5 and "@" not in line:
            out.append(line)
    return out


def keywords_from(jd: str, n: int = 25) -> list[str]:
    stop = set(RULES["stopwords"])
    cnt = Counter(w.lower() for w in _words(jd) if len(w) >= 3 and w.lower() not in stop and not w.isdigit())
    return [w for w, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def analyse(text: str, jd: str = "") -> dict:
    text = text or ""
    low = text.lower()
    words = _words(text)
    lines = content_lines(text)
    secs = _heading_set(text)
    checks: list[dict] = []

    def add(cid, label, ok, tip, weight):
        checks.append({"id": cid, "label": label, "ok": ok, "tip": tip, "weight": weight})

    n = len(words)
    add("length", f"Length ({n} words)", L["min_words"] <= n <= L["max_words"],
        "Too short: add specific work, projects and results." if n < L["min_words"]
        else "Too long: aim for one page as a fresher, two at most with experience.", 10)
    add("sec_exp", "Experience or projects section", bool(secs & {"experience", "projects"}),
        "Add an Experience, Internship or Projects heading. Freshers can use projects and training.", 10)
    add("sec_edu", "Education section", "education" in secs, "Add an Education heading with course, institute and year.", 8)
    add("sec_skills", "Skills section", "skills" in secs, "Add a Skills heading listing tools and skills you really have.", 10)
    add("email", "Email address present", EMAIL.search(text) is not None,
        "Add a professional email. (If you removed it for privacy before pasting, ignore this.)", 4)

    if lines:
        strong = set(RULES["strong_verbs"])
        starts = sum(1 for l in lines if (_words(l) or [""])[0].lower() in strong)
        nums = sum(1 for l in lines if re.search(r"\d", l))
        add("verbs", f"Lines starting with a strong action verb ({starts}/{len(lines)})",
            starts / len(lines) >= L["strong_start_share"],
            "Start lines with verbs like Built, Led, Reduced, Improved, Organised.", 12)
        add("numbers", f"Lines with numbers or results ({nums}/{len(lines)})", nums / len(lines) >= L["number_share"],
            "Add real numbers where true: how many, how much, how often, how fast, what percent.", 14)
        longl = [l for l in lines if len(_words(l)) > L["long_line_words"]]
        add("long", "No very long lines", not longl, f"{len(longl)} line(s) are over {L['long_line_words']} words. Split them.", 4)
    else:
        add("verbs", "Achievement lines found", False,
            "Write bullet lines of 5 or more words, one achievement per line.", 12)

    weak = [p for p in RULES["weak_phrases"] if _has_phrase(low, p)]
    add("weak", "No weak phrases", not weak, ("Replace: " + ", ".join(weak)) if weak else "", 8)
    cl = [p for p in RULES["cliches"] if _has_phrase(low, p)]
    add("cliche", "No empty buzzwords", not cl, ("Show it with evidence instead of saying: " + ", ".join(cl)) if cl else "", 6)
    fp = re.search(r"(^|\n)\s*[\-•*]?\s*(i|my)\s", low) is not None
    add("pronoun", "No 'I' or 'my' in lines", not fp, "Drop 'I' and 'my'. Write 'Built a tool', not 'I built my tool'.", 4)
    pers = [p for p in RULES["unneeded_personal"] if _has_phrase(low, p)]
    add("personal", "No unneeded personal details", not pers,
        ("Not needed and can invite bias or misuse: " + ", ".join(pers)) if pers else "", 4)

    kw = missing = []
    cover = None
    if jd.strip():
        kw = keywords_from(jd)
        rtoks = {w.lower() for w in words}
        missing = [k for k in kw if k not in rtoks]
        cover = 1 - len(missing) / len(kw) if kw else None
        if cover is not None:
            add("jd", f"Keywords from the job description found ({len(kw) - len(missing)}/{len(kw)})",
                cover >= L["jd_coverage"], "Add the missing words only where they are true for you.", 10)

    scored = [c for c in checks if c["ok"] is not None]
    total = sum(c["weight"] for c in scored)
    got = sum(c["weight"] for c in scored if c["ok"])
    return {"score": round(100 * got / total) if total else 0, "checks": checks, "words": n,
            "keywords": kw, "missing": missing, "coverage": cover}


def improve_lines(text: str, limit: int = 6) -> list[dict]:
    """Suggest fixes for weak lines. Never invents facts or numbers."""
    out = []
    for line in content_lines(text):
        low = line.lower()
        notes, rewrite = [], None
        for ws in RULES["weak_starts"]:
            if low.startswith(ws + " "):
                rest = line[len(ws):].strip()
                parts = rest.split(" ", 1)
                g = RULES["gerunds"].get(parts[0].lower())
                if g:
                    rewrite = g + (" " + parts[1] if len(parts) > 1 else "")
                else:
                    notes.append("Start with what you actually did, using a strong verb (Led, Built, Handled, Reduced...).")
                break
        base = rewrite or line
        if not re.search(r"\d", base):
            notes.append("Add a real result in numbers if you have one: how many, how much, how often, what percent. "
                         "Do not guess or invent a number.")
        if len(_words(base)) > L["long_line_words"]:
            notes.append("Split into two shorter lines.")
        if rewrite or notes:
            out.append({"original": line, "rewrite": rewrite, "notes": notes})
        if len(out) >= limit:
            break
    return out


def _clean(s: str, n: int) -> str:
    return re.sub(r"\s+", " ", s or "").strip()[:n]


def cover_letter(d: dict) -> str:
    name, role, company = _clean(d.get("name"), 60), _clean(d.get("role"), 80), _clean(d.get("company"), 80)
    skills = [_clean(x, 40) for x in (d.get("skills") or []) if _clean(x, 40)][:4]
    ach, why = _clean(d.get("achievement"), 300), _clean(d.get("why"), 300)
    fresher = d.get("level", "fresher") == "fresher"
    sk = ", ".join(skills[:-1]) + (" and " if len(skills) > 1 else "") + skills[-1] if skills else "the skills listed in my resume"
    p = [f"Dear Hiring Manager,",
         f"I am writing to apply for the {role or '[role]'} position at {company or '[company]'}."
         + (f" {why}" if why else " [One sentence: why this company or this role interests you.]")]
    if fresher:
        p.append(f"I am early in my career and I have built my skills in {sk} through my studies and projects. "
                 + (ach if ach else "[One sentence: a project, internship or result that shows these skills, with a number if you have one.]"))
        p.append("I learn quickly, I am willing to be trained on your tools and processes, and I would value the chance to contribute to your team.")
    else:
        p.append(f"My experience includes {sk}. "
                 + (ach if ach else "[One sentence: your strongest result in this area, with a number if you have one.]"))
        p.append(f"I would bring the same focus to {company or 'your team'} and I would welcome a conversation about how I can help.")
    p.append("Thank you for your time and consideration. My resume is attached.")
    p.append(f"Sincerely,\n{name or '[Your name]'}")
    return "\n\n".join(p)
