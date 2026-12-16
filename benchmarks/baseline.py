"""LuckyLook's performance baseline: run it before and after a change, compare the two JSON files.

    .venv\\Scripts\\python benchmarks\\baseline.py [--walk] [--tests] [--model] [--popup] [--commands]

Read-only: it changes nothing in the index or settings. It records timings and counts only, never paths or file
names, so the results are safe to share. Start LuckyLook (and Ollama, for --model) first.
  always   hardware, LuckyLook's process tree memory and idle CPU (60 s), find_files latency
  --walk   drive-walk throughput (a minute or more: it lists every fixed drive)
  --tests  how long the self-check takes
  --model  time to the first word, and to the whole answer, for one fixed question (cold, then warm)
  --popup  how fast the popup opens (it opens and closes once on your screen)
  --commands  plain commands answered by router.py vs. by the model, with the model unloaded (cold) and loaded
           (warm). Reminders and audit lines go to a temporary folder; any Allow card is answered Deny
"""
import ctypes
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import agent  # noqa: E402
import settings  # noqa: E402
import tools_local  # noqa: E402
import indexer  # noqa: E402

SEARCHES = [dict(name="resume"), dict(name="invoice", ext="pdf"), dict(name="zzqxnotathing"),
            dict(ext="docx", sort="largest"), dict(name="python script", modified_within_days=30)]
u32 = ctypes.windll.user32


def processes():
    """{pid: (name, parent pid, private bytes, cpu seconds)} for every process."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine,"
                          "PrivatePageCount,KernelModeTime,UserModeTime | ConvertTo-Json -Compress"],
                         capture_output=True, text=True, timeout=60).stdout
    return {p["ProcessId"]: p for p in json.loads(out)}


def tree():
    """LuckyLook's own processes: lucky.py and everything started under it (its WebView2 windows)."""
    ps = processes()
    roots = {pid for pid, p in ps.items() if "lucky.py" in (p.get("CommandLine") or "") and "python" in p["Name"].lower()}
    mine, grew = set(roots), True
    while grew:
        more = {pid for pid, p in ps.items() if p["ParentProcessId"] in mine} - mine
        mine |= more
        grew = bool(more)
    return {pid: ps[pid] for pid in mine}


def cpu(p):
    return ((p["KernelModeTime"] or 0) + (p["UserModeTime"] or 0)) / 1e7  # 100 ns units


def memory_and_cpu(seconds=60):
    t = tree()
    if not t:
        return {"running": False}
    start = {pid: cpu(p) for pid, p in t.items()}
    time.sleep(seconds)
    after = tree()
    used = sum(cpu(after[pid]) - start[pid] for pid in start if pid in after)
    by = lambda match: round(sum(p["PrivatePageCount"] for p in after.values() if match(p["Name"].lower())) / 2**20)
    return {"running": True, "processes": len(after),
            "private_mb_python": by(lambda n: "python" in n), "private_mb_webview2": by(lambda n: "webview" in n),
            "private_mb_total": by(lambda n: True), "idle_cpu_pct_of_one_core": round(100 * used / seconds, 2)}


def ms(f, runs=5):
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        f()
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    return {"p50_ms": round(statistics.median(times), 1), "p95_ms": round(times[-1], 1)}  # ponytail: 5 runs, max as p95


def searches():
    return {json.dumps(q, sort_keys=True): ms(lambda q=q: tools_local.find_files(**q)) for q in SEARCHES}


def walk():
    out = {}
    for i, root in enumerate(indexer.ROOTS):
        t, n = time.perf_counter(), 0
        for _ in indexer.walk(root):
            n += 1
        s = time.perf_counter() - t
        out[f"drive{i}"] = {"entries": n, "seconds": round(s, 1), "us_per_entry": round(s / max(n, 1) * 1e6, 1)}
    return out


