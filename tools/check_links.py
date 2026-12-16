"""Link checker.

    python tools/check_links.py --site dist          # internal links in the built site (must all pass)
    python tools/check_links.py --external           # official URLs in data/ (network needed)
    python tools/check_links.py --external --strict  # fail on any non-2xx/3xx (default tolerates 403/405/429)

Many official sites block automated requests, so 403/405/429 are reported as warnings unless --strict.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (compatible; CareerPlatformLinkCheck/1.0)"


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            self.ids.add(d["id"])
        for k in ("href", "src"):
            if d.get(k):
                self.urls.append(d[k])


def check_site(site: Path) -> list[str]:
    problems: list[str] = []
    pages = {p: _Links() for p in site.rglob("*.html")}
    for p, parser in pages.items():
        parser.feed(p.read_text(encoding="utf-8"))
    for p, parser in pages.items():
        for u in parser.urls:
            if re.match(r"^(https?:|mailto:|tel:|javascript:|data:)", u):
                continue
            target, frag = urldefrag(u)
            path = (p.parent / target).resolve() if target else p
            if path.is_dir():
                path = path / "index.html"
            if not path.exists():
                problems.append(f"{p.relative_to(site)}: broken link {u}")
            elif frag and path in pages and frag not in pages[path].ids:
                problems.append(f"{p.relative_to(site)}: missing anchor {u}")
    return problems


def collect_urls() -> dict[str, str]:
    urls: dict[str, str] = {}
    D = ROOT / "data"

    def walk(o, label):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("url", "official_url", "study_portal", "visa_url") and isinstance(v, str):
                    urls[v] = label + ":" + str(o.get("id") or o.get("name") or "")
                else:
                    walk(v, label)
        elif isinstance(o, list):
            for i in o:
                walk(i, label)
    for f in ("exams", "skills", "countries", "portals", "finance", "pathways"):
        walk(json.loads((D / f"{f}.json").read_text(encoding="utf-8")), f)
    return urls


def fetch(url: str, timeout: int = 20) -> int:
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 501):
                continue
            return e.code
        except Exception:                                  # noqa: BLE001
            if method == "HEAD":
                continue
            return 0
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site")
    ap.add_argument("--external", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    bad = 0
    if a.site:
        probs = check_site(Path(a.site))
        for p in probs:
            print("BROKEN", p)
        print(f"Internal links: {len(probs)} problem(s)")
        bad += len(probs)
    if a.external:
        soft = {403, 405, 429}
        for url, label in sorted(collect_urls().items()):
            code = fetch(url)
            ok = 200 <= code < 400
            warn = code in soft and not a.strict
            print(("OK   " if ok else "WARN " if warn else "FAIL ") + f"{code or 'ERR'} {url}  [{label}]")
            if not ok and not warn:
                bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
