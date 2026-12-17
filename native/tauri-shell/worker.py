"""The experiment's Python worker: one JSON request per line on stdin, one reply per line on stdout. Runs LuckyLook's
own execution.run_tool, for reading tools only, and denies any Allow card (it can't show one)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import execution  # noqa: E402
import permissions  # noqa: E402

permissions.CONFIRM = lambda text: False
READ = {name for name, risk in permissions.RISK.items() if risk == "read"}
for line in sys.stdin:
    try:
        req = json.loads(line)
        if req.get("tool") not in READ:
            out = {"status": "refused", "text": "only reading tools in this experiment"}
        else:
            r = execution.run_tool(req["tool"], req.get("args") or {})
            out = {"status": r.status, "text": str(r)}
    except Exception as e:
        out = {"status": "error", "text": repr(e)}
    print(json.dumps(out), flush=True)
