"""Personal memory: facts the user asked to remember (memory.md) and reminders (reminders.json)."""
import datetime
import json
import threading

import events
import settings


REMIND_LOCK = threading.Lock()  # the popup takes due reminders out while the agent may be adding one


def remind_me(at: str, text: str):
    """Remind the user later with a Windows notification. at: "YYYY-MM-DD HH:MM", worked out from the time now
    ("in 20 minutes", "at 5 pm", "tomorrow morning" = 09:00). text: what to remind them of."""
    t = datetime.datetime.strptime(at.strip(), "%Y-%m-%d %H:%M")
    if t <= datetime.datetime.now():
        return f"{at} has already passed; work out the time again from now"
    with REMIND_LOCK:
        items = json.loads(settings.REMINDERS.read_text(encoding="utf-8")) if settings.REMINDERS.exists() else []
        settings.REMINDERS.write_text(json.dumps(items + [{"at": f"{t:%Y-%m-%d %H:%M}", "text": text}], ensure_ascii=False),
                             encoding="utf-8")
    events.publish("reminder_set", text=text)
    return f"set for {t:%A %Y-%m-%d %H:%M}. A notification will pop up then, as long as LuckyLook is running."


def due_reminders(now=None):
    """Takes the reminders that are due out of reminders.json: [text]. LuckyLook shows them as notifications."""
    now = f"{now or datetime.datetime.now():%Y-%m-%d %H:%M}"
    with REMIND_LOCK:
        if not settings.REMINDERS.exists():
            return []
        items = json.loads(settings.REMINDERS.read_text(encoding="utf-8"))
        due = [r for r in items if r["at"] <= now]
        if due:
            settings.REMINDERS.write_text(json.dumps([r for r in items if r["at"] > now], ensure_ascii=False), encoding="utf-8")
    return [r["text"] + ("" if r["at"] == now else f" (was due {r['at']})") for r in due]


def next_due():
    """When the next reminder is due (a datetime), or None."""
    with REMIND_LOCK:
        items = json.loads(settings.REMINDERS.read_text(encoding="utf-8")) if settings.REMINDERS.exists() else []
    return min((datetime.datetime.strptime(r["at"], "%Y-%m-%d %H:%M") for r in items), default=None)


def remember(fact: str):
    """Save a lasting fact or preference about the user. Only use when the user asks you to remember something."""
    with open(settings.HERE / "memory.md", "a", encoding="utf-8") as f:
        f.write(f"- {fact.strip()}\n")
    return "saved"
