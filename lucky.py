"""LuckyLook: the popup (Ctrl+Alt+L), the tab at the top of the screen and the app window, drawn by Windows' own web
view (WebView2, through pywebview) as Apple-style frosted glass. It also keeps the index of the drives up to date.

Run:  pythonw lucky.py          (no console window; errors go to lucky.log)
      pythonw lucky.py --app    (opens the app window; starts LuckyLook first if it isn't running)
"""
import base64
import collections
import contextlib
import datetime
import ctypes
import functools
import html
import json
import os
import queue
import re
import shutil
import sqlite3
import string
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).parent
LOG = HERE / "lucky.log"
LOG_BYTES = 1_000_000  # at start, a longer log is cut to its last quarter


class Stamped:
    """lucky.log with the date and time at the start of every line."""
    def __init__(self, f):
        self.f, self.fresh = f, True

    def write(self, s):
        for part in s.splitlines(keepends=True):
            if self.fresh:
                self.f.write(time.strftime("%Y-%m-%d %H:%M:%S "))
            self.f.write(part)
            self.fresh = part.endswith("\n")
        return len(s)

    def flush(self):
        self.f.flush()

    def __getattr__(self, name):  # encoding, fileno, isatty…: the file's own
        return getattr(self.f, name)


if sys.stderr is None:  # pythonw has no console
    if LOG.exists() and LOG.stat().st_size > LOG_BYTES:
        LOG.write_bytes(LOG.read_bytes()[-LOG_BYTES // 4:])
    sys.stdout = sys.stderr = Stamped(open(LOG, "a", encoding="utf-8", buffering=1))
# numpy's maths library reserves memory for a thread per CPU core (500 MB on 16 threads); LuckyLook's sums are tiny
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import webview  # noqa: E402

import agent  # noqa: E402
import audit  # noqa: E402
import automations  # noqa: E402
import backup  # noqa: E402
import browser  # noqa: E402
import connectors  # noqa: E402
import workspace  # noqa: E402
import events  # noqa: E402
import execution  # noqa: E402
import media  # noqa: E402
import memory  # noqa: E402
import tasks  # noqa: E402
import today  # noqa: E402
import workflows  # noqa: E402
import modes  # noqa: E402
import pc_events  # noqa: E402
import phone  # noqa: E402
import link  # noqa: E402
import permissions  # noqa: E402
import settings  # noqa: E402
import setup_check  # noqa: E402
import registry  # noqa: E402
import sources  # noqa: E402
import tools_actions  # noqa: E402
import tools_computer  # noqa: E402
import tools_local  # noqa: E402
import tools_web  # noqa: E402
import indexer  # noqa: E402
import tg  # noqa: E402
import undo  # noqa: E402
import voice  # noqa: E402

MOD_NOREPEAT, WM_HOTKEY = 0x4000, 0x312
NEW_ASK_KEY = 0x8001  # WM_APP + 1, to the hotkey thread: the shortcut for selected text changed
HOTKEY = "Ctrl+Alt+L"  # change it from the tray menu (saved in local_settings.py)
ASK_KEYS = ("Ctrl+Alt+K", "Ctrl+Alt+J", "Ctrl+Shift+Space", "Ctrl+Alt+Space")  # to ask about the selected text (Settings › General)
READY_SECONDS = 8  # an answer that took longer than this says it's ready, if you're in another window by then
CHAT = HERE / "chat.json"  # the popup's conversation, so it's still there after a restart
CHATS = HERE / "chats"  # the app's conversations, one file each
VOICES = [("af_heart", "Heart (American)"), ("af_bella", "Bella (American)"), ("af_sarah", "Sarah (American)"),
          ("bf_emma", "Emma (British)"), ("bf_isabella", "Isabella (British)"), ("hf_alpha", "Alpha (Hindi)")]
PREFS = HERE / "prefs.json"  # what the toggles were left at: speak answers, listen for "Hey Lucky"
DOWNLOADS = Path.home() / "Downloads"  # exported chats go here
PASTED = HERE / "pasted"  # pictures pasted into a question: kept, as follow-up questions may need them again
REINDEX_HOURS = 6  # a full pass of all drives this often (and from the tray menu: Reindex now)
LIVE = False  # True: also watch for changes, so a file you save, rename or delete shows up within LIVE_SECONDS.
LIVE_SECONDS = 5  # Costs a little CPU all the time, noticeable on battery.
IDLE_MINUTES = 2  # pictures get described (graphics card busy) only after this long without mouse or keyboard
MAX_DEFER = settings.MAX_DEFER_HOURS * 3600
REMIND_CHECK = 300  # seconds: reminders also checked this often, in case the PC slept without Windows saying so
KEEP_HISTORY = 12  # messages of earlier conversation sent along with each question
APPROVAL_SECONDS = 300  # an Allow/Deny card left unanswered this long counts as Deny
WIDGET = True  # tab hanging off the top of the screen: hover pulls it down, click opens the popup (/widget hides it)
PEEK = 5  # pixels of the tab left on screen while it's tucked away
POPUP = (860, 600)  # width, height (at 100% screen scale)
APP = (1180, 760)
TAB = (168, 46)
FROST_SECONDS = 1  # how often the popup's glass catches up with what's behind it while it's open
FROST_K = 16  # the glass is the screen behind, shrunk this many times; the page enlarges and blurs it
SEND_SECONDS = 0.08  # streamed text goes to the window this often
EDGE = 0x00423C3C  # hairline border, 0x00BBGGRR
SCREENSHOTS = os.environ.get("LUCKYLOOK_SCREENSHOTS", "")  # for README pictures: windows show up in screenshots, and
# the next window to open asks this question by itself ("1": none)
# a path in backticks (may contain spaces), or a bare path (no spaces)
PATH_RE = re.compile(r"`([A-Za-z]:\\[^`\n]*)`|\b([A-Za-z]:\\[^\s`\"'<>|*?]*)")

try:
    from local_settings import *  # noqa: F401,F403  your own settings, never uploaded
except ImportError:
    pass

DEFAULT_MODEL, DEFAULT_HISTORY = settings.MODEL, settings.HISTORY  # before the Settings page's choices
SWITCHES = {"think": (settings, "THINK"), "route": (settings, "ROUTE"), "computer": (settings, "COMPUTER"),
            "gaming_unload": (settings, "GAMING_UNLOAD")}  # Settings page: name -> where it lives
SLIDERS = {"speed": (voice, "SPEED", 0.7, 1.4), "pause": (voice, "SILENCE_SECONDS", 0.5, 2.5)}  # and the range allowed
NUMBERS = {"context": (settings, "NUM_CTX", (16384, 24576, 32768)), "sends": (tg, "SENDS_PER_HOUR", (1, 3, 5, 10)),  # the choices
           "hours": (sys.modules[__name__], "REINDEX_HOURS", (3, 6, 12, 24))}
PROGRAMS = {"computer_apps": (settings, "COMPUTER_APPS"), "games": (settings, "GAMES")}  # lists of .exe names
LOOKS = {"theme": ("auto", "dark", "light"), "size": ("small", "normal", "large", "larger"), "motion": ("full", "calm", "off")}

u32 = ctypes.windll.user32
u32.GetWindowLongPtrW.restype = u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
OPEN_APP = u32.RegisterWindowMessageW("LuckyLookOpenApp")  # from a second `lucky.py --app`: open the app window
TOGGLE = u32.RegisterWindowMessageW("LuckyLookToggle")  # from a second `lucky.py`: open the popup


def parse_hotkey(text):
    """"Ctrl+Alt+L" -> (modifier flags, virtual key) for RegisterHotKey. Keys: A-Z, 0-9, F1-F24, Space."""
    *mods, key = text.lower().split("+")
    if re.fullmatch(r"f([1-9]|1\d|2[0-4])", key):
        vk = 0x6F + int(key[1:])
    elif key == "space":
        vk = 0x20
    elif re.fullmatch(r"[a-z0-9]", key):
        vk = ord(key.upper())
    else:
        raise ValueError(f"can't use {text!r} as a hotkey")
    return sum({"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}[m] for m in mods), vk


# ---------- the answer as HTML ----------

def esc(s):
    return html.escape(s, quote=True)


def chip(path, live):
    """A file or folder in an answer: a chip that opens it (programs only show in Explorer, they never run)."""
    if live or not os.path.exists(path):  # while streaming, no disk checks yet
        return f'<span class="path">{esc(path)}</span>'
    p = Path(path)
    kind = "folder" if p.is_dir() else KINDS.get(p.suffix.lower(), "file")
    return (f'<span class="chip" data-path="{esc(path)}" title="{esc(path)}"><i class="ic ic-{kind}"></i>'
            f'<span class="name">{esc(p.name or path)}</span><span class="where">{esc(str(p.parent))}</span>'
            f'<b class="reveal" title="Show in Explorer">⋯</b></span>')


KINDS = {**dict.fromkeys(".pdf .doc .docx .rtf .odt .txt .md".split(), "doc"),
         **dict.fromkeys(".xls .xlsx .csv .ods".split(), "sheet"),
         **dict.fromkeys(".ppt .pptx .odp".split(), "slides"),
         **dict.fromkeys(".png .jpg .jpeg .gif .webp .bmp .heic .svg".split(), "image"),
         **dict.fromkeys(".mp3 .wav .flac .m4a .mp4 .mkv .mov .avi".split(), "media"),
         **dict.fromkeys(".py .js .ts .html .css .json .c .cpp .cs .java .go .rs .ps1 .bat .sh .yml .toml".split(), "code"),
         **dict.fromkeys(".zip .7z .rar .tar .gz".split(), "zip"),
         **dict.fromkeys(".exe .msi .lnk".split(), "app")}


def file_card(path):
    """An attached file, for the page."""
    p = Path(path)
    folder = p.is_dir()
    return {"path": str(path), "name": p.name or str(path), "kind": "folder" if folder else KINDS.get(p.suffix.lower(), "file")}


def sources_html(items):
    """The line under an answer: what was opened for it, then what searches only turned up."""
    out = []
    for how, label in (("read", "Used"), ("found", "Also found")):
        chips = []
        for s in (s for s in items if s["how"] == how):
            if "path" in s:
                chips.append(chip(s["path"], False))
            elif "url" in s:
                site = re.sub(r"^https?://(www\.)?([^/?#]+).*", r"\2", s["url"])
                chips.append(f'<a href="#" class="chip" data-url="{esc(s["url"])}" title="{esc(s["url"])}">'
                             f'<i class="ic ic-globe"></i><span class="name">{esc(site)}</span></a>')
            else:
                chips.append(f'<span class="chip plain"><span class="name">{esc(s["name"])}</span></span>')
        if chips:
            out.append(f'<div class="src"><span class="src-label">{label}</span>{"".join(chips)}</div>')
    return "".join(out)


INLINE = re.compile(r"`([^`\n]+)`|\*\*(.+?)\*\*|(https?://[^\s<>`)\]]+)")


def inline(s, live):
    out, pos = [], 0
    for m in INLINE.finditer(s):
        out.append(bare(s[pos:m.start()], live))
        pos = m.end()
        if m[1] is not None:
            out.append(chip(m[1], live) if re.match(r"[A-Za-z]:\\", m[1]) else f"<code>{esc(m[1])}</code>")
        elif m[2] is not None:
            out.append(f"<b>{inline(m[2], live)}</b>")
        else:
            out.append(f'<a href="#" data-url="{esc(m[3])}">{esc(m[3])}</a>')
    return "".join(out) + bare(s[pos:], live)


def bare(s, live):
    """Text with bare paths (no backticks) made into chips, the rest escaped."""
    out, pos = [], 0
    for path, at in find_paths(s):
        out.append(esc(s[pos:at]))
        out.append(chip(path, live))
        pos = at + len(path)
    return "".join(out) + esc(s[pos:])


def markdown(text, live=False):
    """The model's light markdown as safe HTML: everything is escaped first, then styled: **bold**, `code`, ``` blocks,
    # headings, - and 1. lists, | tables |, links, and paths (live: still streaming, so no disk checks)."""
    parts = re.split(r"^```.*$\n?", text, flags=re.M)  # odd parts are code (an unclosed block runs to the end)
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            out.append(f'<div class="code"><button class="copy">Copy</button><pre><code>{esc(part.rstrip())}</code></pre></div>')
            continue
        lst, rows = None, []
        for line in part.split("\n") + [""]:
            if rows and not line.lstrip().startswith("|"):
                out.append(table(rows, live))
                rows = []
            m = re.match(r"\s*(?:([-*•])|(\d+)[.)])\s+(.*)", line)
            kind = ("ul" if m[1] else "ol") if m else None
            if lst and kind != lst:
                out.append(f"</{lst}>")
                lst = None
            if line.lstrip().startswith("|"):
                rows.append(line)
            elif m:
                if not lst:
                    out.append(f"<{kind}>")
                    lst = kind
                out.append(f"<li>{inline(m[3], live)}</li>")
            elif re.fullmatch(r"\s*(?:---+|\*\*\*+|___+)\s*", line):
                out.append("<hr>")
            elif h := re.match(r"#{1,4}\s+(.*)", line):
                out.append(f"<h4>{inline(h[1], live)}</h4>")
            elif line.strip():
                out.append(f"<p>{inline(line, live)}</p>")
        if lst:
            out.append(f"</{lst}>")
    return "".join(out)


def table(rows, live):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    cells = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c) for c in r)]  # the |---| line
    head, *body = cells or [[]]
    return ("<table><tr>" + "".join(f"<th>{inline(c, live)}</th>" for c in head) + "</tr>" +
            "".join("<tr>" + "".join(f"<td>{inline(c, live)}</td>" for c in r) + "</tr>" for r in body) + "</table>")


def find_paths(text):
    """Yields (path, offset) for Windows paths in text."""
    for m in PATH_RE.finditer(text):
        if m[1]:
            yield m[1].strip(), m.start(1)
        else:
            yield m[2].rstrip(".,;:)]"), m.start(2)


STEPS = {"spending": ("Adding up your spending", "period"),   # what each tool is doing, in plain words, and which argument to show with it
    "search_content": ("Searching inside your files", "query"), "search_meaning": ("Searching by meaning", "query"),
    "find_files": ("Looking for files", "name"), "find_folders": ("Looking for folders", "name"),
    "read_file": ("Reading", "path"), "list_dir": ("Looking in", "path"), "system_info": ("Checking", "kind"),
    "recent_files": ("Checking recent files", ""), "look_at_image": ("Looking at the picture", "path"),
    "look_at_screen": ("Looking at your screen", ""), "clipboard": ("Reading the clipboard", ""),
    "browser_history": ("Searching your browsing history", "search"), "remember": ("Remembering", "fact"),
    "forget_memory": ("Forgetting", "id"),
    "remind_me": ("Setting a reminder", "text"), "add_task": ("Adding a task", "title"),
    "list_tasks": ("Checking your tasks", ""), "change_task": ("Updating", "item"), "open_item": ("Opening", "path"), "open_app": ("Starting", "name"),
    "open_website": ("Opening in Edge", "search"), "close_app": ("Closing", "name"), "move_item": ("Moving", "path"),
    "create_folder": ("Creating a folder", "path"), "write_file": ("Writing", "path"), "edit_file": ("Editing", "path"),
    "run_command": ("Running a command", "command"), "send_message": ("Messaging", "to"), "call": ("Calling", "to"),
    "telegram_chats": ("Checking Telegram", ""), "telegram_read": ("Reading Telegram", "chat"),
    "telegram_search": ("Searching Telegram", "query"), "telegram_download": ("Downloading from Telegram", "chat"),
    "undo": ("Undoing", ""), "pc_controls": ("Changing the PC's controls", ""), "recycle_item": ("Sending to the Recycle Bin", "path"),
}
SEARCHES = {"search_content", "search_meaning", "find_files", "find_folders", "list_dir", "recent_files", "browser_history"}


def step_text(name, args):
    label, key = STEPS.get(name, (name.replace("_", " ").capitalize(), ""))
    detail = str(args.get(key) or args.get("url") or "") if key else ""
    if key == "path" and detail:
        detail = Path(detail).name or detail
    return label, detail[:80]


def result_text(name, out):
    """A tool's output in a few words, for its step: "12 found", or its first line."""
    lines = [ln for ln in out.splitlines() if ln.strip()]
    if name in SEARCHES:
        return "nothing found" if not lines or lines[0].startswith("nothing") else f"{len(lines)} found"
    if out.startswith(("refused", "NOT DONE")):
        return "not done"
    if out.startswith(("error", "doesn't", "couldn't", "nothing", "only")):
        return lines[0][:60]
    return "done"


# ---------- chats ----------

def chat_file(cid):
    if not re.fullmatch(r"[0-9a-f]{12}", cid or ""):
        raise ValueError("bad chat id")
    return CHATS / f"{cid}.json"


def change_chat(cid, keep_time=True, **changes):
    """Rewrites parts of a saved chat (made if it's new). keep_time: renaming or pinning doesn't make it look recent."""
    f = chat_file(cid)
    old, was = (json.loads(f.read_text(encoding="utf-8")), f.stat().st_mtime_ns) if f.exists() else ({}, None)
    CHATS.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({**old, **changes}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)
    if keep_time and was:
        os.utime(f, ns=(was, was))


def search_chats(query):
    """Saved chats with all these words in their title, questions or answers: as list_chats, with a bit of the text."""
    words = query.lower().split()
    out = []
    for c in list_chats() if words else []:  # ponytail: reads every chat each time; an index if there are thousands
        try:
            saved = json.loads(chat_file(c["id"]).read_text(encoding="utf-8"))["messages"]
        except (OSError, ValueError, KeyError):
            continue
        texts = [RECORD.sub("", m["content"]) for m in saved]
        everything = "\n".join([c["title"], *texts]).lower()
        if not all(w in everything for w in words):
            continue
        n, at = next(((i, t.lower().find(w)) for w in words for i, t in enumerate(texts) if w in t.lower()), (0, 0))
        text = texts[n] if texts else ""
        start = max(at - 30, 0)
        out.append({**c, "turn": n // 2, "snippet": ("…" if start else "") + " ".join(text[start:at + 70].split())})
    return out[:50]


def chat_text(title, messages, plain=False):
    """A chat as Markdown, without the notes only the model sees. plain: for Word and PDF, which have no tables or code
    here: a table's rows become lines, and code keeps a bar in front (so a # comment isn't taken for a heading)."""
    out = [f"# {title}"]
    for q, a in zip(messages[::2], messages[1::2]):
        out.append(f"## {' '.join(q['content'].split())}")
        if q.get("quote"):
            out.append("About this text: " + " ".join(q["quote"].split())[:500])
        if q.get("files"):
            out.append("Attached: " + ", ".join(Path(f).name for f in q["files"]))
        lines, code = [], False
        for ln in RECORD.sub("", a["content"]).splitlines():
            if plain and ln.strip().startswith("```"):
                code = not code
            elif plain and code:
                lines.append("│ " + ln)
            elif plain and ln.strip().startswith("|"):
                cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    lines.append("- " + "  ·  ".join(cells))
            else:
                lines.append(re.sub(r"^#{1,2} ", "### ", ln) if not code and not ln.startswith("```") else ln)
                code = code != (not plain and ln.strip().startswith("```"))
        out.append("\n".join(lines))
        used = [s.get("path") or s.get("url") or s["name"] for s in a.get("sources", []) if s["how"] == "read"]
        if used:
            out.append("Sources: " + ", ".join(used))
    return "\n\n".join(out) + "\n"


def link_chat(cid):
    """A saved chat for the phone app: text as it was written, without the notes for the model."""
    f = chat_file(cid)
    messages = json.loads(f.read_text(encoding="utf-8"))["messages"] if f.exists() else []
    return [{"q": q["content"], "a": RECORD.sub("", a["content"])} for q, a in zip(messages[::2], messages[1::2])]


def list_chats():
    """The saved chats, pinned ones first, then the newest."""
    out = []
    for f in sorted(CHATS.glob("*.json"), key=lambda f: -f.stat().st_mtime) if CHATS.exists() else []:
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": f.stem, "title": c["title"], "when": f.stat().st_mtime, "pinned": bool(c.get("pinned"))})
        except (OSError, ValueError, KeyError):
            pass
    return sorted(out, key=lambda c: not c["pinned"])


ACTIONS = {name for name, risk in permissions.RISK.items() if risk in ("act", "local")}  # tools that change something
RECORD = re.compile(r"\n\n⟨(done|nothing was done)[^⟩]*⟩$")


def record(done, not_done=()):
    """A note kept with each saved answer of what was really done, for the model only (the page hides it). Without it,
    an answer that only said "I'll send that" looked done, and the next question could do it again. done: actions
    that ran; not_done: ones that were denied, refused or stopped (so the model doesn't think they happened)."""
    tail = f"; not done: {'; '.join(not_done)}" if not_done else ""
    if done:
        return f"\n\n⟨done: {'; '.join(done)}{tail}⟩"
    return f"\n\n⟨nothing was done this turn{': ' + '; '.join(not_done) if not_done else ''}⟩"


def ideas(p):
    """What the start screen suggests: {"mode", "list"}. smart: short questions asked at least twice, from the saved
    chats (nothing else is kept for this); own: the user's list; off: none."""
    mode = p.get("ideas", "smart")
    if mode != "smart":
        return {"mode": mode, "list": p.get("my_ideas", []) if mode == "own" else []}
    count, said = collections.Counter(), {}
    for c in list_chats()[:200]:
        try:
            messages = json.loads(chat_file(c["id"]).read_text(encoding="utf-8"))["messages"]
        except (OSError, ValueError, KeyError):
            continue
        for m in messages[::2]:
            q = " ".join(m["content"].split())
            if 6 <= len(q) <= 60 and not m.get("files") and not m.get("quote"):
                key = q.lower().strip(" ?!.")
                count[key] += 1
                said.setdefault(key, q)
    return {"mode": mode, "list": [said[k] for k, n in count.most_common(4) if n > 1]}


def nothing_done(answer):
    """Did this saved answer change nothing? Then asking its question again may take its place."""
    m = RECORD.search(answer["content"])
    return bool(m) and m[1] == "nothing was done"


def turns(messages):
    """Earlier messages as the page shows them: [{q, html}], with files and sources where there were any."""
    return [{"q": q["content"], "html": markdown(RECORD.sub("", a["content"])),
             **({"files": [file_card(f) for f in q["files"]]} if q.get("files") else {}),
             **({"quote": q["quote"]} if q.get("quote") else {}),
             **({"sources": sources_html(a["sources"])} if a.get("sources") else {}),
             **({"undo": a["undo"]} if undo.state(a.get("undo")) == "open" else {}),
             **({"again": True} if nothing_done(a) else {})}
            for q, a in zip(messages[::2], messages[1::2])]


# ---------- stats for the info strip and the At a glance panel ----------

class FILETIME(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]


def cpu_times():
    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    t = [(f.high << 32) | f.low for f in (idle, kernel, user)]
    return t[0], t[1] + t[2]  # kernel time includes idle


def ollama_note(url):
    """What's wrong with an Ollama address someone set, if anything: kept as set, only reported."""
    import ipaddress
    import urllib.parse
    host = urllib.parse.urlparse(url).hostname or ""
    if host == "localhost":
        return f"{url}: 'localhost' costs about 2 s a call on Windows; 127.0.0.1 is the same place, faster"
    try:
        if ipaddress.ip_address(host).is_loopback:
            return ""
    except ValueError:
        pass
    return f"{url}: not on this PC, so questions and what LuckyLook reads for them are sent to {host}"


def ollama_state():
    try:
        with urllib.request.urlopen(settings.OLLAMA.replace("/api/chat", "/api/ps"), timeout=1) as r:
            models = json.load(r)["models"]
    except OSError:
        return {"state": "off", "name": settings.MODEL}
    m = next((m for m in models if m["name"].startswith(settings.MODEL)), None)
    return {"state": "ready" if m else "asleep", "name": settings.MODEL,
            "vram": round(m["size_vram"] / 1e9, 1) if m else 0, "size": round(m["size"] / 1e9, 1) if m else 0}


def index_counts():
    """The slow numbers (about a second on a big index): files, documents, by meaning, pictures."""
    with closing_ro() as con:
        pics = tuple(indexer.IMAGE_EXT)
        q = f"select count(*) from files where ext in ({','.join('?' * len(pics))})"
        return {"files": con.execute("select count(*) from files").fetchone()[0],
                "meaning": con.execute("select count(*) from vectors").fetchone()[0],
                "pictures": con.execute(q, pics).fetchone()[0],
                "described": con.execute(f"select count(*) from files f cross join content c on c.rowid = f.id "
                                         f"where f.ext in ({','.join('?' * len(pics))}) and c.name <> ''", pics).fetchone()[0]}


class closing_ro:
    def __enter__(self):
        self.con = sqlite3.connect(f"file:{indexer.DB}?mode=ro", uri=True, timeout=2)
        return self.con

    def __exit__(self, *a):
        self.con.close()


def reminders():
    try:
        return tasks.jobs(limit=5)  # coming ones, and any that failed or may not have shown
    except Exception as e:  # e.g. the store is locked a moment: the panel just shows none
        print(f"reminders: {e!r}", flush=True)
        return []


def drives():
    out = []
    for d in string.ascii_uppercase:
        if ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") == 3:  # fixed drives
            try:
                u = shutil.disk_usage(f"{d}:\\")
                out.append({"name": f"{d}:", "free": round(u.free / 1e9), "total": round(u.total / 1e9),
                            "pct": round(100 * u.used / u.total)})
            except OSError:
                pass
    return out


# ---------- the glass ----------

def behind(x, y, w, h):
    """A tiny (w/FROST_K by h/FROST_K) average of the screen at x, y, w, h, as a BMP: the page enlarges and blurs it into
    frosted glass. LuckyLook's own windows are left out of screen captures, so this sees what's behind them."""
    g, H = ctypes.windll.gdi32, ctypes.c_void_p
    for f in (u32.GetDC, g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
        f.restype = H
    sw, sh = max(w // FROST_K, 1), max(h // FROST_K, 1)
    screen = H(u32.GetDC(None))
    dc = H(g.CreateCompatibleDC(screen))
    bmp = H(g.CreateCompatibleBitmap(screen, sw, sh))
    g.SelectObject(dc, bmp)
    g.SetStretchBltMode(dc, 4)  # HALFTONE: average the pixels, don't just drop them
    g.StretchBlt(dc, 0, 0, sw, sh, screen, x, y, w, h, 0xCC0020)  # SRCCOPY
    g.DeleteDC(dc)  # GetDIBits wants the bitmap out of any DC
    head = struct.pack("<IiiHHIIiiII", 40, sw, sh, 1, 24, 0, 0, 0, 0, 0, 0)
    pixels = ctypes.create_string_buffer(((sw * 3 + 3) & ~3) * sh)  # rows padded to 4 bytes, bottom up: BMP's own layout
    g.GetDIBits(screen, bmp, 0, sh, pixels, head, 0)
    g.DeleteObject(bmp)
    u32.ReleaseDC(None, screen)
    return b"BM" + struct.pack("<IHHI", 54 + len(pixels.raw), 0, 0, 54) + head + pixels.raw


def hwnd(window):
    return int(window.native.Handle.ToInt64())


def rect(h):
    r = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def dress(window, taskbar=False, private=True):
    """Rounded corners and a hairline border; no taskbar button unless asked; left out of screenshots (so screen
    questions and the frost see what's behind it, and nobody's screen share shows it)."""
    h = hwnd(window)
    if not taskbar:
        ex = u32.GetWindowLongPtrW(h, -20)
        u32.SetWindowLongPtrW(h, -20, (ex | 0x80) & ~0x40000)  # WS_EX_TOOLWINDOW, not WS_EX_APPWINDOW
    dwm = ctypes.windll.dwmapi
    dwm.DwmSetWindowAttribute(h, 33, ctypes.byref(ctypes.c_int(2)), 4)  # rounded corners (Windows 11)
    dwm.DwmSetWindowAttribute(h, 34, ctypes.byref(ctypes.c_int(EDGE)), 4)  # border colour
    if private and not SCREENSHOTS:
        u32.SetWindowDisplayAffinity(h, 0x11)  # WDA_EXCLUDEFROMCAPTURE
    return h


def scale():
    return u32.GetDpiForSystem() / 96


def place(h, x, y, w, ht):
    """Moves and sizes a window in real pixels without showing, activating or raising it (pywebview's own move and
    resize also show the window, which would pop up the hidden popup)."""
    u32.SetWindowPos(h, None, x, y, w, ht, 0x0214)  # SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER


@functools.lru_cache(None)
def page(name):
    """ui/<name>.html with the shared style, script and logo put inline (no web server, nothing from the internet).
    Read once: after an update, a window opened again must still match the code that is running."""
    ui = HERE / "ui"
    text = (ui / f"{name}.html").read_text(encoding="utf-8")
    logo = base64.b64encode((HERE / "assets" / "logo-34.png").read_bytes()).decode()
    return (text.replace('<link rel="stylesheet" href="style.css">', f"<style>{(ui / 'style.css').read_text(encoding='utf-8')}</style>")
            .replace('<script src="chat.js"></script>', f"<script>{(ui / 'chat.js').read_text(encoding='utf-8')}</script>")
            .replace("LOGO.png", f"data:image/png;base64,{logo}"))


class Lucky:
    def __init__(self):
        self.q = queue.Queue()  # from the hotkey, tray and index threads: things to do
        self.reindex = threading.Event()  # Reindex now, from the tray or the app
        self.tray = None
        self.answering = threading.Lock()  # one answer at a time: the actions' Allow/Deny is shared
        self.stop = threading.Event()
        self.waiting = {}  # Allow/Deny cards waiting for a click: id -> (event, [answer])
        self.status, self.status_at = "", 0.0
        self.cpu_last = cpu_times()
        self.counts, self.counts_at = {}, 0.0
        self.today_cache, self.today_at = {}, 0.0
        self.widget_on, self.tab_gone, self.tab_at, self.tab_goal = WIDGET, False, None, None
        self.frost_last = {}
        try:  # the popup's conversation from before the last restart
            self.history = json.loads(CHAT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.history = []
        self.app, self.app_hwnd, self.shown, self.move_timer = None, None, False, None
        try:
            self.prefs = {"speak": True, "wake": voice.WAKE_WORD, **json.loads(PREFS.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            self.prefs = {"speak": True, "wake": voice.WAKE_WORD}
        self.fullscreen, self.listen_where, self.spoken_turn = False, "popup", False
        voice.VOICE = self.prefs.get("voice", voice.VOICE)  # chosen on the Settings page
        settings.ONLINE = self.prefs.get("online", settings.ONLINE)
        settings.MEMORY = self.prefs.get("memory", settings.MEMORY)
        settings.MEMORY_MEANING = self.prefs.get("meaning", settings.MEMORY_MEANING)
        voice.BARGE_IN = self.prefs.get("barge", voice.BARGE_IN)
        apply_prefs(self.prefs)
        today.SUGGEST = self.prefs.get("suggest", True)
        settings.QUIET = self.prefs.get("quiet", settings.QUIET)
        modes.start(self.prefs.get("mode", settings.MODE))
        self.mic_error = ""  # why "Hey Lucky" couldn't start, for the Settings page
        self.widget_on = self.prefs.get("tab", self.widget_on)
        self.voice = voice.Voice(on_wake=lambda: self.q.put(("wake", None)), on_heard=self.heard,
                                 on_level=self.level, paused=lambda: self.fullscreen or not modes.get("voice"))
        media.VOICE = self.voice  # (dictation and meetings use the same microphone stream)
        phone.ASK = self.phone_ask
        link.ASK, link.CHATS, link.CHAT = self.link_ask, list_chats, link_chat
        link.CHANGED = lambda: self.js("app", "window.phones && phones()")
        self.api = api = Api(self)
        page("app")  # (its window opens later, maybe after an update of the files)
        self.popup = webview.create_window("LuckyLook", html=page("popup"), js_api=api, width=POPUP[0], height=POPUP[1],
                                           hidden=True, frameless=True, easy_drag=False, on_top=True,
                                           background_color="#1c1c1e")
        self.tab = webview.create_window("LuckyLook tab", html=page("tab"), js_api=api, width=TAB[0], height=TAB[1],
                                         x=-2000, y=-2000, frameless=True, easy_drag=False, on_top=True, focus=False,
                                         background_color="#0a84ff", min_size=(20, 10))

    # --- startup (pywebview calls this on its own thread once the windows exist) ---

    def started(self):
        for w in (self.popup, self.tab):
            w.events.loaded.wait(20)  # its native window and page exist from here on
        dress(self.popup)
        dress(self.tab, private=False)
        self.take_drops("popup", self.popup)
        for loop in (self.hotkey_loop, self.pump, self.tab_loop, self.frost_loop):
            threading.Thread(target=loop, daemon=True).start()
        events.publish("startup")
        threading.Timer(20, lambda: print("threads: " + ", ".join(  # (for profiling: Windows thread id -> what it runs)
            f"{t.native_id}={getattr(getattr(t, '_target', None), '__name__', t.name)}" for t in threading.enumerate()),
            flush=True)).start()
        for url in (settings.OLLAMA, indexer.OLLAMA_EMBED):
            if ollama_note(url):
                print(f"Ollama address: {ollama_note(url)}", flush=True)
        if "--app" in sys.argv:
            self.q.put(("app", None))
        if self.prefs["wake"]:
            self.set_wake(True)
        events.subscribe("mode_changed", lambda kind, data: self.q.put(("hold_mic", None)))  # not on the bus thread
        self.q.put(("hold_mic", None))
        try:
            start_menu_shortcut()
        except Exception as e:  # e.g. a locked-down PC: LuckyLook works without it
            print(f"start menu shortcut: {e}", flush=True)

    def hold_mic(self):
        """Eco and Gaming let the microphone go; it's taken back when the mode allows voice again (only if "Hey Lucky"
        is on and the mic opened before: voice.wake_on)."""
        try:
            self.voice.hold(not modes.get("voice"))
            if self.mic_error.startswith("The microphone couldn't be reopened"):
                self.mic_error = ""
        except Exception as e:  # e.g. unplugged meanwhile, or Windows' microphone access turned off
            print(f"microphone: {e!r}", flush=True)
            self.mic_error = self.mic_error or f"The microphone couldn't be reopened after {modes.CURRENT.title()} mode ended: {e}"

    # --- background threads ---

    def hotkey_loop(self):
        mods, vk = parse_hotkey(HOTKEY)
        for _ in range(10):  # after a restart, the old LuckyLook may need a moment to let go of it
            if u32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                break
            time.sleep(0.5)
        else:
            self.q.put(("fatal", f"{HOTKEY} is already in use (LuckyLook already running, or another app). "
                                 "Set another one with HOTKEY in local_settings.py."))
            return
        threading.Thread(target=self.index_loop, daemon=True).start()
        self.tray = Tray(self.q)
        self.tray.ticked = lambda kind: (kind == "wake" and self.prefs["wake"]) or kind == f"mode_{modes.CHOSEN}"
        threading.Thread(target=self.remind_loop, daemon=True).start()  # (it needs the tray, for notifications)
        automations.NOTIFY = lambda text: self.tray.notify("LuckyLook automation", text)
        automations.RUN_REQUEST = lambda text: (self.tray.notify("LuckyLook automation", f"Working on: {text[:80]}"),
                                                self.ask("popup", "", text))
        automations.start(alive=lambda: bool(self.tray))  # (nothing listens unless the user has automations)
        if self.prefs.get("phone", settings.PHONE):
            threading.Thread(target=lambda: print(phone.start() or "phone: listening", flush=True), daemon=True).start()
        if self.prefs.get("link"):
            threading.Thread(target=self.link_start, daemon=True).start()
        pc_events.register(self.tray.hwnd)  # power, battery, display: Windows tells this window
        if not pc_events.foreground_hook():  # the app in front: on this thread, which pumps messages
            print("foreground events: Windows refused the hook", flush=True)
        pc_events.watch_memory()
        self.hot_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        self.take_ask_key()
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.q.put(("toggle" if msg.wParam == 1 else "selected", None))
            elif msg.message == NEW_ASK_KEY and not msg.hWnd:
                self.take_ask_key()
            else:
                u32.DispatchMessageW(ctypes.byref(msg))  # tray clicks

    def take_ask_key(self):
        """Registers the shortcut for asking about selected text (on the thread that gets the key presses)."""
        u32.UnregisterHotKey(None, 2)
        key = self.prefs.get("ask_key", ASK_KEYS[0])
        self.ask_key_error = ""
        if key:
            mods, vk = parse_hotkey(key)
            if not u32.RegisterHotKey(None, 2, mods | MOD_NOREPEAT, vk):
                self.ask_key_error = f"{key} is used by another app: choose another one."

    def selected(self):
        """The shortcut was pressed: the popup opens with the text selected in the app in front."""
        text, why = tools_computer.selection(sources.MAX_QUOTE)  # (first: the popup takes the keyboard)
        if not self.shown:
            self.toggle()
        self.popup.run_js(f"LL.selected({json.dumps(text)}, {json.dumps(why)})")

    def index_loop(self):
        """A full pass every REINDEX_HOURS, counted from the last one (so a restart doesn't redo it), and whenever
        Reindex now is clicked. With LIVE, file changes in between reach the index within LIVE_SECONDS."""
        changes = indexer.Watcher(indexer.ROOTS) if LIVE else None  # before the pass, so changes during it count
        hours = REINDEX_HOURS
        next_full = indexer.last_full() + hours * 3600
        meaning = pictures = True  # documents may need meaning vectors, pictures descriptions (each says when done)
        meaning_retry = picture_retry = held = 0
        try:
            indexer.migrate_paths()  # once, after an update: the fast filename search (a minute or so)
        except Exception as e:
            print(f"index upgrade: {e!r}", flush=True)
        try:
            indexer.forget_secrets()
        except Exception as e:  # busy: at the next start (read_file refuses them anyway)
            print(f"index secrets: {e!r}", flush=True)
        while True:
            if LIVE:  # (or just turned on, or a drive added, in Settings)
                changes = changes or indexer.Watcher([])
                changes.follow(indexer.ROOTS)
            if hours != REINDEX_HOURS:  # changed in Settings
                next_full += (REINDEX_HOURS - hours) * 3600
                hours = REINDEX_HOURS
            due = time.time() >= next_full
            held = held or (due and not modes.get("full_pass") and time.time())  # since when Eco or Gaming held it back
            if self.reindex.is_set() or due and (modes.get("full_pass") or time.time() - held >= MAX_DEFER):
                held = 0
                self.reindex.clear()
                meaning = pictures = True
                next_full = time.time() + REINDEX_HOURS * 3600
                events.publish("index_started")
                try:
                    indexer.index(log=lambda m: self.q.put(("status", m)))
                    events.publish("index_finished")
                except Exception as e:  # e.g. indexer.py is running by hand right now
                    print(f"index error: {e}", flush=True)  # lands in lucky.log
                    self.q.put(("status", f"index error: {e} (retrying in 10 min)"))
                    next_full = time.time() + 600
            if self.reindex.wait(LIVE_SECONDS):
                continue
            if changes:
                paths = changes.take()
                paths = paths if LIVE else ()  # (turned off: what it saw is let go)
                if paths is None:  # Windows dropped some changes: only a full pass can catch up
                    next_full = 0
                    continue
                if paths:
                    events.publish("files_changed", count=len(paths))  # how many only, never which
                    try:
                        indexer.update(paths, log=lambda m: None)
                        meaning = pictures = True
                    except RuntimeError:  # indexer.py running by hand: apply these when it's done
                        changes.give_back(paths)
                    except Exception as e:
                        print(f"live index error: {e}", flush=True)
            embed = meaning and time.time() >= meaning_retry
            describe = not embed and pictures and time.time() >= picture_retry and idle() and plugged_in()
            if not (embed or describe) or not modes.get("background") or not cpu_free(modes.get("cpu_busy")):
                continue  # nothing to do; or Eco, Gaming, or the PC is busy: the model stays out of it for now
            batch = modes.get("batch")
            if embed:
                try:
                    meaning = indexer.embed_some(max(1, int(256 * batch))) > 0
                except RuntimeError:  # index busy (by hand): next time
                    pass
                except Exception as e:  # e.g. Ollama busy or restarting, or the model isn't downloaded yet
                    print(f"meaning index error: {e} (retrying in a minute)", flush=True)
                    meaning_retry = time.time() + 60
            else:
                try:
                    pictures = indexer.describe_some(tools_local.look_at_image, max(1, int(3 * batch))) > 0
                    meaning = True  # the new descriptions get meaning vectors too
                except RuntimeError:  # index busy (by hand): next time
                    pass
                except Exception as e:  # e.g. Ollama not running
                    print(f"picture index error: {e} (retrying in 10 minutes)", flush=True)
                    picture_retry = time.time() + 600

    def pump(self):
        """Carries out what the other threads ask for, one at a time."""
        while True:
            kind, val = self.q.get()
            try:
                if kind == "toggle":
                    self.toggle()
                elif kind == "widget":
                    self.widget_on = not self.widget_on  # tab_loop moves the tab within a second
                elif kind == "wake":
                    self.woken()
                elif kind == "selected":
                    self.selected()
                elif kind == "app":
                    self.open_app()
                elif kind == "quit":
                    self.quit()
                    return
                elif kind == "status":
                    self.status, self.status_at = val, time.time()
                elif kind in SETTINGS:
                    SETTINGS[kind](self)
                elif kind == "fatal":
                    u32.MessageBoxW(None, val, "LuckyLook", 0x10)
                    self.quit()
                    return
            except Exception as e:
                print(f"{kind}: {e!r}", flush=True)

    def remind_loop(self):
        """Reminders (remind_me) pop up as notifications when due. Sleeps until the next one, woken early when one is
        set, the PC wakes up or the clock changes (a wait doesn't count time the PC spent asleep)."""
        wake = threading.Event()
        clock = [False]
        for kind in ("reminder_set", "resume", "time_change"):
            events.subscribe(kind, lambda k, d: wake.set())
        events.subscribe("time_change", lambda k, d: clock.__setitem__(0, True))
        try:
            workflows.recover()  # a workflow cut off by closing waits for "resume the workflow"
            tasks.import_json()  # v1.8's reminders.json, once
        except Exception as e:
            print(f"reminders: importing reminders.json: {e!r}", flush=True)
        while self.tray:  # (the self-check ends its loop by taking the tray away)
            wake.clear()  # (before looking: a reminder set from here on wakes the wait below)
            wait = REMIND_CHECK
            try:
                if clock[0]:  # the clock or time zone changed: 9:00 stays 9:00 on the wall
                    clock[0] = False
                    tasks.resync()
                tasks.tick(time.time(), lambda text: self.tray.notify("LuckyLook reminder", text))
                due = tasks.next_due()
                if due:
                    wait = due - time.time() + 0.5
                quiet = tasks.quiet_until(time.time())
                if quiet:  # (the next due may be in the past: held until the quiet hours end)
                    wait = quiet - time.time() + 0.5
            except Exception as e:  # e.g. the store locked a moment: try again later
                print(f"reminders: {e!r}", flush=True)
            # ponytail: also every REMIND_CHECK s, for PCs that sleep without Windows saying so (Modern Standby)
            wake.wait(min(max(wait, 0.5), REMIND_CHECK))

    def tab_loop(self):
        """Every second: while a full-screen app (video, game, slides) is in front, or after /widget, the tab goes
        all the way up out of sight. (Moved, not hidden: showing a window again can steal the keyboard.)"""
        state = ctypes.c_int()
        while True:
            ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
            self.fullscreen = state.value in (2, 3, 4)  # full-screen app, full-screen game, presentation
            if state.value != getattr(self, "_fullscreen_told", None):
                self._fullscreen_told = state.value
                events.publish("fullscreen", on=self.fullscreen, state=state.value)
            gone = not self.widget_on or self.fullscreen
            if gone != self.tab_gone or self.tab_at is None:
                self.tab_gone = gone
                self.pull_tab(False)
            time.sleep(1)

    def frost_loop(self):
        """Keeps the glass in step with what's behind: the popup's every FROST_SECONDS while it's open, the app's when
        it comes to the front (and when it opens or moves). Re-blurring a whole big window often costs real CPU."""
        front = None
        while not SCREENSHOTS:  # (then a capture would see the window itself: the glass is set only as it opens)
            time.sleep(FROST_SECONDS)
            if self.shown:
                self.frost(self.popup)
            now = u32.GetForegroundWindow()
            if self.app and now == self.app_hwnd != front:
                self.frost(self.app)
            front = now

    def frost(self, window, at=None):
        try:
            h = hwnd(window)
            data = behind(*(at or rect(h)))
        except Exception:
            return  # e.g. the window was just closed
        if self.frost_last.get(h) != data:
            self.frost_last[h] = data
            window.run_js(f"LL.frost('data:image/bmp;base64,{base64.b64encode(data).decode()}')")

    # --- windows ---

    def toggle(self):
        if self.shown:
            self.popup.hide()
            self.shown = False
            self.popup.run_js("LL.hidden()")
            return
        s = scale()
        box = screen_box(round(POPUP[0] * s), round(POPUP[1] * s))
        self.frost(self.popup, box)  # before it shows, so the glass is right at once
        place(hwnd(self.popup), *box)
        self.popup.show()
        self.shown = True
        self.focus(self.popup)
        self.popup.run_js("LL.shown()")
        self.screenshot_question(self.popup)

    def focus(self, window):
        h = hwnd(window)
        u32.keybd_event(0x12, 0, 0, 0)  # an Alt tap: lets this process bring its window to the front
        u32.keybd_event(0x12, 0, 2, 0)
        u32.SetForegroundWindow(h)

    def open_app(self):
        if self.app:
            self.app.restore()
            self.app.show()
            self.focus(self.app)
            return
        s = scale()
        area = wintypes.RECT()
        u32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # screen minus taskbar
        w = min(APP[0], int((area.right - area.left) / s * 0.92))
        h = min(APP[1], int((area.bottom - area.top) / s * 0.92))
        x = round((area.left + area.right) / 2 / s - w / 2)
        y = round((area.top + area.bottom) / 2 / s - h / 2)
        self.app_box = tuple(round(v * s) for v in (x, y, w, h))
        self.app = webview.create_window("LuckyLook app", html=page("app"), js_api=self.api, width=w, height=h, x=x,
                                         y=y, frameless=True, easy_drag=False, background_color="#1c1c1e",
                                         min_size=(760, 520), hidden=True)
        self.app.events.loaded += self.app_loaded
        self.app.events.moved += self.app_moved
        self.app.events.closed += self.app_closed

    def app_loaded(self):
        self.app_hwnd = dress(self.app, taskbar=True)
        place(self.app_hwnd, *self.app_box)
        self.frost(self.app, self.app_box)  # while it's still hidden, so the glass is right at once
        self.app.show()
        threading.Thread(target=self.take_drops, args=("app", self.app), daemon=True).start()
        self.screenshot_question(self.app)
        self.focus(self.app)

    def screenshot_question(self, window):
        global SCREENSHOTS
        if len(SCREENSHOTS) > 1:
            window.run_js(f"send({json.dumps(SCREENSHOTS)})")
            SCREENSHOTS = "1"

    def app_moved(self, *_):
        """The glass catches up once the window has stopped moving (re-blurring on every step of a drag stutters)."""
        if self.move_timer:
            self.move_timer.cancel()
        self.move_timer = threading.Timer(0.25, lambda: self.app and self.frost(self.app))
        self.move_timer.start()

    def app_closed(self):
        self.app = self.app_hwnd = None

    def pull_tab(self, down):
        s = scale()  # in real pixels from here on
        w, h = round(TAB[0] * s), round(TAB[1] * s)
        area = wintypes.RECT()
        u32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # screen minus taskbar
        x = (area.left + area.right - w) // 2
        goal = area.top - round(8 * s) if down else area.top - h - 40 if self.tab_gone else area.top - h + round(PEEK * s)
        self.tab.run_js(f"LL.tab({'true' if down else 'false'})")
        self.tab_goal = (x, goal, w, h)
        threading.Thread(target=self.slide, args=(self.tab_goal,), daemon=True).start()

    def slide(self, goal):
        """Moves the tab halfway to goal each frame, so it eases into place."""
        x, y, w, h = goal
        at = self.tab_at if self.tab_at is not None else y
        tab = hwnd(self.tab)
        while self.tab_goal == goal:
            at += (y - at) // 2 if abs(y - at) > 1 else y - at
            place(tab, x, at, w, h)
            self.tab_at = at
            if at == y:
                return
            time.sleep(0.015)

    def js(self, where, code):
        window = self.popup if where == "popup" else self.app
        if window:
            window.run_js(code)

    # --- files for a question ---

    def take_drops(self, where, window):
        """Files dropped on a window: pywebview hands over their full paths only to a handler set from here."""
        from webview.dom import DOMEventHandler

        def dropped(e):
            files = [f.get("pywebviewFullPath") for f in e.get("dataTransfer", {}).get("files", [])]
            if any(files):
                self.attach(where, [f for f in files if f])
            else:
                self.js(where, "LL.toast('Drop files or folders from Explorer. For a picture in a browser, copy it and paste it here.')")
        try:
            window.dom.document.events.drop += DOMEventHandler(dropped, prevent_default=True)
        except Exception as e:  # the attach button and pasting still work
            print(f"dropping files on the {where}: {e!r}", flush=True)

    def attach(self, where, paths):
        """Shows files next to the question being written (LL.attach), without the ones LuckyLook mustn't read."""
        no = [why for why in map(sources.refuse, paths) if why]
        ok = [file_card(p) for p in paths if not sources.refuse(p)]
        if ok:
            self.js(where, f"LL.attach({json.dumps(ok)})")
        if no:
            self.js(where, f"LL.toast({json.dumps(no[0] + (f' (and {len(no) - 1} more)' if len(no) > 1 else ''))})")

    # --- answering ---

    def ask(self, where, cid, question, spoken=False, files=(), redo=False, quote=""):
        if not self.answering.acquire(blocking=False):
            self.js(where, "LL.fail('LuckyLook is answering in another window. Try again when it’s done.')")
            return
        try:
            start = time.time()
            self.answer(where, cid, question, spoken, files, redo, quote)
            if time.time() - start > READY_SECONDS:
                self.nudge(where, "Your answer is ready")
        finally:
            self.answering.release()

    def nudge(self, where, text):
        """A notification when something waits in a LuckyLook window that isn't being looked at. Clicking it opens
        that window. Never says what the question or the answer was: others may see the screen."""
        seen = self.shown if where == "popup" else self.app and u32.GetForegroundWindow() == self.app_hwnd
        if seen or not self.tray or not self.prefs.get("notify", True):
            return
        try:
            self.tray.notify("LuckyLook", text, "toggle" if where == "popup" else "app")
        except OSError as e:
            print(f"notification: {e}", flush=True)

    def answer(self, where, cid, question, spoken=False, files=(), redo=False, quote=""):
        """redo: this question takes the place of the last one, if that changed nothing (Edit, Ask again). The old
        answer is only let go of once there's a new one to save."""
        self.stop.clear()
        self.voice.shut_up()
        self.spoken_turn = speak = spoken and self.prefs["speak"]
        if where == "popup":
            history = self.history
        else:
            history = json.loads(chat_file(cid).read_text(encoding="utf-8"))["messages"] if chat_file(cid).exists() else []
        if redo and history and nothing_done(history[-1]):
            history = history[:-2]
        text, sent, steps, done, not_done, start = [""], [0.0], [], [], [], time.time()
        used = sources.Sources()

        def on_text(t):
            text[0] += t
            if time.time() - sent[0] >= SEND_SECONDS:
                sent[0] = time.time()
                self.js(where, f"LL.answer({json.dumps(markdown(text[0], live=True))})")

        def on_tool(name, args):
            used.tool(name, args)
            label, detail = step_text(name, args)
            steps.append(label)
            self.js(where, f"LL.step({json.dumps(label)}, {json.dumps(detail)})")

        def on_result(name, out):
            used.result(name, out)
            self.js(where, f"LL.stepDone({json.dumps(result_text(name, out))})")
            if name in ACTIONS:
                status = getattr(out, "status", "ok")
                first = out.splitlines()[0][:100] if out else ""
                if status in ("ok", "allowed"):
                    done.append(f"{name}: {first or 'done'}")
                else:
                    not_done.append(f"{name} ({status})")

        note = ""
        try:
            reply = agent.ask(sources.with_files(question, files, quote), sources.for_model(history[-KEEP_HISTORY:]), on_text=on_text, on_tool=on_tool, on_result=on_result,
                              on_confirm=lambda t: (self.nudge(where, "Waiting for your Allow or Deny"), self.confirm(where, t))[1], stop=self.stop, spoken=speak)
        except agent.Stopped:
            reply, note = text[0].strip() + "\n\n(stopped)", "stopped"
        except Exception as e:
            reply, note = text[0], f"⚠ {e}"
        changed = undo.GROUP["id"] if undo.state(undo.GROUP["id"]) == "open" else ""
        if reply.strip():
            history = history + [{"role": "user", "content": question, **({"files": list(files)} if files else {}),
                                  **({"quote": quote} if quote else {})},
                                 {"role": "assistant", "content": reply + record(done, not_done),
                                  **({"sources": used.list()} if used.list() else {}), **({"undo": changed} if changed else {})}]
            if where == "popup":
                self.history = history[-KEEP_HISTORY:]
                CHAT.write_text(json.dumps(self.history, ensure_ascii=False), encoding="utf-8")  # back after a restart
            else:
                change_chat(cid, keep_time=False, messages=history, **({} if chat_file(cid).exists() else {"title": question[:60]}))
        meta = {"seconds": round(time.time() - start, 1), "steps": steps, "note": note, "sources": sources_html(used.list()),
                "saved": bool(reply.strip()), "again": not done, "undo": changed}
        self.js(where, f"LL.done({json.dumps(markdown(reply))}, {json.dumps(meta)}, {json.dumps(reply)})")
        if speak and not note:
            self.voice.say(reply, then=(lambda: self.follow_up(where)) if self.prefs.get("conversation", True) else None)

    def phone_ask(self, question):
        """v3.0: a question from the phone (the owner's Telegram bot); its Allow cards go to the phone too."""
        if not self.answering.acquire(timeout=120):
            return "LuckyLook is busy answering on the PC; ask again in a minute."
        try:
            return phone.remote_answer(question, lambda q: agent.ask(q, on_text=lambda s: None))
        finally:
            self.answering.release()

    def link_start(self):
        """As LuckyLook starts: Tailscale may still be starting too, so it's tried for a few minutes."""
        for wait in (0, 10, 30, 60, 120):
            time.sleep(wait)
            if not self.prefs.get("link"):
                return
            try:
                link.start()
                self.link_error = ""
                print("link: ready for the phone app", flush=True)
                return
            except ValueError as e:
                self.link_error = str(e)
        print(f"link: {self.link_error}", flush=True)

    def link_ask(self, job, question):
        """A question from the phone app: its steps, text and Allow requests go into the job (link.py), and the chat is
        saved with the app's others."""
        while not self.answering.acquire(timeout=0.5):  # one answer at a time
            if job.stop.is_set():
                return
            if not job.events:
                job.add("step", text="Waiting for the answer LuckyLook is giving on the PC")
        try:
            history = json.loads(chat_file(job.chat).read_text(encoding="utf-8"))["messages"] if chat_file(job.chat).exists() else []
            done, not_done, text, used, held, sent = [], [], [""], sources.Sources(), [""], [0.0]

            def flush():
                if held[0]:
                    job.add("text", text=held[0])
                    held[0], sent[0] = "", time.time()

            def on_text(t):
                text[0] += t
                held[0] += t
                if time.time() - sent[0] >= 0.3:
                    flush()

            def on_tool(name, args):
                flush()
                used.tool(name, args)
                job.add("step", text=" ".join(step_text(name, args)).strip())

            def on_result(name, out):
                used.result(name, out)
                if name in ACTIONS:
                    (done if getattr(out, "status", "ok") in ("ok", "allowed") else not_done).append(f"{name}: {out.splitlines()[0][:100] if out else 'done'}")

            note = ""
            try:
                reply = agent.ask(question, sources.for_model(history[-KEEP_HISTORY:]), on_text=on_text, on_tool=on_tool, on_result=on_result,
                                  on_confirm=lambda t: (flush(), job.confirm(t))[1], stop=job.stop)
            except agent.Stopped:
                reply, note = text[0].strip() + "\n\n(stopped)", "Stopped"
            except Exception as e:
                reply, note = text[0], f"{e}"
            if reply.strip():
                changed = undo.GROUP["id"] if undo.state(undo.GROUP["id"]) == "open" else ""
                history += [{"role": "user", "content": question},
                            {"role": "assistant", "content": reply + record(done, not_done), **({"sources": used.list()} if used.list() else {}), **({"undo": changed} if changed else {})}]
                change_chat(job.chat, keep_time=False, messages=history, **({} if chat_file(job.chat).exists() else {"title": question[:60]}))
                self.js("app", "chats()")
            job.add("answer", text=reply)  # the whole of it: what was streamed may have been a first try
            if note:
                job.add("note", text=note)
        finally:
            self.answering.release()

    def follow_up(self, where):
        """v2.5 conversation: after a spoken answer, listen a few seconds for a follow-up, without "Hey Lucky"."""
        if self.voice.recording is not None or modes.CURRENT in ("gaming", "eco"):
            return
        self.listen_where = where
        self.js(where, "LL.listening(true)")
        try:
            text = self.voice.record(give_up=voice.FOLLOW_UP_SECONDS)
        except Exception as e:  # e.g. the microphone can't open
            print(f"follow-up: {e!r}", flush=True)
            text = ""
        if text:
            self.heard(text)
        else:
            self.js(where, "LL.listening(false)")

    def confirm(self, where, text):
        """Asked by the agent (on its thread) before it changes anything: an Allow/Deny card, then wait for a click."""
        cid = uuid.uuid4().hex[:8]
        done, answer = threading.Event(), []
        self.waiting[cid] = (done, answer)
        first, _, rest = text.partition("\n\n")
        card = f'<div class="ask-title">LuckyLook wants to {esc(first.strip())}</div>'
        if rest.strip():
            card += f"<pre>{esc(rest.rstrip())}</pre>"
        if where == "popup" and not self.shown:
            self.q.put(("toggle", None))  # it can't be answered unseen
        self.js(where, f"LL.confirm({json.dumps(cid)}, {json.dumps(card)})")
        if self.spoken_turn:  # asked by voice: ask by voice too ("yes" / "no"); the card still works
            threading.Thread(target=self.confirm_by_voice, args=(where, cid, first), daemon=True).start()
        asked_at = time.time()
        while not done.wait(0.2):
            if self.stop.is_set():
                answer.append(False)
                break
            if time.time() - asked_at > APPROVAL_SECONDS:  # an Allow given much later wouldn't fit what's happening now
                answer.append(False)
                self.js(where, f"LL.expired({json.dumps(cid)})")
                break
        del self.waiting[cid]
        return answer[0]

    def confirm_by_voice(self, where, cid, what):
        self.voice.say(f"Shall I {what.strip().rstrip(':')}?", wait=True)
        if cid not in self.waiting:
            return  # clicked meanwhile
        self.listen_where = where
        self.js(where, "LL.listening(true)")
        ok = voice.answer_yes(self.voice.record(give_up=5))
        self.js(where, "LL.listening(false)")
        if ok is not None and cid in self.waiting:
            self.api.decide(cid, ok)
            self.js(where, f"LL.decided({json.dumps(cid)}, {'true' if ok else 'false'})")

    # --- voice ---

    def woken(self):
        """Heard "Hey Lucky": the popup opens and listens (voice.py is already recording the request)."""
        self.listen_where = "popup"
        if not self.shown:
            self.toggle()
        self.voice.chime()
        self.popup.run_js("LL.listening(true)")

    def listen(self, where):
        """The mic button: record one request, then ask it (a second click while listening stops)."""
        if self.voice.recording is not None:
            self.voice.cancel()
            return
        self.listen_where = where
        self.js(where, "LL.listening(true)")
        try:
            text = self.voice.record()
        except Exception as e:  # no microphone, or the voice models aren't downloaded
            print(f"voice: {e!r}", flush=True)
            self.js(where, f"LL.listening(false); LL.toast({json.dumps('Voice isn’t working: ' + str(e)[:120])})")
            return
        self.heard(text)

    def heard(self, text):
        where = self.listen_where
        if text:
            self.js(where, f"LL.listening(false); send({json.dumps(text)}, true)")
        else:
            self.js(where, "LL.listening(false); LL.toast('Didn’t catch that.')")

    def level(self, x):
        self.js(self.listen_where, "LL.listening(true, 'Understanding…')" if x < 0 else f"LL.level({x:.2f})")

    def choose_mode(self, name):
        modes.choose(name)
        self.prefs["mode"] = name
        save_prefs(self.prefs)

    def set_wake(self, on):
        self.prefs["wake"] = on
        save_prefs(self.prefs)
        self.mic_error = ""
        try:
            self.voice.wake(on)
        except Exception as e:  # no microphone, or the models aren't downloaded: LuckyLook works without it
            print(f"wake word: {e!r}", flush=True)
            self.prefs["wake"] = False
            self.mic_error = ("The microphone couldn't be opened. Check Windows Settings › Privacy & security › "
                              "Microphone: “Microphone access” and “Let desktop apps access your microphone” must be on."
                              if "PortAudio" in repr(e) else f"“Hey Lucky” couldn't start: {e}")

    def stats(self):
        now = time.time()
        if now - self.counts_at > 60:
            self.counts_at = now
            threading.Thread(target=self.count, daemon=True).start()
        idle_t, total_t = cpu_times()
        d_idle, d_total = idle_t - self.cpu_last[0], total_t - self.cpu_last[1]
        self.cpu_last = (idle_t, total_t)
        mem = settings.MEMORYSTATUSEX(ctypes.sizeof(settings.MEMORYSTATUSEX))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        power = SYSTEM_POWER_STATUS()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
        last = indexer.last_full()
        return {
            "model": ollama_state(), "busy": self.answering.locked(),
            "cpu": round(100 * (1 - d_idle / d_total)) if d_total else 0,
            "ram": {"pct": mem.load, "total": round(mem.total / 2 ** 30)},
            "battery": None if power.flag & 128 else {"pct": power.percent, "charging": power.ac == 1},
            "drives": drives(), "reminders": reminders(), "today": self.today(),
            "index": {**self.counts, "last": last, "next": last + REINDEX_HOURS * 3600 if last else 0,
                      "status": self.status if now - self.status_at < 15 else ""},
        }

    def today(self):
        """The Today panel (worked out at most every 15 s: it reads the store, the audit and project folders)."""
        if time.time() - self.today_at > 15:
            try:
                self.today_cache = today.snapshot()
            except Exception as e:  # e.g. the store locked a moment: the last one stays
                print(f"today: {e!r}", flush=True)
            self.today_at = time.time()
        return self.today_cache

    def count(self):
        try:
            self.counts = index_counts()
        except Exception as e:  # no index yet, or busy
            print(f"index counts: {e}", flush=True)

    # --- tray menu ---

    def quit(self):
        events.publish("shutdown", why="quit")
        threading.Thread(target=browser.stop, daemon=True).start()  # LuckyLook's own browser window, if open
        if self.tray:
            self.tray.remove()  # else a dead icon lingers in the tray until the mouse passes over it
        for w in list(webview.windows):
            w.destroy()

    def restart(self):
        """To apply settings: start a fresh LuckyLook, then quit this one."""
        exe = Path(sys.executable).with_name("pythonw.exe")  # no console window, even if this one was started with python
        subprocess.Popen([str(exe if exe.exists() else sys.executable), str(HERE / "lucky.py"), "--restarted"], cwd=HERE)
        self.quit()

    def connect_telegram(self):
        """A console window where the user connects their Telegram once (app id, phone number, code): tg.py login."""
        self.console("tg.py", "login")

    def console(self, *args):
        """Runs LuckyLook's own Python in a console window of its own."""
        exe = Path(sys.executable).with_name("python.exe")  # with a console, to type into
        subprocess.Popen([str(exe if exe.exists() else sys.executable), *args], cwd=HERE, creationflags=0x10)  # CREATE_NEW_CONSOLE

    def edit(self, name, example):
        """Opens one of LuckyLook's settings files in Notepad, starting it from its example if it's not there yet."""
        path = HERE / name
        if not path.exists():
            path.write_text((HERE / example).read_text(encoding="utf-8"), encoding="utf-8")
        subprocess.Popen(["notepad.exe", str(path)])

    def change_hotkey(self):
        if not self.shown:
            self.toggle()
        self.popup.run_js(f"LL.hotkeyMode({json.dumps(HOTKEY)})")


class Api:
    """What the pages can call (pywebview's js_api). Only these methods are reachable: state lives on Lucky."""

    def __init__(self, lucky):
        self._l = lucky

    def ask(self, where, cid, text, spoken=False, files=(), redo=False, quote=""):
        """Returns the chat's id (a new one for the app's first question)."""
        text = (text or "").strip()
        if where == "popup" and text in ("/new", "/widget", "/quit"):
            if text == "/new":
                self._l.history = []
                CHAT.unlink(missing_ok=True)
                self._l.popup.run_js("LL.clear()")
            else:
                self._l.q.put(("widget" if text == "/widget" else "quit", None))
            return ""
        if not text:
            return cid
        if where == "app" and not cid:
            cid = uuid.uuid4().hex[:12]
        files = [str(f) for f in files or () if not sources.refuse(str(f))][:sources.MAX_FILES]
        threading.Thread(target=self._l.ask, args=(where, cid, text, bool(spoken), files, bool(redo), str(quote or "")[:sources.MAX_QUOTE]), daemon=True).start()
        return cid

    def pick_files(self, where):
        """The attach button: Windows' own Open dialog."""
        window = self._l.popup if where == "popup" else self._l.app
        self._l.attach(where, window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True) or ())

    def paste(self, where):
        """Ctrl+V with files (copied in Explorer) or a picture (a snip) on the clipboard: attaches them."""
        PASTED.mkdir(exist_ok=True)
        png = PASTED / f"Pasted {datetime.datetime.now():%Y-%m-%d %H.%M.%S}.png"
        out = tools_local.powershell(
            "Add-Type -AssemblyName System.Drawing; $f = Get-Clipboard -Format FileDropList; if ($f) { $f.FullName } else { "
            f"$i = Get-Clipboard -Format Image; if ($i) {{ $i.Save('{str(png).replace(chr(39), chr(39) * 2)}', "
            "[Drawing.Imaging.ImageFormat]::Png) } }")
        self._l.attach(where, [str(png)] if png.exists() else [ln for ln in out.splitlines() if ln.strip()])

    def stop(self):
        self._l.stop.set()
        self._l.voice.shut_up()
        self._l.voice.cancel()

    def listen(self, where):
        threading.Thread(target=self._l.listen, args=(where,), daemon=True).start()

    def prefs(self):
        return self._l.prefs

    def speak_toggle(self):
        """Answers to spoken questions: voice + text, or text only. Returns the new setting."""
        p = self._l.prefs
        p["speak"] = not p["speak"]
        save_prefs(p)
        if not p["speak"]:
            self._l.voice.shut_up()
        return p["speak"]

    def hush(self):
        self._l.voice.shut_up()

    # --- the app's Settings page ---

    def settings(self):
        p, name, linked, kept = self._l.prefs, "", tg.connected(), settings.accounts()
        if linked:
            try:
                name = tg.me()
            except tg.NotConnected:  # the files are there but the login never finished
                linked = False
            except Exception as e:  # e.g. offline: still shows as connected
                print(f"telegram: {e!r}", flush=True)
        return {"speak": p["speak"], "wake": p["wake"], "voice": voice.VOICE, "voices": VOICES, "tab": self._l.widget_on,
                "hotkey": HOTKEY, "model": settings.MODEL, "telegram": linked, "telegram_name": name,
                "online": settings.ONLINE, "mic_error": self._l.mic_error, "mode": modes.CHOSEN, "mode_now": modes.CURRENT,
                "memory": settings.MEMORY, "meaning": settings.MEMORY_MEANING, "memories": memory.listing(), "legacy": memory.import_preview(),
                "suggest": today.SUGGEST, "briefing": today.briefing_time(), "quiet": settings.QUIET,
                "conversation": p.get("conversation", True), "barge": voice.BARGE_IN,
                "phone": p.get("phone", settings.PHONE), "link": p.get("link", False), "link_error": getattr(self._l, "link_error", ""),
                "phones": [{"id": k, "name": v["name"], "health": v.get("health"), "seen": link._state["seen"].get(k, 0)} for k, v in link.phones().items()],
                **{k: getattr(home, name) for k, (home, name) in SWITCHES.items()},
                **{k: getattr(home, name) for k, (home, name, _, _) in SLIDERS.items()},
                **{k: p.get(k, "normal" if k == "size" else options[0]) for k, options in LOOKS.items()},
                "history": bool(settings.HISTORY), "history_fixed": not DEFAULT_HISTORY, "live": p.get("live", LIVE),
                "startup": startup_link().exists(), "folder": str(HERE), "models_auto": DEFAULT_MODEL,
                "private": [{"path": f, "fixed": f in indexer.FIXED_PRIVATE} for f in indexer.PRIVATE],
                **{k: getattr(home, name) for k, (home, name, _) in NUMBERS.items()},
                **{k: list(getattr(home, name)) for k, (home, name) in PROGRAMS.items()},
                "keys": {k: "here" if k in kept else "file" if settings.LOCAL_VALUES[k] else "" for k in settings.ACCOUNT_KEYS},  # never the keys
                "google_signed_in": connectors.GOOGLE_TOKEN.exists(), "google_write": settings.GOOGLE_WRITE,
                "edge": settings.EDGE_PROFILE, "edges": edge_profiles(),
                "drives": [{"path": d, "on": d in indexer.ROOTS} for d in dict.fromkeys([*fixed_drives(), *indexer.ROOTS])],
                "ideas": p.get("ideas", "smart"), "my_ideas": p.get("my_ideas", []), "notify": p.get("notify", True),
                "ask_key": p.get("ask_key", ASK_KEYS[0]), "ask_keys": ASK_KEYS, "ask_key_error": getattr(self._l, "ask_key_error", ""),
                "private_windows": [{"title": w, "fixed": w in settings.FIXED_PRIVATE_WINDOWS} for w in settings.PRIVATE_WINDOWS],
                "pasted": len(list(PASTED.glob("*.png"))) if PASTED.exists() else 0, "chats": len(list_chats())}

    def _set_drives(self, drives):
        if not drives:
            raise ValueError("Keep at least one drive, or LuckyLook can't find any files.")
        gone, new = [d for d in indexer.ROOTS if d not in drives], [d for d in drives if d not in indexer.ROOTS]
        try:
            for d in gone:
                indexer.forget(d)
        except RuntimeError:
            raise ValueError("The index is being updated right now. Try again when it's done.") from None
        self._l.prefs["roots"] = drives
        apply_prefs(self._l.prefs)
        if new:
            self._l.reindex.set()

    def set_key(self, name, value):
        """Settings › Accounts: keeps a service's key ("" takes it away again). The page never gets a key back."""
        settings.set_account(name, value or None)
        if name.startswith("GOOGLE"):
            connectors._access.clear()
        if name == "PHONE_BOT_TOKEN" and self._l.prefs.get("phone"):
            phone.stop()
            why = phone.start() if value else ""
            if why or not value:
                self._l.prefs["phone"] = False
                save_prefs(self._l.prefs)
        return self.settings()

    def pair_phone(self):
        """A new code for the phone app, with its QR as SVG."""
        if not self._l.prefs.get("link"):
            raise ValueError("Switch on the phone app link first.")
        got = link.new_code()
        try:
            import segno
        except ImportError:  # updated without install.bat: the code can still be typed
            return {**got, "qr": ""}
        return {**got, "qr": segno.make(got["qr"], error="m").svg_inline(scale=5, border=3, light="#fff", dark="#000")}

    def remove_phone(self, pid):
        link.remove(pid)
        return self.settings()

    def google_sign_out(self):
        connectors.GOOGLE_TOKEN.unlink(missing_ok=True)
        connectors._access.clear()
        return self.settings()

    def check_accounts(self):
        """What each connected service says it is (asked only when the button is pressed)."""
        return str(execution.run_tool("connections", {}))

    def setup(self):
        return setup_check.run()

    def private_window(self, title, on):
        settings.set_private_window(title, bool(on))
        return self.settings()

    def about(self):
        """me.md, for the box in Settings › Answers."""
        for name in ("me.md", "me.example.md"):
            if (HERE / name).exists():
                return (HERE / name).read_text(encoding="utf-8")
        return ""

    def save_about(self, text):
        me = HERE / "me.md"
        if me.exists() and me.read_text(encoding="utf-8") != text and tools_actions.to_recycle_bin(str(me)):
            raise ValueError("The old version couldn't be moved to the Recycle Bin, so nothing was changed.")
        me.write_text(text, encoding="utf-8")

    def reset_settings(self):
        """Back to the defaults, except what protects or connects something; the old ones are kept next to them."""
        p = self._l.prefs
        keep = {k: p[k] for k in ("roots", "phone", "computer_apps", "history", "online", "link") if k in p}
        if PREFS.exists():
            shutil.copyfile(PREFS, PREFS.with_name("prefs.json.before-restore"))
        p.clear()
        p.update({"speak": True, "wake": voice.WAKE_WORD, **keep})
        save_prefs(p)
        self._l.q.put(("restart", None))

    def models(self):
        """The chat models Ollama has on this PC (its own request: Ollama may be slow or off)."""
        try:
            with urllib.request.urlopen(settings.OLLAMA.replace("/api/chat", "/api/tags"), timeout=5) as r:
                found = json.load(r)["models"]
        except (OSError, ValueError):
            return []
        return [{"name": m["name"], "gb": round(m["size"] / 1e9, 1)} for m in found if "embed" not in m["name"]]

    def activity(self, n=30):
        """The last actions in audit.jsonl, newest first."""
        try:
            lines = settings.AUDIT.read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []
        out = []
        for ln in reversed(lines):
            try:
                a = json.loads(ln)
                asked = a.get("asked") or [{}]
                out.append({"at": a["time"], "what": asked[0].get("what") or a["tool"].replace("_", " "), "status": a["status"]})
            except (ValueError, KeyError, AttributeError):  # a line cut short
                pass
        return out

    def test_mic(self):
        try:
            loud, name = self._l.voice.test()
        except Exception as e:
            return {"ok": False, "text": f"The microphone couldn't be opened: {str(e)[:120]}"}
        if loud < 0.004:
            return {"ok": False, "text": f"{name} opened but only gives silence. Check that it isn't muted, and that it's the "
                                         "right one in Windows Settings › System › Sound."}
        return {"ok": True, "text": f"{name} works" + (", but it's quiet: move closer or turn it up." if loud < 0.05 else ".")}

    def pick_folder(self):
        """For the backup's folder: the chosen one, or ""."""
        got = self._l.app.create_file_dialog(webview.FileDialog.FOLDER)
        return got[0] if got else ""

    def add_private(self):
        got = self.pick_folder()
        if got:
            indexer.set_private(got, True)
        return self.settings()

    def remove_private(self, path):
        indexer.set_private(path, False)
        return self.settings()

    def clear(self, what):
        """All the app's chats, or the pasted pictures: to the Recycle Bin (the page asks first)."""
        folder = {"chats": CHATS, "pasted": PASTED}[what]
        if self._l.answering.locked():
            raise ValueError("Wait until the current answer is finished.")
        if folder.exists() and tools_actions.to_recycle_bin(str(folder)):
            raise ValueError("They couldn't be moved to the Recycle Bin.")
        return self.settings()

    def free_memory(self):
        """Takes LuckyLook's models out of the graphics card now."""
        if self._l.answering.locked():
            raise ValueError("Wait until the current answer is finished.")
        return modes.unload()

    def set(self, name, value):
        """Changes one setting from the Settings page; returns them all again."""
        p = self._l.prefs
        if name == "speak":
            p["speak"] = bool(value)
            if not value:
                self._l.voice.shut_up()
        elif name == "wake":
            self._l.set_wake(bool(value))
        elif name == "voice" and value in dict(VOICES):
            p["voice"] = voice.VOICE = value
            self._l.voice.tts = None  # the next answer loads the new voice
        elif name == "conversation":
            p["conversation"] = bool(value)
        elif name == "barge":
            p["barge"] = voice.BARGE_IN = bool(value)
        elif name == "phone":
            why = phone.start(greet=True) if value else phone.stop()
            if why:
                raise ValueError(why)
            p["phone"] = bool(value)
        elif name == "link":
            link.start() if value else link.stop()  # (raises with why it can't)
            p["link"], self._l.link_error = bool(value), ""
        elif name == "tab":
            p["tab"] = self._l.widget_on = bool(value)  # tab_loop moves the tab within a second
        elif name == "online":
            p["online"] = settings.ONLINE = bool(value)
        elif name == "memory":
            p["memory"] = settings.MEMORY = bool(value)
        elif name == "meaning":
            p["meaning"] = settings.MEMORY_MEANING = bool(value)
            if not value:
                memory.drop_meaning()
        elif name == "quiet" and (value == "" or re.fullmatch(r"\d{2}:\d{2}-\d{2}:\d{2}", str(value))):
            p["quiet"] = settings.QUIET = value
            events.publish("reminder_set")  # (the reminder loop works out its wait again)
        elif name == "suggest":
            p["suggest"] = today.SUGGEST = bool(value)
            self._l.today_at = 0
        elif name == "briefing" and (value == "" or re.fullmatch(r"\d{2}:\d{2}", str(value))):
            today.schedule(value)  # (kept in tasks.db, not prefs: the scheduler is what shows it)
            events.publish("reminder_set")
        elif name == "mode":
            self._l.choose_mode(value)
        elif name in SWITCHES or name in ("history", "live"):
            p[name] = bool(value)
            apply_prefs(p)
            if name == "gaming_unload":
                modes.update("settings")
        elif name in NUMBERS and value in NUMBERS[name][2]:
            p[name] = value
            apply_prefs(p)
        elif name in PROGRAMS:
            got = list(dict.fromkeys(str(x).strip() for x in value if str(x).strip()))[:50]
            got = [x if x.lower().endswith(".exe") else x + ".exe" for x in got]
            if any(re.search(r'[\\/:*?"<>|]', x) for x in got):
                raise ValueError("Use the program's file name only, like Spotify.exe.")
            p[name] = got
            apply_prefs(p)
            modes.update("settings")
        elif name == "roots":
            self._set_drives([d for d in dict.fromkeys(value) if d in {*fixed_drives(), *indexer.ROOTS}])
        elif name == "edge":
            if value not in edge_profiles():
                raise ValueError("That Edge profile isn't there, or it's private.")
            settings.set_account("EDGE_PROFILE", value)
        elif name == "google_write":
            settings.set_account("GOOGLE_WRITE", bool(value))
        elif name == "notify":
            p["notify"] = bool(value)
        elif name == "ask_key" and value in ("", *ASK_KEYS):
            p["ask_key"] = value
            u32.PostThreadMessageW(self._l.hot_thread, NEW_ASK_KEY, 0, 0)
            time.sleep(0.2)  # (so the answer says whether Windows gave it)
        elif name == "ideas" and value in ("smart", "own", "off") or name == "my_ideas":
            p[name] = value if name == "ideas" else [" ".join(str(x).split())[:100] for x in value if str(x).strip()][:8]
            for where in ("popup", "app"):
                self._l.js(where, f"LL.ideas = {json.dumps(ideas(p))}")
        elif name in SLIDERS:
            _, _, low, high = SLIDERS[name]
            p[name] = round(min(max(float(value), low), high), 2)
            apply_prefs(p)
        elif name in LOOKS and value in LOOKS[name]:
            p[name] = value
            for where in ("popup", "app"):
                self._l.js(where, f"LL.look({json.dumps({k: p[k] for k in LOOKS if k in p})})")
        elif name == "model":
            if value:
                can_chat(value)
            p["model"] = value
            apply_prefs(p)
        elif name == "startup":
            start_with_windows(bool(value))
            return self.settings()
        else:
            raise ValueError(f"no setting {name!r}")
        save_prefs(p)
        return self.settings()

    def do(self, what):
        """A button on the Settings page."""
        lk = self._l
        if what == "hear":
            lk.voice.say("Hi! This is how I sound. Ask me anything about your PC.")
        elif what == "telegram":
            lk.connect_telegram()
        elif what == "disconnect_telegram":
            tg.disconnect()
        elif what == "google":
            lk.console("connectors.py", "google")
        elif what == "start_ollama":
            start_ollama()
        elif what in ("get_model", "get_meaning"):
            subprocess.Popen(["ollama", "pull", settings.MODEL if what == "get_model" else indexer.EMBED_MODEL], creationflags=0x10)  # CREATE_NEW_CONSOLE
        elif what == "get_voice":
            lk.console("-c", "import voice; voice.download(); input('Done. Press Enter to close.')")
        elif what == "folder":
            os.startfile(HERE)
        elif what in ("hotkey", "aboutme", "private", "restart", "reindex", "quit"):
            lk.q.put((what, None))
        else:
            raise ValueError(f"no button {what!r}")

    # --- Settings › Memory: the user's own clicks, so no Allow card ---

    def forget(self, mid):
        memory.delete(int(mid))
        return self.settings()

    def remove_project(self, name):
        """The × on a project in the Today panel: its record only (the user's own click: no card)."""
        today.remove_project(name)
        self._l.today_at = 0
        return self._l.today()

    def correct(self, mid, text):
        """An edit is a correction: the old text is kept, marked as replaced."""
        old = next(m for m in memory.listing() if m["id"] == int(mid))
        memory.add(text, old["kind"], old["project"], replaces=old["id"])  # raises with why, if it can't be saved
        return self.settings()

    def export_memories(self):
        """Saves the memories, in memory.md's format, to Downloads and shows the file."""
        out = Path.home() / "Downloads" / f"LuckyLook memories {datetime.date.today()}.md"
        out.write_text("# LuckyLook memories\n\n" + memory.export_md(), encoding="utf-8")
        self.reveal(str(out))
        return str(out)

    def import_memories(self):
        memory.import_legacy()
        return self.settings()

    def decide(self, cid, ok):
        done, answer = self._l.waiting.get(cid, (None, None))
        if done and not answer:
            answer.append(bool(ok))
            done.set()

    def history(self):
        return turns(self._l.history)

    def chats(self):
        return list_chats()

    def load(self, cid):
        return turns(json.loads(chat_file(cid).read_text(encoding="utf-8"))["messages"])

    def delete(self, cid):
        chat_file(cid).unlink(missing_ok=True)

    def commands(self):
        """The user's own entries for the / menu: saved skills and workspaces."""
        if not settings.TASKS_DB.exists():
            return []
        with contextlib.closing(tasks.connect()) as con:
            return ([{"name": n, "what": f"Skill: {g}"[:90], "say": f"run the {n} skill"} for n, g in con.execute("select name, goal from skills order by name")] +
                    [{"name": n, "what": "Open this workspace", "say": f"start my {n} workspace"} for (n,) in con.execute("select name from workspaces order by name")])

    def ideas(self):
        return ideas(self._l.prefs)

    def search_chats(self, query):
        return search_chats(query)

    def rename(self, cid, title):
        title = " ".join(title.split())[:120]
        if not title:
            raise ValueError("A chat needs a name.")
        self._chat_there(cid)
        change_chat(cid, title=title)

    def pin(self, cid, on):
        self._chat_there(cid)
        change_chat(cid, pinned=bool(on))

    def _chat_there(self, cid):
        if not chat_file(cid).exists():
            raise ValueError("That chat isn't saved (yet).")

    def export_chat(self, cid, kind):
        """Saves a chat to Downloads (md, docx or pdf) and shows the file."""
        maker = {"md": None, "docx": tools_actions.document, "pdf": tools_actions.document}[kind]
        c = json.loads(chat_file(cid).read_text(encoding="utf-8"))
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", c["title"])[:60].strip(" .") or "Chat"
        out, n = DOWNLOADS / f"{name}.{kind}", 2
        while out.exists():
            out, n = DOWNLOADS / f"{name} ({n}).{kind}", n + 1
        text = chat_text(c["title"], c["messages"], plain=bool(maker))
        if maker:
            said = maker(str(out), text, False)
            if isinstance(said, permissions.Failed):
                raise ValueError(str(said))
        else:
            out.write_text(text, encoding="utf-8")
        self.reveal(str(out))
        return out.name

    def undo_what(self, gid):
        """What the Undo button under an answer would put back, to show before doing it ("": nothing any more)."""
        group = undo.find(gid)
        return undo.describe(group) if undo.can(group) else ""

    def undo(self, gid):
        """The Undo button, after the page showed what it does and the user agreed."""
        if not self._l.answering.acquire(blocking=False):
            raise ValueError("Wait until the current answer is finished.")
        try:
            group = undo.find(gid)
            if not undo.can(group):
                raise ValueError("There's nothing left to undo here.")
            said = undo.run(group)
        finally:
            self._l.answering.release()
        failed = isinstance(said, permissions.Failed)
        audit.audit("undo", "failed" if failed else "allowed", [(undo.describe(group).partition("\n")[0].rstrip(":"), True)])
        return {"ok": not failed, "text": str(said), "left": undo.state(gid) == "open"}

    def backup(self, folder, passphrase):
        """Settings › Backup: an encrypted backup into folder (e.g. a OneDrive folder, to restore on another PC)."""
        try:
            path = Path(folder) / f"LuckyLook {datetime.date.today()}.llbackup"
            names = backup.make(path, passphrase)
            return {"ok": f"Backed up {', '.join(names)} to {path}"}
        except (OSError, ValueError) as e:
            return {"error": str(e)}

    def restore(self, path, passphrase):
        try:
            names = backup.restore(path, passphrase)
        except (OSError, ValueError, KeyError) as e:
            return {"error": str(e)}
        threading.Timer(2, self._l.restart).start()
        return {"ok": f"Restored {', '.join(names)}; LuckyLook restarts in a moment (the old ones are kept as .before-restore)."}

    def workspace(self):
        try:
            return workspace.dashboard()
        except Exception as e:
            print(f"workspace: {e!r}", flush=True)
            return {"documents": [], "automations": [], "runs": [], "models": []}

    def open_doc(self, path):
        return workspace.open_doc(path)

    def save_doc(self, path, text):
        return workspace.save_doc(path, text)

    def automation_set(self, aid, on):
        return automations.automation("on" if on else "off", id=int(aid))

    def open(self, path):
        if os.path.exists(path):
            if Path(path).suffix.lower() in tools_actions.RUNS:  # a program only shows in Explorer: clicking never runs it
                self.reveal(path)
            else:
                os.startfile(path)

    def reveal(self, path):
        if os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", path])

    def url(self, url):
        tools_web.edge(url)

    def copy(self, text):
        set_clipboard(text)

    def stats(self):
        return self._l.stats()

    def reindex(self):
        self._l.reindex.set()

    def hide(self):
        if self._l.shown:
            self._l.q.put(("toggle", None))

    def toggle(self):
        self._l.q.put(("toggle", None))

    def tab(self, down):
        self._l.pull_tab(bool(down))

    def open_app(self):
        if self._l.shown:
            self._l.q.put(("toggle", None))
        self._l.q.put(("app", None))

    def drag(self):
        """Hands a drag of the app's title area to Windows, which moves the window with the mouse itself."""
        app = self._l.app
        if app:
            from System import Action  # .NET, loaded by pywebview

            def start():
                u32.ReleaseCapture()
                u32.PostMessageW(self._l.app_hwnd, 0xA1, 2, 0)  # WM_NCLBUTTONDOWN on HTCAPTION: as if on a title bar
            app.native.Invoke(Action(start))

    def minimize(self):
        if self._l.app:
            self._l.app.minimize()

    def close(self):
        if self._l.app:
            self._l.app.destroy()

    def set_hotkey(self, combo):
        parse_hotkey(combo)  # raises if it can't be a hotkey
        settings = HERE / "local_settings.py"
        lines = settings.read_text(encoding="utf-8").splitlines() if settings.exists() else []
        lines = [ln for ln in lines if not ln.startswith("HOTKEY =")] + [f'HOTKEY = "{combo}"']
        settings.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._l.q.put(("restart", None))


def apply_prefs(p):
    """Puts the Settings page's choices where they're used (only ones made there: local_settings.py decides the rest)."""
    global LIVE
    for k, (home, name, *_) in {**SWITCHES, **SLIDERS, **NUMBERS, **PROGRAMS}.items():
        if k in p:
            setattr(home, name, p[k])
    if "history" in p:
        settings.HISTORY = DEFAULT_HISTORY if p["history"] else []
    if "model" in p:
        settings.MODEL = p["model"] or DEFAULT_MODEL
    if p.get("roots"):
        indexer.ROOTS[:] = p["roots"]
    LIVE = p.get("live", LIVE)  # (index_loop follows within seconds)


def fixed_drives():
    return [d for d in (f"{c}:\\" for c in string.ascii_uppercase[2:]) if ctypes.windll.kernel32.GetDriveTypeW(d) == 3]


def edge_profiles():
    """{folder: name} of Edge's profiles, without the ones in a private folder."""
    data = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data"))
    try:
        found = json.loads((data / "Local State").read_text(encoding="utf-8"))["profile"]["info_cache"]
    except (OSError, ValueError, KeyError):
        return {}
    return {k: v.get("name", k) for k, v in found.items() if not indexer.private(str(data / k))}


def start_ollama():
    """Its own app if it's installed the usual way (tray icon, updates), else its server."""
    app = Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"))
    if app.exists():
        os.startfile(app)
    elif shutil.which("ollama"):
        subprocess.Popen(["ollama", "serve"], creationflags=settings.NO_WINDOW)
    else:
        raise ValueError("Ollama isn't installed. Get it from ollama.com/download.")


def can_chat(model):
    """Raises unless Ollama has this model and it can use tools (LuckyLook can't do anything without them)."""
    try:
        can = modes.ollama("/api/show", {"model": model}).get("capabilities")
    except OSError:
        raise ValueError(f"Ollama isn't running, or it doesn't have {model}.") from None
    if can is not None and "tools" not in can:
        raise ValueError(f"{model} can't use tools, so LuckyLook couldn't look anything up with it.")


def save_prefs(prefs):
    PREFS.write_text(json.dumps(prefs), encoding="utf-8")


def set_clipboard(text):
    k, H = ctypes.windll.kernel32, ctypes.c_void_p
    k.GlobalAlloc.restype = k.GlobalLock.restype = H
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [H]
    u32.SetClipboardData.argtypes = [wintypes.UINT, H]
    data = text.encode("utf-16-le") + b"\0\0"
    mem = k.GlobalAlloc(0x2, len(data))  # GMEM_MOVEABLE
    ctypes.memmove(k.GlobalLock(mem), data, len(data))
    k.GlobalUnlock(mem)
    for _ in range(10):  # another app may have the clipboard open for a moment
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    u32.EmptyClipboard()
    u32.SetClipboardData(13, mem)  # CF_UNICODETEXT; Windows owns the memory now
    u32.CloseClipboard()


SETTINGS = {  # tray menu choices that the pump thread carries out
    "aboutme": lambda p: p.edit("me.md", "me.example.md"),
    "private": lambda p: p.edit("local_settings.py", "local_settings.example.py"),
    "hotkey": Lucky.change_hotkey,
    "restart": Lucky.restart,
    "reindex": lambda p: p.reindex.set(),  # index_loop starts a full pass within a few seconds
    "wake": lambda p: p.set_wake(not p.prefs["wake"]),
    "hold_mic": Lucky.hold_mic,
    "telegram": lambda p: p.connect_telegram(),
    **{f"mode_{m}": (lambda m: lambda p: p.choose_mode(m))(m) for m in ("auto", "balanced", "performance", "eco", "gaming")},
}


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


def idle():
    """Away from the PC: no mouse or keyboard for IDLE_MINUTES, and no full-screen game, video or slides."""
    info, state = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO)), ctypes.c_int()
    u32.GetLastInputInfo(ctypes.byref(info))
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    away_ms = (ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF  # the tick count wraps every 49 days
    return away_ms >= IDLE_MINUTES * 60_000 and state.value not in (2, 3, 4)


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                ("life", wintypes.DWORD), ("full_life", wintypes.DWORD)]


def cpu_free(limit, seconds=0.5):
    """Is the PC's processor under limit % right now (None: don't check)? Measured only when about to start model
    work, never in between."""
    if limit is None:
        return True
    i0, t0 = cpu_times()
    time.sleep(seconds)
    i1, t1 = cpu_times()
    return t1 <= t0 or 100 * (1 - (i1 - i0) / (t1 - t0)) < limit


def plugged_in():
    """On the charger (or a desktop PC): the graphics card can work on pictures without draining the battery."""
    s = SYSTEM_POWER_STATUS()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return s.ac != 0  # 0 battery, 1 charger, 255 unknown


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def screen_box(w, h):
    """(x, y, w, h) for the popup: centred, a sixth of the way down, on the screen the mouse is on."""
    u32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    u32.MonitorFromPoint.restype = ctypes.c_void_p
    u32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
    pt = wintypes.POINT()
    u32.GetCursorPos(ctypes.byref(pt))
    info = MONITORINFO(ctypes.sizeof(MONITORINFO))
    u32.GetMonitorInfoW(u32.MonitorFromPoint(pt, 2), ctypes.byref(info))  # 2: the nearest screen
    a = info.work  # minus the taskbar
    return a.left + (a.right - a.left - w) // 2, a.top + (a.bottom - a.top) // 6, w, h


LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
WM_TRAY, WM_LBUTTONUP, WM_RBUTTONUP = 0x8001, 0x0202, 0x0205


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", WNDPROC), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE),
                ("background", wintypes.HBRUSH), ("menu_name", wintypes.LPCWSTR), ("class_name", wintypes.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("hwnd", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
                ("callback", wintypes.UINT), ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128),
                ("state", wintypes.DWORD), ("state_mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256),
                ("version", wintypes.UINT), ("info_title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD),
                ("guid", ctypes.c_byte * 16), ("balloon_icon", wintypes.HICON)]


class Tray:
    """LuckyLook's icon in the system tray. Click: open or close the popup. Right-click: a menu.
    Runs on the hotkey thread (its message loop delivers the clicks) and talks to the rest only through q."""
    MENU = [(1, f"Open LuckyLook\t{HOTKEY}", "toggle"), (9, "Open LuckyLook app", "app"),
            (10, 'Listen for "Hey Lucky"', "wake"), (11, "Connect Telegram…", "telegram"),
            (2, "Show or hide the top tab", "widget"), (0, None, None),
            (12, "Mode: Auto", "mode_auto"), (13, "Mode: Balanced", "mode_balanced"),
            (14, "Mode: Performance", "mode_performance"), (15, "Mode: Eco", "mode_eco"), (16, "Mode: Gaming", "mode_gaming"),
            (0, None, None),
            (8, "Reindex now", "reindex"), (4, "About me…", "aboutme"), (5, "Private folders and windows…", "private"),
            (6, "Change hotkey…", "hotkey"), (7, "Restart LuckyLook (applies settings)", "restart"), (0, None, None),
            (3, "Quit LuckyLook", "quit")]

    def __init__(self, q):
        H = ctypes.c_void_p
        u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.DefWindowProcW.restype = LRESULT
        u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + \
            [ctypes.c_int] * 4 + [wintypes.HWND, H, H, H]
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.LoadImageW.restype = wintypes.HICON
        u32.CreatePopupMenu.restype = H
        u32.AppendMenuW.argtypes = [H, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        u32.TrackPopupMenu.argtypes = [H, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, H]
        u32.DestroyMenu.argtypes = [H]
        self.q = q
        self.opens = ""  # the window a click on the last notification opens ("": none)
        self.ticked = lambda kind: False  # Lucky sets this: which menu items show a tick
        self.proc = WNDPROC(self.on_message)  # kept alive: Windows calls it as long as the window exists
        self.explorer_restarted = u32.RegisterWindowMessageW("TaskbarCreated")  # before the window: it gets messages at once
        u32.RegisterClassW(ctypes.byref(WNDCLASSW(proc=self.proc, class_name="LuckyLookTray")))
        self.hwnd = u32.CreateWindowExW(0, "LuckyLookTray", "LuckyLook", 0, 0, 0, 0, 0, None, None, None, None)  # never shown
        icon = u32.LoadImageW(None, str(HERE / "assets" / "logo.ico"), 1, u32.GetSystemMetrics(49), u32.GetSystemMetrics(50),
                              0x10)  # IMAGE_ICON, small-icon size, LR_LOADFROMFILE
        self.nid = NOTIFYICONDATAW(size=ctypes.sizeof(NOTIFYICONDATAW), hwnd=self.hwnd, id=1, flags=0x7,
                                   callback=WM_TRAY, icon=icon, tip=f"LuckyLook ({HOTKEY})")  # message+icon+tip
        self.add()

    def add(self):
        ctypes.windll.shell32.Shell_NotifyIconW(0, ctypes.byref(self.nid))  # NIM_ADD

    def remove(self):
        ctypes.windll.shell32.Shell_NotifyIconW(2, ctypes.byref(self.nid))  # NIM_DELETE

    def notify(self, title, text, opens=""):
        """A Windows notification from the tray icon. opens: what clicking it opens ("toggle", "app" or nothing)."""
        self.opens = opens
        self.nid.flags, self.nid.info, self.nid.info_title, self.nid.info_flags = 0x17, text[:255], title[:63], 0x4
        if not ctypes.windll.shell32.Shell_NotifyIconW(1, ctypes.byref(self.nid)):  # NIM_MODIFY, NIF_INFO: the user's icon
            raise OSError("Windows didn't take the notification")  # (a reminder then counts as not shown, and is retried)
        self.nid.flags = 0x7  # so re-adding the icon later doesn't show it again

    def on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY and lparam & 0xFFFF == WM_LBUTTONUP:
            self.q.put(("toggle", None))
        elif msg == WM_TRAY and lparam & 0xFFFF == WM_RBUTTONUP:
            self.menu()
        elif msg == WM_TRAY and lparam & 0xFFFF == 0x405 and self.opens:  # NIN_BALLOONUSERCLICK: "your answer is ready"
            self.q.put((self.opens, None))
            self.opens = ""
        elif msg == self.explorer_restarted:  # Explorer crashed or restarted: the icon must be added again
            self.add()
        elif msg in (OPEN_APP, TOGGLE):  # LuckyLook started a second time (Start menu, startup)
            self.q.put(("app" if msg == OPEN_APP else "toggle", None))
        elif pc_events.message(msg, wparam, lparam) and msg == pc_events.WM_POWERBROADCAST:
            return 1  # (TRUE: power broadcasts want it)
        return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def items(self):
        """[(flags, id, text)] for the menu: 0x800 a separator, 0x8 a ticked item."""
        return [(0x800, 0, None) if not cid else (0x8 if self.ticked(kind) else 0, cid, text)
                for cid, text, kind in self.MENU]

    def menu(self):
        m = u32.CreatePopupMenu()
        for flags, cid, text in self.items():
            u32.AppendMenuW(m, flags, cid, text)
        pt = wintypes.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.SetForegroundWindow(self.hwnd)  # else the menu doesn't close when you click elsewhere
        choice = u32.TrackPopupMenu(m, 0x180, pt.x, pt.y, 0, self.hwnd, None)  # return the choice, don't notify
        u32.DestroyMenu(m)
        for cid, _, kind in self.MENU:
            if cid and cid == choice:
                self.q.put((kind, None))


def startup_link(folder=None):
    """The shortcut in the Startup folder that starts LuckyLook with Windows (install.bat makes the same one)."""
    if folder is None:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, buf)  # CSIDL_STARTUP
        folder = buf.value
    return Path(folder) / "LuckyLook.lnk"


def start_with_windows(on, folder=None):
    lnk = startup_link(folder)
    if on:
        shortcut(lnk, "")
    elif lnk.exists():
        if "lucky.py".encode("utf-16-le") not in lnk.read_bytes():
            raise ValueError("The LuckyLook shortcut in the Startup folder isn't one LuckyLook made, so it was left alone.")
        lnk.unlink()
    if lnk.exists() != on:
        raise ValueError("Windows didn't let LuckyLook change its Startup folder.")


def start_menu_shortcut(folder=None):
    """Puts LuckyLook in the Start menu (opens the app) if it isn't there yet. install.bat does this too; this covers
    updating with git pull or the ZIP without running it again. Returns the shortcut's path."""
    if folder is None:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 2, None, 0, buf)  # CSIDL_PROGRAMS: the user's Start menu
        folder = buf.value
    return shortcut(Path(folder) / "LuckyLook.lnk", " --app")


def shortcut(lnk, args):
    if not lnk.exists():
        exe = HERE / ".venv" / "Scripts" / "pythonw.exe"  # LuckyLook's own Python, with no console window
        if not exe.exists():
            exe = Path(sys.executable).with_name("pythonw.exe")
        q = lambda s: "'" + str(s).replace("'", "''") + "'"  # noqa: E731  a PowerShell string
        tools_local.powershell(f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({q(lnk)}); "
                         f"$s.TargetPath = {q(exe if exe.exists() else sys.executable)}; "
                         f"$s.Arguments = {q(chr(34) + str(HERE / 'lucky.py') + chr(34) + args)}; "
                         f"$s.WorkingDirectory = {q(HERE)}; $s.IconLocation = {q(HERE / 'assets' / 'logo.ico')}; "
                         f"$s.Description = 'LuckyLook: a private AI for this PC'; $s.Save()")
    return lnk


def already_running():
    """If LuckyLook is running, hand it this start (open the app or the popup) and say so."""
    other = u32.FindWindowW("LuckyLookTray", None)
    if not other or "--restarted" in sys.argv:
        return False
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(other, ctypes.byref(pid))
    u32.AllowSetForegroundWindow(pid.value)  # so it may bring its window to the front
    u32.PostMessageW(other, OPEN_APP if "--app" in sys.argv else TOGGLE, 0, 0)
    return True


if __name__ == "__main__":
    if not already_running():
        # its own taskbar identity and the LuckyLook logo (otherwise Windows shows Python's)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LuckyLook.App")
        lucky = Lucky()
        webview.start(lucky.started, private_mode=True, icon=str(HERE / "assets" / "logo.ico"))
