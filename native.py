"""The native helper (lucky-core.exe, built from native/lucky-core with cargo): a v1.8 experiment, off unless
settings.NATIVE is True. It's a child process that talks only over its own stdin/stdout, sits in a job object so it
dies with LuckyLook (even a crash), and can only report and set low-level things: processes, system stats, volume,
file changes, power and foreground events. Anything that changes something is still asked for (permissions.CONFIRM)
by the tool before calling it. When the exe is missing, too slow or gone, core() is None and Python does the job."""
import ctypes
import itertools
import json
import subprocess
import threading
from ctypes import wintypes

import indexer
import settings

EXE = settings.HERE / "native" / "lucky-core" / "target" / "release" / "lucky-core.exe"
VERSION = 1
TIMEOUT = 2.0  # seconds for an answer; slower than that counts as broken
_core, _failed, _lock = None, False, threading.Lock()


class NativeError(RuntimeError):
    pass


class _Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (only the kill-on-close flag is set)
    _fields_ = [("user_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("processes", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
                ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


def _job_for(proc):
    """Puts proc in a job that Windows ends when LuckyLook's handle to it closes, i.e. when LuckyLook exits."""
    k = ctypes.windll.kernel32
    k.CreateJobObjectW.restype = ctypes.c_void_p
    job = k.CreateJobObjectW(None, None)
    limits = _Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(limits), ctypes.sizeof(limits))
    if not job or not k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(int(proc._handle))):
        raise NativeError("couldn't tie lucky-core to LuckyLook's lifetime")
    return job  # kept (never closed) for as long as LuckyLook runs


def inside_private(path):
    """The same check as the Python watcher's (indexer.live): in, or one of, the PRIVATE folders."""
    low = path.lower()
    return any(low == p or low.startswith(p + "\\") for p in indexer.PRIVATE)


class Core:
    def __init__(self, on_event=lambda e: None, exe=EXE):
        self.on_event, self.ids, self.waiting = on_event, itertools.count(1), {}
        self.send_lock = threading.Lock()
        self.proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                     encoding="utf-8", bufsize=1, creationflags=settings.NO_WINDOW)
        try:
            self.job = _job_for(self.proc)
        except NativeError:
            self.proc.kill()
            self.close()
            raise
        hello = threading.Event()
        self.hello = None

        def read():
            try:
                for line in self.proc.stdout:
                    self.received(json.loads(line), hello)
            except (OSError, ValueError):  # its pipe was closed by close(): it has ended anyway
                pass
            for slot in list(self.waiting.values()):  # it ended: nobody waits for nothing
                slot[0].set()
        threading.Thread(target=read, daemon=True).start()
        if not hello.wait(TIMEOUT) or (self.hello or {}).get("version") != VERSION:
            self.close()
            raise NativeError("lucky-core didn't say hello (or it's another version)")

    def received(self, msg, hello):
        if "id" in msg:
            slot = self.waiting.pop(msg["id"], None)
            if slot:
                slot[1] = msg
                slot[0].set()
        elif msg.get("event") == "hello":
            self.hello = msg
            hello.set()
        else:
            if msg.get("event") == "changed":  # private folders never leave this file, whatever was watched
                msg["paths"] = [p for p in msg["paths"] if not inside_private(p)]
                if not msg["paths"]:
                    return
            try:
                self.on_event(msg)
            except Exception as e:  # a listener's mistake mustn't stop the reading
                print(f"native event: {e!r}", flush=True)

    def call(self, command, arg=""):
        if command == "watch" and indexer.private(arg):
            raise NativeError("that folder is private")
        if self.proc.poll() is not None:
            raise NativeError("lucky-core has stopped")
        i, done = next(self.ids), threading.Event()
        slot = self.waiting[i] = [done, None]
        with self.send_lock:
            try:
                self.proc.stdin.write(f"{i}\t{command}\t{arg}\n" if arg != "" else f"{i}\t{command}\n")
                self.proc.stdin.flush()
            except OSError as e:
                raise NativeError(f"lucky-core has stopped ({e})")
        if not done.wait(TIMEOUT) or slot[1] is None:
            self.waiting.pop(i, None)
            raise NativeError(f"lucky-core didn't answer {command}")
        if "error" in slot[1]:
            raise NativeError(slot[1]["error"])
        return slot[1]["ok"]

    def close(self):
        """Ends it (it exits when its input ends) and lets go of its pipes; also after it has died."""
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


def core(on_event=lambda e: None):
    """The running helper, started the first time; None when it's switched off, not built, or has failed (then
    LuckyLook uses its Python code until it restarts)."""
    global _core, _failed
    if not settings.NATIVE or _failed:
        return None
    with _lock:
        if _core and _core.proc.poll() is not None:
            _core.close()
            _core, _failed = None, True  # it died: don't keep restarting something broken
            return None
        if not _core:
            if not EXE.exists():
                return None
            try:
                _core = Core(on_event)
            except (OSError, NativeError) as e:
                print(f"native: {e}", flush=True)
                _failed = True
        return _core


def call(command, arg=""):
    """The helper's answer, or None if it isn't available or fails (the caller then does it in Python)."""
    c = core()
    if not c:
        return None
    try:
        return c.call(command, arg)
    except NativeError as e:
        print(f"native: {e}", flush=True)
        return None
