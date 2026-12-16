"""Telegram and WhatsApp: reading Telegram through its API, sending messages and making WhatsApp calls,
always checking on screen that the right chat is open before the user's Allow."""
import contextlib
import ctypes
import os
import re
import subprocess
import time

import desktop
import permissions
import tg
import tools_local


def same_person(asked, shown):
    """Whether the chat that opened is the person asked for: every word asked appears (allowing for small spelling
    differences) in the name shown, e.g. "Yeshwanth" in "Yeshwanth Kumar"."""
    import difflib
    words = re.findall(r"\w+", shown.lower())
    return bool(words) and all(any(difflib.SequenceMatcher(None, a, w).ratio() >= 0.8 for w in words)
                               for a in re.findall(r"\w+", asked.lower()))


CHAT_APPS = {  # the desktop apps send_message can type into: their window's program, how to start them, how to search
    "telegram": {"name": "Telegram", "exe": "Telegram.exe",
                 "start": os.path.expandvars(r"%APPDATA%\Telegram Desktop\Telegram.exe"),
                 "search": [0x1B, 0x1B, (0x11, 0x46)]},  # Esc Esc (out of any chat), Ctrl+F: search chats
    "whatsapp": {"name": "WhatsApp", "exe": "WhatsApp.Root.exe",  # the Microsoft Store app
                 "start": "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App",
                 "search": [0x1B, 0x1B, (0x11, 0x46)]},  # Esc Esc, Ctrl+F: "Search or start a new chat"
}


def send_message(to: str, text: str, app: str = "telegram"):
    """Send a message for the user on Telegram or WhatsApp (app: "telegram" or "whatsapp"), typed into the desktop
    app like they would: it opens the chat with that person (to: their name as saved there; "Saved Messages" on
    Telegram), reads the screen to make sure the right chat is open, asks the user, then sends text exactly as the
    user said it. Asks the user first."""
    a = CHAT_APPS.get(app.lower().replace(" ", ""))
    if not a:
        return f"can send on {' and '.join(c['name'] for c in CHAT_APPS.values())} only"
    found = None
    if a is CHAT_APPS["telegram"] and tg.connected():  # through Telegram's API: no typing into the window
        with contextlib.suppress(tg.NotConnected):  # the login never finished: type into the window instead
            found = tg.find_chat(to)
    if found is not None:
        if tg.send_limit():  # checked before asking, so the user isn't asked for something that can't go
            return tg.send_limit() + ", so nothing was sent"
        if isinstance(found, str):
            return found + ", so nothing was sent"
        entity, title = found
        if not permissions.CONFIRM(f"send this Telegram message to {title}:\n\n{text}\n"):
            return permissions.NO
        tg.send(entity, text)
        return f"sent to {title} on Telegram"
    opened = open_chat(a, to)
    if isinstance(opened, str):
        return opened + ", so nothing was sent"
    h, shown = opened
    name = a["name"]
    if not permissions.CONFIRM(f"send this {name} message to {shown}:\n\n{text}\n"):
        return permissions.NO
    if not desktop.to_front(h):  # clicking Allow put LuckyLook in front
        return permissions.Failed(f"couldn't bring {name} back to the front, so nothing was sent")
    time.sleep(0.3)
    if not desktop.keys_to(h, text):
        return permissions.Failed("you switched to another window, so nothing was sent")
    if not desktop.keys_to(h, 0x0D):  # typed but not sent: it's left in the box, not sent anywhere else
        return permissions.Failed(f"you switched to another window before it was sent; the message is typed in {name}, not sent")
    return f"sent to {shown} on {name}"


def telegram_chats(unread_only: bool = False, limit: int = 20):
    """The user's Telegram chats, newest first: name | unread count | time of the last message | the last message.
    unread_only=True: only chats with unread messages ("any new Telegram messages?", "summarise my unread")."""
    return tg.chats(limit, unread_only)


def telegram_read(chat: str, limit: int = 30, since: str = ""):
    """Read a Telegram chat's recent messages, to answer or summarise ("what did Yeshwanth say today?").
    chat: its name (a person, a group, a channel, or "Saved Messages"). since: "YYYY-MM-DD" or "YYYY-MM-DD HH:MM" for
    only the messages from then. Each line: [message id] time sender: text [file or photo, if any]."""
    return tg.read(chat, limit, since)


def telegram_search(query: str, chat: str = ""):
    """Search the user's Telegram messages for words ("the message with the hotel address"), in every chat or in one
    chat. Each line: chat | [message id] time sender: text [file]."""
    return tg.search(query, chat)


def telegram_download(chat: str, message_id: int = 0, kind: str = ""):
    """Download a file, photo, video or voice message from a Telegram chat into Downloads\\Telegram\\<chat>.
    message_id: from telegram_read or telegram_search; or 0 for the newest one, of a kind if given ("photo", "video",
    "pdf", "document", "voice"). Asks the user first."""
    picked = tg.pick_media(chat, message_id, kind)
    if isinstance(picked, str):
        return picked
    m, title, what = picked
    if not permissions.CONFIRM(f"download {what} from {title} into Downloads\\Telegram"):
        return permissions.NO
    return f"saved: {tg.download(m, title)}"


