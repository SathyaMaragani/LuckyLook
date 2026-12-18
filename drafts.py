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
