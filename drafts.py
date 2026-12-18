"""Drafts kept on this PC (v2.1 Phase C): a reply to an email, as a .eml file the mail app opens as an unsent draft,
and a meeting proposal, as a .ics file. Nothing is sent, created or changed in any account: the owner hasn't approved
writing to Gmail, Calendar, Notion or GitHub, so those stay unbuilt. Each draft asks first, showing all of it.

- The reply's recipient, subject and thread come from the real email (found again here), never from the model's
  words; more than one sender matching: it asks which.
- The proposal says when it clashes with the calendar, and that opening the .ics in a mail app and sending it would
  notify the people on it.
"""
import datetime
import email.policy
import os
import uuid
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import Path

import connectors
import permissions
import settings

SEP = "\n" + "─" * 40 + "\n"


def default_path(name, ext):
    import plans
    safe = "".join(c if c.isalnum() or c in " -_" else " " for c in name).strip()[:60] or "draft"
    return str(plans.out_dir() / f"{safe}{ext}")


def save_new(path, data):
    """Writes a new file (never over one) and reads it back."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as f:
        f.write(data)
    return Path(path).read_bytes() == data


def email_reply_draft(query: str, text: str, path: str = ""):
    """Draft a reply to an email, saved on this PC as an unsent .eml (Outlook or Mail opens it ready to send).
    query: a Gmail search finding the email (e.g. "from:priya newer_than:7d"); text: the reply's body. Nothing is
    sent. Asks first, showing who it goes to and all of it."""
    if not connectors.connected("google"):
        return connectors.not_connected("Gmail", "Connect Google")
    if not settings.ONLINE:
        return "error: answers from the internet are off, so the email can't be found"
    ids = connectors.google("gmail/v1/users/me/messages", q=query or "in:inbox", maxResults=5).get("messages", [])
    if not ids:
        return f"error: no email matches {query}"
    found = []
    for m in ids:
        msg = connectors.google(f"gmail/v1/users/me/messages/{m['id']}", format="metadata",
                                metadataHeaders=["From", "Reply-To", "Subject", "Message-ID", "References"])
        found.append({h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])})
    senders = {parseaddr(h.get("from", ""))[1].lower() for h in found}
    if len(senders) > 1:
        return ("error: that matches emails from more than one person (" + ", ".join(sorted(senders)[:4]) +
                "): say whose email to reply to")
    head = found[0]  # the newest
    to = head.get("reply-to") or head.get("from", "")
    subject = head.get("subject", "")
    subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["To"], msg["Subject"], msg["X-Unsent"] = to, subject, "1"  # (X-Unsent: opens as a draft, not as received)
    if head.get("message-id"):
        msg["In-Reply-To"] = head["message-id"]
        msg["References"] = (head.get("references", "") + " " + head["message-id"]).strip()
    msg.set_content(text)
    path = path or default_path(subject, ".eml")
    if Path(path).suffix.lower() != ".eml":
        return "error: a reply draft is saved as a .eml file"
    if os.path.exists(path):
        return f"error: {path} already exists"
    if not permissions.CONFIRM(f"save a reply draft (NOT sent) to {path}:{SEP}To: {to}\nSubject: {subject}\n"
                               f"In reply to: {head.get('from', '?')}{SEP}{text}{SEP}It stays on this PC: nothing is "
                               "sent. Opening it in your mail app lets you check and send it yourself."):
        return permissions.NO
    data = msg.as_bytes()
    if not save_new(path, data):
        return permissions.Failed(f"the draft at {path} didn't read back the same")
    back = BytesParser(policy=email.policy.default).parsebytes(Path(path).read_bytes())
    if back["To"] != to or back.get_content().strip() != text.strip():
        return permissions.Failed(f"the draft at {path} didn't read back the same")
    return f"saved the reply draft to {path} (to {to}, “{subject}”); nothing was sent"


def ics_text(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def event_proposal(title: str, start: str, minutes: int = 60, attendees: str = "", notes: str = "", path: str = ""):
    """Propose a meeting as a .ics file on this PC (nothing is added to any calendar). start: local time like
    "2026-12-22 15:00"; attendees: email addresses, comma-separated (optional). Says if it clashes with the
    calendar. Asks first."""
    try:
        begin = datetime.datetime.fromisoformat(start.strip().replace("T", " ")).astimezone()  # local time, with its zone
    except ValueError:
        return 'error: start must be a date and time like "2026-12-22 15:00"'
    if not 5 <= minutes <= 24 * 60:
        return "error: minutes must be between 5 and 1440"
    end = begin + datetime.timedelta(minutes=minutes)
    people = [a.strip() for a in attendees.split(",") if a.strip()]
    bad = [a for a in people if "@" not in parseaddr(a)[1]]
    if bad:
        return f"error: not email addresses: {', '.join(bad)}"
    clash = "not checked (Google Calendar isn't connected)"
    if connectors.connected("google") and settings.ONLINE:
        try:
            got = connectors.google("calendar/v3/calendars/primary/events", timeMin=begin.isoformat(),
                                    timeMax=end.isoformat(), singleEvents="true", orderBy="startTime").get("items", [])
            clash = ("clashes with: " + "; ".join(f"{e['start'].get('dateTime', e['start'].get('date', ''))[11:16]} "
                                                    f"{e.get('summary', '(no title)')}" for e in got)) if got else "free then"
        except Exception as e:  # (a proposal is still useful without the check)
            clash = f"couldn't check the calendar ({type(e).__name__})"
    zone = begin.tzname() or str(begin.utcoffset())
    when = f"{begin:%A %d %B %Y, %H:%M}–{end:%H:%M} ({zone})"
    utc = "%Y%m%dT%H%M%SZ"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LuckyLook//Draft//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
             f"UID:{uuid.uuid4()}@luckylook", f"DTSTAMP:{datetime.datetime.now(datetime.timezone.utc):{utc}}",
             f"DTSTART:{begin.astimezone(datetime.timezone.utc):{utc}}", f"DTEND:{end.astimezone(datetime.timezone.utc):{utc}}",
             f"SUMMARY:{ics_text(title)}"] + ([f"DESCRIPTION:{ics_text(notes)}"] if notes else []) + \
        [f"ATTENDEE;RSVP=TRUE:mailto:{parseaddr(a)[1]}" for a in people] + ["END:VEVENT", "END:VCALENDAR"]
    data = ("\r\n".join(lines) + "\r\n").encode()
    path = path or default_path(f"{title} {begin:%Y-%m-%d}", ".ics")
    if Path(path).suffix.lower() != ".ics":
        return "error: a meeting proposal is saved as a .ics file"
    if os.path.exists(path):
        return f"error: {path} already exists"
    warn = ("\nWith people on it: opening this file in a mail app and sending it invites them." if people else "")
    if not permissions.CONFIRM(f"save a meeting proposal (NOT added to any calendar) to {path}:{SEP}{title}\n{when}\n"
                               f"Calendar: {clash}" + (f"\nWith: {', '.join(people)}" if people else "")
                               + (f"\nNotes: {notes}" if notes else "") + f"{SEP}It stays on this PC.{warn}"):
        return permissions.NO
    if not save_new(path, data):
        return permissions.Failed(f"the proposal at {path} didn't read back the same")
    return f"saved the meeting proposal to {path}: {title}, {when}; calendar: {clash}; nothing was added or sent"


# --- v2.2: sending what was drafted, only with Google write access turned on and an Allow for each ---

def mine(path, ext):
    """Why LuckyLook won't send this file, or "": only a draft it saved itself (in its documents folder)."""
    import plans
    p = Path(path)
    if p.suffix.lower() != ext:
        return f"error: only a {ext} draft LuckyLook saved can be sent this way"
    if not p.is_file():
        return f"error: there's no draft at {path}"
    if p.resolve().parent != plans.out_dir().resolve():
        return f"error: only drafts in LuckyLook's own documents folder ({plans.out_dir()}) can be sent"
    return ""


