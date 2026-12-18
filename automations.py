"""Automations (v2.2): "when <trigger>, <action>", made by the user in words and kept in tasks.db.

Opt-in: nothing watches anything until the user adds one (and Allows it: a standing rule). No model runs to check a
trigger; only an "ask" action uses the model, and then only like a question the user typed (its actions ask first).

Triggers (when):
  app:<program.exe>       that program comes to the front (once per opening: not again until another app has been)
  battery:<percent>       the battery falls below this (once, until it has been charged above it again)
  charger:on | charger:off
  files:<folder>          new files appear at the top of that folder (looked at once a minute)
  daily:<HH:MM>           every day at that time (while LuckyLook runs; a missed one is skipped)
Actions (then):
  notify:<text>           a Windows notification
  open:<app, folder, file or web address>   asks Allow each time
  ask:<a request>         run like a typed request ("save a summary of my unread email to a note"): its plan asks Allow
  briefing                today's briefing as a notification (this PC only)
At most RATE runs per automation per hour; every run is kept in its history (when, what, how it went).
"""
import datetime
import json
import os
import re
import threading
import time
from contextlib import closing

import events
import indexer
import permissions
import tasks

RATE = 6  # runs per automation per hour, at most (a trigger that flaps can't flood)
POLL = 60  # seconds between looks at folders and the clock
TRIGGERS = ("app", "battery", "charger", "files", "daily")
ACTIONS = ("notify", "open", "ask", "briefing")
NOTIFY = print  # lucky.py swaps in the tray's notification
RUN_REQUEST = None  # lucky.py swaps in: runs an "ask" action's request like a typed one
_state = {"app": None, "battery": {}, "files": {}, "daily": {}, "on_ac": None, "started": False}


def parse(when, then):
    """(trigger, arg, action, payload) from the user's words, or raises ValueError saying what's wrong."""
    t, _, arg = when.strip().partition(":")
    t, arg = t.strip().lower(), arg.strip()
    if t not in TRIGGERS:
        raise ValueError(f"when must start with one of {', '.join(TRIGGERS)} (like app:Code.exe or battery:20)")
    if t == "app" and not arg.lower().endswith(".exe"):
        raise ValueError("app: needs a program file, like app:Code.exe")
    if t == "battery" and not (arg.isdigit() and 1 <= int(arg) <= 99):
        raise ValueError("battery: needs a percent from 1 to 99")
    if t == "charger" and arg.lower() not in ("on", "off"):
        raise ValueError("charger: is on or off")
    if t == "files":
        if indexer.private(arg):
            raise ValueError("that folder is off limits")
        if not os.path.isdir(arg):
            raise ValueError(f"{arg} isn't a folder")
    if t == "daily" and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", arg):
        raise ValueError("daily: needs a time like 09:00")
    a, _, payload = then.strip().partition(":")
    a, payload = a.strip().lower(), payload.strip()
    if a not in ACTIONS:
        raise ValueError(f"then must start with one of {', '.join(ACTIONS)} (like notify:Drink water)")
    if a != "briefing" and not payload:
        raise ValueError(f"{a}: needs what to {'say' if a == 'notify' else a}")
    if a == "open" and indexer.private(payload):
        raise ValueError("that is off limits")
    return t, arg.lower() if t in ("app", "charger") else arg, a, payload[:500]


def describe(row):
    _, name, t, arg, a, payload, enabled = row[:7]
    return f"#{row[0]} {name}: when {t}:{arg} → {a}{':' + payload if payload else ''}" + ("" if enabled else " (off)")


def rows(enabled_only=False):
    if not tasks.settings.TASKS_DB.exists():
        return []
    with closing(tasks.connect()) as con:
        return con.execute("select id, name, trigger, arg, action, payload, enabled from automations"
                           + (" where enabled = 1" if enabled_only else "") + " order by id").fetchall()


def history(aid=0, n=15):
    with closing(tasks.connect()) as con:
        got = con.execute("select a.name, r.at, r.status, r.note from automation_runs r join automations a on a.id = "
                          "r.automation_id" + (" where r.automation_id = ?" if aid else "") + " order by r.at desc limit ?",
                          ((aid, n) if aid else (n,))).fetchall()
    return [f"{datetime.datetime.fromtimestamp(at):%d %b %H:%M} {name}: {status}" + (f" ({note})" if note else "")
            for name, at, status, note in got]


