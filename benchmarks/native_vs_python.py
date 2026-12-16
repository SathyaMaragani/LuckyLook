"""The native helper (lucky-core) against Python doing the same with the same Windows calls (v1.8 Rust evaluation).

    .venv\\Scripts\\python benchmarks\\native_vs_python.py

Changes nothing on the PC: the volume is only read; file churn happens in a temporary folder. Prints timings,
counts and memory only (no paths), and saves them in benchmarks/results/.
"""
import ctypes
import json
import os
import statistics
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import desktop  # noqa: E402
import native  # noqa: E402
import settings  # noqa: E402
import tools_actions  # noqa: E402

k32 = ctypes.windll.kernel32


def ms(f, runs=20):
    f()  # warm
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        f()
        times.append((time.perf_counter() - t) * 1000)
    return {"p50_ms": round(statistics.median(times), 2), "p95_ms": round(sorted(times)[int(runs * 0.95) - 1], 2)}


# ---- Python, the same Windows calls as the helper ----

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD),
                ("base_pri", ctypes.c_long), ("flags", wintypes.DWORD), ("exe", ctypes.c_wchar * 260)]


def py_processes():
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    e = PROCESSENTRY32W(size=ctypes.sizeof(PROCESSENTRY32W))
    out, ok = [], k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
    while ok:
        out.append((e.pid, e.parent, e.exe))
        ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
    k32.CloseHandle(ctypes.c_void_p(snap))
    return out


def py_stats():
    i, kk, u = (wintypes.FILETIME() for _ in range(3))
    k32.GetSystemTimes(ctypes.byref(i), ctypes.byref(kk), ctypes.byref(u))
    m = settings.MEMORYSTATUSEX(ctypes.sizeof(settings.MEMORYSTATUSEX))
    k32.GlobalMemoryStatusEx(ctypes.byref(m))
    p = (ctypes.c_byte * 12)()
    k32.GetSystemPowerStatus(ctypes.byref(p))
    return m.load, p[0], p[2]


def py_volume():
    v = desktop.speakers()
    try:
        level, muted = ctypes.c_float(), ctypes.c_int()
        desktop.com(v, 9, ctypes.byref(level))
        desktop.com(v, 15, ctypes.byref(muted))
        return round(level.value * 100), bool(muted.value)
    finally:
        desktop.com(v, 2)


def cpu_seconds(pid):
    """CPU time (user + kernel) a process has used so far."""
    h = k32.OpenProcess(0x1000, 0, pid)
    c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
    k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut))
    k32.CloseHandle(h)
    t = lambda f: ((f.dwHighDateTime << 32) | f.dwLowDateTime) / 1e7
    return t(kt) + t(ut)


def tree(pid):
    """pid and all its descendants (the venv's python.exe is a launcher: the real interpreter is its child)."""
    procs, ids = py_processes(), [pid]
    for p, parent, _ in procs * 3:
        if parent in ids and p not in ids:
            ids.append(p)
    return ids


def private_mb(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).PrivateMemorySize64"],
                         capture_output=True, text=True).stdout.strip()
    return round(int(out) / 2**20, 1) if out.isdigit() else None


# ---- file watching: each side in its own process, so its CPU can be measured alone ----

PY_WATCHER = textwrap.dedent("""
    import sys, time; sys.path.insert(0, sys.argv[1]); import indexer
    indexer.live = lambda p: True  # count everything, like the helper (the rules come after, in both)
    w = indexer.Watcher([sys.argv[2]]); seen, dropped = set(), False
    while True:
        line = sys.stdin.readline()
        got = w.take()
        if got is None: dropped = True
        else: seen |= got
        if line.strip() == "report": print(len(seen), dropped, flush=True); seen.clear(); dropped = False
""")
RUST_CLIENT = textwrap.dedent("""
    import sys, threading; sys.path.insert(0, sys.argv[1]); import native, settings, indexer
    indexer.PRIVATE = []  # count everything, like the Python side
    seen, dropped = set(), [False]
    def ev(e):
        if e["event"] == "changed": seen.update(e["paths"])
        elif e["event"] == "dropped": dropped[0] = True
    c = native.Core(ev); c.call("watch", sys.argv[2])
    print(c.proc.pid, flush=True)
    for line in sys.stdin:
        if line.strip() == "report": print(len(seen), dropped[0], flush=True); seen.clear(); dropped[0] = False
""")


