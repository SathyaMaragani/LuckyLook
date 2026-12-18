"""To-dos and scheduled reminders, kept in memory/tasks.db (the private folder memory.py makes).

Tasks are things to track (open, done, cancelled). Jobs are scheduled, of two kinds: "notify" (a Windows notification
with the text) and "briefing" (a notification of today's briefing, worked out when due by today.py: read-only, no
model). No job ever runs a tool, sends, deletes or runs a command: tick() refuses any other kind.

Times: a job keeps the local wall-clock time it's for ("2026-12-18 09:00") and the UTC moment that is now. Windows'
own clock rules turn one into the other (to_utc); after a clock or time-zone change (resync), the UTC moment is worked
out again, so a 9:00 reminder stays at 9:00 on the wall. A time that doesn't exist (clocks jump forward past it)
fires once the jump has passed; one that happens twice (clocks go back) fires once.

Delivery: tick() claims a due job inside a transaction (pending -> running, with a lease), shows it, then records how it
went. If LuckyLook stops between showing and recording, the job is found "running" with its lease run out: it's marked
uncertain and listed, not shown again (a possibly missed reminder, rather than a possibly doubled one).
"succeeded" means Windows was handed the notification; whether anyone saw it, LuckyLook can't know.

Missed (LuckyLook not running, PC asleep or off): a one-off reminder is shown once when LuckyLook next runs, saying when
it was due (missed = "notify"), or recorded as skipped (missed = "skip"). A repeating one shows once for all it missed
and goes on from the next time in the future. Nothing can fire while the PC is off or LuckyLook isn't running.
"""
import calendar
import datetime
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing

import events
import memory
import permissions
import settings

STATUSES = ("pending", "due", "running", "waiting_approval", "succeeded", "failed", "cancelled", "skipped", "uncertain")
KINDS = {"notify", "briefing"}  # the only jobs the scheduler runs: a notification, of fixed text or of today's briefing
REPEATS = ("", "daily", "weekdays", "weekly", "monthly")
GRACE = 120  # seconds late that still count as on time (a PC waking from sleep)
LEASE = 60  # seconds a claimed job may take before it counts as interrupted
TRIES = 3  # a notification that fails is tried this often, then the job is failed
FMT = "%Y-%m-%d %H:%M"
MIGRATIONS = [
    ["""create table tasks(id integer primary key, title text not null, project text not null default '',
        due text, status text not null default 'open' check (status in ('open', 'done', 'cancelled')),
        created text not null, updated text not null)""",
     f"""create table jobs(id integer primary key, kind text not null, payload text not null, local_at text not null,
        first_at text,
        due_utc real not null, repeat text not null default '', missed text not null default 'notify',
        status text not null default 'pending' check (status in ({",".join(repr(s) for s in STATUSES)})),
        lease_until real, attempts integer not null default 0, key text unique, last_run real, note text,
        task_id integer references tasks(id), created text not null, updated text not null)""",
     "create index jobs_due on jobs(status, due_utc)",
     "create table meta(key text primary key, value text)"],
    ["""create table workflows(id integer primary key, template text not null, target text not null default '',
        goal text not null, status text not null, created text not null, updated text not null)""",
     """create table steps(workflow_id integer not null references workflows(id), seq integer not null, tool text not null,
        args text not null, needs text not null default '[]', status text not null check (status in ('pending', 'running',
        'succeeded', 'failed', 'denied', 'skipped', 'cancelled', 'uncertain')), attempts integer not null default 0,
        result text, evidence text, started real, finished real, primary key (workflow_id, seq))"""],  # workflows.py
    ["create table projects(id integer primary key, name text not null, path text not null, created text not null)"],  # today.py
    ["""create table automations(id integer primary key, name text not null, trigger text not null,
        arg text not null default '', action text not null, payload text not null default '',
        enabled integer not null default 1, created text not null)""",
     """create table automation_runs(automation_id integer not null, at real not null, status text not null,
        note text not null default '')"""],  # automations.py (v2.2)
    ["""create table cards(id integer primary key, deck text not null collate nocase, front text not null, back text not null,
        ease real not null default 2.5, interval integer not null default 0, reps integer not null default 0,
        due text not null, created text not null)""",  # study.py (v2.3)
     """create table clients(id integer primary key, name text not null unique collate nocase,
        email text not null default '', notes text not null default '', created text not null)""",
     """create table invoices(id integer primary key, number text not null unique, kind text not null, client text not null,
        total real not null, currency text not null, status text not null default 'open', path text not null,
        created text not null, due text)"""],  # business.py (v2.3)
    ["create table workspaces(id integer primary key, name text not null unique collate nocase, items text not null, created text not null)",
     """create table skills(id integer primary key, name text not null unique collate nocase, goal text not null,
        plan text not null, publisher text not null default 'you', created text not null)"""],  # workspace.py, skills.py (v2.4)
]


