"""The link to the LuckyLook phone app (mobile/). Off until Settings › Phone switches it on.

This PC's side listens on 127.0.0.1 only. Tailscale hands it what arrives from the owner's own Tailscale devices
(`tailscale serve --tcp`), encrypted all the way: nothing is open to the internet or the local network, and Windows
Firewall needs no new rule. On top of that every phone is paired: Settings shows a code (as a QR too) that works once,
for PAIR_SECONDS; the phone gets a key of its own for it. Only the key's hash is kept here (memory/phones.key), and
removing a phone in Settings ends what it was doing at once.

Every call is a POST with JSON both ways. A question runs as a job with numbered events, which the phone fetches with
/events (waiting up to WAIT seconds): a phone that loses the connection asks again from the last event it saw, so no
answer or Allow request gets lost. An Allow request without an answer in CONFIRM_SECONDS is a Deny.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import money
import settings

PORT = 8770
PAIR_SECONDS, PAIR_TRIES = 300, 5
CONFIRM_SECONDS = 300
WAIT = 25
MAX_BODY = 64_000
PER_HOUR = 120  # questions, from all phones together
KEEP_JOBS = 20
LETTERS = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # nothing that looks like something else
ASK = None  # lucky.py sets: (job, question) -> None, puts events in the job and returns when the answer is there
APP = settings.HERE / "mobile" / "build" / "app" / "outputs" / "apk" / "release"  # the phone app as last built on this PC
CHATS = lambda: []  # noqa: E731  lucky.py sets these two: the saved chats, and one chat's [{"q", "a"}]
CHAT = lambda cid: []  # noqa: E731
CHANGED = lambda: None  # noqa: E731  lucky.py sets: a phone was added, removed or reported how it is
_state = {"server": None, "pair": None, "times": [], "jobs": {}, "seen": {}}
_lock = threading.RLock()


# ---------- paired phones ----------

def phones_file():
    return settings.MEMORY_DB.with_name("phones.key")  # (.key: never indexed or read by the AI, and not in backups)


def phones():
    """{id: {"name", "added", "key" (its hash), "health"}}"""
    try:
        return json.loads(phones_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def new_code():
    """A code for pairing one phone, shown in Settings: what the phone needs to know, as text for the QR too."""
    ip = address()
    code = "".join(secrets.choice(LETTERS) for _ in range(10))
    _state["pair"] = {"code": code, "until": time.time() + PAIR_SECONDS, "tries": PAIR_TRIES}
    return {"address": f"{ip}:{PORT}", "code": f"{code[:5]}-{code[5:]}", "seconds": PAIR_SECONDS, "qr": f"luckylook:{ip}:{PORT}:{code}"}


def pair(code, name):
    """The phone's key, or None if the code is wrong, used or too old."""
    given = re.sub(r"[^A-Z0-9]", "", str(code).upper())
    with _lock:
        p = _state["pair"]
        if not p or time.time() > p["until"] or p["tries"] <= 0:
            return None
        p["tries"] -= 1
        if not secrets.compare_digest(given, p["code"]):
            return None
        _state["pair"] = None  # works once
        key, pid = secrets.token_urlsafe(32), secrets.token_hex(4)
        name = " ".join(re.sub(r"[^\w .()+'-]", "", str(name)).split())[:40] or "Phone"
        settings.save_file(phones_file(), {**phones(), pid: {"name": name, "added": time.time(), "key": digest(key)}})
    CHANGED()
    return key


def remove(pid):
    """Forgets a phone: its key stops working, and what it was doing ends (an open Allow request counts as Deny)."""
    with _lock:
        settings.save_file(phones_file(), {k: v for k, v in phones().items() if k != pid})
        jobs = [j for j in _state["jobs"].values() if j.phone == pid]
    money.forget(pid)
    for j in jobs:
        j.end()


def who(key):
    """The id of the phone this key belongs to, or None."""
    given = digest(key or "")
    found = None
    for pid, p in phones().items():
        if secrets.compare_digest(p["key"], given):
            found = pid
    return found


# ---------- questions ----------

