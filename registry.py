"""Tool registration and argument checks: the tools the model can call, their schemas (made from each
function's signature and docstring), and fixing or rejecting the arguments the model sends."""
import inspect

import desktop
import memory
import permissions
import settings
import tools_actions
import tools_chat
import tools_computer
import automations
import browser
import business
import dev
import drafts
import mcp_client
import media
import money
import connectors
import tools_local
import study
import skills
import tasks
import workspace
import tools_web
import undo


FUNCS = {f.__name__: f for f in [tools_local.search_content, tools_local.search_meaning, tools_local.find_files, tools_local.find_folders, tools_local.read_file, tools_local.list_dir, tools_local.system_info,
                                  tools_local.recent_files, tools_local.look_at_image, tools_local.look_at_screen, tools_local.clipboard, tools_local.browser_history, memory.remember, memory.forget_memory,
                                  tools_web.weather, tools_web.web_search, tools_web.read_webpage,
                                  tasks.remind_me, tasks.add_task, tasks.list_tasks, tasks.change_task, desktop.pc_controls, tools_chat.send_message, tools_chat.call, tools_chat.telegram_chats, tools_chat.telegram_read,
                                  tools_chat.telegram_search, tools_chat.telegram_download, tools_actions.open_item, tools_actions.open_app, tools_web.open_website, tools_actions.close_app, tools_actions.move_item, tools_actions.create_folder,
                                  tools_actions.write_file, tools_actions.edit_file, tools_actions.run_command, tools_actions.recycle_item, undo.undo,
                                  tools_computer.read_window, tools_computer.use_window, connectors.gmail, connectors.calendar,
                                  connectors.drive_files, connectors.github, connectors.notion_search, connectors.connections,
                                  drafts.email_reply_draft, drafts.event_proposal, mcp_client.mcp_call,
                                  drafts.send_draft, drafts.add_event, connectors.todoist, connectors.todoist_add,
                                  automations.automation, dev.project, browser.browser,
                                  memory.knowledge, dev.code, study.study, business.business,
                                  workspace.workspace, workspace.search_everywhere, skills.skill,
                                  media.transcribe, media.similar_images, media.dictate, media.meeting, connectors.home, money.spending]}
OPTIONAL = {"read_window": lambda: settings.COMPUTER, "use_window": lambda: settings.COMPUTER,  # off: not shown to the model
            **{t: (lambda: connectors.connected("google")) for t in ("gmail", "calendar", "drive_files")},
            "email_reply_draft": lambda: connectors.connected("google"),
            "mcp_call": lambda: bool(settings.MCP_SERVERS), "spending": lambda: money.there(),
            "home": lambda: connectors.connected("home_assistant") and bool(settings.HOME_ASSISTANT_URL),
            "dictate": lambda: False, "meeting": lambda: False,  # the microphone: only from the user's own words (router)
            **{t: (lambda: settings.GOOGLE_WRITE and connectors.connected("google")) for t in ("send_draft", "add_event")},
            **{t: (lambda: connectors.connected("todoist")) for t in ("todoist", "todoist_add")},
            "github": lambda: connectors.connected("github"), "notion_search": lambda: connectors.connected("notion"),
            "connections": lambda: any(map(connectors.connected, ("google", "github", "notion")))}
TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", dict: "object"}
assert set(permissions.RISK) == set(FUNCS), "every tool needs a RISK class"


def bad_args(fn, args):
    """Why these arguments don't fit fn, or "" (the model sometimes invents an argument or leaves one out)."""
    params = inspect.signature(fn).parameters
    if any(v.kind is v.VAR_KEYWORD for v in params.values()):
        return ""
    extra = sorted(set(args) - set(params))
    missing = [p for p, v in params.items() if v.default is v.empty and v.kind is not v.VAR_POSITIONAL and p not in args]
    if extra:
        return f"{fn.__name__} has no argument {', '.join(extra)}; it takes: {', '.join(params)}"
    return f"{fn.__name__} needs {', '.join(missing)}" if missing else ""


def schema(fn):
    params = list(inspect.signature(fn).parameters.values())
    return {"type": "function", "function": {
        "name": fn.__name__, "description": inspect.getdoc(fn),
        "parameters": {"type": "object",
                       "properties": {p.name: {"type": TYPES.get(p.annotation, "string")} for p in params},
                       "required": [p.name for p in params if p.default is p.empty]}}}


SCHEMAS = []


def refresh():
    """The tools the model is offered now: an account connected or a switch changed in Settings counts at once."""
    SCHEMAS[:] = [schema(f) for f in FUNCS.values() if OPTIONAL.get(f.__name__, lambda: True)()]


refresh()


def typed(fn, args):
    """The model sometimes sends numbers as text ("0", "40%", "40.0") or yes/no as "true": make them what fn takes."""
    hints = {p.name: p.annotation for p in inspect.signature(fn).parameters.values()}
    out = dict(args)
    for k, v in args.items():
        kind = hints.get(k)
        if isinstance(v, str) and kind in (int, float):
            out[k] = kind(float(v.strip().rstrip("%").strip()))
        elif isinstance(v, float) and kind is int:
            out[k] = round(v)
        elif isinstance(v, str) and kind is bool:
            out[k] = v.strip().lower() in ("true", "yes", "1", "on")
    return out
