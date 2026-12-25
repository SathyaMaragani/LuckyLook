"""Intent routing: short, unambiguous commands ("mute", "volume 40", "open Downloads", "timer for 10 minutes") are
done straight away, without asking the model: a second instead of several. Anything else, anything with more to it
("volume 40 and open Chrome"), or anything that could mean two things goes to the model as before.

A routed command runs through execution.run_tool like a model's tool call, so it gets the same argument checks,
private-folder refusals, Allow cards and audit record."""
import datetime
import json
import os
import re
import time
import winreg
from pathlib import Path

import execution
import tools_local
import today
import plans
import workflows

APPS_SECONDS = 600  # the Start menu's app list is read again after this long
_apps = (0.0, [])

POLITE = re.compile(r"^(hey |hi |ok |okay )?(lucky[, ]+)?(please |can you |could you |would you )?|( please| for me| now)?[.!?]*$")
SHELL_FOLDERS = {"desktop": "Desktop", "documents": "Personal", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
                 "pictures": "My Pictures", "music": "My Music", "videos": "My Video"}
UNITS = {"minute": 1, "minutes": 1, "min": 1, "mins": 1, "hour": 60, "hours": 60, "hr": 60, "hrs": 60}
NUMBER = r"(\d{1,3})"


def clean(question):
    q = " ".join(question.lower().replace("’", "'").split())
    return POLITE.sub("", q).strip()


def start_apps():
    """{lower-case name: name} of the Start menu's apps, kept for APPS_SECONDS."""
    global _apps
    if time.time() - _apps[0] > APPS_SECONDS:
        found = json.loads(tools_local.powershell("Get-StartApps | Select-Object Name | ConvertTo-Json -Compress") or "[]")
        found = [found] if isinstance(found, dict) else found
        _apps = (time.time(), [a["Name"] for a in found])
    return {n.lower(): n for n in _apps[1]}


PLAN_VERB = re.compile(r"(please )?(prepare|write|make|create|draft|put together|compile|summari[sz]e|go through|turn|read)\b")
PLAN_THING = re.compile(r"\b(brief|briefing|report|plan|digest|note|summary|document|doc|checklist|reply|response)\b")
PLAN_SOURCE = re.compile(r"\b(meetings?|e-?mails?|inbox|calendar|github|issues|drive|notion|to-?dos|tasks|files?|folder|"
                         r"project|week|save[ds]?|word|pdf|markdown)\b")


def folder(name):
    """Where Windows really keeps the user's Desktop, Documents, Downloads... (they can be moved to another drive)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, SHELL_FOLDERS[name])[0]))
    except OSError:
        return Path.home() / name.capitalize()


def app_named(said):
    """The one Start menu app the user means: the exact name, else the only app with all those words. None if unsure."""
    apps = start_apps()
    if said in apps:
        return apps[said]
    words = said.split()
    hits = [n for low, n in apps.items() if all(re.search(rf"\b{re.escape(w)}\b", low) for w in words)]
    return hits[0] if len(hits) == 1 else None


def timespan(n, unit):
    base = "hour" if unit.startswith("h") else "minute"
    return int(n) * UNITS[base], f"{n} {base}{'' if n == '1' else 's'}"


def at_time(minutes):
    t = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
    t += datetime.timedelta(seconds=59)  # round up: a 1-minute timer never rings early
    return f"{t:%Y-%m-%d %H:%M}"


def clock(h, m, ampm):
    """The next time it's h:m (today, or tomorrow if that's passed), "YYYY-MM-DD HH:MM"; None if it isn't a time."""
    h, m = int(h), int(m or 0)
    if ampm:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ampm == "pm" else 0)
    elif h > 23:
        return None
    if m > 59:
        return None
    now = datetime.datetime.now()
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        if not ampm and h <= 12:
            return None  # "at 5" when it's 6 pm: 5 am tomorrow or 5 pm? Let the model ask
        t += datetime.timedelta(days=1)
    return f"{t:%Y-%m-%d %H:%M}"


BARE = {"next", "skip", "skip it", "previous", "play", "pause", "resume", "unpause", "play pause", "play/pause"}


