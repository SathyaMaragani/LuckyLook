"""Phone companion and remote access (v3.0), through the owner's own Telegram bot.

Opt-in (PHONE = True in local_settings.py, or Settings): nothing listens otherwise. One-time setup:
1. In Telegram, message @BotFather, send /newbot and pick a name; it gives a token.
2. Put PHONE_BOT_TOKEN = "…" in local_settings.py (never in git), restart LuckyLook, open your bot and press Start.
3. ⚙ Settings › Phone companion.

The bot answers only the owner: the Telegram account connected to LuckyLook (or PHONE_OWNER_ID), in a private chat.
Everyone else, groups, and messages older than STALE seconds are ignored. No server, open port or LAN listener:
LuckyLook asks Telegram for new messages (long polling) over HTTPS.

Every message is a question, answered like one typed on the PC (the router, then the model and its tools). An action
asks right there: Allow/Deny buttons, or a reply of "yes <code>"; no answer within CODE_SECONDS is Deny. The code stops
an old reply from approving something else. "status": battery, mode, to-dos due; no model. At most PER_HOUR requests.
Anyone who can use the owner's Telegram account could ask LuckyLook things: that is why it's off unless chosen.
"""
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request

import permissions
import settings

CODE_SECONDS = 300
PER_HOUR = 30
STALE = 600  # sent while LuckyLook was off for longer than this: not answered
ASK = None  # lucky.py sets: question -> answer text (on its own thread, with ask() below as the Allow card)
_state = {"on": False, "pending": {}, "times": [], "owner": 0, "offset": 0, "bot": "", "gen": 0}


def api(method, **params):
    """One Telegram Bot API call. (The token is in the address: never shown in errors.)"""
    req = urllib.request.Request(f"https://api.telegram.org/bot{settings.PHONE_BOT_TOKEN}/{method}",
                                 json.dumps(params).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=params.get("timeout", 0) + 20) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            why = json.load(e).get("description", "")
        except ValueError:
            why = ""
        raise RuntimeError(f"Telegram said {e.code} {why}".strip()) from None
    if not d.get("ok"):
        raise RuntimeError(f"Telegram said {d.get('description', 'no')}")
    return d["result"]


def send(text, buttons=()):
    markup = {"inline_keyboard": [[{"text": t, "callback_data": data} for t, data in buttons]]} if buttons else None
    api("sendMessage", chat_id=_state["owner"], text=text[:4000], **({"reply_markup": markup} if markup else {}))


def ask(text):
    """An Allow card, on the phone: True only after Allow (or "yes <code>") within CODE_SECONDS."""
    code = f"{random.SystemRandom().randrange(10000):04d}"
    done, answer = threading.Event(), []
    _state["pending"][code] = (done, answer)
    send(f"May I {text.strip()}\n\n(or reply “yes {code}” / “no {code}”; no answer in {CODE_SECONDS // 60} minutes is no)",
         [("✅ Allow", f"yes {code}"), ("✖ Deny", f"no {code}")])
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


def answer_code(text):
    """ "yes 1234" / "no 1234": answers a waiting Allow card. True if text was one."""
    m = re.fullmatch(r"(?i)\s*(yes|no)\s+(\d{4})\s*", text)
    if not m:
        return False
    waiting = _state["pending"].get(m[2])
    if waiting:
        waiting[1].append(m[1].lower() == "yes")
        waiting[0].set()
    else:
        send(f"No request is waiting for {m[2]} (it may have timed out).")
    return True


