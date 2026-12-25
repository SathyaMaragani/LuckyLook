"""Workspace (v2.4): the documents LuckyLook wrote (preview and edit), saved app workspaces, one search across
everything, reusable skills (saved plans), and the dashboard's numbers.

- Documents: only LuckyLook's own documents folder (plans.out_dir()). A .docx, .pdf, .xlsx or .pptx it wrote there
  keeps its Markdown source next to it (.sources/), so editing changes the text and the file is made again. Saving
  from the editor is the user's own click: the old file goes to the Recycle Bin first, and the new one is read back.
- Workspaces: a named set of apps, folders, files and web addresses. Starting one asks once, listing all of it.
- Search everywhere: file names, file contents, memories, to-dos; plus Gmail, Drive and Notion when connected and
  answers from the internet are on (a few results each, read-only).
"""
import datetime
import json
import os
import re
from contextlib import closing
from pathlib import Path

import indexer
import permissions
import plans
import settings
import tasks

RICH = {".docx", ".pdf", ".xlsx", ".pptx"}
TEXT = {".md", ".txt", ".csv", ".json", ".html", ".py", ".js", ".css"}
SHOWN = RICH | TEXT | {".eml", ".ics"}


# --- documents ---

def source_of(path):
    p = Path(path)
    return p.parent / ".sources" / (p.name + ".md")


def keeps_source(path):
    p = Path(path)
    return p.suffix.lower() in RICH and p.parent.resolve() == plans.out_dir().resolve()


def keep_source(path, text):
    """Called by write_file after it made a rich document in LuckyLook's folder: its Markdown, for the editor."""
    p = Path(path)
    if keeps_source(p):
        src = source_of(p)
        src.parent.mkdir(exist_ok=True)
        src.write_text(text, encoding="utf-8")


def mine(path):
    """Why the editor won't touch this path, or ""."""
    p = Path(path)
    if p.parent.resolve() != plans.out_dir().resolve():
        return "only documents in LuckyLook's own folder can be edited here"
    if p.suffix.lower() not in SHOWN or not p.is_file():
        return "not a document LuckyLook can show"
    return ""


def documents():
    folder = plans.out_dir()
    if not folder.is_dir():
        return []
    out = [{"name": e.name, "path": e.path, "ext": Path(e.name).suffix.lower(), "size": e.stat().st_size,
            "changed": e.stat().st_mtime} for e in os.scandir(folder) if e.is_file() and Path(e.name).suffix.lower() in SHOWN]
    return sorted(out, key=lambda d: -d["changed"])[:200]


def open_doc(path):
    """{"text": what to show, "editable": bool, "source": the text to edit (Markdown for rich ones)}."""
    why = mine(path)
    if why:
        return {"error": why}
    p = Path(path)
    ext = p.suffix.lower()
    if ext in TEXT or ext in (".eml", ".ics"):
        text = p.read_text(encoding="utf-8", errors="replace")[:200_000]
        return {"text": text, "editable": ext in TEXT, "source": text}
    src = source_of(p)
    shown = indexer.extract(str(p), 200_000)
    return {"text": shown, "editable": src.exists(), "source": src.read_text(encoding="utf-8") if src.exists() else ""}


def save_doc(path, text):
    """The user's own edit, from the editor: the old file to the Recycle Bin, the new one written and read back."""
    import tools_actions
    why = mine(path)
    if why:
        return {"error": why}
    p, ext = Path(path), Path(path).suffix.lower()
    if ext in RICH and not source_of(p).exists():
        return {"error": "this document has no source to edit (it wasn't made by LuckyLook here)"}
    if ext not in RICH | TEXT:
        return {"error": "this kind of file can't be edited here"}
    if tools_actions.to_recycle_bin(str(p)):
        return {"error": "couldn't move the old version to the Recycle Bin, so nothing was changed"}
    text = text.replace("\r\n", "\n")
    text = text if text.endswith("\n") else text + "\n"
    if ext in RICH:
        out = {".docx": tools_actions.document, ".pdf": tools_actions.document, ".xlsx": tools_actions.spreadsheet,
               ".pptx": tools_actions.slides}[ext](str(p), text, True)
        if isinstance(out, permissions.Failed) or str(out).startswith("error"):
            return {"error": str(out)}
        source_of(p).write_text(text, encoding="utf-8")
    else:
        p.write_text(text, encoding="utf-8")
        if p.read_text(encoding="utf-8") != text:
            return {"error": "the file didn't read back the same"}
    import audit
    audit.audit("edit_document", "allowed", [(f"save {p.name} (edited in the document editor)", True)])
    return {"ok": f"Saved {p.name} (the old version is in the Recycle Bin)."}


# --- app workspaces ---

def item_tool(item):
    if re.match(r"(?i)https?://|www\.|localhost(:\d+)?(/|$)|[\w-]+(\.[\w-]+)*\.(com|org|net|io|dev|in|app|ai|co)(:\d+)?(/|$)", item):
        return "open_website", {"url": item if item.lower().startswith("http") else "https://" + item}
    if re.match(r"[A-Za-z]:[\\/]", item):
        return "open_item", {"path": item}
    return "open_app", {"name": item}