class Job:
    """One question from a phone and everything that happened to it, as numbered events."""

    def __init__(self, phone, chat):
        self.id, self.phone, self.chat = secrets.token_hex(8), phone, chat
        self.events, self.new, self.stop = [], threading.Condition(), threading.Event()
        self.waiting = {}  # Allow requests: id -> (event, [answer])
        self.over = False

    def add(self, kind, **data):
        with self.new:
            last = self.events[-1] if self.events else None
            if kind == "done":
                self.over = True
            self.events.append({"n": last["n"] + 1 if last else 1, "kind": kind, **data})
            self.new.notify_all()

    def after(self, n, wait=WAIT):
        """The events after number n; waits a while for the next if there are none yet."""
        with self.new:
            self.new.wait_for(lambda: len(self.events) > n or self.over, wait)
            return self.events[n:]

    def confirm(self, text):
        """The Allow request, on the phone. True only after its Allow."""
        cid, done, answer = secrets.token_hex(4), threading.Event(), []
        first, _, rest = text.strip().partition("\n\n")
        self.waiting[cid] = (done, answer)
        if self.stop.is_set():
            return False
        self.add("allow", id=cid, title=first, text=rest)
        done.wait(CONFIRM_SECONDS)
        self.waiting.pop(cid, None)
        ok = bool(answer and answer[0]) and not self.stop.is_set()
        self.add("decided", id=cid, ok=ok)
        return ok

    def decide(self, cid, ok):
        done, answer = self.waiting.get(cid, (None, None))
        if not done or answer:
            return False
        answer.append(ok is True)
        done.set()
        return True

    def end(self):
        self.stop.set()
        for done, _ in list(self.waiting.values()):
            done.set()


def ask(phone, text, chat):
    with _lock:
        now = time.time()
        _state["times"] = [t for t in _state["times"] if now - t < 3600]
        if len(_state["times"]) >= PER_HOUR:
            raise Refused(429, f"That's {PER_HOUR} questions this hour, the limit. Try again later.")
        _state["times"].append(now)
        job = Job(phone, chat if re.fullmatch(r"[0-9a-f]{12}", chat or "") else secrets.token_hex(6))
        jobs = _state["jobs"]
        jobs[job.id] = job
        for old in [k for k, j in jobs.items() if j.over][:max(0, len(jobs) - KEEP_JOBS)]:
            del jobs[old]

    def go():
        try:
            ASK(job, text)
        except Exception as e:
            print(f"link: {e!r}", flush=True)
            job.add("note", text=f"Something went wrong: {type(e).__name__}")
        finally:
            job.add("done")
    threading.Thread(target=go, daemon=True, name="link-ask").start()
    return job


# ---------- the calls ----------