def handle(text):
    """One message the owner sent the bot (called on its own thread)."""
    if answer_code(text):
        return
    question = re.sub(r"(?is)^\s*lucky\b[\s,:]*", "", text).strip()  # ("lucky, …" works too, out of habit)
    if not question:
        return
    if question == "/start":
        send("Hi! Ask me anything, like “status” or “find my resume”. Anything I'd do on your PC asks you first.")
        return
    now = time.time()
    _state["times"] = [t for t in _state["times"] if now - t < 3600]
    if len(_state["times"]) >= PER_HOUR:
        send(f"That's {PER_HOUR} requests this hour, my limit; try again later.")
        return
    _state["times"].append(now)
    if re.fullmatch(r"(?i)/?status|how('s| is) (my |the )?pc( doing)?\??", question):
        send(status())
        return
    if not ASK:
        send("LuckyLook isn't ready yet.")
        return
    try:
        send(ASK(question) or "(no answer)")
    except Exception as e:
        send(f"Something went wrong: {type(e).__name__}")


def dispatch(update):
    """One update from Telegram: only the owner's own private messages and button presses count."""
    q = update.get("callback_query")
    if q:
        if q.get("from", {}).get("id") != _state["owner"]:
            return
        yes = str(q.get("data", "")).startswith("yes")
        api("answerCallbackQuery", callback_query_id=q["id"], text="Allowed" if yes else "Denied")
        msg = q.get("message") or {}
        if msg:  # the buttons go, so they can't be pressed twice
            api("editMessageReplyMarkup", chat_id=msg["chat"]["id"], message_id=msg["message_id"],
                reply_markup={"inline_keyboard": []})
        answer_code(str(q.get("data", "")))
        return
    m = update.get("message")
    if (not m or m.get("from", {}).get("id") != _state["owner"] or m.get("chat", {}).get("type") != "private"
            or time.time() - m.get("date", 0) > STALE or not m.get("text")):
        return
    threading.Thread(target=handle, args=(m["text"],), daemon=True).start()


def poll(gen):
    """Asks Telegram for new messages (waits up to 50 s each time) until stopped (or started again: a newer poll)."""
    wait = 5
    while _state["on"] and _state["gen"] == gen:
        try:
            for u in api("getUpdates", offset=_state["offset"], timeout=50,
                         allowed_updates=["message", "callback_query"]):
                if _state["gen"] != gen:
                    break
                _state["offset"] = u["update_id"] + 1
                try:
                    dispatch(u)
                except Exception as e:
                    print(f"phone: {type(e).__name__}", flush=True)
            wait = 5
        except Exception as e:  # offline, or Telegram busy: try again, more slowly each time
            print(f"phone: {e}"[:200], flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 300)


def owner_id():
    if getattr(settings, "PHONE_OWNER_ID", 0):
        return int(settings.PHONE_OWNER_ID)
    import tg
    if not tg.connected():
        return 0

    async def go():
        return (await (await tg.client()).get_me()).id
    return tg.run(go())


def start(greet=False):
    """Starts answering the bot (once). greet: say hello, which also checks the owner has pressed Start.
    Returns why not, or ""."""
    if _state["on"]:
        return ""
    if not getattr(settings, "PHONE_BOT_TOKEN", ""):
        return ("Make a bot first: in Telegram, message @BotFather, send /newbot, then put PHONE_BOT_TOKEN = \"…\" in "
                "local_settings.py and restart LuckyLook")
    try:
        _state["owner"] = owner_id()
        if not _state["owner"]:
            return "Connect Telegram first (tray menu › Connect Telegram…), or set PHONE_OWNER_ID in local_settings.py"
        _state["bot"] = api("getMe")["username"]
        if greet:
            send("LuckyLook is listening. Ask me anything; actions ask you here first.")
    except RuntimeError as e:
        if "chat not found" in str(e) or "403" in str(e):
            return f"Open t.me/{_state['bot']} in Telegram, press Start, then switch this on again"
        return f"The bot couldn't start: {e}"
    except OSError as e:
        return f"The bot couldn't reach Telegram: {type(e).__name__}"
    _state["on"] = True
    _state["gen"] += 1
    threading.Thread(target=poll, args=(_state["gen"],), daemon=True, name="phone").start()
    return ""


def stop():
    _state["on"] = False  # (the poll ends after its current wait)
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