def connect():
    return memory.open_db(settings.TASKS_DB, MIGRATIONS)


def now_text():
    return datetime.datetime.now().isoformat(timespec="seconds")


def to_utc(local):
    """A local wall-clock datetime (naive) -> a UTC timestamp, by Windows' rules for this PC's zone."""
    return local.timestamp()


def next_local(local, repeat, day=None):
    """The next wall-clock time after `local` for this repeat rule (day: a monthly one's day of the month)."""
    if repeat == "daily":
        return local + datetime.timedelta(days=1)
    if repeat == "weekdays":
        nxt = local + datetime.timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += datetime.timedelta(days=1)
        return nxt
    if repeat == "weekly":
        return local + datetime.timedelta(weeks=1)
    if repeat == "monthly":  # the same day of the month, or the month's last day (31 Jan -> 28/29 Feb -> 31 Mar)
        return monthly(local, 1, day)
    raise ValueError(f"no repeat {repeat!r}")


def monthly(local, months, day=None):
    y, m = divmod(local.month - 1 + months, 12)
    y, m = local.year + y, m + 1
    return local.replace(year=y, month=m, day=min(day or local.day, calendar.monthrange(y, m)[1]))


def job_key(kind, text, local, repeat):
    """What makes two jobs the same: a one-off's text and time; a repeating one's text and rule (every day at 9:00 is
    the same reminder whichever day it was asked for)."""
    when = {"": f"{local:{FMT}}", "daily": f"{local:%H:%M}", "weekdays": f"{local:%H:%M}", "weekly": f"{local:%w %H:%M}",
            "monthly": f"{local:%d %H:%M}"}[repeat]
    return hashlib.sha256(json.dumps([kind, text, when, repeat]).encode()).hexdigest()[:32]


def add_job(text, local_at, repeat="", missed="notify", kind="notify", task_id=None):
    """A scheduled job; returns its id. The same job again returns the first one's id; if that one was cancelled,
    failed, skipped or uncertain, it's set to wait again (at the time asked now)."""
    if kind not in KINDS:
        raise ValueError(f"no job kind {kind!r}")
    if repeat not in REPEATS:
        raise ValueError("repeat is one of: daily, weekdays, weekly, monthly")
    local = datetime.datetime.strptime(local_at, FMT)
    key = job_key(kind, text, local, repeat)
    with closing(connect()) as con:
        con.execute("begin immediate")
        old = con.execute("select id, status from jobs where key = ?", (key,)).fetchone()
        if old and old[1] in ("cancelled", "failed", "skipped", "uncertain", "succeeded"):
            con.execute("update jobs set status = 'pending', local_at = ?, first_at = ?, due_utc = ?, lease_until = null, "
                        "attempts = 0, note = null, updated = ? where id = ?", (local_at, local_at, to_utc(local), now_text(), old[0]))
        elif not old:
            con.execute("insert into jobs(kind, payload, local_at, first_at, due_utc, repeat, missed, key, task_id, created, "
                        "updated) values (?,?,?,?,?,?,?,?,?,?,?)",
                        (kind, text, local_at, local_at, to_utc(local), repeat, missed, key, task_id, now_text(), now_text()))
        con.execute("commit")
        return con.execute("select id from jobs where key = ?", (key,)).fetchone()[0]


