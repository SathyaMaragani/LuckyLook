"""Actions on files and apps: open, start, close, move, write, edit, run, create, send to the Recycle
Bin. Each asks permissions.CONFIRM first and checks the result where it can (a Failed outcome when it didn't happen)."""
import html
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import indexer
import permissions
import settings
import tools_local
import undo


PREVIEW_LINES = 30  # of a file write_file is about to save (or a change, or a command), shown with Allow/Deny
RUNS = {".exe", ".bat", ".cmd", ".ps1", ".py", ".pyw", ".vbs", ".js", ".msi", ".lnk", ".reg", ".com", ".scr"}


def open_item(path: str):
    """Open a file or folder with its usual app (a document, a picture, a folder in Explorer). Asks the user first."""
    if not os.path.exists(path):
        return "doesn't exist"
    if not permissions.CONFIRM(f"{'run' if Path(path).suffix.lower() in RUNS else 'open'} {path}"):
        return permissions.NO
    os.startfile(path)
    return "opened"


def open_app(name: str):
    """Start an installed app by its name in the Start menu (e.g. "Notepad", "Blender 5.2"). Asks the user first.
    If several apps match, it lists them instead: call again with the exact name."""
    apps = json.loads(tools_local.powershell("Get-StartApps | ConvertTo-Json -Compress") or "[]")  # Store apps too
    apps = [apps] if isinstance(apps, dict) else apps
    words = name.lower().split()
    hits = [a for a in apps if a["Name"].lower() == name.lower()] or \
        [a for a in apps if all(w in a["Name"].lower() for w in words)]
    if not hits:
        return f"no app called {name!r} in the Start menu"
    if len(hits) > 1:
        return "several apps match, which one? " + ", ".join(a["Name"] for a in hits[:15])
    if not permissions.CONFIRM(f"start {hits[0]['Name']}"):
        return permissions.NO
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + hits[0]["AppID"]])
    return f"started {hits[0]['Name']}"


def move_item(path: str, to: str):
    """Move or rename a file or folder. to: the new full path, or an existing folder to move it into.
    Never overwrites anything. Asks the user first."""
    if not os.path.exists(path):
        return "doesn't exist"
    dest = os.path.join(to, os.path.basename(path)) if os.path.isdir(to) else to
    if os.path.exists(dest):
        return f"{dest} already exists, so nothing was moved"
    if not permissions.CONFIRM(f"move {path} to {dest}"):
        return permissions.NO
    shutil.move(path, dest)
    if not os.path.exists(dest) or os.path.exists(path):  # checked, not assumed
        return permissions.Failed(f"tried to move it to {dest}, but it isn't there")
    undo.note("move", f"moved {path} to {dest}", path=os.path.abspath(path), to=os.path.abspath(dest))
    return f"moved to {dest}"


def recycle_item(path: str):
    """Delete a file or folder by sending it to the Recycle Bin, where it can be restored. Asks the user first."""
    if not os.path.exists(path):
        return "doesn't exist"
    if not permissions.CONFIRM(f"send {path} to the Recycle Bin"):
        return permissions.NO
    if to_recycle_bin(path):
        return permissions.Failed("couldn't delete it")
    undo.note("recycle", f"deleted {path}", path=os.path.abspath(path), deleted=time.time())
    return "sent to the Recycle Bin"


def to_recycle_bin(path):
    """True if it's still there afterwards."""
    kind = "Directory" if os.path.isdir(path) else "File"
    quoted = path.replace("'", "''")
    tools_local.powershell(f"Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::Delete{kind}"
               f"('{quoted}', 'OnlyErrorDialogs', 'SendToRecycleBin')")
    return os.path.exists(path)


def write_file(path: str, text: str):
    """Create a file with this text: code, notes, a list, anything (e.g. path D:\\Code\\hello.py, text: the whole program).
    A path ending .docx or .pdf makes a Word or PDF document: # headings, - bullets and **bold** in the text are formatted.
    .xlsx makes a spreadsheet from Markdown tables (| a | b |), a sheet per ## heading; numbers stay numbers and a cell
    may be a formula like =SUM(B2:B9). .pptx makes slides: # title slide, then a slide per ## heading, its lines as bullets.
    path: the full path; missing folders are created. If the file exists, the old one goes to the Recycle Bin first.
    Asks the user first, showing them the text."""
    if os.path.isdir(path):
        return f"{path} is a folder; give the full path of the file"
    old = os.path.exists(path)
    verb = "replace" if old else "create"
    if not permissions.CONFIRM(f"{verb} {path}{' (the old one goes to the Recycle Bin)' if old else ''} with:\n\n{shorten(text)}\n"):
        return permissions.NO
    if old and to_recycle_bin(path):
        return permissions.Failed("couldn't move the old file to the Recycle Bin, so nothing was written")
    deleted, made, kept = time.time(), undo.missing(os.path.dirname(path) or "."), {}
    if made:
        undo.note("folder", f"created the folder {made[-1]}", path=made[-1], made=made)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    try:
        return save_file(path, text, old, kept)
    finally:  # (also when writing failed halfway: the old file is in the Recycle Bin by now)
        if old or os.path.exists(path):
            undo.note("replace" if old else "create", f"{'replaced' if old else 'created'} {path}", path=os.path.abspath(path),
                      deleted=deleted, stamp=undo.stamp(path), **kept)


