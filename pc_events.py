"""What Windows tells LuckyLook's tray window, turned into events (events.py). Nothing here polls while all is well:
the tray thread sleeps in GetMessageW until Windows has something to say.
  message()          the tray window's handler calls this with every message: power, sleep, display, clock, shutdown
  register(hwnd)     asks Windows for the power-setting messages (it sends the current values straight away)
  foreground_hook()  the app in front, by program file name (never the window title); on the calling thread
  watch_memory()     Windows' own low-memory signal, on a thread of its own
"""
import ctypes
import os
import struct
import threading
from ctypes import wintypes

import events

u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
WM_POWERBROADCAST, WM_TIMECHANGE, WM_ENDSESSION = 0x218, 0x1E, 0x16
PBT_SUSPEND, PBT_RESUME_AUTO, PBT_RESUME_SUSPEND, PBT_POWERSTATUS, PBT_SETTING = 0x4, 0x12, 0x7, 0xA, 0x8013
SETTINGS = {  # power-setting GUIDs (as Windows sends their bytes) -> what they mean
    "5D3E9A59-E9D5-4B00-A6BD-FF34FF516548": "power_source",  # 0 charger, 1 battery, 2 UPS
    "A7AD8041-B45A-4CAE-87A3-EECBB468A9E1": "battery_pct",
    "E00958C0-C213-4ACE-AC77-FECCED2EEEA5": "saver",  # battery saver on/off
    "6FE69556-704A-47A0-8F24-C28D936FDA47": "display",  # 0 off, 1 on, 2 dimmed
}


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_byte * 16)]


def guid(text):
    g = GUID()
    ctypes.windll.ole32.CLSIDFromString("{" + text + "}", ctypes.byref(g))
    return g


def guid_text(raw):
    a, b, c = struct.unpack_from("<IHH", raw)
    return f"{a:08X}-{b:04X}-{c:04X}-{raw[8:10].hex().upper()}-{raw[10:16].hex().upper()}"


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte), ("saver", ctypes.c_byte),
                ("life", wintypes.DWORD), ("full", wintypes.DWORD)]


def power_now():
    s = SYSTEM_POWER_STATUS()
    k32.GetSystemPowerStatus(ctypes.byref(s))
    pct = s.percent & 0xFF
    return {"on_ac": s.ac != 0, "battery_pct": None if pct == 255 or s.flag & 0x80 else pct, "saver": bool(s.saver)}


_power = {}  # the last power event's data, to publish changes only


def _power_changed():
    now = power_now()
    if now != _power:
        _power.clear()
        _power.update(now)
        events.publish("power", **now)


def message(msg, wparam, lparam):
    """Turns one window message into events. Quick: publishing only queues (suspend gives about two seconds)."""
    if msg == WM_POWERBROADCAST:
        if wparam == PBT_SUSPEND:
            events.publish("suspend")
        elif wparam == PBT_RESUME_AUTO:  # (PBT_RESUME_SUSPEND follows it when a person woke the PC: one is enough)
            events.publish("resume")
        elif wparam == PBT_POWERSTATUS:
            _power_changed()
        elif wparam == PBT_SETTING and lparam:
            raw = ctypes.string_at(lparam, 20)  # POWERBROADCAST_SETTING: GUID, data length, then the data
            what = SETTINGS.get(guid_text(raw[:16]))
            value = struct.unpack_from("<I", ctypes.string_at(lparam + 20, 4))[0] if struct.unpack_from("<I", raw, 16)[0] >= 4 else None
            if what == "display" and value is not None:
                events.publish("display", on=value != 0)
            elif what:
                _power_changed()
        return True
    if msg == WM_TIMECHANGE:
        events.publish("time_change")
        return True
    if msg == WM_ENDSESSION and wparam:
        events.publish("shutdown", why="windows")
        return True
    return False


def register(hwnd):
    u32.RegisterPowerSettingNotification.restype = ctypes.c_void_p
    for text in SETTINGS:
        u32.RegisterPowerSettingNotification(wintypes.HWND(hwnd), ctypes.byref(guid(text)), 0)  # to this window


def exe_of(hwnd):
    """The program file name of a window's process ("msedge.exe"), or "" if Windows won't say."""
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k32.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value) if ok else ""
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


WINEVENTPROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wintypes.DWORD, wintypes.HWND, ctypes.c_long, ctypes.c_long,
                                  wintypes.DWORD, wintypes.DWORD)
_front = [None]
LAST = {"hwnd": None, "exe": ""}  # the last window in front that isn't LuckyLook's own (v2.3 context awareness)


def on_foreground(hook, event, hwnd, obj, child, thread, at):
    exe = exe_of(hwnd) if hwnd else ""
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if hwnd and exe and pid.value != os.getpid():
        LAST.update(hwnd=hwnd, exe=exe)
    if exe and exe != _front[0]:  # Alt-Tab through windows of one app: one event
        _front[0] = exe
        events.publish("foreground", exe=exe)


_proc = WINEVENTPROC(on_foreground)  # kept alive for as long as Windows may call it


def in_front():
    """What the user was looking at before LuckyLook: "Code.exe — app.py - shop - Visual Studio Code". A private
    window (settings.PRIVATE_WINDOWS) gives only "a private window"; "" if nothing is known."""
    import fnmatch
    import settings
    hwnd = LAST["hwnd"]
    if not hwnd or not u32.IsWindow(wintypes.HWND(hwnd)):
        return ""
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(wintypes.HWND(hwnd), buf, 512)
    if any(fnmatch.fnmatch(buf.value, p) for p in settings.PRIVATE_WINDOWS):
        return "a private window"
    return f"{LAST['exe']} — {buf.value}" if buf.value else LAST["exe"]


def foreground_hook():
    """Call on a thread that pumps messages (the tray's). Returns the hook handle (0 if Windows refused)."""
    u32.SetWinEventHook.restype = ctypes.c_void_p
    return u32.SetWinEventHook(3, 3, None, _proc, 0, 0, 0)  # EVENT_SYSTEM_FOREGROUND, out of context


def watch_memory():
    """memory_low when Windows signals low memory; memory_ok once it clears (checked each minute only while low)."""
    k32.CreateMemoryResourceNotification.restype = ctypes.c_void_p
    low = k32.CreateMemoryResourceNotification(0)  # LowMemoryResourceNotification
    if not low:
        return

    def run():
        state = wintypes.BOOL()
        while True:
            k32.WaitForSingleObject(ctypes.c_void_p(low), 0xFFFFFFFF)  # sleeps until Windows signals
            events.publish("memory_low")
            while True:  # ponytail: no "memory is fine again" signal exists; a minute's check, only while low
                k32.QueryMemoryResourceNotification(ctypes.c_void_p(low), ctypes.byref(state))
                if not state.value:
                    break
                threading.Event().wait(60)
            events.publish("memory_ok")
    threading.Thread(target=run, daemon=True, name="memory").start()
