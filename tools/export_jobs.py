"""Manual export of approved employer jobs from the bot database to data/employer_jobs.json.
Use this if you do not set up automatic GitHub publishing.   python tools/export_jobs.py [db_path]"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from bot.db import DB  # noqa: E402

db = DB(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "var" / "bot.sqlite3"))
db.hr.expire_old()
jobs = db.hr.public_jobs()
(ROOT / "data" / "employer_jobs.json").write_text(json.dumps(jobs, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Exported {len(jobs)} job(s). Commit and push to publish.")
