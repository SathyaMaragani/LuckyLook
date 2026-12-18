"""Media, dictation and meetings (v2.5).

- transcribe: an audio or video file on this PC to text (Whisper, on the processor), saved next to nothing: the text
  goes into the search index under the file's name, so "find the recording where we talked about pricing" works.
- similar_images: pictures that look like this one (the model describes it; the index finds pictures described alike).
- dictate: speak, then (after one Allow showing the text) it's typed into the window you were in.
- meeting: record a meeting with the microphone, only after Allow saying everyone there should know; on stop it is
  transcribed and summarised with action items into a note in LuckyLook's documents folder. The audio is deleted once
  transcribed (the note and transcript stay). Nothing leaves this PC.
Dictation and meetings start only from the user's own words (routes) or buttons: the model can't start the microphone.
"""
import ctypes
import datetime
import queue
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import indexer
import permissions
import settings

MEDIA_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}
MAX_MEDIA_MB = 2000
MEETING_HOURS = 3  # a recording stops itself after this long
DICTATE_SECONDS = 60
VOICE = None  # lucky.py sets its voice.Voice (the one microphone stream)
_meeting = {"q": None, "blocks": [], "started": None, "thread": None}


def whisper_text(path):
    """The words in an audio or video file (faster-whisper decodes both)."""
    import voice
    v = VOICE or voice.Voice.__new__(voice.Voice)
    if VOICE is None:  # (outside LuckyLook: a model of our own)
        v.lock, v.whisper, v.used = threading.Lock(), None, time.time()
    with v.lock:
        if not v.whisper:
            from faster_whisper import WhisperModel
            local = voice.MODELS / f"whisper-{voice.WHISPER_MODEL}"
            v.whisper = WhisperModel(str(local) if local.exists() else voice.WHISPER_MODEL, device="cpu", compute_type="int8")
        model = v.whisper
    v.used = time.time()
    segments, info = model.transcribe(str(path), beam_size=1, vad_filter=True)
    lines = [f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text.strip()}" for s in segments]
    return "\n".join(lines), info.duration


def index_text(path, text):
    """Puts a transcript in the search index under the media file (so search_content finds it)."""
    if not indexer.DB.exists():
        return False
    with closing(sqlite3.connect(indexer.DB, timeout=30)) as con:
        row = con.execute("select id from files where path = ?", (str(path),)).fetchone()
        if not row:
            return False
        con.execute("delete from content where rowid = ?", (row[0],))
        con.execute("insert into content(rowid, name, body) values (?,?,?)", (row[0], Path(path).name, text))
        con.commit()
    return True


def transcribe(path: str):
    """Transcribe an audio or video file on this PC (a recording, voice note, lecture, video) to text with times, on
    this PC. The transcript is also added to the search index, so the recording can be found by what was said."""
    p = Path(path)
    if p.suffix.lower() not in MEDIA_EXT:
        return f"error: not an audio or video file ({', '.join(sorted(MEDIA_EXT))})"
    if not p.is_file():
        return f"error: there's no file {path}"
    if p.stat().st_size > MAX_MEDIA_MB * 1e6:
        return f"error: that file is over {MAX_MEDIA_MB} MB"
    text, secs = whisper_text(p)
    if not text:
        return f"No speech found in {p.name}."
    found = index_text(p, text)
    return (f"Transcript of {p.name} ({int(secs // 60)} min {int(secs % 60)} s)" + (" — now searchable by what was said" if found else "")
            + ":\n" + text[:settings.MAX_TOOL_CHARS - 200])


def similar_images(path: str, limit: int = 8):
    """Find pictures on this PC that look like this one (same place, person, object or kind of scene)."""
    import tools_local
    p = Path(path)
    if p.suffix.lower() not in settings.IMAGE_EXT or not p.is_file():
        return "error: give the full path of a png or jpg picture"
    seen = tools_local.look_at_image(str(p), "Describe this picture in one short paragraph: the main subject, the place, "
                                     "colours and anything written. No preamble.")
    hits = tools_local.search_meaning(seen, limit * 3)
    pics = [line for line in hits.splitlines() if any(line.lower().split(" (")[0].endswith(e) for e in settings.IMAGE_EXT)
            and str(p).lower() not in line.lower()]
    return f"It shows: {seen.strip()[:300]}\n\nPictures like it:\n" + ("\n".join(pics[:limit]) or "none found among the described pictures")