def route(question, history=()):
    """(tool, args, what to say if it works) for a command that needs no thinking, else None. history: the
    conversation so far; a bare "next" or "play" in the middle of one may be about the answer, not the music."""
    q = clean(question)
    if q in BARE and history:
        return None
    m = re.fullmatch(rf"(set |turn |change )?(the )?volume (to |at )?{NUMBER}( ?%| percent)?", q) or \
        re.fullmatch(rf"(set |turn )?(the )?volume (up |down )?to {NUMBER}( ?%| percent)?", q)
    if m and int(m[4]) <= 100:  # (the level is group 4 in both)
        n = int(m[4])
        return "pc_controls", {"volume": n}, f"Volume {n}%."
    if q in ("mute", "mute it", "mute the sound", "mute the volume", "mute the pc", "mute sound", "mute audio"):
        return "pc_controls", {"mute": "on"}, "Muted."
    if q in ("unmute", "unmute it", "unmute the sound", "unmute the volume", "unmute the pc", "unmute sound", "unmute audio"):
        return "pc_controls", {"mute": "off"}, "Sound on."
    m = re.fullmatch(rf"(set |turn |change )?(the )?(screen )?brightness (to |at )?{NUMBER}( ?%| percent)?", q)
    if m and int(m[5]) <= 100:
        return "pc_controls", {"brightness": int(m[5])}, f"Brightness {m[5]}%."
    if re.fullmatch(r"(pause|resume|play|unpause)( the (music|song|video|media)| music| media)?|play pause|play/pause", q):
        return "pc_controls", {"media": "play_pause"}, "Done."
    if re.fullmatch(r"(next|skip)( (the |this )?(song|track|video))?|skip it|play the next (song|track)", q):
        return "pc_controls", {"media": "next"}, "Next."
    if re.fullmatch(r"previous( (song|track|video))?|(last|go back a|back a) (song|track)|play the previous (song|track)", q):
        return "pc_controls", {"media": "previous"}, "Previous."

    if re.fullmatch(r"undo( (that|it|this|your|the|my)?( ?last)?( ?(action|change|thing|move|edit|one))?)?|undo what you( just)? did", q):
        return "undo", {}, None

    m = re.fullmatch(rf"(set )?(a |an )?(timer|alarm) (for )?{NUMBER} ?(minutes?|mins?|hours?|hrs?)|"
                     rf"{NUMBER} ?(minute|min|hour|hr) (timer|alarm)( please)?", q)
    if m:
        minutes, what = timespan(*((m[5], m[6]) if m[5] else (m[7], m[8])))
        if 1 <= minutes <= 24 * 60:
            return "remind_me", {"at": at_time(minutes), "text": f"Timer: {what} is up"}, f"Timer set for {what}."
    m = re.fullmatch(rf"remind me (to |about )?(.+?) in {NUMBER} ?(minutes?|mins?|hours?|hrs?)|"
                     rf"remind me in {NUMBER} ?(minutes?|mins?|hours?|hrs?) (to |about )?(.+)", q)
    if m:
        text, n, unit = (m[2], m[3], m[4]) if m[2] else (m[8], m[5], m[6])
        minutes, what = timespan(n, unit)
        if 1 <= minutes <= 7 * 24 * 60 and len(text) >= 2:
            return "remind_me", {"at": at_time(minutes), "text": text[0].upper() + text[1:]}, f"I'll remind you in {what}."
    m = re.fullmatch(r"remind me (to |about )?(.+?) at (\d{1,2})(?::(\d{2}))? ?(am|pm|a\.m\.|p\.m\.)?|"
                     r"remind me at (\d{1,2})(?::(\d{2}))? ?(am|pm|a\.m\.|p\.m\.)? (to |about )?(.+)", q)
    if m:
        text, h, mm, ampm = (m[2], m[3], m[4], m[5]) if m[2] else (m[10], m[6], m[7], m[8])
        at = clock(h, mm, (ampm or "").replace(".", "") or None)
        if at and len(text) >= 2:
            return "remind_me", {"at": at, "text": text[0].upper() + text[1:]}, f"I'll remind you at {at[11:]}."

    m = re.fullmatch(r"(save|keep|write down) (my |the )?(daily |morning )?briefing( to a file| as a file| as (a )?(word|docx|pdf)( file| document)?)?", q)
    if m and folder("documents").is_dir():
        ext = {"word": ".docx", "docx": ".docx", "pdf": ".pdf"}.get(m[6], ".md")
        path = folder("documents") / "LuckyLook" / f"Daily briefing {datetime.date.today()}{ext}"
        return "write_file", {"path": str(path), "text": today.briefing() + "\n"}, f"Saved the briefing to {path}."
    if re.fullmatch(r"(which|what) (services|accounts|connections) (are|is) (connected|linked)|(connection|connections|connector) status|show (my )?connections", q):
        return "connections", {}, None
    if re.fullmatch(r"((give me |show me )?(my |the |a )?(daily|morning) briefing|brief me on (my |the )?day|what'?s on (for )?today)", q):
        return "today", {"do": "briefing"}, None
    if re.fullmatch(r"((give me |show me |do )?(my |an |the )?end[- ]of[- ](the[- ])?day (review|summary|recap)|review my day|"
                    r"how did (my|the) day go|what did i (get done|finish|do) today)", q):
        return "today", {"do": "end"}, None
    m = re.fullmatch(r"(?i)(add|track|save) (a |the )?project (called |named )?(.+?) (at|in) ([a-z]:\\[^?!*\"<>|]*?)[.!]*", question.strip())
    if m:
        return "today", {"do": "add", "name": m[4], "path": m[6]}, None
    m = re.fullmatch(r"(?i)(remove|stop tracking) (the |my )?project (.+?)[.!]*", question.strip())
    if m:
        return "today", {"do": "remove", "name": m[3]}, None
    if re.fullmatch(r"(plan my day|make (me )?a (daily )?plan( for (today|my day))?|what should i (do|work on) today)", q):
        return "workflow", {"template": "daily_plan"}, None
    m = re.fullmatch(r"(?i)(organi[sz]e|tidy( up)?|clean up|sort( out)?) (my |the )?(downloads( folder)?|([a-z]:\\[^?!*\"<>|]*?))[.!]*",
                     question.strip())
    if m and (m[7] and os.path.isdir(m[7]) or not m[7]):
        return "workflow", {"template": "organize", "target": m[7] or str(folder("downloads"))}, None
    m = re.fullmatch(r"(?i)(brief me on|(write|make|draft) (me )?a briefing (on|for|about)) (the |my )?(.+?)( project| folder)?[.!]*",
                     question.strip())
    if m and len(m[6]) >= 2 and (os.path.isdir(m[6]) or today.project_path(m[6]) or indexed_folder(m[6])):
        return "workflow", {"template": "briefing", "target": today.project_path(m[6]) or m[6]}, None  # (only for a real folder: "brief me on the news" goes to the model)
    m = re.fullmatch(r"(?i)what('s| has| have)? changed in (the |my )?(.+?)( project| folder)?( this week| lately| recently)?[?.!]*",
                     question.strip())
    if m and (os.path.isdir(m[3]) or today.project_path(m[3])):
        return "workflow", {"template": "changes", "target": today.project_path(m[3]) or m[3]}, None
    m = re.fullmatch(r"(?i)(where was i (on|with)|(what'?s |show )?(the )?(status|context) (of|for)|catch me up on|"
                     r"remind me where i was (on|with)) (the |my )?(.+?)( project)?[?.!]*", question.strip())
    if m and (today.project_path(m[9]) or re.match(r"[A-Za-z]:\\", m[9]) and os.path.isdir(m[9])):
        return "project", {"name": m[9]}, None
    if re.fullmatch(r"(start )?(dictat(e|ion)|take dictation|type what i say)( mode)?", q):
        return "dictate", {}, None
    m = re.fullmatch(r"(start|stop|end|finish) (recording )?(the |this |my )?meeting( recording| notes)?|"
                     r"(record|transcribe) (the |this |my )?meeting", q)
    if m:
        return "meeting", {"action": "stop" if m[1] in ("stop", "end", "finish") else "start"}, None
    if re.fullmatch(r"(is the meeting (still )?being recorded|meeting (recording )?status)", q):
        return "meeting", {"action": "status"}, None
    m = re.fullmatch(r"(search|look) (everywhere|across everything|all my stuff) for (.+)", q)
    if m:
        return "search_everywhere", {"query": m[3]}, None
    m = re.fullmatch(r"(run|start|do|use) (my |the )?(.+?) skill", q)
    if m:
        return "skill", {"action": "run", "name": m[3]}, None
    m = re.fullmatch(r"(start|open|launch|load) (my |the )?(.+?) workspace", q)
    if m:
        return "workspace", {"action": "start", "name": m[3]}, None
    m = re.fullmatch(r"(run|do) (my |the )?(.+?) skill( again)?", q)
    if m:
        return "skill", {"action": "run", "name": m[3]}, None
    m = re.fullmatch(r"save (that|this|it|the last plan) as (a |the )?skill (called |named )?(.+)", q)
    if m:
        return "skill", {"action": "save", "name": m[4]}, None
    if re.fullmatch(r"(list |show |show me |what are )?(my |the )?automations", q):
        return "automation", {"action": "list"}, None
    if re.fullmatch(r"(resume|continue|carry on with) (the |my )?(last )?workflow", q):
        return "workflow", {"template": "resume"}, None
    if re.fullmatch(r"(show |what'?s |what is )?(the |my )?(last )?workflow('?s)?( status)?", q):
        return "workflow", {"template": "status"}, None
    if PLAN_VERB.match(q) and PLAN_THING.search(q) and PLAN_SOURCE.search(q):  # a document from several sources: planned
        return "make_plan", {"request": question.strip()}, None  # (the 9B model, offered make_plan, rarely picks it)

    if re.fullmatch(r"(how much )?(free |disk |storage )*space( do i have| is there| is left| left| free)*"
                    r"( on (my |the )?(pc|computer|laptop|drives?|disks?))?|(show |check )?(my )?(disk|storage) space", q):
        return "system_info", {"kind": "disk"}, None
    if re.fullmatch(r"(what are |show |show me )?(my |the )?(pc|computer|laptop|system) (specs|specifications|info|details)", q):
        return "system_info", {"kind": "machine"}, None

    m = re.fullmatch(r"(find|search for|look for) (the |a |my )?(files?|folders?) (named|called) (.+)", q)
    if m and len(m[5]) >= 2:
        name = m[5].strip("'\" ")
        if m[3].startswith("folder"):
            return "find_folders", {"name": name}, None
        return "find_files", {"name": name}, None

    m = re.fullmatch(r"(open|show|show me) (my |the )?(\w+)( folder)?", q)
    if m and m[3] in SHELL_FOLDERS and folder(m[3]).is_dir():
        return "open_item", {"path": str(folder(m[3]))}, f"Opened {m[3].capitalize()}."
    m = re.fullmatch(r"(?i)(open|show|show me) ([a-z]:\\[^?!*\"<>|]*?)[.!]*", question.strip())
    if m and os.path.isdir(m[2]):
        return "open_item", {"path": m[2]}, f"Opened {m[2]}."
    m = re.fullmatch(r"(open|start|launch|run) (the )?(app |application |program )?(.+?)( app)?", q)
    if m and not re.search(r"\b(my|file|folder|website|site|page|video|song|\.com)\b|[\\/.]", m[4]):
        name = app_named(m[4])
        if name:
            return "open_app", {"name": name}, f"Started {name}."
    return None