def resync():
    """After a clock or time-zone change: each waiting job's UTC moment from its wall-clock time again."""
    with closing(connect()) as con:
        con.execute("begin immediate")
        for jid, local in con.execute("select id, local_at from jobs where status = 'pending'").fetchall():
            con.execute("update jobs set due_utc = ? where id = ?", (to_utc(datetime.datetime.strptime(local, FMT)), jid))
        con.execute("commit")


def recover(now):
    """Jobs left "running" by a LuckyLook that stopped mid-way: not shown again. A one-off one becomes uncertain; a
    repeating one goes on from its next time, with a note."""
    with closing(connect()) as con:
        con.execute("begin immediate")
        for jid, repeat, local, first in con.execute("select id, repeat, local_at, first_at from jobs where status = "
                                                     "'running' and lease_until < ?", (now,)).fetchall():
            if repeat:
                nxt = upcoming(datetime.datetime.strptime(local, FMT), repeat, now, day_of(first))[0]
                con.execute("update jobs set status = 'pending', local_at = ?, due_utc = ?, lease_until = null, "
                            "attempts = 0, note = 'the last one may not have been shown', updated = ? where id = ?",
                            (f"{nxt:{FMT}}", to_utc(nxt), now_text(), jid))
            else:
                con.execute("update jobs set status = 'uncertain', note = 'LuckyLook stopped while showing it: it may "
                            "not have been shown', updated = ? where id = ?", (now_text(), jid))
        con.execute("commit")


def upcoming(local, repeat, now, day=None):
    """(the first occurrence after now, how many were passed over) for a repeating job last due at `local`."""
    missed = 0
    while to_utc(local) <= now:
        local, missed = next_local(local, repeat, day), missed + 1
    return local, missed


def day_of(first_at):
    return int(first_at[8:10]) if first_at else None


def quiet_until(now):
    """In the user's quiet hours (settings.QUIET, "HH:MM-HH:MM", may cross midnight): when they end; otherwise None."""
    if not settings.QUIET:
        return None
    t = datetime.datetime.fromtimestamp(now)
    start, end = (t.replace(hour=int(x[:2]), minute=int(x[3:5]), second=0, microsecond=0) for x in settings.QUIET.split("-"))
    if start <= end:
        return end.timestamp() if start <= t < end else None
    if t >= start:
        return (end + datetime.timedelta(days=1)).timestamp()
    return end.timestamp() if t < end else None


