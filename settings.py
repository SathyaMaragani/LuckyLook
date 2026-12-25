"""Settings: this PC's hardware and chat model, and every setting local_settings.py can override. Other
modules read them as settings.NAME when they run, so an override (or the Settings page) takes effect everywhere."""
import ctypes
import json
import re
import os
import winreg
from pathlib import Path

import indexer


HERE = Path(__file__).parent


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                ("rest", ctypes.c_ulonglong * 6)]


def specs():
    """(graphics card memory, PC memory) in GB. The card's comes from its driver's registry entry; the biggest card
    counts (built-in graphics report only a little, e.g. 0.5 GB, so they don't win over a real card)."""
    vram = 0
    cards = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cards) as key:
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                with winreg.OpenKey(key, winreg.EnumKey(key, i)) as card:
                    size = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")[0]
                    vram = max(vram, size if isinstance(size, int) else int.from_bytes(size, "little"))
            except OSError:  # not a card, or an old driver without the 64-bit size
                pass
    mem = MEMORYSTATUSEX(ctypes.sizeof(MEMORYSTATUSEX))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    return vram / 1e9, mem.total / 1e9


def pick_model(pc=None):
    """The chat model for this PC (or for pc = (graphics GB, RAM GB)), from models.json."""
    vram, ram = pc or specs()
    table = json.loads((HERE / "models.json").read_text(encoding="utf-8"))
    for row in table["graphics_card"]:
        if vram >= row["memory_gb"]:
            return row["model"]
    return next(row["model"] for row in table["no_graphics_card"] if ram >= row["memory_gb"])