def call(to: str, app: str = "whatsapp", video: bool = False):
    """Start a WhatsApp voice call (or a video call: video=True) with someone, from WhatsApp Desktop: it opens the
    chat with that person (to: their name as saved there), reads the screen to make sure the right chat is open,
    asks the user, then presses the call button. Telegram's call button can't be pressed from outside, so WhatsApp
    only. Asks the user first."""
    a = CHAT_APPS.get(app.lower().replace(" ", ""))
    if a is not CHAT_APPS["whatsapp"]:
        return "can call on WhatsApp only (Telegram doesn't let other programs press its call button)"
    opened = open_chat(a, to)
    if isinstance(opened, str):
        return opened + ", so no call was made"
    h, shown = opened
    kind = "video call" if video else "voice call"
    import uiautomation as auto  # Windows' UI Automation 3: it can see inside WhatsApp's web-based window
    auto.Logger.SetLogFile("")  # it would otherwise write @AutomationLog.txt into the current folder
    with auto.UIAutomationInitializerInThread():
        button = auto.ControlFromHandle(h).ButtonControl(Name=kind.capitalize(), searchDepth=60)
        if not button.Exists(3, 0.3):
            return f"couldn't find WhatsApp's {kind} button, so no call was made"
        if not permissions.CONFIRM(f"start a WhatsApp {kind} with {shown}"):
            return permissions.NO
        if not desktop.to_front(h):  # clicking Allow put LuckyLook in front
            return permissions.Failed("couldn't bring WhatsApp back to the front, so no call was made")
        time.sleep(0.4)
        before = {w for _, w in desktop.app_windows(a["exe"])}
        problem = click(auto, button, h)  # a real click: pressing it through accessibility didn't start calls
        if problem:
            return permissions.Failed(problem + ", so no call was made")
    for _ in range(8):  # a call opens its own window
        time.sleep(0.5)
        if {w for _, w in desktop.app_windows(a["exe"])} - before:
            return f"started a WhatsApp {kind} with {shown} (the call window is open)"
    seen = tools_local.look_at_window(h, "Is a voice or video call ringing, connecting or in progress in this WhatsApp window? "
                             "Answer YES or NO only.")
    if seen.strip().upper().startswith("YES"):
        return f"started a WhatsApp {kind} with {shown}"
    return permissions.Failed(f"clicked WhatsApp's {kind} button for {shown}, but no call appeared: the call didn't start. "
            "Tell the user it didn't work.")


def click(auto, control, window):
    """Clicks the middle of a control with the mouse, after checking it's on screen and that window (its app) is
    what's there, not another window covering it. Returns why not, or None once clicked."""
    u = ctypes.windll.user32
    r = control.BoundingRectangle
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    if r.width() <= 0 or r.height() <= 0 or x < 0 or y < 0:
        return "the button isn't on screen"
    u.WindowFromPoint.restype = ctypes.c_void_p
    u.WindowFromPoint.argtypes = [ctypes.c_int64]  # a POINT, passed by value
    u.GetAncestor.restype = ctypes.c_void_p
    at = u.WindowFromPoint((y << 32) | (x & 0xFFFFFFFF))
    if not at or u.GetAncestor(ctypes.c_void_p(at), 2) != window:  # GA_ROOT: the top-level window at that point
        return "another window is covering the button"
    auto.Click(x, y, waitTime=0.2)
    return None


def open_chat(a, to):
    """Opens the chat with to in a CHAT_APPS app and checks on screen that it's that person's.
    Returns (window, the name shown at the top of the chat), or why not as a str."""
    name = a["name"]
    h = desktop.app_window(a["exe"])
    if not h:
        if a["start"].startswith("shell:"):
            subprocess.Popen(["explorer.exe", a["start"]])
        elif os.path.exists(a["start"]):
            os.startfile(a["start"])
        else:
            return f"{name} Desktop isn't installed"
        for _ in range(40):
            time.sleep(0.5)
            h = desktop.app_window(a["exe"])
            if h:
                break
        else:
            return f"{name} didn't open"
        time.sleep(3)  # its chat list loads
    if not desktop.to_front(h):
        return f"couldn't bring {name} to the front"
    moved = f"you switched to another window while {name} was being used, so it stopped"
    for attempt in range(2):  # now and then the chat hasn't opened yet when the screen is read: search once more
        if not desktop.keys_to(h, *a["search"]):
            return moved
        time.sleep(0.5)
        if not desktop.keys_to(h, (0x11, 0x41), to):  # Ctrl+A over anything typed before, then the name
            return moved
        time.sleep(1.5 + attempt)  # results appear
        if not desktop.keys_to(h, 0x0D):  # open the first result
            return moved
        time.sleep(1.5 + attempt)
        shown = tools_local.look_at_window(h, f"This is {name} Desktop. Which chat is open: what name is shown at the top of the "
                                  "conversation? Reply with only that name, or NONE if no conversation is open.")
        shown = shown.strip().strip(" .\"'*")
        if shown.upper() != "NONE":
            break
    if shown.upper() == "NONE" or not same_person(to, shown):
        desktop.keys_to(h, 0x1B)
        return f"couldn't find a chat with {to!r} in {name} (the first match was {shown!r})"
    return h, shown
