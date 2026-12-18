"""Tools that only look at this PC: the index, files, folders, system facts, the screen, images, the
clipboard and browser history. PowerShell helpers too."""
import base64
import ctypes
import datetime
import glob
import json
import os
import re
import shutil
import sqlite3
import string
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import winreg
from contextlib import closing
from pathlib import Path

import indexer
import modes
import settings


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def when(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_content(query: str, limit: int = 10):
    """Full-text search INSIDE documents, PDFs, Word, PowerPoint, Excel, notes, code and zips (the file names in them)
    on this PC, and in descriptions of pictures (photos, screenshots, scans). Returns best matching files with snippets."""
    words = re.findall(r"\w+", query)
    if not words:
        return "empty query"
    match = " OR ".join(f'"{w}"' for w in words)
    with closing(indexer.connect()) as con:
        rows = con.execute(
            "select f.path, f.mtime, snippet(content, 1, '«', '»', '…', 16) from content "
            "join files f on f.id = content.rowid where content match ? "
            "order by bm25(content, 5.0, 1.0) limit ?", (match, int(limit))).fetchall()
    return "\n".join(f"{p} (modified {when(m)})\n  {s}" for p, m, s in rows) or "no matches"


MEANING = {"count": -1}  # all document vectors as one matrix, reloaded when the index has more or fewer


def search_meaning(query: str, limit: int = 10):
    """Find documents (PDF, Word, PowerPoint, notes, text) and pictures by what they're about, when the exact words
    aren't known: "bill from the plumber" finds invoices, "trip ideas" finds travel notes, "my dog at the beach" finds
    photos. Use with search_content."""
    import numpy as np  # only needed here
    with closing(indexer.connect()) as con:
        count = con.execute("select count(*) from vectors where length(vec) > 0").fetchone()[0]
        if not count:
            return "no documents understood by meaning yet (it builds in the background); use search_content"
        if count != MEANING["count"]:
            rows = con.execute("select id, vec from vectors where length(vec) > 0").fetchall()
            MEANING.update(count=count, ids=[i for i, _ in rows],
                           matrix=np.frombuffer(b"".join(v for _, v in rows), dtype=np.float32).reshape(len(rows), -1))
        q = np.array(indexer.embed([f"search_query: {query}"])[0], dtype=np.float32)  # nomic's prefix for queries
        best = np.argsort(MEANING["matrix"] @ q)[::-1][:int(limit)]
        out = []
        for i in best:
            row = con.execute("select f.path, f.mtime, substr(c.body, 1, 160) from files f join content c "
                              "on c.rowid = f.id where f.id = ?", (MEANING["ids"][i],)).fetchone()
            if row:
                out.append(f"{row[0]} (modified {when(row[1])})\n  {' '.join(row[2].split())}…")
    return "\n".join(out) or "no matches"


def find_files(name: str = "", ext: str = "", under: str = "", min_size_mb: float = 0,
               modified_within_days: float = 0, sort: str = "recent", limit: int = 20):
    """Find files anywhere on the PC. name: words that must appear in the file's name or folder path.
    ext: extension(s) like "pdf,docx". under: only inside this folder. sort: "recent", "largest" or "name".
    Also reports the total count and size of all matches."""
    where, args, fast = ["1=1"], [], []
    for word in re.split(r"[\s_\-]+", name):
        if not word:
            continue
        where.append("path like ? escape '\\'")
        args.append(f"%{like(word)}%")
        fast.append(word)
    exts = ["." + e.lstrip(".") for e in re.split(r"[,\s]+", ext.lower()) if e]
    if exts:
        where.append(f"ext in ({','.join('?' * len(exts))})")
        args += exts
    if under:
        where.append("path like ? escape '\\'")
        args.append(like(under.rstrip("\\/") + "\\") + "%")
        fast.append(under.rstrip("\\/") + "\\")
    # the trigram index (indexer.migrate_paths) narrows it to paths holding every word of 3+ letters; the LIKEs above
    # still decide, so the results are exactly what a full scan gives
    terms = [f'"{t.replace(chr(34), chr(34) * 2)}"' for t in fast if len(t) >= 3]
    if float(min_size_mb):
        where.append("size >= ?")
        args.append(float(min_size_mb) * 1024 * 1024)
    if float(modified_within_days):
        where.append("mtime >= ?")
        args.append(time.time() - float(modified_within_days) * 86400)
    order = {"largest": "size desc", "name": "name"}.get(sort, "mtime desc")
    with closing(indexer.connect()) as con:
        if terms and con.execute("pragma user_version").fetchone()[0] >= 2:  # (built in the background on first run)
            where.insert(0, "id in (select rowid from paths where paths match ?)")
            args.insert(0, " AND ".join(terms))
        w = " and ".join(where)
        count, total = con.execute(f"select count(*), sum(size) from files where {w}", args).fetchone()
        rows = con.execute(f"select path, size, mtime from files where {w} order by {order} limit ?",
                           args + [int(limit)]).fetchall()
    head = f"{count:,} matching files, {human(total or 0)} total. Showing {len(rows)}:"
    return "\n".join([head] + [f"{p}  {human(s)}  {when(m)}" for p, s, m in rows])


def find_folders(name: str, under: str = "", limit: int = 20):
    """Find folders anywhere on the PC whose folder name contains these words (e.g. "proj" finds "MyProjects").
    Results closest to the drive root come first. Use list_dir on a result to see what's inside."""
    where, args = [], []
    for word in name.split():
        where.append("name like ? escape '\\'")
        args.append(f"%{like(word)}%")
    if under:
        where.append("path like ? escape '\\'")
        args.append(like(under.rstrip("\\/") + "\\") + "%")
    if not where:
        return "give a folder name"
    with closing(indexer.connect()) as con:
        rows = con.execute(f"select path from folders where {' and '.join(where)} "
                           "order by length(path) - length(replace(path, '\\', '')), path limit ?",
                           args + [int(limit)]).fetchall()
    return "\n".join(p for (p,) in rows) or "no matching folders (the index may not have reached it yet)"


def read_file(path: str):
    """Read the text of one file (document, PDF, Word, code, notes). Long files are cut off."""
    p = Path(path)
    if not p.is_file():
        return "not a file"
    if indexer.SECRET.match(p.name):
        return "refused: looks like a secrets file"
    if p.suffix.lower() not in indexer.DOC_EXT:
        with open(p, "rb") as f:
            if b"\x00" in f.read(4096):
                return "binary file, can't read as text"
    text = indexer.extract(str(p), settings.MAX_READ)
    return text + ("\n…[truncated]" if len(text) >= settings.MAX_READ else "")


def list_dir(path: str):
    """List what's inside a folder."""
    with os.scandir(path) as it:  # skip hidden/system entries like desktop.ini
        entries = sorted((e for e in it if not e.stat(follow_symlinks=False).st_file_attributes & 0x6),
                         key=lambda e: (not e.is_dir(), e.name.lower()))
    lines = [e.name + "\\" if e.is_dir() else f"{e.name}  {human(e.stat().st_size)}" for e in entries[:300]]
    return "\n".join(lines) + (f"\n…and {len(entries) - 300} more" if len(entries) > 300 else "") or "empty folder"


class _Name(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_void_p)]


