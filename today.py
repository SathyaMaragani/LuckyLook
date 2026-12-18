"""Today: what's on (to-dos, reminders, workflows to finish), the user's projects, and what LuckyLook did lately.
Everything comes from this PC (tasks.db, audit.jsonl, the project folders); nothing from accounts, no model.

- "daily briefing" in the chat: the same, as text, plus (asked for, so read then: never in the background) the next
  24 hours of Google Calendar and unread important Gmail, each with when it was read, or why it couldn't be.
- "end of day review": what got done today, what's left, what's due tomorrow (this PC only).
- A daily briefing notification, at a time the user picks in Settings (off unless they do): a scheduled job of kind
  "briefing", worked out when it's due, read-only.
- Suggestions (overdue to-dos, a workflow to resume, a reminder that may not have shown) can be switched off.
"""
import datetime
import json
import os
from contextlib import closing

import indexer
import settings
import tasks

SUGGEST = True  # the user's choice (prefs): suggestions in the Today panel and the briefing


def connect():
    return tasks.connect()


# --- projects: a name and a folder, linked to to-dos by name ---

def add_project(name: str, path: str):
    name, path = " ".join(name.split())[:60], path.strip()
    if len(path) > 3:  # (a drive's root keeps its slash: "D:" alone means D:'s current folder)
        path = path.rstrip("\\/")
    if indexer.private(path):  # (first: whether an off-limits folder exists isn't said either)
        return "refused: that folder is off limits"
    if not name or not os.path.isdir(path):
        return f"error: {path} isn't a folder"
    with closing(connect()) as con:
        if con.execute("select 1 from projects where name = ? collate nocase", (name,)).fetchone():
            return f"error: there's already a project called {name}"
        con.execute("insert into projects(name, path, created) values (?,?,?)", (name, path, tasks.now_text()))
    return f"Added the project {name} ({path})."


def remove_project(name):
    with closing(connect()) as con:
        n = con.execute("delete from projects where name = ? collate nocase", (name,)).rowcount
    return f"Removed the project {name} (its folder and files are untouched)." if n else f"There's no project called {name}."


def project_path(name):
    if not settings.TASKS_DB.exists():
        return None
    with closing(connect()) as con:
        row = con.execute("select path from projects where name = ? collate nocase", (name,)).fetchone()
    return row[0] if row else None


def changed(path):
    """When the folder or anything at its top level last changed (a quick look, not the whole tree)."""
    try:
        with os.scandir(path) as it:
            return max([os.stat(path).st_mtime] + [e.stat().st_mtime for e in it if not e.name.startswith(".")])
    except OSError:
        return None


def projects():
    if not settings.TASKS_DB.exists():
        return []
    open_by = {}
    for t in tasks.open_tasks():
        open_by[t["project"].lower()] = open_by.get(t["project"].lower(), 0) + 1
    with closing(connect()) as con:
        rows = con.execute("select name, path from projects order by name collate nocase").fetchall()
    out = []
    for name, path in rows:
        if indexer.private(path):  # put off limits after it was added: not shown, not looked at
            continue
        out.append({"name": name, "path": path, "open": open_by.get(name.lower(), 0), "changed": changed(path),
                    "missing": not os.path.isdir(path)})
    return out


# --- what LuckyLook did lately (audit.jsonl: tool, outcome, each card's first line) ---

def activity(n=5):
    try:
        with open(settings.AUDIT, "rb") as f:
            f.seek(max(0, os.path.getsize(settings.AUDIT) - 16384))
            lines = f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue  # (the first line of the tail may be cut)
        what = row["asked"][0]["what"].removesuffix(" with") if row.get("asked") else ""  # (write_file's card: "create X with")
        out.append({"at": row["time"], "tool": row["tool"], "status": row["status"], "what": what[:90]})
    return out


# --- the day ---