def write_ready(scope):
    """Why a Google write can't happen now, or ""."""
    if not settings.GOOGLE_WRITE:
        return ("error: sending and adding to Google is turned off (GOOGLE_WRITE in local_settings.py). The draft "
                "stays on this PC; the user can open and send it themselves")
    if not connectors.connected("google"):
        return connectors.not_connected("Google", "Connect Google")
    if not settings.ONLINE:
        return "error: answers from the internet are off, so nothing can be sent"
    connectors.google_token()
    if scope not in connectors._access.get("scope", scope):
        return ("error: Google's sign-in doesn't include this yet: sign in again with "
                ".venv\\Scripts\\python connectors.py google (it will ask for sending and calendar access)")
    return ""


def send_draft(path: str):
    """Send an email reply draft LuckyLook saved earlier (a .eml in its documents folder), from the user's Gmail.
    Shows the whole email and asks first. Only when Google write access is turned on."""
    why = write_ready("gmail.send") or mine(path, ".eml")
    if why:
        return why
    msg = BytesParser(policy=email.policy.default).parsebytes(Path(path).read_bytes())
    to, subject, body = msg["To"] or "", msg["Subject"] or "", msg.get_body(("plain",)).get_content()
    if not to:
        return "error: the draft has no recipient"
    thread = ""
    if msg["In-Reply-To"]:
        hits = connectors.google("gmail/v1/users/me/messages", q=f"rfc822msgid:{msg['In-Reply-To'].strip('<>')}",
                                 maxResults=1).get("messages", [])
        thread = hits[0]["threadId"] if hits else ""
    if not permissions.CONFIRM(f"SEND this email from your Gmail:{SEP}To: {to}\nSubject: {subject}{SEP}{body}{SEP}"
                               "Once sent it can't be taken back."):
        return permissions.NO
    del msg["X-Unsent"]
    import base64
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    sent = connectors.google_post("gmail/v1/users/me/messages/send", {"raw": raw, **({"threadId": thread} if thread else {})})
    if not sent.get("id"):
        return permissions.Failed("Gmail didn't confirm the email was sent")
    return f"sent the email to {to} (“{subject}”); Gmail id {sent['id']}"