def save_file(path, text, old, kept):
    """write_file's own writing. kept: gets where a document's text was kept, and when its old one went to the bin."""
    text = text.replace("\r\n", "\n")  # Windows adds its own \r when writing
    text = text if text.endswith("\n") else text + "\n"
    maker = {".docx": document, ".pdf": document, ".xlsx": spreadsheet, ".pptx": slides}.get(Path(path).suffix.lower())
    if maker:
        out = maker(path, text, old)
        if not isinstance(out, permissions.Failed) and not str(out).startswith("error"):
            import workspace
            src = workspace.source_of(path)
            if workspace.keeps_source(path):
                kept["source"] = os.path.abspath(src)
                if src.exists() and not to_recycle_bin(str(src)):
                    kept["source_deleted"] = time.time()
            workspace.keep_source(path, text)  # (in LuckyLook's own folder: the editor edits this Markdown)
        return out
    Path(path).write_text(text, encoding="utf-8")
    if Path(path).read_text(encoding="utf-8") != text:
        return permissions.Failed(f"wrote {path}, but reading it back gave different text")
    return f"{'replaced' if old else 'created'} {path} ({len(text.splitlines())} lines)"


def blocks(text):
    """Markdown-ish text → [(kind, words)]: kind "h1".."h3", "li" or "p"; **bold** stays in the words."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"(#{1,3})\s+(.*)", s)
        if m:
            out.append((f"h{len(m[1])}", m[2]))
        elif re.match(r"[-*•]\s+", s):
            out.append(("li", re.sub(r"^[-*•]\s+", "", s)))
        else:
            out.append(("p", s))
    return out


def document(path, text, old):
    """Writes a .docx (python-docx) or .pdf (fpdf2: Segoe UI, with Nirmala UI for Indian scripts) and reads it back."""
    parts = blocks(text)
    plain = [re.sub(r"\*\*(.+?)\*\*", r"\1", w) for _, w in parts]
    if path.lower().endswith(".docx"):
        import docx
        d = docx.Document()
        for (kind, words) in parts:
            para = d.add_heading(level=int(kind[1])) if kind[0] == "h" else \
                d.add_paragraph(style="List Bullet" if kind == "li" else None)
            for i, bit in enumerate(re.split(r"\*\*(.+?)\*\*", words)):
                para.add_run(bit).bold = bool(i % 2) or None
        d.save(path)
        back = [p.text for p in docx.Document(path).paragraphs]
    else:
        from fpdf import FPDF
        from pypdf import PdfReader
        __import__("logging").getLogger("fontTools").setLevel(40)  # (its font-subsetting notes are noise)
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        pdf = FPDF()
        pdf.add_font("ui", "", str(fonts / "segoeui.ttf"))
        pdf.add_font("ui", "B", str(fonts / "segoeuib.ttf"))
        if (fonts / "Nirmala.ttc").exists():  # Segoe UI has no Indian scripts: Hindi, Telugu, Tamil… come from Nirmala UI
            pdf.add_font("ind", "", str(fonts / "Nirmala.ttc"), collection_font_number=0)
            pdf.add_font("ind", "B", str(fonts / "Nirmala.ttc"), collection_font_number=1)
            pdf.set_fallback_fonts(["ind"])
        pdf.set_text_shaping(True)  # (uharfbuzz: joins letters the way each script needs)
        pdf.add_page()
        for kind, words in parts:
            size = {"h1": 18, "h2": 15, "h3": 13}.get(kind, 11)
            pdf.set_font("ui", "B" if kind[0] == "h" else "", size)
            pdf.multi_cell(0, size * 0.55, ("•  " if kind == "li" else "") + words, markdown=True,
                           new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        pdf.output(path)
        back = [" ".join(PdfReader(path).pages[i].extract_text().split()) for i in range(len(PdfReader(path).pages))]
    found = " ".join(back)
    if plain and plain[0].split()[0] not in found:
        return permissions.Failed(f"wrote {path}, but reading it back didn't find its text")
    return f"{'replaced' if old else 'created'} {path} ({len(parts)} headings and paragraphs)"


FORMULA_FUNCS = {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "ROUND", "IF", "ABS", "SUMIF", "COUNTIF"}


class Text(str):
    """A cell that must stay text, even if it starts with "=" (written as a plain string: never run)."""


def cell(value):
    """A table cell's text → what goes in the sheet: a number, a safe formula, or text. A formula may only do
    arithmetic and FORMULA_FUNCS on this workbook's cells: no links to other files or the web (=WEBSERVICE,
    =HYPERLINK, [book.xlsx]A1, DDE "cmd|"), which a document read earlier could have slipped into the text."""
    v = re.sub(r"\*\*(.+?)\*\*", r"\1", value.strip())
    if v.startswith("="):
        bare = re.sub(r'"[^"]*"', "", v[1:])
        words = {w.upper() for w in re.findall(r"[A-Za-z_]+", re.sub(r"\$?[A-Za-z]{1,3}\$?\d+", "", bare))}
        safe = words <= FORMULA_FUNCS and re.fullmatch(r'[A-Za-z0-9_:+\-*/().,<>=$% "]*', v[1:])
        return v if safe else Text(v)
    num = v.replace(",", "")
    for kind in (int, float):
        try:
            return kind(num.lstrip("$₹€£").rstrip("%")) / (100 if num.endswith("%") else 1) if num else ""
        except ValueError:
            pass
    return Text(v) if v.startswith(("+", "-", "@")) else v


def spreadsheet(path, text, old):
    """Writes an .xlsx (openpyxl): each Markdown table a block of rows, on the sheet of the ## heading above it; other
    lines go in column A. Header rows bold, columns sized. Reads it back."""
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws, rows, header = wb.active, 0, True
    ws.title = "Sheet1"
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"#{1,3}\s+(.*)", s)
        if m:
            name = re.sub(r"[\\/*?:\[\]]", "", m[1])[:31] or "Sheet"
            if rows or ws.title != "Sheet1":
                ws = wb.create_sheet()
            ws.title, rows, header = name if name not in wb.sheetnames else f"{name[:28]} {len(wb.sheetnames)}", 0, True
            continue
        if not s:
            header = True
            continue
        if s.startswith("|"):
            cells = [c for c in s.strip("|").split("|")]
            if all(re.fullmatch(r"\s*:?-{2,}:?\s*", c) for c in cells):
                continue  # the |---|---| line
            values = [cell(c) for c in cells]
        else:
            values = [cell(s)]
        ws.append(values)
        for c, v in zip(ws[ws.max_row], values):
            if isinstance(v, Text):
                c.data_type = "s"
        rows += 1
        if header:
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
            header = False
    for sheet in wb.worksheets:
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(60, max(8, *(len(str(c.value or "")) + 2 for c in col)))
    wb.save(path)
    back = openpyxl.load_workbook(path)
    filled = sum(1 for sh in back.worksheets for row in sh.iter_rows() for c in row if c.value not in (None, ""))
    if not filled:
        return permissions.Failed(f"wrote {path}, but reading it back found no cells")
    return f"{'replaced' if old else 'created'} {path} ({len(back.sheetnames)} sheets, {filled} cells; formulas are worked out when it's opened in Excel)"


def slides(path, text, old):
    """Writes a .pptx (python-pptx): # line the title slide, each ## heading a slide with the lines under it as
    bullets. Reads it back."""
    from pptx import Presentation
    deck, slide, made = Presentation(), None, []
    for kind, words in blocks(text):
        words = re.sub(r"\*\*(.+?)\*\*", r"\1", words)
        if kind == "h1" and not made:
            slide = deck.slides.add_slide(deck.slide_layouts[0])
            slide.shapes.title.text = words
        elif kind[0] == "h" or slide is None:
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = words if kind[0] == "h" else ""
            if kind[0] != "h":
                slide.placeholders[1].text_frame.text = words
        else:
            body = slide.placeholders[1].text_frame if len(slide.placeholders) > 1 else None
            if body is None:  # the title slide: its subtitle
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                body = slide.placeholders[1].text_frame
            if body.text:
                body.add_paragraph().text = words
            else:
                body.text = words
        made.append(words)
    deck.save(path)
    back = Presentation(path)
    found = " ".join(sh.text_frame.text for s in back.slides for sh in s.shapes if sh.has_text_frame)
    if made and made[0].split()[0] not in found:
        return permissions.Failed(f"wrote {path}, but reading it back didn't find its text")
    return f"{'replaced' if old else 'created'} {path} ({len(back.slides)} slides)"


def shorten(text, prefix=""):
    lines = text.splitlines() or [""]
    more = len(lines) - PREVIEW_LINES
    return "\n".join(prefix + s for s in lines[:PREVIEW_LINES]) + (f"\n… {more} more lines" if more > 0 else "")


def edit_file(path: str, old: str, new: str):
    """Change part of a text file (code, settings, notes): replaces the exact text old with new. old must appear
    exactly once, so read_file first and copy it exactly, with a line or two around it. For a new file use write_file.
    The previous version goes to the Recycle Bin. Asks the user first, showing the change."""
    if not os.path.isfile(path):
        return "doesn't exist"
    raw = Path(path).read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
    if not old or text.count(old) != 1:
        return (f"the text to replace is in the file {text.count(old) if old else 0} times; it must be exactly once. "
                "read_file and copy it exactly, with more of the lines around it")
    if not permissions.CONFIRM(f"change {path} (the old version goes to the Recycle Bin):\n\n{shorten(old, '− ')}\n{shorten(new, '+ ')}\n"):
        return permissions.NO
    if to_recycle_bin(path):
        return permissions.Failed("couldn't move the old version to the Recycle Bin, so nothing was changed")
    deleted = time.time()
    try:
        with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="\r\n" if b"\r\n" in raw else "\n") as f:
            f.write(text.replace(old, new))
    finally:
        undo.note("replace", f"changed {path}", path=os.path.abspath(path), deleted=deleted, stamp=undo.stamp(path))
    if Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n") != text.replace(old, new):
        return permissions.Failed(f"changed {path}, but reading it back gave different text")
    return f"changed {path}"


def run_command(command: str):
    """Run a PowerShell command and get its output: run a script you wrote (python D:\\Code\\hello.py), convert or
    process files, work something out. Runs in the user's home folder and stops after 2 minutes.
    Asks the user first, showing the exact command."""
    low = os.path.normcase(command)
    if any(f in low or os.path.basename(f) in low for f in indexer.PRIVATE):
        return permissions.REFUSED
    if not permissions.CONFIRM(f"run this command:\n\n{shorten(command)}\n"):
        return permissions.NO
    try:
        r = tools_local.run_powershell(command, cwd=Path.home(), timeout=settings.RUN_SECONDS)
    except subprocess.TimeoutExpired:
        return permissions.Failed(f"still running after {settings.RUN_SECONDS} seconds, so it was stopped")
    err = r.stderr  # PowerShell sends its errors as XML when run like this: just their text
    if err.startswith("#< CLIXML"):
        err = html.unescape("".join(re.findall(r'<S S="Error">(.*?)</S>', err, re.S))).replace("_x000D__x000A_", "\n")
    out = "\n".join(s for s in (f"exit code {r.returncode}", r.stdout.strip(), err.strip()) if s)
    return permissions.Failed(out) if r.returncode else out


def processes(name=""):
    """[(image name, pid)] of running programs whose name contains name, LuckyLook itself left out."""
    me = {os.getpid(), os.getppid()}
    return [(n, pid) for n, pid, _ in tools_local.running() if name.lower() in n.lower() and pid not in me]


def close_app(name: str, force: bool = False):
    """Close a running app by name ("Chrome", "Word", "Spotify"). It closes the normal way, so it can still ask to save.
    force=True ends it at once and unsaved work is lost: only when the user says kill it, or it's frozen.
    If several programs match, it lists them: call again with the exact name. Asks the user first."""
    procs = processes(name)
    names = sorted({n for n, _ in procs}, key=str.lower)
    exact = [n for n in names if n.lower() in (name.lower(), name.lower() + ".exe")]
    if len(names) > 1 and len(exact) == 1:
        names, procs = exact, [p for p in procs if p[0] == exact[0]]
    if not procs:
        return f"nothing called {name!r} is running"
    if len(names) > 1:
        return "several programs match, which one? " + ", ".join(names[:20])
    if not permissions.CONFIRM(f"{'force-close' if force else 'close'} {names[0]}{'' if force else ' (it may ask you to save)'}"):
        return permissions.NO
    subprocess.run(["taskkill", *(["/f", "/t"] if force else []), *[a for _, p in procs for a in ("/pid", str(p))]],
                   capture_output=True, creationflags=settings.NO_WINDOW)
    time.sleep(3)
    left = {p for _, p in processes(names[0])} & {p for _, p in procs}
    if not left:
        return f"closed {names[0]}"
    return permissions.Failed(f"asked {names[0]} to close, but it's still running ({len(left)} of {len(procs)} processes): it may be "
            "asking to save, or have no window. force=True ends it, but only if the user says so")


def create_folder(path: str):
    """Create a new folder (and any missing folders above it). path: the full path, with the folder name exactly
    as the user said it, spaces and all ("Old Photos" on D: is D:\\Old Photos). Asks the user first."""
    if os.path.exists(path):
        return f"{path} already exists"
    if not permissions.CONFIRM(f"create the folder {path}"):
        return permissions.NO
    made = undo.missing(path)
    os.makedirs(path)
    if not os.path.isdir(path):
        return permissions.Failed(f"tried to create {path}, but it isn't there")
    undo.note("folder", f"created the folder {path}", path=os.path.abspath(path), made=made)
    return f"created {path}"
