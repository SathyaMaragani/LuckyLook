"""Phone companion and remote access (v3.0), through the user's own Telegram "Saved Messages".

Opt-in (PHONE = True in local_settings.py, or Settings): nothing listens otherwise. No new account, server, open port
or app store: Saved Messages is a chat only the user's own Telegram account can write in, from any of its devices.

From the phone, in Saved Messages, start a message with "lucky" ("lucky, how much battery is left?",
"lucky status", "lucky find my resume"):
- it is answered like a question typed on the PC (the router, then the model and its tools);
- an action asks right there: LuckyLook replies with what it wants to do and a 4-digit code, and does it only after
  "yes <code>" within 5 minutes ("no <code>", or no answer, is Deny). The code stops an old or mistyped reply from
  approving something else;
- "lucky status": battery, mode, what's running, to-dos due, unpaid invoices; no model.
At most PER_HOUR requests an hour. Replies start with REPLY_MARK, and LuckyLook ignores its own messages.
Anyone who can use the user's Telegram account could ask LuckyLook things: that is why it's off unless chosen.
"""
import random
import re
import threading
import time

import permissions
import tg

PREFIX = re.compile(r"(?is)^\s*lucky\b[\s,:]*(.*)$")
REPLY_MARK = "🍀 LuckyLook:"
CODE_SECONDS = 300
PER_HOUR = 30
ASK = None  # lucky.py sets: question -> answer text (on its own thread, with ask() below as the Allow card)
_state = {"on": False, "pending": {}, "times": [], "handler": None}


def send(text):
    async def go():
        await (await tg.client()).send_message("me", f"{REPLY_MARK} {text}"[:4000])
    tg.run(go())


def ask(text):
    """An Allow card, on the phone: True only after "yes <code>" within CODE_SECONDS."""
    code = f"{random.SystemRandom().randrange(10000):04d}"
    done, answer = threading.Event(), []
    _state["pending"][code] = (done, answer)
    send(f"May I {text.strip()}\n\nReply “yes {code}” to allow or “no {code}” to deny (within {CODE_SECONDS // 60} minutes).")
    try:
        done.wait(CODE_SECONDS)
    finally:
        _state["pending"].pop(code, None)
    return bool(answer and answer[0])


def status():
    import datetime
    import modes
    import pc_events
    import tasks
    import today
    p = pc_events.power_now()
    lines = [f"Status at {datetime.datetime.now():%H:%M}:", f"- mode: {modes.CURRENT}"]
    if p.get("battery_pct") is not None:
        lines.append(f"- battery: {p['battery_pct']}%" + (" (charging)" if p.get("on_ac") else ""))
    lines.append("- " + today.summary_line())
    late = [t["title"] for t in tasks.open_tasks() if t["due"] and t["due"][:10] < f"{datetime.date.today()}"]
    if late:
        lines.append(f"- overdue: {', '.join(late[:5])}")
    return "\n".join(lines)


def handle(text):
    """One message the user wrote in Saved Messages (called on its own thread)."""
    m = re.fullmatch(r"(?i)\s*(yes|no)\s+(\d{4})\s*", text)
    if m:
        waiting = _state["pending"].get(m[2])
        if waiting:
            waiting[1].append(m[1].lower() == "yes")
            waiting[0].set()
        else:
            send(f"No request is waiting for {m[2]} (it may have timed out).")
        return
    m = PREFIX.match(text)
    if not m or not m[1].strip():
        return  # not for LuckyLook
    now = time.time()
    _state["times"] = [t for t in _state["times"] if now - t < 3600]
    if len(_state["times"]) >= PER_HOUR:
        send(f"That's {PER_HOUR} requests this hour, my limit; try again later.")
        return
    _state["times"].append(now)
    question = m[1].strip()
    if re.fullmatch(r"(?i)status|how('s| is) (my |the )?pc( doing)?\??", question):
        send(status())
        return
    if not ASK:
        send("LuckyLook isn't ready yet.")
        return
    try:
        send(ASK(question) or "(no answer)")
    except Exception as e:
        send(f"Something went wrong: {type(e).__name__}")


def start():
    """Starts listening to Saved Messages (once). Returns why not, or ""."""
    if _state["on"]:
        return ""
    if not tg.connected():
        return "Telegram isn't connected (tray menu › Connect Telegram…)"
    from telethon import events

    async def hook():
        c = await tg.client()

        async def on_message(event):
            text = event.raw_text or ""
            if text.startswith(REPLY_MARK):
                return  # its own reply
            threading.Thread(target=handle, args=(text,), daemon=True).start()
        c.add_event_handler(on_message, events.NewMessage(chats="me", outgoing=True))
        _state["handler"] = on_message
    tg.run(hook())
    _state["on"] = True
    return ""


def stop():
    if not _state["on"]:
        return

    async def unhook():
        (await tg.client()).remove_event_handler(_state["handler"])
    try:
        tg.run(unhook())
    except Exception:
        pass
    _state["on"] = False
    for done, answer in list(_state["pending"].values()):
        done.set()  # (no answer: Deny)


def remote_answer(question, answer_fn):
    """Runs answer_fn(question) with Allow cards sent to the phone instead of the PC's popup."""
    real = permissions.CONFIRM
    permissions.CONFIRM = ask
    try:
        return answer_fn(question)
    finally:
        permissions.CONFIRM = real

