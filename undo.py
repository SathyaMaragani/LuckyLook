"""Undo: puts files back as they were before LuckyLook's last change.

- tools_actions notes each change right after making it (note): where, when, and the new file's size and time; never
  what's in a file. Everything done for one question is one group, undone together, last first.
- A step is only undone if that's safe: nothing is overwritten, a file changed since is left alone, and a folder is
  only removed while it's empty. What couldn't be undone stays in the list and is said.
- Deleted and replaced files come back from the Recycle Bin, found by their old path and the time they went in.
- Commands, messages and the like can't be undone; they're noted too, so "undo" says so instead of skipping past them.
"""
import datetime
import glob
import json
import os
import shutil
import struct
import threading
import time
import uuid
from pathlib import Path

import indexer
import permissions
import settings

KEEP = 50  # groups remembered
GROUP = {"id": ""}  # the question being answered now
_lock = threading.RLock()


def begin():
    """A new question: what's done from here on is undone together. Returns the group's id."""
    GROUP["id"] = uuid.uuid4().hex[:12]
    return GROUP["id"]


def load():
    try:
        return json.loads(settings.UNDO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def save(groups):
    settings.UNDO.parent.mkdir(parents=True, exist_ok=True)
    tmp = settings.UNDO.with_suffix(".tmp")
    tmp.write_text(json.dumps(groups[-KEEP:], ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, settings.UNDO)


def stamp(path):
    """What a file looks like now, to tell later whether someone changed it."""
    try:
        s = os.stat(path)
        return [s.st_size, s.st_mtime_ns]
    except OSError:
        return None


def note(op, what, **step):
    """Remembers one change. op: move, create, replace, folder, recycle, or other (can't be undone)."""
    try:
        with _lock:
            groups = load()
            gid = GROUP["id"] or begin()
            if not groups or groups[-1]["id"] != gid:
                groups.append({"id": gid, "at": time.time(), "steps": []})
            groups[-1]["steps"].append({"op": op, "what": what, "at": time.time(), **step})
            save(groups)
    except OSError as e:  # the change itself went fine: not being able to undo it later doesn't stop it
        print(f"undo: {e!r}", flush=True)


def missing(folder):
    """The folders that making this one would create, outermost first."""
    out, p = [], Path(os.path.abspath(folder))
    while not p.exists() and p != p.parent:
        out.insert(0, str(p))
        p = p.parent
    return out


def find(gid=""):
    """The group to undo: this one, or the last with anything in it."""
    groups = [g for g in load() if g["steps"]]
    return next((g for g in groups if g["id"] == gid), None) if gid else (groups[-1] if groups else None)


def can(group):
    return [s for s in group["steps"] if s["op"] != "other"] if group else []


def state(gid):
    """"open" (something of it can be undone), "undone", or "" (nothing to undo, or too long ago)."""
    g = next((g for g in load() if g["id"] == gid), None) if gid else None
    return "" if not g else "open" if can(g) else "undone" if g.get("undone") else ""


def describe(group):
    at = datetime.datetime.fromtimestamp(group["at"])
    when = f"{at:%H:%M}" if at.date() == datetime.date.today() else f"{at:%d %b, %H:%M}"
    lines = [f"- {s['what']}" for s in reversed(can(group))]
    more = f"\n… and {len(lines) - 15} more" if len(lines) > 15 else ""
    other = [s["what"] for s in group["steps"] if s["op"] == "other"]
    return (f"undo this, done at {when}:\n\n" + "\n".join(lines[:15]) + more +
            (f"\n\nThis can't be undone and stays: {'; '.join(other[:5])}" if other else ""))


# ---------- the Recycle Bin ----------

def same(a, b):
    def norm(p):  # (the folder may be written with a short name or through a link)
        return os.path.normcase(os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)))
    return norm(a) == norm(b)