def ics_fields(text):
    """The first event's fields from a .ics file (lines unfolded, values unescaped; ATTENDEE gathered)."""
    lines = text.replace("\r\n ", "").replace("\n ", "").splitlines()
    out, people = {}, []
    for line in lines:
        key, _, value = line.partition(":")
        name = key.split(";")[0].upper()
        if name == "ATTENDEE":
            people.append(value.split(":", 1)[-1] if value.lower().startswith("mailto:") else value)
        elif name not in out:
            out[name] = value.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    out["ATTENDEES"] = people
    return out


def add_event(path: str, invite: bool = False):
    """Add a meeting proposal LuckyLook saved earlier (a .ics in its documents folder) to the user's Google Calendar.
    invite: also email the invitation to the people on it (off: they are listed but not notified). Asks first.
    Only when Google write access is turned on."""
    why = write_ready("calendar.events") or mine(path, ".ics")
    if why:
        return why
    f = ics_fields(Path(path).read_text(encoding="utf-8"))
    try:
        fmt = "%Y%m%dT%H%M%SZ"
        begin = datetime.datetime.strptime(f["DTSTART"], fmt).replace(tzinfo=datetime.timezone.utc)
        end = datetime.datetime.strptime(f["DTEND"], fmt).replace(tzinfo=datetime.timezone.utc)
    except (KeyError, ValueError):
        return "error: the proposal's times can't be read"
    title, people = f.get("SUMMARY", "(no title)"), f["ATTENDEES"]
    local = begin.astimezone()
    note = (f"\nGoogle will email the invitation to: {', '.join(people)}" if invite and people else
            f"\nListed but NOT notified: {', '.join(people)}" if people else "")
    if not permissions.CONFIRM(f"ADD to your Google Calendar:{SEP}{title}\n{local:%A %d %B %Y, %H:%M}–"
                               f"{end.astimezone():%H:%M}" + (f"\nNotes: {f['DESCRIPTION']}" if f.get("DESCRIPTION") else "")
                               + f"{note}{SEP}"):
        return permissions.NO
    event = {"summary": title, "description": f.get("DESCRIPTION", ""), "start": {"dateTime": begin.isoformat()},
             "end": {"dateTime": end.isoformat()}, "attendees": [{"email": p} for p in people]}
    made = connectors.google_post("calendar/v3/calendars/primary/events?sendUpdates=" + ("all" if invite else "none"), event)
    if not made.get("id"):
        return permissions.Failed("Google Calendar didn't confirm the event")
    return f"added “{title}” to your Google Calendar, {local:%a %d %b %H:%M}" + (" and sent the invitations" if invite and people else "")
