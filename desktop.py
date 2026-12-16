"""The Windows desktop: speakers, media keys and brightness (pc_controls), typing into a window only while
it's in front, and finding and focusing app windows."""
import ctypes
import time

import tools_local


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_byte * 16)]

    def __init__(self, text):
        super().__init__()
        ctypes.windll.ole32.CLSIDFromString(text, ctypes.byref(self))


def com(obj, index, *args):
    """Calls method number index of a COM object (its place in the interface, IUnknown's three first)."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    kinds = (ctypes.c_void_p if not isinstance(a, ctypes._SimpleCData) else type(a) for a in args)  # byref(): a pointer
    hr = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(vtable[index])(obj, *args)
    if hr < 0:
        raise OSError(f"Windows audio error {hr & 0xFFFFFFFF:#x}")


def speakers():
    """The default speakers' IAudioEndpointVolume (Windows' own volume control). Release it with com(v, 2)."""
    ctypes.windll.ole32.CoInitialize(None)  # each tool call may come on a new thread
    enum, device, vol = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    hr = ctypes.windll.ole32.CoCreateInstance(ctypes.byref(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 1,
                                              ctypes.byref(GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")),
                                              ctypes.byref(enum))
    if hr < 0:
        raise OSError("no audio devices")
    try:
        com(enum, 4, ctypes.c_int(0), ctypes.c_int(1), ctypes.byref(device))  # GetDefaultAudioEndpoint(render, multimedia)
        com(device, 3, ctypes.byref(GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")), ctypes.c_int(1), ctypes.c_void_p(),
            ctypes.byref(vol))  # Activate IAudioEndpointVolume
    finally:
        for o in (device, enum):
            if o.value:
                com(o, 2)
    return vol


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}


def pc_controls(volume: int = -1, mute: str = "", brightness: int = -1, media: str = ""):
    """The PC's own controls: volume 0-100 (turn it up = the current level + 10), mute "on" or "off", screen brightness
    0-100 (laptop screens), media "play_pause", "next" or "previous" (music and videos). Leave them all out to read the
    current volume and brightness. Use this for these, never run_command."""
    out = []
    vol = speakers()
    try:
        if 0 <= volume <= 100:
            com(vol, 7, ctypes.c_float(volume / 100), ctypes.c_void_p())  # SetMasterVolumeLevelScalar
        if volume > 0 and mute not in ("on", "off"):
            mute = "off"  # like Windows' own slider: choosing a level means you want to hear it
        if mute in ("on", "off"):
            com(vol, 14, ctypes.c_int(mute == "on"), ctypes.c_void_p())  # SetMute
        level, muted = ctypes.c_float(), ctypes.c_int()
        com(vol, 9, ctypes.byref(level))  # GetMasterVolumeLevelScalar
        com(vol, 15, ctypes.byref(muted))  # GetMute
        out.append(f"volume {round(level.value * 100)}%{', muted' if muted.value else ''}")
    finally:
        com(vol, 2)
    if 0 <= brightness <= 100:
        tools_local.powershell(f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods) | "
                   f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={int(brightness)}}}")
    if brightness >= 0 or (volume < 0 and not mute and not media):  # asked for it, or for everything (it's slow-ish)
        now = tools_local.powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
        out.append(f"brightness {now}%" if now.strip().isdigit() else "brightness: this screen can't be set from Windows")
    if media in MEDIA_KEYS:
        ctypes.windll.user32.keybd_event(MEDIA_KEYS[media], 0, 0, 0)
        ctypes.windll.user32.keybd_event(MEDIA_KEYS[media], 0, 2, 0)
        out.append(f"pressed {media.replace('_', '/')}")
    return ", ".join(out)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("extra", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 8)]  # the union's mouse size


def keys(*presses):
    """Presses keys in the window in front: a str is typed as text (any language), an int is a key (VK_...);
    a tuple of ints is a combination, like (0x11, 0x46) for Ctrl+F."""
    events = []
    for p in presses:
        if isinstance(p, str):
            for ch in p:
                events += [INPUT(1, KEYBDINPUT(0, ord(ch), 4)), INPUT(1, KEYBDINPUT(0, ord(ch), 4 | 2))]  # UNICODE, UP
        else:
            combo = p if isinstance(p, tuple) else (p,)
            events += [INPUT(1, KEYBDINPUT(k, 0, 0)) for k in combo] + [INPUT(1, KEYBDINPUT(k, 0, 2)) for k in combo[::-1]]
    arr = (INPUT * len(events))(*events)
    ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def keys_to(h, *presses):
    """keys(), but only while window h is the one in front: if the user clicks elsewhere meanwhile it stops (False),
    so nothing gets typed into the wrong window."""
    for p in presses:
        if ctypes.windll.user32.GetForegroundWindow() != h:
            return False
        keys(p)
    return True


def app_window(exe):
    """The biggest visible window of a running program (by its .exe name), or None."""
    found = app_windows(exe)
    return max(found)[1] if found else None


def app_windows(exe):
    """[(area, window)] of a running program's visible windows."""
    u, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            proc = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
            name, size = ctypes.create_unicode_buffer(260), ctypes.c_ulong(260)
            if proc and ctypes.windll.kernel32.QueryFullProcessImageNameW(proc, 0, name, ctypes.byref(size)):
                if name.value.lower().endswith("\\" + exe.lower()):
                    r = (ctypes.c_long * 4)()
                    u.GetWindowRect(ctypes.c_void_p(h), r)
                    found.append(((r[2] - r[0]) * (r[3] - r[1]), h))
            ctypes.windll.kernel32.CloseHandle(proc)
        return True
    u.EnumWindows(each, 0)
    return found


def to_front(h):
    """Brings a window to the front (restoring it if minimised). True if it got there."""
    u = ctypes.windll.user32
    r = (ctypes.c_long * 4)()
    u.GetWindowRect(ctypes.c_void_p(h), r)
    if u.IsIconic(ctypes.c_void_p(h)) or r[0] <= -10000:  # minimised (some apps park it off-screen instead)
        u.ShowWindow(ctypes.c_void_p(h), 9)  # SW_RESTORE
    for _ in range(3):
        u.keybd_event(0x12, 0, 0, 0)  # an Alt tap: Windows lets a program that just had input bring a window forward
        u.keybd_event(0x12, 0, 2, 0)
        u.SetForegroundWindow(ctypes.c_void_p(h))
        time.sleep(0.3)
        if u.GetForegroundWindow() == h:
            return True
    return False
