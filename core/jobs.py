"""Job-board logic shared by the bot, the exporter and the website builder.

Covers: option lists, job-title normalisation, scam/fee screening, salary parsing,
filtering, and explainable candidate-to-job matching.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAX = json.loads((ROOT / "data" / "job_titles.json").read_text(encoding="utf-8"))

CATEGORIES = {c["id"]: c for c in TAX["categories"]}
OPTS = {k: TAX[k] for k in ("emp_types", "work_modes", "exp_levels", "availability", "intl", "support")}
LABEL = {k: dict(v) for k, v in OPTS.items()}
LABEL["category"] = {c["id"]: c["name"] for c in TAX["categories"]}

JOB_LIFETIME_DAYS = 30


def label(kind: str, key: str) -> str:
    return LABEL.get(kind, {}).get(key, key or "")


def clean(text: str, maxlen: int) -> str:
    """Strip control characters, collapse whitespace, cap the length."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text or ""))
    return re.sub(r"[ \t]+", " ", text).strip()[:maxlen]


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#]+", (text or "").lower())


# --------------------------------------------------------------------------- titles
def canonical_title(raw: str, category: str | None = None) -> str | None:
    """Map free-text titles like 'Sr. Python Developer' to a standard role for filtering."""
    raw_l = " " + " ".join(tokens(raw)) + " "
    best, best_score = None, 0
    cats = [CATEGORIES[category]] if category in CATEGORIES else TAX["categories"]
    for cat in cats:
        for t in cat["titles"]:
            score = 0
            for phrase in [t["title"].lower(), *t["aliases"]]:
                p = " " + " ".join(tokens(phrase)) + " "
                if p in raw_l:
                    score = max(score, 10 + len(p))
            if score > best_score:
                best, best_score = t["title"], score
    return best


def roles_for(category: str) -> list[str]:
    return [t["title"] for t in CATEGORIES[category]["titles"]] if category in CATEGORIES else []


# --------------------------------------------------------------------------- safety
BLOCK_PATTERNS = [
    (r"registration\s+fee", "asks candidates for a registration fee"),
    (r"(security|refundable)\s+deposit", "asks candidates for a deposit"),
    (r"(processing|training|joining|application|interview|kit|uniform|id\s*card)\s+(fee|charge|charges|cost)", "asks candidates to pay a fee"),
    (r"\bpay\s+(rs\.?|inr|₹|\$)?\s*\d", "asks candidates to pay money"),
    (r"(pay|deposit|transfer)\s+(to|before)\s+(join|start|get)", "asks candidates to pay before joining"),
    (r"guaranteed\s+(job|placement|income|salary)", "promises a guaranteed outcome"),
    (r"100\s*%\s*(placement|job)", "promises a guaranteed outcome"),
    (r"(earn|income)\s+(up\s+to\s+)?(rs\.?|inr|₹|\$)?\s*\d[\d,]*\s*(per|a|/)\s*(day|daily|hour)", "income-per-day style promise"),
    (r"work\s+from\s+home.{0,40}(earn|income).{0,20}(daily|weekly)", "income-per-day style promise"),
]
FLAG_PATTERNS = [
    (r"whatsapp", "asks to continue on WhatsApp"),
    (r"\btelegram\b.{0,15}(@|t\.me)", "asks to continue on Telegram"),
    (r"(no|without)\s+(interview|experience\s+needed\s+high)", "no-interview promise"),
    (r"\bimmediate\s+joining\b.{0,30}\bbonus\b", "joining-bonus pressure"),
    (r"(aadhaar|aadhar|passport|bank\s+account|pan\s+card|otp)", "asks for sensitive documents or codes"),
]
FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.in", "outlook.com", "hotmail.com", "rediffmail.com", "proton.me",
             "protonmail.com", "icloud.com", "live.com", "ymail.com", "aol.com"}


def scan(text: str) -> dict[str, list[str]]:
    """block = reject automatically; flag = show to the moderator."""
    t = text.lower()
    return {"block": sorted({why for pat, why in BLOCK_PATTERNS if re.search(pat, t)}),
            "flag": sorted({why for pat, why in FLAG_PATTERNS if re.search(pat, t)})}


def valid_email(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}", s or ""))


def valid_https_url(s: str) -> bool:
    return bool(re.fullmatch(r"https://[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}(:\d+)?(/[^\s<>\"']*)?", s or "")) and len(s) <= 300


def email_domain(s: str) -> str:
    return s.rsplit("@", 1)[-1].lower() if "@" in s else ""


def host_of(url: str) -> str:
    m = re.match(r"https://([^/:]+)", url or "")
    return (m.group(1).lower() if m else "").removeprefix("www.")


def domain_matches(email: str, website: str) -> bool:
    e, w = email_domain(email), host_of(website)
    return bool(e and w and (e == w or e.endswith("." + w) or w.endswith("." + e)))


# --------------------------------------------------------------------------- salary
def parse_salary(text: str) -> dict | None:
    """'400000-600000 INR year' -> {min, max, currency, period}. Returns None if unreadable."""
    m = re.fullmatch(r"\s*([\d,]+(?:\.\d+)?)\s*(?:-|–|to)\s*([\d,]+(?:\.\d+)?)\s*([A-Za-z]{3})?\s*(?:per|/)?\s*(year|yr|annum|month|mo|hour|hr)?\s*", text or "")
    if not m:
        return None
    lo, hi = float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))
    if lo <= 0 or hi < lo or hi > 1e9:
        return None
    per = {"yr": "year", "annum": "year", "mo": "month", "hr": "hour"}.get((m.group(4) or "year").lower(), (m.group(4) or "year").lower())
    return {"min": lo, "max": hi, "currency": (m.group(3) or "INR").upper(), "period": per}