def automation(action: str, when: str = "", then: str = "", name: str = "", id: int = 0):
    """The user's automations: "when <trigger>, do <action>". action: add, list, remove, on, off, test, history.
    add: when = app:<program.exe> | battery:<percent> | charger:on|off | files:<folder> | daily:<HH:MM>;
    then = notify:<text> | open:<app, folder, file or web address> | ask:<a request to run> | briefing;
    name: a short name. Adding asks the user first. remove/on/off/test/history: by id."""
    action = action.strip().lower()
    if action == "list":
        got = rows()
        return "\n".join(map(describe, got)) if got else "No automations yet."
    if action == "history":
        return "\n".join(history(id)) or "No automation has run yet."
    if action == "add":
        try:
            t, arg, a, payload = parse(when, then)
        except ValueError as e:
            return f"error: {e}"
        name = " ".join((name or f"{t} {arg}").split())[:60]
        if not permissions.CONFIRM(f"add the automation “{name}”: when {t}:{arg}, {a}{':' + payload if payload else ''}"
                                   + ("\n(Each time, opening asks Allow again.)" if a == "open" else
                                      "\n(Each time, its actions ask Allow.)" if a == "ask" else "")
                                   + f"\nAt most {RATE} times an hour. Settings › Automations lists it; 'automation off' stops it."):
            return permissions.NO
        with closing(tasks.connect()) as con:
            aid = con.execute("insert into automations(name, trigger, arg, action, payload, created) values (?,?,?,?,?,?)",
                              (name, t, arg, a, payload, tasks.now_text())).lastrowid
        start()
        return f"Added automation #{aid}: {name}."
    with closing(tasks.connect()) as con:
        row = con.execute("select id, name, trigger, arg, action, payload, enabled from automations where id = ?",
                          (id,)).fetchone()
        if not row:
            return f"error: there's no automation #{id}"
        if action == "remove":
            con.execute("delete from automation_runs where automation_id = ?", (id,))
            con.execute("delete from automations where id = ?", (id,))
            return f"Removed automation #{id} ({row[1]})."
        if action in ("on", "off"):
            con.execute("update automations set enabled = ? where id = ?", (int(action == "on"), id))
            return f"Automation #{id} ({row[1]}) is {action}."
    if action == "test":
        return f"Ran #{id} as a test: {fire(row, test=True)}"
    return "error: action is add, list, remove, on, off, test or history"


def fire(row, test=False):
    """Runs one automation's action; returns how it went (and records it)."""
    aid, name, t, arg, a, payload = row[:6]
    now = time.time()
    with closing(tasks.connect()) as con:
        recent = con.execute("select count(*) from automation_runs where automation_id = ? and at > ? and status != "
                             "'limited'", (aid, now - 3600)).fetchone()[0]
    if recent >= RATE and not test:
        status, note = "limited", f"already ran {RATE} times this hour"
    else:
        try:
            if a == "notify":
                NOTIFY(f"{name}: {payload}")
                status, note = "ok", ""
            elif a == "briefing":
                import today
                NOTIFY(today.summary_line())
                status, note = "ok", ""
            elif a == "open":
                import execution
                tool, args = (("open_website", {"url": payload}) if re.match(r"(?i)https?://|www\.", payload) else
                              ("open_app", {"name": payload}) if not re.match(r"[A-Za-z]:[\\/]", payload) else
                              ("open_item", {"path": payload}))
                out = execution.run_tool(tool, args)
                status, note = out.status, "" if out.status == "allowed" else str(out)[:120]
            else:  # ask
                if not RUN_REQUEST:
                    raise RuntimeError("LuckyLook's chat isn't running")
                RUN_REQUEST(payload)
                status, note = "started", ""
        except Exception as e:
            status, note = "error", f"{type(e).__name__}: {e}"[:200]
    with closing(tasks.connect()) as con:
        con.execute("insert into automation_runs(automation_id, at, status, note) values (?,?,?,?)",
                    (aid, now, status + (" (test)" if test else ""), note))
    return status + (f": {note}" if note else "")


def matching(trigger, test):
    for row in rows(enabled_only=True):
        if row[2] == trigger and test(row[3]):
            threading.Thread(target=fire, args=(row,), daemon=True).start()


def on_event(kind, data):
    if kind == "foreground":
        exe = (data.get("exe") or "").lower()
        if exe and exe != _state["app"]:
            _state["app"] = exe
            matching("app", lambda arg: arg == exe)
    elif kind == "power":
        on_ac, pct = data.get("on_ac"), data.get("battery_pct")
        if _state["on_ac"] is not None and on_ac != _state["on_ac"]:
            matching("charger", lambda arg: arg == ("on" if on_ac else "off"))
        _state["on_ac"] = on_ac
        if pct is not None:
            for row in rows(enabled_only=True):
                if row[2] == "battery":
                    below, was = pct < int(row[3]), _state["battery"].get(row[0], False)
                    _state["battery"][row[0]] = below
                    if below and not was and not on_ac:
                        threading.Thread(target=fire, args=(row,), daemon=True).start()


def look(now=None):
    """Once a minute: new files in watched folders, and daily times (nothing to do without such automations)."""
    now = now or datetime.datetime.now()
    for row in rows(enabled_only=True):
        aid, t, arg = row[0], row[2], row[3]
        if t == "files":
            try:
                names = {e.name for e in os.scandir(arg) if e.is_file() and not e.name.startswith(("~$", "."))
                         and not e.name.endswith((".crdownload", ".part", ".tmp"))}
            except OSError:
                continue
            seen = _state["files"].get(aid)
            _state["files"][aid] = names
            if seen is not None and names - seen:
                fire(row)
        elif t == "daily" and f"{now:%H:%M}" == arg.zfill(5) and _state["daily"].get(aid) != f"{now:%Y-%m-%d}":
            _state["daily"][aid] = f"{now:%Y-%m-%d}"
            fire(row)


def loop(alive):
    while alive():
        try:
            look()
        except Exception as e:  # (the store locked a moment: next minute)
            print(f"automations: {e!r}", flush=True)
        time.sleep(POLL)


def start(alive=lambda: True):
    """Listens for the triggers (once). Called at start-up when there are automations, or when the first is added."""
    if _state["started"] or not rows(enabled_only=True):
        return
    _state["started"] = True
    events.subscribe("foreground", on_event)
    events.subscribe("power", on_event)
    threading.Thread(target=loop, args=(alive,), daemon=True, name="automations").start()


def payload_json(row):
    return json.dumps({"id": row[0], "name": row[1], "when": f"{row[2]}:{row[3]}", "then": row[4], "what": row[5],
                       "on": bool(row[6])})