def tick(now, notify):
    """Shows every due job (notify(text) raises if it couldn't), records each outcome. Returns the texts shown.
    Never asks the model, and runs no kind but "notify". In quiet hours nothing is shown: what comes due then shows
    once they end, saying when it was due (or is skipped, if it's a missed = "skip" one, like the daily briefing)."""
    recover(now)
    if quiet_until(now):
        return []
    shown = []
    with closing(connect()) as con:
        due = con.execute("select id from jobs where status in ('pending', 'due') and due_utc <= ? order by due_utc",
                          (now,)).fetchall()
        import modes
        for (jid,) in due:
            if modes.CURRENT == "gaming" and con.execute("select kind from jobs where id = ?", (jid,)).fetchone()[0] == "briefing":
                continue  # not while a game runs (like quiet hours, for the briefing only: reminders still show)
            con.execute("begin immediate")
            claimed = con.execute("update jobs set status = 'running', lease_until = ?, attempts = attempts + 1 "
                                  "where id = ? and status in ('pending', 'due')", (now + LEASE, jid)).rowcount
            row = con.execute("select kind, payload, local_at, due_utc, repeat, missed, attempts, first_at from jobs "
                              "where id = ?", (jid,)).fetchone()
            con.execute("commit")
            if not claimed:
                continue  # someone else has it
            kind, text, local_at, due_utc, repeat, missed, attempts, first = row
            if kind not in KINDS:
                finish(con, jid, "failed", note=f"a {kind!r} job isn't allowed to run")
                continue
            try:
                local = datetime.datetime.strptime(local_at, FMT)
                nxt, passed = upcoming(local, repeat, now, day_of(first)) if repeat else (None, 1)
            except ValueError as e:  # a row edited by hand: this one fails, the others still run
                finish(con, jid, "failed", note=f"its time can't be read: {e}")
                continue
            late = now - due_utc > GRACE
            if late and missed == "skip":
                finish(con, jid, "skipped", nxt, note=f"missed {local_at}")
                continue
            try:
                if kind == "briefing":  # worked out now, from this PC only (read-only, no model)
                    import today
                    text = today.summary_line()
                words = text + (f" (was due {local_at}" + (f"; {passed} missed" if passed > 1 else "") + ")" if late else "")
                notify(words)
            except Exception as e:  # e.g. the tray icon is gone: try again next time, a few times
                finish(con, jid, "pending" if attempts < TRIES else "failed", None, note=f"couldn't show it: {e}")
                continue
            finish(con, jid, "succeeded", nxt, last_run=now)
            shown.append(words)
            events.publish("reminder_due", text=text)
    return shown


def finish(con, jid, status, nxt=None, note=None, last_run=None):
    """Records a claimed job's outcome; a repeating one waits for its next time again."""
    con.execute("begin immediate")
    if nxt is not None and status in ("succeeded", "skipped"):
        con.execute("update jobs set status = 'pending', local_at = ?, due_utc = ?, lease_until = null, attempts = 0, "
                    "last_run = coalesce(?, last_run), note = ?, updated = ? where id = ?",
                    (f"{nxt:{FMT}}", to_utc(nxt), last_run, note, now_text(), jid))
    else:
        con.execute("update jobs set status = ?, lease_until = null, last_run = coalesce(?, last_run), note = ?, "
                    "updated = ? where id = ?", (status, last_run, note, now_text(), jid))
    con.execute("commit")


def next_due():
    """The UTC timestamp of the next waiting job, or None."""
    if not settings.TASKS_DB.exists():
        return None
    with closing(connect()) as con:
        return con.execute("select min(due_utc) from jobs where status in ('pending', 'due')").fetchone()[0]


def jobs(statuses=("pending", "due", "uncertain", "failed"), limit=50):
    """Jobs to show: [{id, text, at, repeat, status, note}]: waiting ones soonest first, then failed or uncertain ones
    from the last 3 days (older ones would only crowd the list)."""
    if not settings.TASKS_DB.exists():
        return []
    recent = (datetime.datetime.now() - datetime.timedelta(days=3)).isoformat(timespec="seconds")
    with closing(connect()) as con:
        marks = ",".join("?" * len(statuses))
        return [{"id": i, "text": t, "at": a, "repeat": r, "status": s, "note": n} for i, t, a, r, s, n in con.execute(
            f"select id, payload, local_at, repeat, status, note from jobs where status in ({marks}) and "
            "(status in ('pending', 'due') or updated >= ?) order by status not in ('pending', 'due'), due_utc limit ?",
            (*statuses, recent, limit))]


def open_tasks():
    if not settings.TASKS_DB.exists():
        return []
    with closing(connect()) as con:
        return [{"id": i, "title": t, "project": p, "due": d} for i, t, p, d in con.execute(
            "select id, title, project, due from tasks where status = 'open' order by due is null, due, id")]