def salary_text(s: dict | None) -> str:
    if not s:
        return "Not stated"
    return f"{s['currency']} {s['min']:,.0f} - {s['max']:,.0f} per {s['period']}"


# --------------------------------------------------------------------------- filtering
def normalise_public(j: dict) -> dict:
    """Give ingested and employer-posted jobs one shape for filtering and display."""
    out = {"id": j["id"], "title": j["title"], "role": j.get("role") or canonical_title(j["title"], j.get("category")) or "",
           "company": j["company"], "category": j.get("category", ""), "emp_type": j.get("emp_type", ""),
           "work_mode": j.get("work_mode", ""), "location": j.get("location", ""), "exp_level": j.get("exp_level", ""),
           "skills": j.get("skills", []), "salary": j.get("salary"), "intl": j.get("intl", ""), "support": j.get("support", ""),
           "apply": j.get("apply") or j.get("apply_url", ""), "description": j.get("description", ""),
           "posted": j.get("posted") or j.get("first_seen", ""), "expires": j.get("expires", ""),
           "source": j.get("source", ""), "verified_org": bool(j.get("verified_org", False)),
           "status": j.get("status", "approved")}
    return out


def filter_jobs(jobs: list[dict], f: dict, today: str | None = None) -> list[dict]:
    """f keys (all optional): q, category, role, emp_type, work_mode, exp_level, location, intl,
    posted_days, has_salary. Matching is AND across keys."""
    today_d = date.fromisoformat(today) if today else date.today()
    qt = tokens(f.get("q", ""))
    out = []
    for j in jobs:
        if j.get("status") not in ("approved", "link_checked", "employer_confirmed"):
            continue
        if j.get("expires") and j["expires"] < today_d.isoformat():
            continue
        if f.get("category") and j["category"] != f["category"]:
            continue
        if f.get("role") and j["role"] != f["role"]:
            continue
        if f.get("emp_type") and j["emp_type"] != f["emp_type"]:
            continue
        if f.get("work_mode") and j["work_mode"] != f["work_mode"]:
            continue
        if f.get("exp_level") and j["exp_level"] not in (f["exp_level"], "any"):
            continue
        if f.get("intl") and j["intl"] != f["intl"]:
            continue
        if f.get("has_salary") and not j["salary"]:
            continue
        if f.get("location") and f["location"].lower() not in j["location"].lower() and j["work_mode"] != "remote":
            continue
        if f.get("posted_days") and j["posted"] and \
                date.fromisoformat(j["posted"]) < today_d - timedelta(days=int(f["posted_days"])):
            continue
        if qt:
            hay = set(tokens(" ".join([j["title"], j["role"], j["company"], " ".join(j["skills"]), j["location"]])))
            if not all(any(t in h or h.startswith(t) for h in hay) for t in qt):
                continue
        out.append(j)
    return sorted(out, key=lambda j: (j["posted"] or ""), reverse=True)


def parse_query(text: str) -> dict:
    """Turn '/jobs remote python fresher internship pune' into filters + free text."""
    f: dict = {}
    rest = []
    words = {**{lab.lower().split()[0]: ("emp_type", k) for k, lab in OPTS["emp_types"]},
             "remote": ("work_mode", "remote"), "hybrid": ("work_mode", "hybrid"), "onsite": ("work_mode", "onsite"),
             "fresher": ("exp_level", "fresher"), "freshers": ("exp_level", "fresher"),
             "internship": ("emp_type", "internship"), "apprenticeship": ("emp_type", "apprenticeship"),
             "freelance": ("emp_type", "freelance"), "contract": ("emp_type", "contract"),
             "international": ("intl", "open_international")}
    for w in tokens(text):
        if w in words and words[w][0] not in f:
            f[words[w][0]] = words[w][1]
        else:
            rest.append(w)
    if rest:
        f["q"] = " ".join(rest)
    return f


# --------------------------------------------------------------------------- matching
EXP_RANK = {"fresher": 0, "junior": 1, "mid": 2, "senior": 3}


def match_score(job: dict, cand: dict) -> tuple[int, list[str]]:
    """Explainable score. Never used to reject anyone; only to order suggestions."""
    score, why = 0, []
    ctoks = set(tokens(" ".join(cand.get("titles", []) if isinstance(cand.get("titles"), list) else [cand.get("titles", "")])))
    jtoks = set(tokens(job["title"] + " " + job["role"]))
    common = ctoks & jtoks - {"engineer", "executive", "manager", "and", "of", "the"}
    if common:
        score += 5 + len(common); why.append("job title matches your target roles")
    elif cand.get("category") and cand["category"] == job["category"]:
        score += 2; why.append("same field as your preference")
    cs = set(tokens(" ".join(cand.get("skills", []))))
    js = set(tokens(" ".join(job["skills"])))
    sk = cs & js
    if sk:
        score += 2 * len(sk); why.append("matching skills: " + ", ".join(sorted(sk)[:5]))
    if job["exp_level"] in ("any", cand.get("exp_level")):
        score += 2; why.append("experience level fits")
    elif job["exp_level"] in EXP_RANK and cand.get("exp_level") in EXP_RANK and abs(EXP_RANK[job["exp_level"]] - EXP_RANK[cand["exp_level"]]) == 1:
        score += 1; why.append("close to your experience level")
    cloc = (cand.get("location") or "").lower()
    if job["work_mode"] == "remote" and cand.get("work_mode") in ("remote", "any", None, ""):
        score += 2; why.append("remote role")
    elif cloc and cloc in job["location"].lower():
        score += 3; why.append("in your preferred location")
    return score, why