# --- dictation ---

def dictate():
    """Speak; after one Allow showing the words, they're typed into the window you were in."""
    import desktop
    import pc_events
    if VOICE is None:
        return "error: the microphone isn't available"
    target, title = pc_events.LAST.get("hwnd"), pc_events.in_front()
    if not target or title == "a private window":
        return "error: click in the window to type into first (not a private one), then say “dictate”"
    text = VOICE.record(give_up=8)
    if not text:
        return "I didn't hear anything."
    if not permissions.CONFIRM(f"type this into {title}:\n\n{text}\n"):
        return permissions.NO
    u = ctypes.windll.user32
    u.SetForegroundWindow(ctypes.c_void_p(target))
    time.sleep(0.3)
    if not desktop.keys_to(target, text):
        return permissions.Failed(f"{title} wasn't in front any more, so nothing more was typed")
    return f"typed {len(text.split())} words into {title}"


# --- meetings ---

def collect(q):
    end = time.time() + MEETING_HOURS * 3600
    while _meeting["q"] is q and time.time() < end:
        try:
            _meeting["blocks"].append(q.get(timeout=0.5))
        except queue.Empty:
            continue


def meeting(action: str):
    """Record a meeting (action: start, stop, status). Start asks first; stop transcribes it and writes notes."""
    import numpy as np
    action = action.strip().lower()
    if action == "status":
        if not _meeting["q"]:
            return "Not recording a meeting."
        return f"Recording since {_meeting['started']:%H:%M} ({len(_meeting['blocks']) // 600} min so far)."
    if action == "start":
        if VOICE is None:
            return "error: the microphone isn't available"
        if _meeting["q"]:
            return "Already recording a meeting: say “stop the meeting recording” to finish."
        if not permissions.CONFIRM("record this meeting with the microphone. Everyone in it should know it's being "
                                   "recorded. It stays on this PC: when you stop, it's transcribed and summarised into "
                                   "notes, and the audio is deleted."):
            return permissions.NO
        VOICE.shut_up()
        VOICE.open()
        q = queue.Queue()
        _meeting.update(q=q, blocks=[], started=datetime.datetime.now())
        VOICE.recording = q
        _meeting["thread"] = threading.Thread(target=collect, args=(q,), daemon=True)
        _meeting["thread"].start()
        return f"Recording the meeting (up to {MEETING_HOURS} hours). Say “stop the meeting recording” to finish."
    if action != "stop":
        return "error: action is start, stop or status"
    if not _meeting["q"]:
        return "Not recording a meeting."
    q, started = _meeting["q"], _meeting["started"]
    _meeting["q"] = None
    VOICE.listen_done(q)
    _meeting["thread"].join(2)
    blocks, _meeting["blocks"] = _meeting["blocks"], []
    if not blocks:
        return "Nothing was recorded."
    audio = np.concatenate(blocks)
    del blocks
    return notes_from(audio, started)


def notes_from(audio, started):
    """Transcript, summary and action items of a recording, as a note in LuckyLook's folder (the audio isn't kept)."""
    import plans
    import workflows
    text = VOICE.transcribe(audio) if VOICE else ""
    if not text.strip():
        return "The recording had no speech in it (is the microphone muted?)."
    summary = workflows.in_thread(workflows.COMPOSE, "Meeting notes: a short summary, decisions, and action items "
                                  "(who does what by when, if said). Then nothing else.", [("transcript", text)])
    path = plans.out_dir() / f"Meeting {started:%Y-%m-%d %H%M}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Meeting, {started:%A %d %B %Y, %H:%M}\n\n{summary}\n\n## Transcript\n\n{text}\n", encoding="utf-8")
    return f"Meeting notes saved to {path}:\n\n{summary}"
