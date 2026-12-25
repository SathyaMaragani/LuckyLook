"""For app_test.dart: LuckyLook's real phone link (../link.py) on a free port, with a stand-in for the AI and its own
temporary folder. Prints the port and a pairing code, then obeys lines: "pair" (a new code), "drop" (the next calls
fail, as if the connection was lost), "remove" (removes every phone)."""
import socket
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import link  # noqa: E402
import settings  # noqa: E402

settings.MEMORY_DB = Path(tempfile.mkdtemp()) / "memory" / "memory.db"
link.tailscale = lambda *a: "100.64.0.9\n" if a[0] == "ip" else ""
socket.gethostname = lambda: "TEST-PC"
link.status = lambda: {"pc": "TEST-PC", "mode": "balanced", "battery": 81, "charging": True, "today": "2 to-dos due"}
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    link.PORT = s.getsockname()[1]
link.WAIT = 2
real_after, drops = link.Job.after, [0]


def after(self, n, wait=link.WAIT):
    if drops[0]:
        drops[0] -= 1
        raise OSError("lost")  # a 500: the app must try again from where it was
    return real_after(self, n, 2)


def answer(job, q):
    job.add("step", text="Looking")
    job.add("text", text="First **tr")
    time.sleep(0.2)
    ok = job.confirm("delete old.log\n\nIt goes to the Recycle Bin.") if "delete" in q else None
    job.add("answer", text=f"You asked: **{q}** ({ok})")


link.Job.after, link.ASK = after, answer
link.CHATS = lambda: [{"id": "0123456789ab", "title": "Yesterday", "when": 0, "pinned": False}]
link.CHAT = lambda cid: [{"q": "old question", "a": "old answer"}]
link.APP = Path(tempfile.mkdtemp())
link.start()
print(link.PORT, link.new_code()["code"], flush=True)
for line in sys.stdin:
    what = line.strip()
    if what == "pair":
        print(link.new_code()["code"], flush=True)
    elif what == "build":
        (link.APP / "app-release.apk").write_bytes(b"PK" * 50000)
        (link.APP / "output-metadata.json").write_text('{"elements": [{"versionCode": 9, "versionName": "0.9"}]}')
        print("ok", flush=True)
    elif what == "drop":
        drops[0] = 2
        print("ok", flush=True)
    elif what == "money":
        print(link.money.spending().split("\n")[1] if link.money.there() else "nothing", flush=True)
    elif what == "phones":
        print(repr([(p["name"], p.get("health", {}).get("level")) for p in link.phones().values()]), flush=True)
    elif what == "remove":
        for p in link.phones():
            link.remove(p)
        print("ok", flush=True)
