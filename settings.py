"""Settings: this PC's hardware and chat model, and every setting local_settings.py can override. Other
modules read them as settings.NAME when they run, so an override (or the Settings page) takes effect everywhere."""
import ctypes
import json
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
OLLAMA = "http://localhost:11434/api/chat"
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
# The Edge profile open_website uses: its folder in Edge's User Data ("Default", "Profile 1"; see edge://version).
# Never a PRIVATE one: without this, Edge would open the page in whichever profile was used last.
EDGE_PROFILE = "Default"
RUN_SECONDS = 120  # run_command stops a command after this long
REMINDERS = HERE / "reminders.json"
ONLINE = True  # answers from the internet (weather, web_search, read_webpage, YouTube lookups); ⚙ Settings switches it
AUDIT = HERE / "audit.jsonl"  # one line per action: when, which tool, what was asked, the answer, how it went
SEARCH = {"youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
          "bing": "https://www.bing.com/search?q="}  # open_website searches these directly; other sites via Bing
ROUTE = True  # short, clear commands ("mute", "open Downloads") skip the model (router.py); False: the model does all
NATIVE = False  # use native/lucky-core (an experiment: build it with cargo first); off: everything in Python

try:
    from local_settings import *  # noqa: F401,F403  your own settings, never uploaded
except ImportError:
    pass