def workflows_open():
    if not settings.TASKS_DB.exists():
        return []
    with closing(connect()) as con:
        return [{"id": i, "goal": g, "status": s} for i, g, s in con.execute(
            "select id, goal, status from workflows where status in ('interrupted', 'cancelled', 'uncertain', 'running') "
            "and updated >= ? order by id desc limit 3", ((datetime.datetime.now() - datetime.timedelta(days=7)).isoformat(),))]


def snapshot():
    today = f"{datetime.date.today()}"
    todo = tasks.open_tasks()
    late = [t for t in todo if t["due"] and t["due"][:10] < today]
    due = [t for t in todo if t["due"] and t["due"][:10] == today]
    rems = tasks.jobs()
    flows = workflows_open()
    tips = []
    if SUGGEST:
        if late:
            tips.append(f"{len(late)} to-do{'s are' if len(late) > 1 else ' is'} overdue: say “plan my day”.")
        if flows:
            tips.append(f"{flows[0]['goal']} was {flows[0]['status']}: say “resume the workflow”.")
        if any(j["status"] in ("uncertain", "failed") for j in rems):
            tips.append("A reminder may not have shown: say “what's on my list?”.")
    return {"tasks": {"late": late, "due": due, "open": len(todo), "top": (late + due + [t for t in todo if t not in late + due])[:4]},
            "reminders_today": [j for j in rems if j["at"][:10] == today and j["status"] == "pending"],
            "workflows": flows, "projects": projects(), "activity": activity(), "suggestions": tips,
            "updated": tasks.now_text(), "suggest": SUGGEST}


ACCOUNTS = (("calendar", {"days": 1}, "Next 24 hours (Google Calendar)"),
            ("gmail", {"query": "is:unread is:important newer_than:2d", "limit": 5}, "Unread important email, last 2 days (Gmail)"))
ACCOUNT_CHARS = 1500  # per source


def from_accounts():
    """The chat briefing's account sections: each read now, through run_tool (the same checks as any read), with the
    time it was read or why not. Shown to the user only; never given to the model."""
    import connectors
    import execution
    if not connectors.connected("google"):
        return ["\nCalendar and email: Google isn't connected (Settings › Connect Google)."]
    out = []
    for tool, args, title in ACCOUNTS:
        r = execution.run_tool(tool, args)
        if r.status == "ok":
            body = str(r).replace(connectors.UNTRUSTED, "").strip()
            body = body if len(body) <= ACCOUNT_CHARS else body[:ACCOUNT_CHARS] + " …"
            out.append(f"\n{title}, read {datetime.datetime.now():%H:%M}:\n{body}")
        else:
            out.append(f"\n{title}: not available now ({r.status}: {str(r).strip()[:120]})")
    return out


def briefing(accounts=True):
    """The daily briefing, as text (from the same sources; accounts: also Calendar and Gmail, read now)."""
    s = snapshot()
    out = [f"**{datetime.date.today():%A %d %B}**"]
    t = s["tasks"]
    out.append(f"\nTo-dos: {len(t['late'])} overdue, {len(t['due'])} due today, {t['open']} open in all.")
    out += [f"- {x['title']}" + (f" (due {x['due']})" if x["due"] else "") for x in t["top"]]
    if s["reminders_today"]:
        out.append("\nReminders today:")
        out += [f"- {j['at'][11:]} {j['text']}" for j in s["reminders_today"]]
    if s["workflows"]:
        out.append("\nWorkflows to finish:")
        out += [f"- w{w['id']} {w['goal']} ({w['status']})" for w in s["workflows"]]
    if s["projects"]:
        out.append("\nProjects:")
        for p in s["projects"]:
            when = datetime.datetime.fromtimestamp(p["changed"]).strftime("%d %b %H:%M") if p["changed"] else "?"
            out.append(f"- {p['name']}: {p['open']} open to-dos, folder last changed {when}" + (" (folder missing)" if p["missing"] else ""))
    if accounts:
        out += from_accounts()
    if s["suggestions"]:
        out.append("\n" + " ".join(s["suggestions"]))
    out.append(f"\n(From your to-do list, reminders, workflows and project folders on this PC, {s['updated'][11:16]}"
               + (", and your Google account where shown." if accounts else ".") + ")")
    return "\n".join(out)