def tests():
    t = time.perf_counter()
    r = subprocess.run([sys.executable, str(HERE / "test_lucky.py")], capture_output=True, text=True, cwd=HERE,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return {"seconds": round(time.perf_counter() - t, 1), "passed": r.stdout.strip().endswith("ok")}


def model():
    q = "What is 7 times 6? Answer with just the number."
    out = {}
    for run in ("cold", "warm"):
        t, first = time.perf_counter(), []
        agent.ask(q, on_text=lambda s: first or first.append(time.perf_counter()))
        out[run] = {"first_word_s": round(first[0] - t, 2) if first else None, "total_s": round(time.perf_counter() - t, 2)}
    out["model"] = settings.MODEL
    return out


COMMANDS = ["how much disk space", "what are my pc specs", "find files named resume", "set a timer for 10 minutes"]


def unload_model():
    body = json.dumps({"model": settings.MODEL, "keep_alive": 0}).encode()
    urllib.request.urlopen(urllib.request.Request(settings.OLLAMA.replace("/api/chat", "/api/generate"), body,
                                                  {"Content-Type": "application/json"}), timeout=60).read()
    time.sleep(2)


def commands():
    """Seconds per plain command: routed, and through the model (cold = right after unloading it, warm = loaded)."""
    tmp = Path(tempfile.mkdtemp())
    settings.REMINDERS, settings.AUDIT = tmp / "reminders.json", tmp / "audit.jsonl"
    deny = dict(on_text=lambda s: None, on_confirm=lambda text: False)

    def timed(q, route):
        settings.ROUTE = route
        t = time.perf_counter()
        agent.ask(q, **deny)
        return round(time.perf_counter() - t, 3)
    out = {}
    for i, q in enumerate(COMMANDS):
        unload_model()
        row = {"routed_model_unloaded_s": timed(q, True), "model_cold_s": timed(q, False),
               "model_warm_s": timed(q, False), "routed_model_loaded_s": timed(q, True)}
        out[f"command{i + 1}"] = row
    settings.ROUTE = True
    return out


def popup():
    """Posts LuckyLook's own "open the popup" message, times until the popup is visible, then closes it."""
    tray = u32.FindWindowW("LuckyLookTray", None)
    if not tray:
        return {"running": False}
    toggle = u32.RegisterWindowMessageW("LuckyLookToggle")
    win = u32.FindWindowW(None, "LuckyLook")
    times = []
    for _ in range(3):
        if win and u32.IsWindowVisible(win):
            u32.PostMessageW(tray, toggle, 0, 0)
            time.sleep(1)
        t = time.perf_counter()
        u32.PostMessageW(tray, toggle, 0, 0)
        while time.perf_counter() - t < 5:
            win = u32.FindWindowW(None, "LuckyLook")
            if win and u32.IsWindowVisible(win):
                break
            time.sleep(0.002)
        times.append((time.perf_counter() - t) * 1000)
        time.sleep(0.5)
        u32.PostMessageW(tray, toggle, 0, 0)  # close it again
        time.sleep(1)
    return {"open_ms": [round(x) for x in times]}


def main():
    flags = set(sys.argv[1:])
    vram, ram = settings.specs()
    result = {"when": time.strftime("%Y-%m-%d %H:%M"), "git": subprocess.run(["git", "rev-parse", "--short", "HEAD"],
              capture_output=True, text=True, cwd=HERE).stdout.strip(),
              "hardware": {"cpu": platform.processor(), "cores": os.cpu_count(), "ram_gb": round(ram, 1),
                           "vram_gb": round(vram, 1), "windows": platform.version()},
              "index": dict(zip(("files", "folders"), indexer.connect().execute(
                  "select (select count(*) from files), (select count(*) from folders)").fetchone())),
              "find_files": searches(), "process_tree": memory_and_cpu()}
    if "--popup" in flags:
        result["popup"] = popup()
    if "--walk" in flags:
        result["walk"] = walk()
    if "--model" in flags:
        result["model"] = model()
    if "--commands" in flags:
        result["commands"] = commands()
    if "--tests" in flags:
        result["self_check"] = tests()
    out = HERE / "benchmarks" / "results" / f"{time.strftime('%Y%m%d-%H%M')}-{result['git']}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    print(f"\nsaved {out.relative_to(HERE)}")


if __name__ == "__main__":
    main()