class Refused(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def status():
    import modes
    import pc_events
    import today
    p = pc_events.power_now()
    return {"pc": socket.gethostname(), "mode": modes.CURRENT, "battery": p.get("battery_pct"), "charging": bool(p.get("on_ac")), "today": today.summary_line()}


def newest():
    """The phone app built on this PC, for phones to update themselves: {"version", "name", "size"}, or None."""
    try:
        e = json.loads((APP / "output-metadata.json").read_text(encoding="utf-8"))["elements"][0]
        return {"version": int(e["versionCode"]), "name": str(e["versionName"]), "size": (APP / "app-release.apk").stat().st_size}
    except (OSError, ValueError, KeyError, IndexError):
        return None


HEALTH = {"level": int, "charging": bool, "temp": float, "free": int, "total": int, "model": str, "android": str,
          "frames": int, "slow": int, "build": int, "raster": int}  # (how smoothly the app runs: 9 of 10 frames took at most build and raster µs)


def call(path, body, key):
    """The answer to one call from a phone, as a dict (or bytes: the app file). Raises Refused."""
    if path == "/pair":
        got = pair(body.get("code", ""), body.get("name", ""))
        if not got:
            time.sleep(0.5)
            raise Refused(403, "That code is wrong or no longer works. Get a new one in LuckyLook on your PC: Settings › Phone.")
        return {"key": got, "pc": socket.gethostname()}
    phone = who(key)
    if not phone:
        raise Refused(401, "This phone isn't paired with LuckyLook (any more).")
    _state["seen"][phone] = time.time()
    if path == "/hello":
        busy = [{"job": j.id, "chat": j.chat} for j in list(_state["jobs"].values()) if j.phone == phone and not j.over]
        return {**status(), "running": busy, "app": newest()}
    if path == "/app":
        if not newest():
            raise Refused(404, "There's no app file on the PC.")
        return (APP / "app-release.apk").read_bytes()  # (Android itself refuses one that isn't signed with the same key)
    if path == "/ask":
        text = str(body.get("text", "")).strip()
        if not text or not ASK:
            raise Refused(400, "Nothing was asked." if not text else "LuckyLook is still starting. Try again in a moment.")
        job = ask(phone, text[:8000], str(body.get("chat") or ""))
        return {"job": job.id, "chat": job.chat}
    if path in ("/events", "/decide", "/stop"):
        job = _state["jobs"].get(str(body.get("job")))
        if not job or job.phone != phone:
            raise Refused(404, "That question isn't here any more. Its answer, if there was one, is in the chat.")
        if path == "/events":
            got = job.after(max(0, int(body.get("after", 0))))
            if not who(key):  # removed while it waited
                raise Refused(401, "This phone was removed in LuckyLook's Settings.")
            return {"events": got, "over": job.over}
        if path == "/decide":
            return {"ok": job.decide(str(body.get("id")), body.get("ok"))}
        job.end()
        return {"ok": True}
    if path == "/chats":
        return {"chats": CHATS()[:100]}
    if path == "/chat":
        if not re.fullmatch(r"[0-9a-f]{12}", str(body.get("chat"))):
            raise Refused(400, "No such chat.")
        return {"turns": CHAT(body["chat"])}
    if path == "/money":
        rows = body.get("rows")
        if not isinstance(rows, list) or not all(isinstance(r, dict) and {"id", "at", "n", "out", "who"} <= set(r) for r in rows):
            raise ValueError
        money.take(phone, body.get("first") is True, body.get("on") is True, rows)
        return {"ok": True}
    if path == "/health":
        health = {k: kind(body[k]) if kind is not str else str(body[k])[:60] for k, kind in HEALTH.items() if body.get(k) is not None}
        with _lock:
            all_ = phones()
            if phone in all_:
                all_[phone]["health"] = {**health, "at": time.time()}
                settings.save_file(phones_file(), all_)
        CHANGED()
        return {"ok": True}
    raise Refused(404, "This LuckyLook doesn't know that yet. Update it on your PC.")


class Handler(BaseHTTPRequestHandler):
    timeout = 40  # seconds for a phone that opened a connection and says nothing
    server_version, sys_version = "LuckyLook", ""

    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= MAX_BODY:
                raise Refused(413, "That's too long.")
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            code, out = 200, call(self.path, body, self.headers.get("Authorization", "").removeprefix("Bearer "))
        except Refused as e:
            code, out = e.code, {"error": str(e)}
        except (ValueError, TypeError):
            code, out = 400, {"error": "LuckyLook didn't understand that."}
        except Exception as e:
            print(f"link: {self.path[:20]!r}: {e!r}", flush=True)
            code, out = 500, {"error": "Something went wrong on the PC."}
        data = out if isinstance(out, bytes) else json.dumps(out, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/octet-stream" if isinstance(out, bytes) else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:  # the phone went away: it asks again
            pass


# ---------- on and off ----------

def tailscale(*args):
    exe = shutil.which("tailscale") or os.path.expandvars(r"%ProgramFiles%\Tailscale\tailscale.exe")
    if not os.path.exists(exe):
        raise ValueError("Tailscale isn't installed on this PC. Get it from tailscale.com/download, on your phone too.")
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, creationflags=settings.NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise ValueError("Tailscale didn't answer. Open it from the tray, check that it's connected, and try again.") from None
    if r.returncode:
        if re.search(r"NoState|NeedsLogin|Stopped|stopped|Logged out|not logged in|no current Tailscale IPs", r.stderr + r.stdout):
            raise ValueError("Tailscale isn't connected on this PC. Open Tailscale from the tray, sign in and connect, then switch this on again.")
        raise ValueError(f"Tailscale said: {(r.stderr or r.stdout).strip()[:200] or 'no'}")
    return r.stdout


def address():
    ip = tailscale("ip", "-4").split()
    if not ip:
        raise ValueError("Tailscale isn't connected on this PC. Open it from the tray and sign in.")
    return ip[0]


def start():
    """Listens, and has Tailscale hand over what comes for PORT. Raises ValueError with why not."""
    address()
    with _lock:
        if not _state["server"]:
            try:
                server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
            except OSError:
                raise ValueError(f"Another program is using port {PORT}, which the phone link needs.") from None
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True, name="link").start()
            _state["server"] = server
    try:
        tailscale("serve", "--bg", f"--tcp={PORT}", f"tcp://127.0.0.1:{PORT}")
    except ValueError:
        close()
        raise


def close():
    with _lock:
        server, _state["server"], _state["pair"] = _state["server"], None, None
    for j in list(_state["jobs"].values()):
        j.end()
    if server:
        server.shutdown()
        server.server_close()


def stop():
    """Switched off: nothing listens, and Tailscale no longer hands anything over."""
    close()
    try:
        tailscale("serve", f"--tcp={PORT}", "off")
    except ValueError as e:  # e.g. Tailscale isn't running: with nothing listening here, it leads nowhere
        print(f"link: {e}", flush=True)