class _Proc(ctypes.Structure):  # the start of SYSTEM_PROCESS_INFORMATION (64-bit)
    _fields_ = [("next", ctypes.c_ulong), ("threads", ctypes.c_ulong), ("private_ws", ctypes.c_longlong),
                ("hard_faults", ctypes.c_ulong), ("threads_peak", ctypes.c_ulong), ("cycles", ctypes.c_ulonglong),
                ("created", ctypes.c_longlong), ("user", ctypes.c_longlong), ("kernel", ctypes.c_longlong),
                ("name", _Name), ("priority", ctypes.c_long), ("pid", ctypes.c_void_p), ("parent", ctypes.c_void_p),
                ("handles", ctypes.c_ulong), ("session", ctypes.c_ulong), ("key", ctypes.c_void_p),
                ("peak_virtual", ctypes.c_size_t), ("virtual", ctypes.c_size_t), ("faults", ctypes.c_ulong),
                ("peak_ws", ctypes.c_size_t), ("ws", ctypes.c_size_t)]


def running():
    """[(image name, pid, working set bytes)] of every process, straight from Windows (what tasklist shows, in ~8 ms
    instead of ~450: v1.9 measured both, same processes and memory)."""
    size = 1 << 20
    while True:
        buf, need = ctypes.create_string_buffer(size), ctypes.c_ulong()
        status = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF
        if status != 0xC0000004:  # (not "the buffer is too small": done, or a real error)
            break
        size = max(size * 2, need.value + 65536)
    if status:
        raise OSError(f"couldn't list the running programs ({status:#x})")
    out, at = [], ctypes.addressof(buf)
    while True:
        p = _Proc.from_address(at)
        pid = p.pid or 0
        name = ctypes.wstring_at(p.name.Buffer, p.name.Length // 2) if p.name.Buffer else "System Idle Process" if not pid else ""
        out.append((name, pid, p.ws))
        if not p.next:
            return out
        at += p.next


def system_info(kind: str):
    """kind: "disk" (free space per drive), "apps" (installed programs), "processes" (running programs by memory),
    "machine" (Windows version, CPU, GPU, RAM, battery, uptime), "crashes" (blue screens, sudden shutdowns, app
    crashes and hangs in the last 14 days: "why did my PC crash"), "startup" (apps that start with Windows)."""
    if kind == "crashes":
        lines = '-EA SilentlyContinue | ForEach-Object { "{0:yyyy-MM-dd HH:mm}  {1}" -f $_.TimeCreated, ($_.Message -split "\\r?\\n")[0] }'
        since = "StartTime=(Get-Date).AddDays(-14)"
        return powershell(f"'Shutdowns and blue screens:'; Get-WinEvent -FilterHashtable @{{LogName='System'; Id=41,6008,1001; {since}}} "
                          f"-MaxEvents 20 {lines}; ''; 'App crashes and hangs:'; Get-WinEvent -FilterHashtable "
                          f"@{{LogName='Application'; Id=1000,1002; {since}}} -MaxEvents 30 {lines}")
    if kind == "startup":
        return powershell('Get-CimInstance Win32_StartupCommand | ForEach-Object { "$($_.Name)  ($($_.Location))" }')
    if kind == "disk":
        out = []
        for d in (f"{c}:\\" for c in string.ascii_uppercase):
            try:
                u = shutil.disk_usage(d)
                out.append(f"{d}  {human(u.free)} free of {human(u.total)}")
            except OSError:
                pass
        return "\n".join(out)
    if kind == "apps":
        return "\n".join(installed_apps())
    if kind == "processes":
        agg = {}
        for name, _, ws in running():
            count, size = agg.get(name, (0, 0))
            agg[name] = (count + 1, size + ws)
        top = sorted(agg.items(), key=lambda kv: -kv[1][1])[:40]
        return "\n".join(f"{name} x{c}  {human(size)}" for name, (c, size) in top)
    if kind == "machine":
        return powershell("Get-CimInstance Win32_OperatingSystem | fl Caption,Version,LastBootUpTime,"
                          "TotalVisibleMemorySize,FreePhysicalMemory; Get-CimInstance Win32_Processor | fl Name;"
                          "Get-CimInstance Win32_VideoController | fl Name; "
                          "Get-CimInstance Win32_Battery | fl EstimatedChargeRemaining")
    return 'kind must be "disk", "apps", "processes", "machine", "crashes" or "startup"'


def recent_files(limit: int = 30):
    """Files and folders the user opened recently (Windows' Recent list), newest first, with when they were opened.
    Use for "what was I working on" or "that file I had open yesterday"."""
    return powershell(
        "$sh = New-Object -ComObject WScript.Shell; Get-ChildItem $env:APPDATA\\Microsoft\\Windows\\Recent\\*.lnk | "
        "Sort-Object LastWriteTime -Descending | Select-Object -First " + str(int(limit)) + " | ForEach-Object { "
        "$t = $sh.CreateShortcut($_.FullName).TargetPath; if ($t) { '{0:yyyy-MM-dd HH:mm}  {1}' -f $_.LastWriteTime, $t } }"
    ) or "nothing in the Recent list"


def look_at_image(path: str, question: str = ""):
    """Look at an image (photo, screenshot, scan) and describe it or read the text in it.
    question: what to find out about it (default: describe it, including any text)."""
    p = Path(path)
    if p.suffix.lower() not in settings.IMAGE_EXT:
        return "can only look at png and jpg images"
    msg = {"role": "user", "content": question or "Describe this image in detail, including any text in it.",
           "images": [base64.b64encode(p.read_bytes()).decode()]}
    # same model and num_ctx as the chat, so Ollama doesn't swap or reload anything
    body = json.dumps({"model": settings.MODEL, "messages": [msg], "stream": False, "think": False,
                       "options": {"num_ctx": settings.NUM_CTX}, **modes.keep_alive()}).encode()
    req = urllib.request.Request(settings.OLLAMA, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)["message"]["content"]


def look_at_screen(question: str = "", region: str = ""):
    """See what's on the user's screen right now, for "what does this error mean", "what am I looking at", etc.
    LuckyLook's own popup doesn't show up in it. question: what to find out. region: "" (whole screen), "window" (just
    the window the user was in), or left, right, top, bottom (that half of the screen)."""
    question = question or "Describe what's on this screen, including any text, errors or dialogs."
    region = region.strip().lower()
    if region == "window":
        import pc_events
        if pc_events.in_front() in ("", "a private window"):
            return "error: I can't tell which window you mean (or it's a private one): say what to look at"
        return look_at_window(pc_events.LAST["hwnd"], question)
    if region and region not in ("left", "right", "top", "bottom"):
        return "error: region is window, left, right, top or bottom"
    return look_at_window(None, question, region)


def look_at_window(hwnd, question, half=""):
    """Asks the model about one window (hwnd: just that window's own picture, even if other windows cover it), or
    the whole screen (None: private windows are blacked out)."""
    png = Path(tempfile.gettempdir()) / "luckylook_screen.png"
    dpi = ('Add-Type -Name Dpi -Namespace W -MemberDefinition \'[DllImport("user32.dll")] public static extern '
           "bool SetProcessDPIAware(); [DllImport(\"user32.dll\")] public static extern bool PrintWindow(IntPtr h, "
           "IntPtr dc, uint flags);'; [W.Dpi]::SetProcessDPIAware() | Out-Null; "  # else it grabs a scaled-down corner
           "Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes; ")
    if hwnd:  # PrintWindow: the window draws itself, so whatever is on top of it on screen doesn't get in
        powershell(dpi + f"$r = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]{hwnd}).Current.BoundingRectangle; "
                   "$i = New-Object Drawing.Bitmap ([int]$r.Width), ([int]$r.Height); $g = [Drawing.Graphics]::FromImage($i); "
                   f"$dc = $g.GetHdc(); [W.Dpi]::PrintWindow([IntPtr]{hwnd}, $dc, 2) | Out-Null; $g.ReleaseHdc($dc); "
                   f"$i.Save('{png}')")  # 2: PW_RENDERFULLCONTENT, so apps drawn by the graphics card come out too
    else:
        pats = ",".join("'" + p.replace("'", "''") + "'" for p in settings.PRIVATE_WINDOWS)  # as a PowerShell list
        powershell(dpi + "$b = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $i = New-Object Drawing.Bitmap $b.Width, $b.Height; "
                   "$g = [Drawing.Graphics]::FromImage($i); $g.CopyFromScreen($b.Location, [Drawing.Point]::Empty, $b.Size); "
                   "$all = [Windows.Automation.AutomationElement]::RootElement.FindAll('Children', "
                   "[Windows.Automation.Condition]::TrueCondition); foreach ($w in $all) { "
                   f"$n = $w.Current.Name; if (@({pats}) | Where-Object {{ $n -like $_ }}) {{ "
                   "$r = $w.Current.BoundingRectangle; if (-not $r.IsEmpty) { "
                   "$g.FillRectangle([Drawing.Brushes]::Black, [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height) } } }; "
                   f"$i.Save('{png}')")
    try:
        if half:  # (v2.5: one half of the screen, cut from the picture whose private windows are already blacked out)
            from PIL import Image
            with Image.open(png) as im:
                w, h = im.size
                box = {"left": (0, 0, w // 2, h), "right": (w // 2, 0, w, h), "top": (0, 0, w, h // 2),
                       "bottom": (0, h // 2, w, h)}[half]
                im.crop(box).save(png)
        return look_at_image(str(png), question)
    finally:
        png.unlink(missing_ok=True)  # screenshots can show private things: don't leave one lying around


def clipboard(question: str = ""):
    """What the user has copied: text, copied files, or an image such as a Win+Shift+S snip (which it then looks at).
    Use for "what I copied" or "this snip". question: what to find out about a copied image."""
    png = Path(tempfile.gettempdir()) / "luckylook_clip.png"
    png.unlink(missing_ok=True)
    out = powershell("Add-Type -AssemblyName System.Drawing; $t = Get-Clipboard -Raw; if ($t) { $t } else { "
                     "$f = Get-Clipboard -Format FileDropList; if ($f) { $f.FullName } else { "
                     f"$i = Get-Clipboard -Format Image; if ($i) {{ $i.Save('{png}', [Drawing.Imaging.ImageFormat]::Png) }} }} }}")
    if not png.exists():
        return out[:settings.MAX_READ] or "nothing copied"
    try:
        return look_at_image(str(png), question)
    finally:
        png.unlink()


def browser_history(search: str = "", day: str = "", limit: int = 30):
    """Web pages the user visited in Edge or Chrome (about the last 3 months), newest first, with when.
    search: words in the page title or web address. day: only that date, like 2026-11-09."""
    where, args = ["u.hidden = 0"], []
    if day:
        start = datetime.datetime.fromisoformat(day[:10]).timestamp()  # local midnight
        where.append("v.visit_time between ? and ?")
        args += [(t + 11644473600) * 1e6 for t in (start, start + 86400)]  # browsers count µs from 1601
    for word in search.split():
        where.append("(u.title like ? escape '\\' or u.url like ? escape '\\')")
        args += [f"%{like(word)}%"] * 2
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, db in enumerate(p for g in settings.HISTORY for p in glob.glob(g) if not indexer.private(p)):
            copy = os.path.join(tmp, str(i))  # the browser keeps its own file busy while it runs, so read a copy
            shutil.copyfile(db, copy)
            if os.path.exists(db + "-journal"):
                shutil.copyfile(db + "-journal", copy + "-journal")  # lets SQLite undo a half-written change
            with closing(sqlite3.connect(copy)) as con:  # every visit, so a page seen again today still counts for yesterday
                rows += con.execute("select max(v.visit_time) t, u.title, u.url from visits v join urls u on u.id = v.url "
                                    f"where {' and '.join(where)} group by u.id order by t desc limit ?",
                                    args + [int(limit)]).fetchall()
    rows.sort(reverse=True)
    return "\n".join(f"{when(t / 1e6 - 11644473600)}  {(title or '')[:90]}  {url[:120]}"
                     for t, title, url in rows[:int(limit)]) or "nothing found"


def powershell(cmd):
    return run_powershell(cmd).stdout.strip()


def run_powershell(cmd, **kw):
    # keep non-English file names intact; no progress bars in the output
    cmd = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $ProgressPreference = 'SilentlyContinue'; " + cmd
    # encoded, so quotes inside cmd reach PowerShell untouched
    return subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", base64.b64encode(cmd.encode("utf-16-le")).decode()],
                          capture_output=True, encoding="utf-8", errors="replace", creationflags=settings.NO_WINDOW, **kw)


def installed_apps():
    names = set()
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive, view in [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)]:
        try:
            key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                        name = winreg.QueryValueEx(sub, "DisplayName")[0]
                        try:
                            name += " " + winreg.QueryValueEx(sub, "DisplayVersion")[0]
                        except OSError:
                            pass
                        names.add(name.strip())
                except OSError:
                    pass
    return sorted(names, key=str.lower)
