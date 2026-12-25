"""Running a tool the model asked for: the only path from the model's words to an action. Checks the
arguments and permissions, records every Allow card, and turns what happened into a typed Result."""
import audit
import indexer
import os
import permissions
import registry
import settings
import undo


# these note their own changes (undo.py), or change nothing worth undoing; every other act is noted as can't be undone
UNDOABLE = {"move_item", "recycle_item", "write_file", "edit_file", "create_folder", "undo", "open_item", "open_app", "open_website"}


class Result(str):
    """A tool's answer, as the model reads it, plus how it went (status):
    ok (it ran), allowed (an action ran after Allow), denied, refused (a private place), not done (an action stopped
    before asking, e.g. no such file), offline, error."""
    status = "ok"


def result(text, status):
    r = Result(text if len(text) <= settings.MAX_TOOL_CHARS else text[:settings.MAX_TOOL_CHARS] + "\n…[truncated]")
    r.status = status
    return r


def run_tool(name, args):
    """Runs one tool the model asked for and returns a Result. The only way the model's words become an action: a
    tool call with valid arguments, through these checks, and (for an act) the user's Allow inside the tool."""
    fn = registry.FUNCS.get(name)
    if not fn:
        return result(f"unknown tool {name}", "error")
    if registry.bad_args(fn, args):
        return result("error: " + registry.bad_args(fn, args), "error")
    if any(isinstance(v, str) and k not in ("text", "old", "new") and indexer.private(v) for k, v in args.items()):
        return result(permissions.REFUSED, "refused")  # every path argument (a file's text isn't one)
    places = [args.get("path")] + ([args.get("to")] if name == "move_item" else [])  # (send_message's "to" is a person)
    if permissions.RISK[name] == "act" and any(isinstance(p, str) and p and not os.path.isabs(p) for p in places):
        return result("error: give the full path (like D:\\Notes\\plan.md): a bare name would land in LuckyLook's own "
                      "folder", "error")
    if not settings.ONLINE and (permissions.RISK[name] == "online" or name == "open_website" and args.get("search")):  # a search sends words out
        return result(permissions.OFFLINE, "offline")
    asked, real_confirm = [], permissions.CONFIRM

    def confirm(text):  # every Allow card this tool shows, and the answer
        ok = bool(real_confirm(text))
        asked.append((text.partition("\n")[0].rstrip(":"), ok))
        return ok
    permissions.CONFIRM = confirm
    try:
        raw = fn(**registry.typed(fn, args))
        out = str(raw)
        if out.startswith("refused"):
            status = "refused"
        elif out == permissions.NO or asked and not all(ok for _, ok in asked):
            status = "denied"
        elif out.startswith("error"):
            status = "error"
        elif isinstance(raw, permissions.Failed):
            status = "failed"  # allowed, but it didn't happen
        elif permissions.RISK[name] == "act":
            status = "allowed" if asked else "not done"  # an action that never asked never acted
        else:
            status = "ok"
    except Exception as e:
        out, status = f"error: {e}", "error"
    finally:
        permissions.CONFIRM = real_confirm
    if status == "allowed" and name not in UNDOABLE:
        undo.note("other", (asked[0][0] if asked else name.replace("_", " "))[:100])
    if permissions.RISK[name] in ("act", "local") or asked:  # (a browser click asks inside an "online" tool)
        audit.audit(name, status, asked)
    return result(out, status)
