"""The audit record: one line per action in audit.jsonl, never message text or file contents."""
import datetime
import json

import settings


def audit(name, status, asked):
    """Appends what an action did to audit.jsonl: never message text or file contents, only each Allow card's first
    line (what and where) and the answer to it."""
    line = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "tool": name, "status": status,
            "asked": [{"what": what, "allowed": ok} for what, ok in asked]}
    try:
        with open(settings.AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as e:  # the record is for the user to look back at; not having it doesn't stop the work
        print(f"audit: {e!r}", flush=True)