def import_json():
    """reminders.json (v1.8's reminders), once: imported in one transaction, then renamed reminders.json.imported.
    Never read for delivery again, so nothing is shown twice."""
    src = settings.REMINDERS
    with closing(connect()) as con:
        done = con.execute("select 1 from meta where key = 'imported_reminders_json'").fetchone()
    if not done and src.exists():
        items = json.loads(src.read_text(encoding="utf-8") or "[]")
        with closing(connect()) as con:
            con.execute("begin immediate")
            try:
                for r in items:
                    local = datetime.datetime.strptime(r["at"], FMT)
                    key = job_key("notify", r["text"], local, "")
                    con.execute("insert or ignore into jobs(kind, payload, local_at, due_utc, key, created, updated) "
                                "values ('notify',?,?,?,?,?,?)", (r["text"], r["at"], to_utc(local), key, now_text(), now_text()))
                con.execute("insert into meta values ('imported_reminders_json', ?)", (now_text(),))
                con.execute("commit")
            except BaseException:
                con.execute("rollback")
                raise
    if src.exists():  # (also if renaming failed last time: it's marked imported, so it's only renamed now)
        os.replace(src, src.with_name(src.name + ".imported"))


def export_json(path=None):
    """Waiting one-off reminders in reminders.json's format (to go back to v1.8). Returns the path written."""
    path = path or settings.REMINDERS
    items = [{"at": j["at"], "text": j["text"]} for j in jobs(("pending", "due")) if not j["repeat"]]
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return path


# --- the tools ---

def remind_me(at: str, text: str, repeat: str = ""):
    """Remind the user later with a Windows notification. at: "YYYY-MM-DD HH:MM", worked out from the time now
    ("in 20 minutes", "at 5 pm", "tomorrow morning" = 09:00). text: what to remind them of. repeat: "" (once),
    daily, weekdays, weekly or monthly."""
    t = datetime.datetime.strptime(at.strip(), FMT)
    if memory.not_storable(text):
        return f"refused: not saved, because {memory.not_storable(text)}."
    if t <= datetime.datetime.now() and not repeat:
        return f"{at} has already passed; work out the time again from now"
    if repeat not in REPEATS:
        return "error: repeat is one of: daily, weekdays, weekly, monthly"
    if repeat:
        t, _ = upcoming(t, repeat, time.time()) if to_utc(t) <= time.time() else (t, 0)
    jid = add_job(text.strip(), f"{t:{FMT}}", repeat)
    events.publish("reminder_set", text=text)
    every = {"": "", "daily": ", then every day", "weekdays": ", then every weekday", "weekly": ", then every week",
             "monthly": ", then every month"}[repeat]
    return (f"set for {t:%A %Y-%m-%d %H:%M}{every} (reminder r{jid}). A notification will pop up then, as long as "
            "LuckyLook is running.")


def add_task(title: str, due: str = "", project: str = ""):
    """Add a to-do to the user's task list, when they ask. due: "YYYY-MM-DD" or "YYYY-MM-DD HH:MM" if they gave one
    (for a reminder at that time, also remind_me). project: a project name if they gave one."""
    title, project = memory.one_line(title), memory.one_line(project)[:80]
    why = memory.not_storable(title)
    if why:
        return f"refused: not saved, because {why}."
    if due:
        datetime.datetime.strptime(due.strip(), FMT if " " in due.strip() else "%Y-%m-%d")
    with closing(connect()) as con:
        cur = con.execute("insert into tasks(title, project, due, created, updated) values (?,?,?,?,?)",
                          (title, project, due.strip() or None, now_text(), now_text()))
    events.publish("task_changed")
    return f"added (task t{cur.lastrowid})"


def list_tasks():
    """The user's open to-dos (t#) and coming reminders (r#), and any reminder that failed or may not have shown."""
    out = [f"t{t['id']}: {t['title']}" + (f" [{t['project']}]" if t["project"] else "") + (f", due {t['due']}" if t["due"] else "")
           for t in open_tasks()]
    out += [f"r{j['id']}: {j['at']} {j['text']}" + (f" ({j['repeat']})" if j["repeat"] else "") +
            (f" — {j['status']}: {j['note']}" if j["status"] in ("uncertain", "failed") else "") for j in jobs()]
    return "\n".join(out) or "no open tasks or reminders"


