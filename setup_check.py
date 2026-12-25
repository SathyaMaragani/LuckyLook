"""Settings › Setup check: is everything LuckyLook needs in place? Each check says what's wrong in plain words and names
the button that fixes it (lucky.Api.do). They run side by side, only when the page asks."""
import json
import shutil
import socket
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import indexer
import settings
import voice


def models():
    """{name: bytes} of the models Ollama has, or None if it isn't running."""
    try:
        with urllib.request.urlopen(settings.OLLAMA.replace("/api/chat", "/api/tags"), timeout=4) as r:
            return {m["name"]: m["size"] for m in json.load(r)["models"]}
    except (OSError, ValueError):
        return None


def has(found, name):
    return name in found or f"{name}:latest" in found


def ollama():
    found = models()
    if found is None:
        return [("Ollama", False, "It isn't running, so LuckyLook can't use the AI.", "start_ollama"),
                ("AI model", None, "Checked once Ollama runs.", ""), ("Search by meaning", None, "Checked once Ollama runs.", "")]
    size = next((m["download_gb"] for rows in json.loads((settings.HERE / "models.json").read_text(encoding="utf-8")).values()
                 for m in rows if isinstance(m, dict) and m["model"] == settings.MODEL), None)
    return [("Ollama", True, "Running.", ""),
            ("AI model", True, f"{settings.MODEL} is ready.", "") if has(found, settings.MODEL) else
            ("AI model", False, f"{settings.MODEL} isn't downloaded{f' ({size} GB)' if size else ''}.", "get_model"),
            ("Search by meaning", True, "Its model is ready.", "") if has(found, indexer.EMBED_MODEL) else
            ("Search by meaning", False, f"Its model, {indexer.EMBED_MODEL}, isn't downloaded (0.3 GB).", "get_meaning")]


def index():
    last = indexer.last_full()
    if not last:
        return [("File index", False, "No full pass has finished yet. The first can take an hour; you can use LuckyLook meanwhile.", "reindex")]
    days = (time.time() - last) / 86400
    ago = "today" if days < 1 else f"{days:.0f} day{'s' if days >= 1.5 else ''} ago"
    return [("File index", days < 3, f"Last full pass {ago}.", "" if days < 3 else "reindex")]


def voices():
    m = voice.MODELS
    missing = [what for what, there in (
        ("understanding speech", (m / f"whisper-{voice.WHISPER_MODEL}" / "model.bin").exists()),
        ("speaking", (m / "kokoro" / "kokoro-v1.0.onnx").exists()),
        ("“Hey Lucky”", bool(list(m.glob("vosk-model-small-en-us*"))))) if not there]
    return [("Voice", False, f"Not downloaded: {', '.join(missing)}.", "get_voice") if missing else ("Voice", True, "All voice models are here.", "")]


def disk():
    free = shutil.disk_usage(settings.HERE).free / 1e9
    return [("Free space", free > 5, f"{free:.0f} GB free on the drive LuckyLook is on.", "")]


def internet():
    if not settings.ONLINE:
        return [("Internet answers", None, "Turned off in Privacy.", "")]
    try:
        socket.create_connection(("html.duckduckgo.com", 443), timeout=4).close()  # (the search it uses anyway)
        return [("Internet answers", True, "Web search can be reached.", "")]
    except OSError:
        return [("Internet answers", False, "The web search can't be reached: check your connection.", "")]


def run():
    """[{"name", "ok": True, False or None (not needed, or can't tell), "text", "fix"}]"""
    def safe(check):
        try:
            return check()
        except Exception as e:  # one broken check mustn't hide the others
            return [(check.__name__.capitalize(), False, f"Couldn't check: {e}", "")]
    with ThreadPoolExecutor() as pool:
        rows = [r for rows in pool.map(safe, (ollama, index, voices, internet, disk)) for r in rows]
    return [dict(zip(("name", "ok", "text", "fix"), r)) for r in rows]
