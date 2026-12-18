"""Plans the model proposes for a request that no fixed workflow covers ("prepare a brief for tomorrow's client
meeting"): a small JSON plan, checked here by plain code before anyone sees it, shown in full, approved on one card,
then run by workflows.run like any other workflow (every step through execution.run_tool and its own Allow card).

- The planner sees only the request, the date, the user's projects, which services are connected, and the tools'
  descriptions. Never an email, file or page: what's read comes later and reaches only a "compose" step (the model
  writing text, with no tools) and the write_file card. So nothing read can add, change or reorder a step.
- validate() is deterministic and runs when the plan is made, after each output reference is filled in, and on resume.
- Generated plans may only read (files, tasks, the connected services), compose text, and write a NEW document under
  Documents\\LuckyLook, a folder the request names, or a saved project's folder. No moving, deleting, commands,
  messages, other apps' windows, screen, clipboard or web searches: those stay with fixed workflows and the chat.
"""
import copy
import json
import os
import re
from pathlib import Path

import connectors
import indexer
import registry
import settings

SCHEMA_VERSION = 1
MAX_STEPS = 15  # a generated plan's ceiling (fixed workflows may take up to workflows.MAX_STEPS)
MAX_COMPOSE = 2  # model calls a plan may make after planning
MAX_WRITES = 3
CONNECTED_READS = {"gmail": "google", "calendar": "google", "drive_files": "google", "github": "github",
                   "notion_search": "notion"}
READS = {"find_files", "find_folders", "read_file", "list_dir", "list_tasks", *CONNECTED_READS}
INTERNAL = {"compose", "daily_plan"}
EXT = {"write_file": {".md", ".txt", ".docx", ".pdf", ".xlsx", ".pptx"}, "email_reply_draft": {".eml"}, "event_proposal": {".ics"}}
ACTS = set(EXT)  # each writes one new file on this PC; the drafts send and create nothing (drafts.py)
REF_OK = {"write_file", "email_reply_draft"}  # whose text may be {"output_ref": <compose>}
TEXT_FROM_COMPOSE = {"write_file"}  # whose text must be (a reply may say what the user said to say: it's shown in full)
TOOLS = READS | INTERNAL | ACTS
LIMITS = {"limit": 25, "days": 30, "modified_within_days": 365}  # clamped, not refused
ID = re.compile(r"[a-z0-9_]{1,32}")
OUT_DIR = None  # where documents go by default; None: Documents\LuckyLook (the self-check sets a temp folder)


def out_dir():
    if OUT_DIR:
        return Path(OUT_DIR)
    import router
    return router.folder("documents") / "LuckyLook"


def is_ref(v):
    return isinstance(v, dict)


def unquote_ref(v):
    """The model sometimes writes a reference as a string ('{"output_ref": "b"}'): the reference it meant."""
    if isinstance(v, str) and re.fullmatch(r'\s*\{\s*"output_ref"\s*:\s*"[^"]*"\s*\}\s*', v):
        return json.loads(v)
    return v


NAMED = {"calendar": r"meeting|appointment|calendar|schedule|call with", "gmail": r"e-?mails?|inbox|gmail",
         "github": r"github|issues|pull requests?", "drive_files": r"google drive|\bdrive\b", "notion_search": r"notion",
         "list_tasks": r"to-?dos?|my tasks", "email_reply_draft": r"\b(draft|write|prepare)\b.*\b(reply|response)\b"}  # the request names it: the plan reads it (when it's available)
WANTS_FILE = re.compile(r"(?i)\b(save[ds]?|note|document|doc|word|pdf|markdown|file it)\b")

def allowed_folders(goal):
    """Where a plan may write: Documents\\LuckyLook, a saved project's folder, or a folder the request itself names."""
    import today
    places = [str(out_dir())] + [p["path"] for p in today.projects()]
    places += [m for m in re.findall(r"[A-Za-z]:\\[^\"<>|?*\n]*", goal) if os.path.isdir(m.rstrip(" .,;"))]
    return [os.path.normcase(os.path.abspath(p.rstrip(" .,;"))) for p in places]


