"""Record that a person checked a record against its official source.

    python tools/mark_verified.py exam cuet-ug
    python tools/mark_verified.py skill python --note "links checked"

Only run this after you have actually opened the official page and compared every claim.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.content import Content  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("kind", choices=["exam", "skill", "career", "country"])
ap.add_argument("id")
ap.add_argument("--note", default="")
ap.add_argument("--yes", action="store_true", help="skip the confirmation question")
args = ap.parse_args()

if not Content().get(args.kind, args.id):
    sys.exit(f"No {args.kind} record with id {args.id!r}")
if not args.yes and input("Did you compare this record with the official source today? [y/N] ").lower() != "y":
    sys.exit("Not recorded.")
path = ROOT / "data" / "verification.json"
ledger = json.loads(path.read_text(encoding="utf-8"))
ledger[f"{args.kind}:{args.id}"] = {"date": date.today().isoformat(), "note": args.note}
path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("Recorded.")