def end_of_day():
    """The end-of-day review: done today, still open, due tomorrow, what LuckyLook did today. This PC only, no model."""
    day, tomorrow = f"{datetime.date.today()}", f"{datetime.date.today() + datetime.timedelta(days=1)}"
    done, flows = [], []
    if settings.TASKS_DB.exists():
        with closing(connect()) as con:
            done = [t for (t,) in con.execute("select title from tasks where status = 'done' and substr(updated, 1, 10) = ? "
                                              "order by updated", (day,))]
            flows = con.execute("select id, goal, status from workflows where substr(updated, 1, 10) = ? order by id",
                                (day,)).fetchall()
    todo = tasks.open_tasks()
    left = [t for t in todo if t["due"] and t["due"][:10] <= day]
    nxt = [t for t in todo if t["due"] and t["due"][:10] == tomorrow]
    rems = [j for j in tasks.jobs() if j["at"][:10] == tomorrow and j["status"] == "pending"]
    acts = [a for a in activity(200) if a["at"][:10] == day]
    out = [f"**End of {datetime.date.today():%A %d %B}**", f"\nDone today: {len(done)}"]
    out += [f"- {t}" for t in done]
    out.append(f"\nStill due (today or overdue): {len(left)}")
    out += [f"- {t['title']} (due {t['due']})" for t in left]
    if flows:
        out.append("\nWorkflows today:")
        out += [f"- w{i} {g} ({s})" for i, g, s in flows]
    if acts:
        counts = {}
        for a in acts:
            counts[a["status"]] = counts.get(a["status"], 0) + 1
        out.append("\nActions today: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    out.append(f"\nTomorrow: {len(nxt)} to-dos due, {len(rems)} reminders")
    out += [f"- {t['title']}" for t in nxt] + [f"- {j['at'][11:]} {j['text']}" for j in rems]
    if left and SUGGEST:
        out.append("\nTo move what's left, say “plan my day” tomorrow, or snooze a to-do.")
    out.append("\n(From your to-do list, reminders, workflows and LuckyLook's own action log on this PC.)")
    return "\n".join(out)


def summary_line():
    """The scheduled briefing's notification (short; this PC only: nothing is read from accounts in the background)."""
    s = snapshot()
    t = s["tasks"]
    bits = [f"{len(t['due'])} to-dos due today", f"{len(s['reminders_today'])} reminders"]
    if t["late"]:
        bits.insert(0, f"{len(t['late'])} overdue")
    if s["workflows"]:
        bits.append(f"{len(s['workflows'])} workflow to finish")
    return "Today: " + ", ".join(bits) + ". Say “daily briefing” for more."


def schedule(at):
    """The daily briefing notification at "HH:MM", or none (""). Returns the time set, or ""."""
    with closing(connect()) as con:
        con.execute("update jobs set status = 'cancelled', updated = ? where kind = 'briefing' and status in "
                    "('pending', 'due', 'failed', 'uncertain')", (tasks.now_text(),))
    if not at:
        return ""
    h, m = map(int, at.split(":"))
    first = datetime.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
    if first <= datetime.datetime.now():
        first += datetime.timedelta(days=1)
    tasks.add_job("Daily briefing", f"{first:{tasks.FMT}}", repeat="daily", missed="skip", kind="briefing")
    return at


def briefing_time():
    if not settings.TASKS_DB.exists():
        return ""
    with closing(connect()) as con:
        row = con.execute("select local_at from jobs where kind = 'briefing' and status = 'pending'").fetchone()
    return row[0][11:] if row else ""