def change_task(item: str, action: str, minutes: int = 0, title: str = "", due: str = ""):
    """Change a task (t#) or reminder (r#) from list_tasks, when the user asks. action: done (a task), cancel,
    snooze (a reminder, by minutes), edit (title and/or due: for a reminder, its text and "YYYY-MM-DD HH:MM")."""
    kind, num = item.strip()[:1].lower(), item.strip()[1:]
    if kind not in "tr" or not num.isdigit() or action not in ("done", "cancel", "snooze", "edit"):
        return "error: item is t# or r# from list_tasks; action is done, cancel, snooze or edit"
    num = int(num)
    with closing(connect()) as con:
        row = (con.execute("select title, status from tasks where id = ?", (num,)) if kind == "t" else
               con.execute("select payload, status from jobs where id = ?", (num,))).fetchone()
        if not row or row[1] not in ("open", "pending", "due", "uncertain", "failed"):
            return f"error: no open {item}"
        if action == "edit" and memory.not_storable(title):
            return f"refused: not saved, because {memory.not_storable(title)}."
        if kind == "r" and action in ("snooze", "edit") and \
                con.execute("select kind from jobs where id = ?", (num,)).fetchone()[0] != "notify":
            return "error: that's the daily briefing: change its time in Settings › Today (or cancel it)"
        what = {"done": "mark done", "cancel": "cancel", "snooze": f"snooze by {max(1, minutes)} minutes", "edit": "change"}[action]
        change = "" if action != "edit" else "\n\nto:\n\n" + "\n".join(x for x in (memory.one_line(title), due.strip()) if x)
        if not permissions.CONFIRM(f"{what} this {'task' if kind == 't' else 'reminder'}:\n\n{row[0]}{change}\n"):
            return permissions.NO  # (text in a page or file mustn't be able to cancel the user's reminders)
        con.execute("begin immediate")
        if kind == "t" and action in ("done", "cancel"):
            con.execute("update tasks set status = ?, updated = ? where id = ?",
                        ("done" if action == "done" else "cancelled", now_text(), num))
        elif kind == "t" and action == "edit":
            con.execute("update tasks set title = coalesce(nullif(?, ''), title), due = coalesce(nullif(?, ''), due), "
                        "updated = ? where id = ?", (memory.one_line(title), due.strip(), now_text(), num))
        elif kind == "r" and action in ("cancel", "done"):
            con.execute("update jobs set status = 'cancelled', updated = ? where id = ?", (now_text(), num))
        elif kind == "r" and action == "snooze":
            at = datetime.datetime.now().replace(second=0, microsecond=0) + datetime.timedelta(minutes=max(1, minutes))
            con.execute("commit")
            jid = add_job(row[0], f"{at:{FMT}}")  # a one-off at the new time (a repeating one keeps its own times)
            if not con.execute("select repeat from jobs where id = ?", (num,)).fetchone()[0]:
                con.execute("update jobs set status = 'cancelled', updated = ? where id = ?", (now_text(), num))
            events.publish("reminder_set")
            return f"snoozed to {at:%H:%M} (reminder r{jid})"
        elif kind == "r" and action == "edit":
            text_now, local_now, repeat = con.execute("select payload, local_at, repeat from jobs where id = ?", (num,)).fetchone()
            text, local = memory.one_line(title) or text_now, due.strip() or local_now
            when = datetime.datetime.strptime(local, FMT)
            try:
                con.execute("update jobs set payload = ?, local_at = ?, first_at = ?, due_utc = ?, key = ?, status = 'pending', "
                            "note = null, updated = ? where id = ?",
                            (text, local, local, to_utc(when), job_key("notify", text, when, repeat), now_text(), num))
            except sqlite3.IntegrityError:
                con.execute("rollback")
                return "error: that reminder already exists"
        else:
            con.execute("rollback")
            return "error: done is for tasks (cancel a reminder instead)"
        con.execute("commit")
    events.publish("reminder_set" if kind == "r" else "task_changed")
    return f"{item}: {action} done"
