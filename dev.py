"""Project context (v2.2) and the coding helper (v2.3): what a project is, where it stands, and its code.

Read-only except "test" (runs the project's tests: through run_command, so it asks Allow and stops after RUN_SECONDS).
git runs with no shell and no prompts (GIT_TERMINAL_PROMPT=0), never fetches, pushes, commits or changes a branch.
"""
import datetime
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import indexer
import memory
import settings
import tasks
import today

TESTS = [("pytest.ini", "python -m pytest -q"), ("pyproject.toml", "python -m pytest -q"), ("package.json", "npm test"),
         ("Cargo.toml", "cargo test"), ("go.mod", "go test ./..."), ("test_*.py", "python {name}")]
GIT_READ = {"status": ["status", "--short", "--branch"], "log": ["log", "--oneline", "-15", "--decorate"],
            "diff": ["diff", "--stat"], "branches": ["branch", "-a", "-vv"], "remotes": ["remote", "-v"]}


def git(path, *args):
    """git's output in this folder ("" when it isn't a repository or git isn't installed)."""
    try:
        out = subprocess.run(["git", "-C", path, "--no-pager", *args], capture_output=True, timeout=20,
                             creationflags=settings.NO_WINDOW, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else ""


def where(name_or_path):
    """A project's folder: its name in Today's projects, or a folder path. ("" with why, if neither.)"""
    path = today.project_path(name_or_path) or name_or_path.strip()
    if indexer.private(path):
        return "", "refused: that folder is off limits"
    if not os.path.isdir(path):
        return "", f"error: there's no project or folder called {name_or_path}"
    return path, ""


def recently_changed(path, days=7, n=10):
    """Files under path changed in the last days (from the file index: no walk)."""
    if not indexer.DB.exists():
        return []
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
    root = os.path.normcase(os.path.abspath(path)).rstrip("\\") + "\\"
    with closing(sqlite3.connect(indexer.DB, timeout=10)) as con:
        got = con.execute("select path, mtime from files where path >= ? and path < ? and mtime > ? order by mtime desc "
                          "limit ?", (root, root[:-1] + "]", since, n * 3)).fetchall()
    return [(p, t) for p, t in got if not indexer.private(p)][:n]


def project(name: str):
    """Everything about one of the user's projects (or any folder): where it is, its git branch and latest commits,
    uncommitted changes, files changed this week, its open to-dos, and what the user asked LuckyLook to remember about
    it. Use for "where was I on X", "status of X", "context for X"."""
    path, why = where(name)
    if why:
        return why
    out = [f"Project: {name} — {path}"]
    branch = git(path, "status", "--short", "--branch")
    if branch:
        lines = branch.splitlines()
        out.append(f"Git: {lines[0].lstrip('# ')}; {len(lines) - 1} uncommitted change(s)")
        out += ["  " + c for c in git(path, "log", "--oneline", "-5").splitlines()]
    files = recently_changed(path)
    if files:
        out.append("Changed this week:")
        out += [f"  {datetime.datetime.fromtimestamp(t):%d %b %H:%M}  {os.path.relpath(p, path)}" for p, t in files]
    todo = [t for t in tasks.open_tasks() if t["project"].lower() == name.lower()]
    if todo:
        out.append("Open to-dos:")
        out += [f"  - {t['title']}" + (f" (due {t['due']})" if t["due"] else "") for t in todo]
    if settings.MEMORY and settings.MEMORY_DB.exists():
        with closing(memory.connect()) as con:
            notes = con.execute("select content from memories where project = ? collate nocase and status = 'active' "
                                "order by id desc limit 8", (name,)).fetchall()
        if notes:
            out.append("Remembered:")
            out += [f"  - {n}" for (n,) in notes]
    return "\n".join(out)


def test_command(path):
    for marker, cmd in TESTS:
        hits = list(Path(path).glob(marker))
        if hits:
            return cmd.format(name=hits[0].name)
    return ""


def code(action: str, path: str, query: str = ""):
    """Look at a code project (a project name or folder). action: status, log, diff, branches, remotes (git, read-only),
    search (the code for query: git grep, or the file index outside git), show (one commit: query = its id),
    test (run the project's tests; asks first)."""
    path, why = where(path)
    if why:
        return why
    action = action.strip().lower()
    if action in GIT_READ:
        return git(path, *GIT_READ[action]) or f"{path} isn't a git repository (or git isn't installed)"
    if action == "show":
        if not re.fullmatch(r"[0-9a-fA-F]{4,40}|HEAD(~\d+)?", query.strip()):
            return "error: query must be a commit id (or HEAD, HEAD~1)"
        return git(path, "show", "--stat", "--format=%h %an %ad%n%s%n%b", query.strip()) or "no such commit"
    if action == "search":
        if not query.strip():
            return "error: search needs query"
        hits = git(path, "grep", "-n", "-I", "--untracked", "--max-count=3", "-F", "-e", query.strip())
        if hits or git(path, "rev-parse", "--git-dir"):
            return "\n".join(hits.splitlines()[:60]) or f"nothing in {path} says {query!r}"
        import tools_local
        return tools_local.search_content(f"{query}", 15)
    if action == "test":
        cmd = test_command(path)
        if not cmd:
            return "error: I can't tell how this project runs its tests (no pytest, npm, cargo or go project found)"
        import execution
        return str(execution.run_tool("run_command", {"command": "Set-Location -LiteralPath '" + path.replace("'", "''") + f"'; {cmd}"}))
    return "error: action is status, log, diff, branches, remotes, show, search or test"