def indexed_folder(name):
    """Is there a folder by this name in the index? (No index yet, or it's busy: no.)"""
    try:
        return os.path.isdir(tools_local.find_folders(name, limit=1).splitlines()[0])
    except Exception:
        return False


REPLIES = {  # what to say when it didn't go through, in place of the tool's note to the model
    "denied": "Okay, I didn't.",
    "refused": "You've put that folder off limits for me, so I can't look in it.",
}


def run(hit, on_tool=lambda n, a: None, on_result=lambda n, out: None, say=lambda s: None, stop=None):
    """Does a route() hit through execution.run_tool. Returns what to tell the user."""
    name, args, said = hit
    if name == "today":  # the user's own words: a briefing, or a project record (no Allow needed, nothing on disk changes)
        return {"briefing": lambda: today.briefing(), "end": lambda: today.end_of_day(), "add": lambda: today.add_project(args["name"], args["path"]),
                "remove": lambda: today.remove_project(args["name"])}[args["do"]]()
    if name == "make_plan":  # each of its steps goes through execution.run_tool, after the plan is approved
        on_tool(name, args)
        said = plans.make_and_run(args["request"], say, on_tool, on_result, stop)
        on_result(name, execution.result("done", "ok"))  # (closes its step in the chat)
        return said
    if name == "workflow":  # each of its steps goes through execution.run_tool
        wid = workflows.latest(unfinished=args["template"] == "resume")
        if args["template"] == "status":
            return workflows.timeline(wid) if wid else "No workflows yet."
        if args["template"] == "resume":
            if wid and workflows.workflow(wid)["template"] == "plan":  # checked and approved again first
                return plans.resume(wid, say, on_tool, on_result, stop)
            return workflows.run(wid, say, on_tool, on_result, stop) if wid else "There's no unfinished workflow."
        return workflows.start(args["template"], args.get("target", ""), say, on_tool, on_result, stop)
    on_tool(name, args)
    out = execution.run_tool(name, args)
    on_result(name, out)
    if out.status in REPLIES:
        return REPLIES[out.status]
    if out.status in ("failed", "error", "not done", "offline"):
        return f"That didn't work: {out.removeprefix('error: ')}"
    if name == "remind_me" and not out.startswith("set for"):
        return out  # e.g. the time had just passed
    return said or str(out)