def workspace(action: str, name: str = "", items: str = ""):
    """Saved workspaces: a set of apps, folders, files and web addresses opened together ("start my dev workspace").
    action: save (name, items separated by ; like "Code; D:\\code\\shop; http://localhost:3000"), start (name: asks once,
    listing everything), list, remove (name)."""
    action, name = action.strip().lower(), " ".join(name.split())[:60]
    with closing(tasks.connect()) as con:
        if action == "list":
            rows = con.execute("select name, items from workspaces order by name").fetchall()
            return "\n".join(f"- {n}: {'; '.join(json.loads(i))}" for n, i in rows) or "No workspaces saved yet."
        if not name:
            return "error: say which workspace"
        if action == "save":
            got = [x.strip() for x in items.split(";") if x.strip()][:15]
            if not got:
                return "error: save needs items (apps, folders, files or web addresses, separated by ;)"
            bad = [x for x in got if indexer.private(x)]
            if bad:
                return "refused: " + ", ".join(bad) + " is off limits"
            con.execute("insert into workspaces(name, items, created) values (?,?,?) on conflict(name) do update set "
                        "items = excluded.items", (name, json.dumps(got), tasks.now_text()))
            return f"Saved the workspace {name}: {'; '.join(got)}. Say “start my {name} workspace” to open it."
        row = con.execute("select items from workspaces where name = ? collate nocase", (name,)).fetchone()
        if not row:
            return f"error: there's no workspace called {name}"
        if action == "remove":
            con.execute("delete from workspaces where name = ? collate nocase", (name,))
            return f"Removed the workspace {name}."
    if action != "start":
        return "error: action is save, start, list or remove"
    got = json.loads(row[0])
    if not permissions.CONFIRM(f"start the workspace “{name}” — open:\n\n" + "\n".join(f"- {x}" for x in got) + "\n"):
        return permissions.NO
    import execution
    real, results = permissions.CONFIRM, []
    permissions.CONFIRM = lambda text: True  # (approved above, as one list)
    try:
        for x in got:
            out = execution.run_tool(*item_tool(x))
            results.append(f"- {x}: {'opened' if out.status in ('allowed', 'ok') else str(out)[:100]}")
    finally:
        permissions.CONFIRM = real
    return f"Started {name}:\n" + "\n".join(results)


# --- one search across everything ---

def search_everywhere(query: str):
    """Search everything at once for query: file names and contents on this PC, saved memories, to-dos, and (when
    connected) Gmail, Google Drive and Notion. A few results from each, grouped by where they came from."""
    import connectors
    import memory
    import tools_local
    q = query.strip()
    if not q:
        return "error: what should I search for?"
    parts = []

    def section(title, fn):
        try:
            text = str(fn()).strip()
        except Exception as e:
            text = f"(couldn't search: {type(e).__name__})"
        if text and not re.match(r"(no |nothing|0 )", text, re.I):
            parts.append(f"## {title}\n{text[:1500]}")
    section("Files by name", lambda: tools_local.find_files(name=q, limit=5))
    section("Inside documents", lambda: tools_local.search_content(q, 5))
    if settings.MEMORY and settings.MEMORY_DB.exists():
        section("Memories", lambda: "\n".join(f"- #{i} {c}" for i, _, c, _ in memory.recall(q, 5)
                                              if any(w in c.lower() for w in q.lower().split())))
    section("To-dos", lambda: "\n".join(f"- {t['title']}" for t in tasks.open_tasks() if q.lower() in t["title"].lower()))
    if settings.ONLINE:
        if connectors.connected("google"):
            section("Gmail", lambda: connectors.gmail(q, 3))
            section("Google Drive", lambda: connectors.drive_files(q, 3))
        if connectors.connected("notion"):
            section("Notion", lambda: connectors.notion_search(q, 3))
    return "\n\n".join(parts) if parts else f"Nothing found for {q!r} anywhere LuckyLook can look."


# --- the dashboard ---

def dashboard():
    import automations
    import study
    out = {"automations": [json.loads(automations.payload_json(r)) for r in automations.rows()],
           "runs": automations.history(n=8) if settings.TASKS_DB.exists() else [], "documents": documents()[:12]}
    if settings.TASKS_DB.exists():
        with closing(tasks.connect()) as con:
            out["decks"] = [{"deck": d, "cards": n, "due": due or 0} for d, n, due in con.execute(
                "select deck, count(*), sum(due <= ?) from cards group by deck", (study.today(),))]
            out["unpaid"] = [{"number": n, "client": c, "total": f"{cur}{t:,.2f}", "due": d,
                              "late": bool(d and d < f"{datetime.date.today()}")} for n, c, t, cur, d in con.execute(
                "select number, client, total, currency, due from invoices where kind = 'invoice' and status = 'open'")]
            out["workspaces"] = [n for (n,) in con.execute("select name from workspaces order by name")]
    out["models"] = loaded_models()
    return out


def loaded_models():
    """What Ollama has in memory now (name, size, on the graphics card), or [] if it isn't running."""
    import urllib.request
    try:
        with urllib.request.urlopen(settings.OLLAMA.replace("/api/chat", "/api/ps"), timeout=2) as r:
            got = json.load(r).get("models", [])
    except (OSError, ValueError):
        return []
    return [{"name": m["name"], "gb": round(m.get("size", 0) / 1e9, 1), "vram_gb": round(m.get("size_vram", 0) / 1e9, 1),
             "until": m.get("expires_at", "")[:19]} for m in got]