def binned(path, at):
    """(its data, its record) in the Recycle Bin for what was at path and went in at about that time, or None. Windows
    keeps a pair for each: $R… is the file or folder itself, $I… says where it was and when it was deleted."""
    best = None
    drive = os.path.splitdrive(os.path.realpath(path))[0]
    for info in glob.glob(glob.escape(drive) + r"\$Recycle.Bin\*\$I*"):  # (other people's can't be listed: skipped)
        try:
            raw = Path(info).read_bytes()
            version, _, when = struct.unpack_from("<qqq", raw)
            if version == 2:
                n = struct.unpack_from("<i", raw, 24)[0]
                was = raw[28:28 + n * 2].decode("utf-16-le")
            else:
                was = raw[24:544].decode("utf-16-le")
            was = was.split("\0")[0]
        except (OSError, struct.error, UnicodeDecodeError):
            continue
        off = abs(when / 1e7 - 11644473600 - at)
        data = os.path.join(os.path.dirname(info), "$R" + os.path.basename(info)[2:])
        if off < 30 and os.path.basename(was).lower() == os.path.basename(path).lower() and same(was, path) \
                and os.path.exists(data) and (best is None or off < best[0]):
            best = (off, data, info)
    return best and best[1:]


def restore(found, path):
    data, info = found
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.rename(data, path)  # (the bin is on the same drive; never overwrites)
    try:
        os.remove(info)
    except OSError:  # a leftover record: Windows clears it up itself
        pass


# ---------- undoing ----------

class Cant(Exception):
    pass


def reverse(s):
    """Undoes one step, or raises Cant with why (then nothing of it was changed)."""
    import tools_actions
    op, path = s["op"], s["path"]
    if any(indexer.private(p) for p in (path, s.get("to")) if p):
        raise Cant("it's in a private folder now")
    if op == "move":
        if not os.path.exists(s["to"]):
            raise Cant(f"{s['to']} isn't there any more")
        if os.path.exists(path) and not same(path, s["to"]):  # (only the case of the name changed: the same file)
            raise Cant(f"there's something else at {path} now")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.move(s["to"], path)
        if not os.path.exists(path):
            raise Cant("it couldn't be moved back")
        return
    if op == "folder":
        for p in reversed(s["made"]):
            if os.path.isdir(p):
                try:
                    os.rmdir(p)  # (refuses unless it's empty)
                except OSError:
                    raise Cant(f"{p} has something in it now") from None
        return
    old = None
    if op in ("recycle", "replace"):
        old = binned(path, s["deleted"])
        if not old:
            raise Cant("the old one isn't in the Recycle Bin any more")
    if op == "recycle":
        if os.path.exists(path):
            raise Cant(f"there's something else at {path} now")
        restore(old, path)
        return
    if os.path.exists(path):  # created or replaced: the new file goes to the Recycle Bin
        if s.get("stamp") and stamp(path) != s["stamp"]:
            raise Cant("it was changed since, so it was left alone")
        if tools_actions.to_recycle_bin(path):
            raise Cant("the new file couldn't be moved to the Recycle Bin (is it open?)")
    if old:
        restore(old, path)
    if s.get("source"):  # the text a Word, PDF, Excel or PowerPoint file is made from (workspace.py): the old one too
        Path(s["source"]).unlink(missing_ok=True)
        text = binned(s["source"], s["source_deleted"]) if s.get("source_deleted") else None
        if text:
            restore(text, s["source"])


def run(group):
    """Undoes a group, last step first. Returns what happened; permissions.Failed if none of it could be undone."""
    done, left = [], []
    with _lock:
        for s in reversed(can(group)):
            try:
                reverse(s)
                done.append(s)
            except (Cant, OSError) as e:
                left.append((s, str(e) if isinstance(e, Cant) else f"Windows said: {e.strerror or e}"))
        groups = load()
        for g in groups:
            if g["id"] == group["id"]:
                g["steps"] = [s for s in g["steps"] if s not in done]
                g["undone"] = bool(done)
        save(groups)
    kept = "\n".join(f"- not undone: {s['what']} ({why})" for s, why in left)
    if not done:
        return permissions.Failed("nothing was undone\n" + kept)
    return "undone:\n" + "\n".join(f"- {s['what']}" for s in done[:15]) + (f"\n… and {len(done) - 15} more" if len(done) > 15 else "") + \
        (f"\n{kept}" if kept else "")


def undo():
    """Undo the last change to files LuckyLook made: puts back what was moved, renamed, deleted, edited or replaced, and
    takes away files and folders it created. Use when the user says to undo or put it back. Asks the user first."""
    group = find()
    if not group:
        return "there's nothing to undo"
    if not can(group):
        return f"the last thing done was: {group['steps'][-1]['what']}. That can't be undone, so nothing was changed"
    if not permissions.CONFIRM(describe(group)):
        return permissions.NO
    return run(group)