# Chosen by this PC's specs (models.json). On an RTX 5060 8 GB, bench.py had qwen3.5:9b at 6/6, ~12 s with thinking.
MODEL = pick_model()
OLLAMA = "http://127.0.0.1:11434/api/chat"  # (not localhost: Windows tries IPv6 first; Ollama answers on IPv4: +2 s a call)
THINK = True  # let the model reason before answering: more accurate, slower
NUM_CTX = 16384
MAX_STEPS = 8
MAX_TOOL_CHARS = 8000
MAX_READ = 12000
NO_WINDOW = 0x08000000  # don't flash a console when running under pythonw
IMAGE_EXT = indexer.IMAGE_EXT
# browser histories browser_history can search (one per profile). Empty this list to keep browsing out of it.
HISTORY = [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data\*\History"),
           os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data\*\History")]
# Window titles blacked out in look_at_screen's screenshots (PowerShell -like patterns, e.g. an Edge profile you keep
# private: "* - Work - Microsoft*"). Set your own in local_settings.py.
PRIVATE_WINDOWS = []
COMPUTER = False  # computer control (read_window, use_window): other apps' windows, through UI Automation, each act after Allow
COMPUTER_APPS = []  # e.g. ["notepad.exe", "Spotify.exe"]: only these; [] = any app that isn't LuckyLook or private
# The Edge profile open_website uses: its folder in Edge's User Data ("Default", "Profile 1"; see edge://version).
# Never a PRIVATE one: without this, Edge would open the page in whichever profile was used last.
EDGE_PROFILE = "Default"
RUN_SECONDS = 120  # run_command stops a command after this long
REMINDERS = HERE / "reminders.json"
QUIET = ""  # "22:00-07:00": LuckyLook's notifications wait until it ends (Settings › Today); "" = never quiet
ONLINE = True  # answers from the internet (weather, web_search, read_webpage, YouTube lookups); ⚙ Settings switches it
GOOGLE_WRITE = False  # v2.2: send LuckyLook's email drafts and add its meeting proposals (each after Allow; sign in again)
HOME_ASSISTANT_URL = ""  # v3.0 smart home: your Home Assistant, e.g. "http://homeassistant.local:8123"
HOME_ASSISTANT_TOKEN = ""  # its long-lived token (your profile › Security): put it in local_settings.py, never here
GITHUB_TOKEN = ""  # these four: Settings › Accounts, or local_settings.py
NOTION_TOKEN = ""
GOOGLE_CLIENT_ID = ""
GOOGLE_CLIENT_SECRET = ""
TODOIST_TOKEN = ""  # v2.2: Todoist › Settings › Integrations › Developer (local_settings.py)
SKILL_CATALOGUE = ""  # v3.0: a folder of .luckyskill files to list and import from (e.g. one your team shares)
TRUSTED_SKILL_KEYS = {}  # publishers whose signed skills you trust: {"name": "-----BEGIN RSA PUBLIC KEY-----..."}
PHONE = False  # v3.0: answer you from your phone through your own Telegram bot (phone.py); Settings switches it
PHONE_BOT_TOKEN = ""  # from @BotFather (/newbot): put it in local_settings.py, never here
PHONE_OWNER_ID = 0  # your Telegram user id; 0 = the account connected to LuckyLook (tray menu › Connect Telegram…)
MCP_SERVERS = {}  # local MCP servers the owner chose (mcp_client.py): {} = none, and the tool isn't offered
MEMORY_MEANING = False  # also recall memories by meaning (the local embedding model; v2.1 Phase D, see docs/v2.1-report.md)
MEMORY = True  # saved memories: remembered and recalled (Settings › Memory switches it off)
MEMORY_DB = HERE / "memory" / "memory.db"  # its folder is readable by this Windows account only
TASKS_DB = HERE / "memory" / "tasks.db"  # to-dos and scheduled reminders (the same private folder)
UNDO = HERE / "memory" / "undo.json"  # the last file changes, to undo them (undo.py): where and when, never contents
AUDIT = HERE / "audit.jsonl"  # one line per action: when, which tool, what was asked, the answer, how it went
SEARCH = {"youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
          "bing": "https://www.bing.com/search?q="}  # open_website searches these directly; other sites via Bing
ROUTE = True  # short, clear commands ("mute", "open Downloads") skip the model (router.py); False: the model does all
# Resource modes (modes.py). keep_alive: how long Ollama keeps the model in memory after a question (None: Ollama's
# own default, 5 min). background: meaning vectors and picture descriptions between questions (the model, on the GPU).
# full_pass: the 6-hourly reindex of all drives may start. voice: "Hey Lucky" listens. batch: background items per go.
# cpu_busy: background model work waits while the processor is busier than this % (None: it doesn't look). For exactly
# LuckyLook before v1.8, copy MODES into local_settings.py with "cpu_busy": None for balanced.
MODES = {
    "balanced": {"keep_alive": None, "background": True, "full_pass": True, "voice": True, "batch": 1.0, "cpu_busy": 60},
    "performance": {"keep_alive": "30m", "background": True, "full_pass": True, "voice": True, "batch": 2.0,
                    "cpu_busy": None},
    "eco": {"keep_alive": "1m", "background": False, "full_pass": False, "voice": False, "batch": 0.5, "cpu_busy": None},
    "gaming": {"keep_alive": 0, "background": False, "full_pass": False, "voice": False, "batch": 0.5, "cpu_busy": None},
}
MODE = "auto"  # auto: Gaming while a full-screen game runs, Eco on battery or battery saver, else Balanced
GAMES = []  # program files that mean Gaming in Auto even when not detected as full screen (borderless): ["game.exe"]
GAMING_UNLOAD = True  # Gaming unloads LuckyLook's models. Ollama is shared: another app using the same model loses it too
MAX_DEFER_HOURS = 24  # a full pass held back by Eco or Gaming runs anyway after this long (search mustn't go stale)

TOOL_SELECT = False  # True: send the model only the tools that fit the question (tool_select.py; see its notes)

NATIVE = False  # use native/lucky-core (an experiment: build it with cargo first); off: everything in Python

try:
    from local_settings import *  # noqa: F401,F403  your own settings, never uploaded
except ImportError:
    pass


# ---------- what Settings › Accounts and Privacy keep in files of their own ----------
# Keys typed on the Settings page: in memory/ (readable by this Windows account only), never in prefs.json (that's in
# the backups), and named so that LuckyLook itself never indexes or reads it (indexer.SECRET).
ACCOUNTS = HERE / "memory" / "accounts.key"
ACCOUNT_KEYS = ("GITHUB_TOKEN", "NOTION_TOKEN", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "TODOIST_TOKEN", "HOME_ASSISTANT_URL",
                "HOME_ASSISTANT_TOKEN", "PHONE_BOT_TOKEN", "GOOGLE_WRITE", "EDGE_PROFILE")  # (the last two: signing in to Google needs them too)
LOCAL_VALUES = {k: globals()[k] for k in ACCOUNT_KEYS}  # from local_settings.py or the defaults, before the page's
PRIVATE_WINDOWS_FILE = HERE / "private_windows.json"
FIXED_PRIVATE_WINDOWS = tuple(PRIVATE_WINDOWS)


def accounts():
    try:
        return json.loads(ACCOUNTS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as e:  # damaged: the services show as not set up, and can be set up again
        print(f"accounts.key: {e}", flush=True)
        return {}


def save_file(path, value):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name("new-" + path.name)  # (keeps the ending, so it's off limits to the index too)
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def set_account(name, value):
    """Keeps a key from the Settings page (None: forgets it, so local_settings.py's counts again) and uses it now."""
    if name not in ACCOUNT_KEYS:
        raise ValueError(f"no key called {name}")
    if isinstance(value, str):
        value = value.strip()
        if not value or re.search(r"\s", value) and name != "EDGE_PROFILE":
            raise ValueError("That doesn't look like a key: paste it whole, without spaces.")
        if name == "HOME_ASSISTANT_URL" and not re.match(r"https?://[^/]+", value):
            raise ValueError("The address starts with http:// or https://, like http://homeassistant.local:8123")
    kept = {k: v for k, v in accounts().items() if k != name}
    save_file(ACCOUNTS, kept if value is None else {**kept, name: value})
    globals()[name] = LOCAL_VALUES[name] if value is None else value


def set_private_window(title, on):
    """Settings › Privacy: windows with this in their title are blacked out and never read, or not any more."""
    word = " ".join(title.split())
    pattern = re.sub(r"[\[\]]", "?", word if "*" in word else f"*{word}*")  # ([ ] mean something in a pattern)
    if on and not word.strip("*? "):
        raise ValueError("Type part of the window's title, like the name of an app or a site.")
    keep = [p for p in PRIVATE_WINDOWS if p not in FIXED_PRIVATE_WINDOWS and p not in (title, pattern)] + ([pattern] if on else [])
    save_file(PRIVATE_WINDOWS_FILE, keep)
    PRIVATE_WINDOWS[:] = [*FIXED_PRIVATE_WINDOWS, *keep]


globals().update({k: v for k, v in accounts().items() if k in ACCOUNT_KEYS})
if PRIVATE_WINDOWS_FILE.exists():  # (a damaged file stops LuckyLook here, rather than showing windows meant to be private)
    PRIVATE_WINDOWS = [*PRIVATE_WINDOWS, *json.loads(PRIVATE_WINDOWS_FILE.read_text(encoding="utf-8"))]