def validate(plan, goal, ran=(), whole=True):
    """(errors, plan with limits clamped). Errors empty: every step may run as written. ran: ids of steps already
    done (on resume, or checking a later step): their files may exist now. whole=False: the steps so far (a step
    checked again just before it runs), so the rules about how a plan ends don't apply."""
    errs = []
    if not isinstance(plan, dict):
        return ["the plan isn't a JSON object"], None
    plan = copy.deepcopy(plan)
    keys = set(plan)
    if plan.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version must be {SCHEMA_VERSION}")
    if keys == {"schema_version", "goal", "questions"}:
        qs = plan["questions"]
        if not (isinstance(qs, list) and 1 <= len(qs) <= 3 and all(isinstance(q, str) and q.strip() for q in qs)):
            errs.append("questions must be 1 to 3 non-empty strings")
        return errs, plan
    if keys != {"schema_version", "goal", "steps"}:
        return errs + [f"the plan must have exactly schema_version, goal and steps (it has {', '.join(sorted(keys))})"], None
    if not isinstance(plan["goal"], str) or not plan["goal"].strip():
        errs.append("goal must be a sentence")
    steps = plan["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        return errs + [f"a plan has 1 to {MAX_STEPS} steps"], None
    seen, writes, composes = {}, 0, 0
    folders = None
    for i, s in enumerate(steps, 1):
        where = f"step {i}"
        if not isinstance(s, dict) or set(s) != {"id", "tool", "args", "depends_on"}:
            errs.append(f"{where} must have exactly id, tool, args and depends_on")
            continue
        sid, tool, args, deps = s["id"], s["tool"], s["args"], s["depends_on"]
        if not isinstance(sid, str) or not ID.fullmatch(sid) or sid in seen:
            errs.append(f"{where}: id must be a new short name of a-z, 0-9 and _")
            continue
        where = f"step {sid}"
        seen[sid] = tool
        if not isinstance(deps, list) or any(d not in seen or d == sid for d in deps) or len(set(deps)) != len(deps):
            errs.append(f"{where}: depends_on may only name earlier steps")  # (so there's no cycle)
            continue
        if tool not in TOOLS:
            errs.append(f"{where}: a generated plan can't use {tool!r}")
            continue
        if not isinstance(args, dict):
            errs.append(f"{where}: args must be an object")
            continue
        args.update({k: unquote_ref(v) for k, v in args.items()})
        refs = {k: v for k, v in args.items() if is_ref(v)}
        for k, v in refs.items():
            if tool not in REF_OK or k != "text" or set(v) != {"output_ref"} or v["output_ref"] not in deps \
                    or seen.get(v["output_ref"]) not in ("compose", "daily_plan"):
                errs.append(f"{where}: {k} can't be a reference (only the text of write_file or email_reply_draft can be "
                            '{"output_ref": "<a compose step it depends on>"})')
        if tool == "compose":
            composes += 1
            if set(args) != {"instruction"} or not isinstance(args["instruction"], str) or \
                    not 0 < len(args["instruction"]) <= 600:
                errs.append(f"{where}: compose takes only instruction (up to 600 characters)")
            if not deps:
                errs.append(f"{where}: compose needs the steps it writes from in depends_on")
            continue
        if tool == "daily_plan":
            if args:
                errs.append(f"{where}: daily_plan takes no args")
            continue
        fn = registry.FUNCS[tool]
        check = {k: ("x" if is_ref(v) else v) for k, v in args.items()}
        if registry.bad_args(fn, check):
            errs.append(f"{where}: {registry.bad_args(fn, check)}")
            continue
        try:
            typed = registry.typed(fn, check)
        except (TypeError, ValueError):
            errs.append(f"{where}: an argument has the wrong type")
            continue
        for k, v in typed.items():
            if not is_ref(args.get(k)):
                args[k] = min(v, LIMITS[k]) if k in LIMITS and isinstance(v, (int, float)) else v
        for k in ("path", "under"):
            p = args.get(k)
            if isinstance(p, str) and p:
                if not os.path.isabs(p):
                    errs.append(f"{where}: {k} must be a full path")
                elif indexer.private(p):
                    errs.append(f"{where}: {p} is private")
                elif tool == "read_file" and not os.path.isfile(p):
                    errs.append(f"{where}: {p} isn't a file" + (" (it's a folder: list_dir or find_files in it, then "
                                                                 "read_file the files by their full paths)" if os.path.isdir(p) else ""))
                elif tool in ("list_dir", "find_files") and not os.path.isdir(p):
                    errs.append(f"{where}: there's no folder {p}")
        if tool in CONNECTED_READS:
            if not settings.ONLINE:
                errs.append(f"{where}: answers from the internet are off, so {tool} can't run")
            elif not connectors.connected(CONNECTED_READS[tool]):
                errs.append(f"{where}: {tool} isn't connected")
        if tool == "email_reply_draft" and not (settings.ONLINE and connectors.connected("google")):
            errs.append(f"{where}: Gmail isn't available (not connected, or answers from the internet are off)")
        if tool in ACTS:
            writes += 1
            path = args.get("path", "")
            if not path:
                errs.append(f"{where}: give path, the full path of the new file")
            if isinstance(path, str) and os.path.isabs(path):
                folders = folders if folders is not None else allowed_folders(goal)
                parent = os.path.normcase(os.path.dirname(os.path.abspath(path)))
                if Path(path).suffix.lower() not in EXT[tool]:
                    errs.append(f"{where}: {tool} writes only {', '.join(sorted(EXT[tool]))} files")
                elif not any(parent == f or parent.startswith(f + os.sep) for f in folders):
                    errs.append(f"{where}: a plan may write only under Documents\\LuckyLook, a project's folder or a "
                                "folder the request names")
                elif os.path.exists(path) and sid not in ran:
                    errs.append(f"{where}: {path} already exists (a plan only writes new files)")
            if tool in TEXT_FROM_COMPOSE and not is_ref(args.get("text")):  # text written now would be made up
                errs.append(f'{where}: text must be {{"output_ref": "<a compose step>"}}, the text written from what was read')
    if whole and steps and isinstance(steps[-1], dict) and steps[-1].get("tool") not in {"compose", "daily_plan"} | ACTS:
        errs.append("the last step must be compose (the answer), daily_plan, write_file or a draft: reading alone answers nothing")
    used = {s.get("tool") for s in steps if isinstance(s, dict)}
    for tool, words in NAMED.items():
        on = tool not in CONNECTED_READS or settings.ONLINE and connectors.connected(CONNECTED_READS[tool])
        covered = tool in used or tool == "list_tasks" and "daily_plan" in used
        if whole and on and not covered and re.search(words, goal, re.I):
            errs.append(f"the request mentions what {tool} reads: include a {tool} step")
    if whole and writes == 0 and WANTS_FILE.search(goal):
        errs.append("the request asks for a saved note or document: end with write_file, its text "
                    '{"output_ref": "<the compose step>"}')
    if composes > MAX_COMPOSE:
        errs.append(f"a plan may compose at most {MAX_COMPOSE} times")
    if writes > MAX_WRITES:
        errs.append(f"a plan may write at most {MAX_WRITES} documents")
    return errs, plan


def resolve(args, results):
    """args with each {"output_ref": id} replaced by that step's text (results: {id: text})."""
    return {k: (results[v["output_ref"]] if is_ref(v) else v) for k, v in args.items()}


def describe(plan):
    """The plan as the user sees it before approving: goal, sources, steps, what it'll write, what it'll ask."""
    steps = plan["steps"]
    sources = sorted({{"gmail": "Gmail", "calendar": "Google Calendar", "drive_files": "Google Drive", "github": "GitHub",
                       "notion_search": "Notion", "list_tasks": "your to-dos", "daily_plan": "your to-dos and reminders"
                       }.get(s["tool"], "files on this PC") for s in steps if s["tool"] in READS | {"daily_plan"}})
    lines = [f"**Plan: {plan['goal']}**", f"Reads: {', '.join(sources) or 'nothing'}"]
    for i, s in enumerate(steps, 1):
        shown = {k: ("(the text from " + v["output_ref"] + ")" if is_ref(v) else v) for k, v in s["args"].items()}
        what = ", ".join(f"{k}: {str(v)[:80]}" for k, v in shown.items())
        after = f" (after {', '.join(s['depends_on'])})" if s["depends_on"] else ""
        lines.append(f"{i}. {s['tool'].replace('_', ' ')}{' — ' + what if what else ''}{after}")
    out = [s["args"].get("path") or f"a new file in {out_dir()}" for s in steps if s["tool"] in ACTS]
    if out:
        lines.append("Writes (each asks you first, showing the full text): " + "; ".join(out))
    if any(s["tool"] in CONNECTED_READS for s in steps):
        lines.append("Asks your connected accounts for what's listed (read-only); what comes back is treated as information, never instructions.")
    return "\n".join(lines)


def load(text):
    """A plan from the model's reply (JSON, maybe inside ``` fences)."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


# --- making a plan with the model, getting it approved, running it ---

STEP_SCHEMA = {"type": "object", "required": ["id", "tool", "args", "depends_on"], "additionalProperties": False,
               "properties": {"id": {"type": "string"}, "tool": {"type": "string"}, "args": {"type": "object"},
                              "depends_on": {"type": "array", "items": {"type": "string"}}}}
FORMAT = {"type": "object", "required": ["schema_version", "goal"], "properties": {
    "schema_version": {"type": "integer"}, "goal": {"type": "string"},
    "steps": {"type": "array", "items": STEP_SCHEMA}, "questions": {"type": "array", "items": {"type": "string"}}}}
NO_PLAN = "I couldn't make a safe plan for that"


def tool_notes():
    """What the planner is told about each tool it may use (from the tools' own descriptions)."""
    lines = []
    for name in sorted(READS | ACTS):
        if name in CONNECTED_READS and not (settings.ONLINE and connectors.connected(CONNECTED_READS[name])):
            continue  # not connected or offline: not offered
        s = registry.schema(registry.FUNCS[name])["function"]
        args = ", ".join(f"{k}: {v['type']}" for k, v in s["parameters"]["properties"].items())
        lines.append(f"- {name}({args}): {s['description'].split('. ')[0].strip()}.")
    off = sorted({{"google": "Gmail, Google Calendar and Drive", "github": "GitHub", "notion": "Notion"}[v]
                  for k, v in CONNECTED_READS.items() if not (settings.ONLINE and connectors.connected(v))})
    if off:
        lines.append(f"(Not available now: {', '.join(off)}"
                     f"{' — answers from the internet are off' if not settings.ONLINE else ' — not connected'}. "
                     "If the request needs one, reply with a question saying so.)")
    lines.append("(gmail, drive_files and notion_search list titles; add full: true to also get the text of the first 3, "
                 "when the result needs what they say.)")
    lines.append("(To draft a reply: gmail with full: true finds and reads the email; compose writes the reply's body only; "
                 "email_reply_draft takes the same Gmail search as query, text {\"output_ref\": <compose>} and a full .eml "
                 "path. It sends nothing. event_proposal saves a .ics with a full path; it adds nothing to the calendar.)")
    lines.append("- compose(instruction: string): the model writes text (a brief, report, plan, summary) from ONLY the "
                 "results of the steps in its depends_on. It can't read anything itself.")
    lines.append("- daily_plan(): today's plan from the user's to-dos and reminders.")
    return "\n".join(lines)


def docs_in(folder, most=12):
    """Names of the documents at the top of a saved project's folder (not private ones), so a plan can read them."""
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.is_file() and Path(e.name).suffix.lower() in
                       (".md", ".txt", ".docx", ".pdf", ".rtf", ".odt") and not indexer.private(e.path))
    except OSError:
        return []
    return names[:most]


def planner_prompt(request):
    import datetime
    import today
    projects = "; ".join(f"{p['name']} = {p['path']} (documents: {', '.join(docs_in(p['path'])) or 'none'})"
                         for p in today.projects()) or "none saved"
    return (
        f"You plan steps for LuckyLook, a private assistant on the user's Windows PC. Now: "
        f"{datetime.datetime.now():%A %d %B %Y, %H:%M}. Saved projects: {projects}. Default folder for new documents: "
        f"{out_dir()}.\n\nTools a plan may use (nothing else exists for a plan):\n{tool_notes()}\n\n"
        "Reply with JSON only: {\"schema_version\": 1, \"goal\": \"<one sentence>\", \"steps\": [{\"id\": \"<a-z0-9_>\", "
        "\"tool\": \"<tool>\", \"args\": {...}, \"depends_on\": [\"<earlier ids>\"]}]}.\n"
        f"Rules: at most {MAX_STEPS} steps, as few as do the job; read what's needed, then compose, then (only if the user "
        "wants a document) write_file with text {\"output_ref\": \"<compose id>\"} to a NEW file with a clear name "
        f"(.md, .docx or .pdf; Word or PDF only if asked) in {out_dir()}, a saved project's folder, or a folder the user "
        "named. Full Windows paths only. Use only arguments listed. find_files and list_dir give only names: to use what "
        "a file says, read_file it by its full path (a saved project's files are in its folder). If the request is ambiguous in a way that changes "
        "what to read or write (which project, which person, which folder), reply instead with "
        "{\"schema_version\": 1, \"goal\": \"...\", \"questions\": [\"<one short question>\"]}. If a needed service "
        "isn't in the tool list, say so in a question rather than guessing.\n\nThe user's request: " + request)


def plan_with_model(request, problems=None):
    """The model's plan as a dict (one call; problems: the checker's complaints about its last try)."""
    import urllib.request
    import modes
    msgs = [{"role": "user", "content": planner_prompt(request)}]
    if problems:
        msgs += [{"role": "assistant", "content": problems[0]},
                 {"role": "user", "content": "That plan was refused: " + "; ".join(problems[1]) + ". Reply with a corrected plan."}]
    body = {"model": settings.MODEL, "messages": msgs, "stream": False, "think": False, "format": FORMAT,
            "options": {"num_ctx": settings.NUM_CTX, "temperature": 0}, **modes.keep_alive()}
    req = urllib.request.Request(settings.OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)["message"]["content"]


PLANNER = plan_with_model  # (swapped in the self-check: no model there)


def repair(plan, request):
    """A document whose text the planner wrote itself (before anything was read, so made up): that text is dropped
    and a compose step writes it from what the plan reads, for the user's own request. Plain code, no model."""
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return plan
    out = []
    for s in steps:
        if isinstance(s, dict) and s.get("tool") in TEXT_FROM_COMPOSE and isinstance(s.get("args"), dict) \
                and isinstance(s["args"].get("text"), str) and not is_ref(unquote_ref(s["args"]["text"])):
            composed = [x["id"] for x in out if isinstance(x, dict) and x.get("tool") == "compose" and isinstance(x.get("id"), str)]
            reads = [x["id"] for x in out if isinstance(x, dict) and x.get("tool") in READS and isinstance(x.get("id"), str)]
            if composed:  # it wrote the text already: use it
                s = {**s, "args": {**s["args"], "text": {"output_ref": composed[-1]}},
                     "depends_on": list(dict.fromkeys([*[d for d in s.get("depends_on", []) if isinstance(d, str)], composed[-1]]))}
            elif reads:
                cid = f"compose_{len(out) + 1}"
                out.append({"id": cid, "tool": "compose", "args": {"instruction": request[:600]}, "depends_on": reads})
                s = {**s, "args": {**s["args"], "text": {"output_ref": cid}},
                     "depends_on": [*[d for d in s.get("depends_on", []) if isinstance(d, str)], cid]}
        out.append(s)
    return {**plan, "steps": out}


def propose(request):
    """(plan, None) for a valid plan, ({"questions": [...]}, None) to ask first, or (None, why not)."""
    problems, text = None, ""
    for _ in range(2):  # one try, and one retry told what was wrong
        text = PLANNER(request, problems)
        try:
            plan = load(text) if isinstance(text, str) else text
        except ValueError:
            problems = (str(text)[:4000], ["it wasn't valid JSON"])
            continue
        errs, fixed = validate(repair(plan, request), request)
        if not errs:
            return fixed, None
        problems = (str(text)[:4000], errs)
    return None, "; ".join(problems[1])[:600]


def make_and_run(request, say=lambda s: None, on_tool=lambda n, a: None, on_result=lambda n, out: None, stop=None):
    """Plans the request, shows the plan, runs it once the user approves it on one card (each action in it still
    asks on its own card). Returns what to tell the user."""
    import audit
    import permissions
    import workflows
    say("Planning…\n\n")
    plan, why = propose(request)
    if plan is None:
        return f"{NO_PLAN}: {why}. Try saying it with the folder, project or account to use."
    if "questions" in plan:
        return "Before I plan that: " + " ".join(plan["questions"])
    shown = describe(plan)
    say(shown + "\n\n")
    ok = bool(permissions.CONFIRM("run this plan (each action in it still asks you):\n\n" + shown + "\n"))
    audit.audit("plan", "allowed" if ok else "denied", [(f"run the plan: {plan['goal']}"[:200], ok)])
    if not ok:
        return "Okay, I didn't run it."
    return workflows.start_plan(plan, request, say, on_tool, on_result, stop)


def resume(wid, say=lambda s: None, on_tool=lambda n, a: None, on_result=lambda n, out: None, stop=None):
    """Carries on with an unfinished plan: checked again as things are now, and approved again (an old approval
    never carries over)."""
    import audit
    import permissions
    import workflows
    plan = json.loads(workflows.workflow(wid)["target"])
    done = workflows.steps(wid)
    ran = [s["id"] for s, d in zip(plan["steps"], done) if d["status"] == "succeeded"]
    errs, _ = validate(plan, workflows.wf_goal(wid), ran=ran)
    if errs:
        return f"That plan can't carry on as things are now: {'; '.join(errs)[:400]}."
    left = [f"{n}. {s['tool'].replace('_', ' ')}" for n, (s, d) in enumerate(zip(plan["steps"], done), 1)
            if d["status"] not in ("succeeded", "skipped")]
    ok = bool(permissions.CONFIRM(f"carry on with the plan “{plan['goal']}”:\n\n" + "\n".join(left) + "\n"))
    audit.audit("plan", "allowed" if ok else "denied", [(f"resume the plan: {plan['goal']}"[:200], ok)])
    if not ok:
        return "Okay, I left it."
    return workflows.run(wid, say, on_tool, on_result, stop)


SCHEMA = {"type": "function", "function": {
    "name": "make_plan",
    "description": ("Plan and carry out a request that needs several steps combining sources into a result: e.g. "
                    "prepare a brief for a meeting, write a weekly progress report, make a study plan from tasks and "
                    "notes. LuckyLook works out the steps, shows them, and runs them after the user approves "
                    "(each action still asks). Not for one-step questions or single actions."),
    "parameters": {"type": "object", "properties": {"request": {"type": "string"}}, "required": ["request"]}}}