def churn(folder, n):
    """n files created, renamed and deleted (3n changes), plus a Unicode name and a subfolder."""
    sub = Path(folder, "sub ü 日本")
    sub.mkdir(exist_ok=True)
    for i in range(n):
        p = Path(sub if i % 2 else folder, f"f{i}.txt")
        p.write_text("x")
        p.rename(p.with_suffix(".tmp"))
        p.with_suffix(".tmp").unlink()


def watchers(seconds_idle=60, n=20000):
    folder = tempfile.mkdtemp()
    py = subprocess.Popen([sys.executable, "-c", PY_WATCHER, str(HERE), folder], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True)
    rs = subprocess.Popen([sys.executable, "-c", RUST_CLIENT, str(HERE), folder], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True)
    core_pid = int(rs.stdout.readline())
    time.sleep(3)  # both ready
    pids = {"python": tree(py.pid), "native": tree(rs.pid)}
    out = {"processes": {s: len(p) for s, p in pids.items()}}
    use = lambda side: sum(cpu_seconds(p) for p in pids[side])

    def report(proc):
        proc.stdin.write("report\n")
        proc.stdin.flush()
        count, dropped = proc.stdout.readline().split()
        return int(count), dropped == "True"
    before = {s: use(s) for s in pids}
    time.sleep(seconds_idle)  # a quiet folder: what watching costs when nothing happens
    out["idle_cpu_pct"] = {s: round((use(s) - before[s]) / seconds_idle * 100, 3) for s in pids}
    report(py), report(rs)
    before = {s: use(s) for s in pids}
    t = time.perf_counter()
    churn(folder, n)
    took = time.perf_counter() - t
    time.sleep(3)  # the last batch arrives
    out["burst"] = {"changes_made": 3 * n, "seconds": round(took, 1),
                    "cpu_seconds": {s: round(use(s) - before[s], 2) for s in pids}}
    py_seen, py_dropped = report(py)
    rs_seen, rs_dropped = report(rs)
    out["burst"]["distinct_paths_seen"] = {"python": py_seen, "native": rs_seen}
    out["burst"]["windows_dropped_some"] = {"python": py_dropped, "native": rs_dropped}
    out["memory_mb"] = {"python_watcher": sum(private_mb(p) or 0 for p in pids["python"]),
                        "native_core": private_mb(core_pid),
                        "python_client_of_native": sum(private_mb(p) or 0 for p in pids["native"] if p != core_pid)}
    for p in (py, rs):
        p.kill()
    return out


def main():
    settings.NATIVE = True
    t = time.perf_counter()
    core = native.Core()
    start_ms = round((time.perf_counter() - t) * 1000, 1)
    result = {"start_to_hello_ms": start_ms,
              "processes": {"native": ms(lambda: core.call("processes")), "python_ctypes": ms(py_processes),
                            "python_tasklist_today": ms(lambda: tools_actions.processes(), runs=5)},
              "stats": {"native": ms(lambda: core.call("stats")), "python_ctypes": ms(py_stats)},
              "volume_read": {"native": ms(lambda: core.call("volume")), "python_ctypes_today": ms(py_volume)},
              "same_answers": {
                  "volume": core.call("volume") == dict(zip(("volume", "muted"), py_volume())),
                  "process_count_diff": abs(len(core.call("processes")) - len(py_processes()))}}
    time.sleep(1)
    before = cpu_seconds(core.proc.pid)
    time.sleep(60)  # idle: events subscribed (power, foreground), nothing asked
    result["native_idle"] = {"cpu_pct": round((cpu_seconds(core.proc.pid) - before) / 60 * 100, 3),
                             "private_mb": private_mb(core.proc.pid)}
    # does a force-killed parent take the helper with it (the job object)?
    child = subprocess.Popen([sys.executable, "-c", f"import sys,time; sys.path.insert(0, {str(HERE)!r}); import native; "
                              "c = native.Core(); print(c.proc.pid, flush=True); time.sleep(60)"], stdout=subprocess.PIPE, text=True)
    orphan = int(child.stdout.readline())
    child.kill()
    time.sleep(1)
    alive = subprocess.run(["tasklist", "/fi", f"PID eq {orphan}", "/nh"], capture_output=True, text=True).stdout
    result["helper_gone_after_parent_killed"] = str(orphan) not in alive
    core.close()
    result["file_watching"] = watchers()
    out = HERE / "benchmarks" / "results" / f"native-{time.strftime('%Y%m%d-%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
