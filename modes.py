"""Resource modes: Balanced (LuckyLook as it always was), Performance, Eco and Gaming. The table is settings.MODES;
this file only decides which one is in force (CURRENT, read as modes.CURRENT or with get()) and acts on a change.

Auto (settings.MODE, or the user's choice in Settings and the tray menu): Gaming while a full-screen Direct3D game
runs, Eco on battery or with battery saver on, else Balanced. It follows the power and fullscreen events (events.py);
nothing here polls. A mode the user picks stays until they pick Auto again.

Entering Gaming unloads LuckyLook's own models from the graphics card (never other models), once nothing of
LuckyLook's is using them; the next question loads the model again. Reminders and Allow cards work in every mode.
Ollama is shared: unloading by name also unloads it for any other app using the same model at that moment (it
reloads on its next request). GAMING_UNLOAD = False keeps the models loaded. A question already being answered
finishes first: Ollama doesn't unload a model while a request is using it.
"""
import collections
import json
import threading
import urllib.request

import events
import indexer
import settings

CURRENT = "balanced"
CHOSEN = "auto"  # "auto" or a mode name
_state = {"on_ac": True, "saver": False, "fullscreen": 0, "front": ""}  # fullscreen: SHQueryUserNotificationState (3 = D3D game)
_busy = collections.Counter()  # model_busy minus model_idle, per what
_unload_pending = [False]
_lock = threading.Lock()


def get(key):
    return settings.MODES[CURRENT][key]


def keep_alive():
    """For a request to the chat model: {"keep_alive": ...}, or {} to leave it to Ollama (Balanced: as always)."""
    k = get("keep_alive")
    return {} if k is None else {"keep_alive": k}


def decide():
    if CHOSEN != "auto":
        return CHOSEN
    if _state["fullscreen"] == 3:  # a full-screen Direct3D game (2 is any full-screen app: also video, so not that)
        return "gaming"
    if _state.get("front") and _state["front"] in {g.lower() for g in settings.GAMES}:  # a listed (borderless) game
        return "gaming"
    if not _state["on_ac"] or _state["saver"]:
        return "eco"
    return "balanced"


def update(why=""):
    global CURRENT
    with _lock:
        new = decide()
        if new == CURRENT:
            return
        was, CURRENT = CURRENT, new
        if new == "gaming":
            _unload_pending[0] = True
    events.publish("mode_changed", mode=new, was=was, why=why or ("chosen" if CHOSEN != "auto" else "auto"))
    _unload_if_idle()


def choose(name):
    """The user's choice: "auto" or one of settings.MODES."""
    global CHOSEN
    if name != "auto" and name not in settings.MODES:
        raise ValueError(f"no mode {name!r}")
    CHOSEN = name
    update("chosen")


def ollama(path, body, timeout=30):
    url = settings.OLLAMA.replace("/api/chat", path)
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def unload():
    """Takes LuckyLook's own models (chat and meaning) out of memory, if loaded. Returns the MB of graphics memory
    they held. Other models someone else is using are left alone."""
    ours = {settings.MODEL: "/api/generate", indexer.EMBED_MODEL: "/api/embed"}
    loaded = {m["name"].removesuffix(":latest"): m.get("size_vram", 0) for m in ollama("/api/ps", None)["models"]}
    freed = 0
    for model, path in ours.items():
        name = model.removesuffix(":latest")
        if name in loaded:
            body = {"model": model, "keep_alive": 0, **({"input": ""} if path == "/api/embed" else {})}
            ollama(path, body)
            freed += loaded[name]
    return round(freed / 2**20)


def _unload_if_idle():
    with _lock:
        if not _unload_pending[0] or CURRENT != "gaming" or sum(_busy.values()) or not settings.GAMING_UNLOAD:
            return
        _unload_pending[0] = False

    def go():
        try:
            mb = unload()
            events.publish("model_unloaded", vram_mb=mb)
        except Exception as e:  # Ollama not running: nothing to unload
            print(f"unload: {e!r}", flush=True)
    threading.Thread(target=go, daemon=True).start()


def _heard(kind, data):
    if kind == "power":
        _state.update(on_ac=data.get("on_ac", True), saver=data.get("saver", False))
        update("power")
    elif kind == "foreground":
        _state["front"] = data.get("exe", "").lower()
        if settings.GAMES or CURRENT == "gaming":
            update("foreground")
    elif kind == "fullscreen":
        _state["fullscreen"] = data.get("state", 0)
        update("fullscreen")
    elif kind in ("model_busy", "model_idle"):
        with _lock:
            _busy[data.get("what")] += 1 if kind == "model_busy" else -1
            if _busy[data.get("what")] <= 0:
                del _busy[data.get("what")]
        if kind == "model_idle":
            if CURRENT == "gaming":  # check again after every call: an unload sent while the model was still
                _unload_pending[0] = True  # loading finds nothing (measured), and it would stay loaded
            _unload_if_idle()


def start(chosen="auto"):
    """LuckyLook calls this once at startup with the user's saved choice."""
    global CHOSEN
    CHOSEN = chosen if chosen == "auto" or chosen in settings.MODES else "auto"
    for kind in ("power", "fullscreen", "foreground", "model_busy", "model_idle"):
        events.subscribe(kind, _heard)
    update("start")
