"""Business helper (v2.3): clients, quotations and invoices as Word or PDF documents, and which invoices are unpaid.

Kept in tasks.db (the private memory folder). Documents are written through write_file (so they ask Allow, showing
everything, and are read back). Numbers are worked out here, never by the model: each line's amount, the tax, the
total. Nothing is sent: a follow-up is a draft for the user (email_reply_draft or a note).
"""
import datetime
import re
from contextlib import closing

import plans
import settings
import tasks

COMPANY = {"name": "", "address": "", "email": "", "currency": "₹", "tax_name": "GST", "tax": 0, "days_to_pay": 15}


def company():
    return {**COMPANY, **getattr(settings, "BUSINESS", {})}


def parse_items(items):
    """ "Website design: 25000; Hosting x2: 3000" -> [(description, quantity, unit price)]."""
    out = []
    for part in re.split(r"[;\n]+", items):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*(.+?)\s*(?:[x×]\s*(\d+))?\s*[:=-]\s*[^\d-]*([\d,]+(?:\.\d+)?)\s*", part)
        if not m:
            raise ValueError(f"can't read {part.strip()!r}: write each item as 'description: price' (or 'description x2: price')")
        out.append((m[1].strip(), int(m[2] or 1), float(m[3].replace(",", ""))))
    if not out:
        raise ValueError("no items given")
    return out


def money(n, cur):
    return f"{cur}{n:,.2f}"


def next_number(con, kind):
    prefix = f"{'INV' if kind == 'invoice' else 'QUO'}-{datetime.date.today():%Y}-"
    last = con.execute("select number from invoices where number like ? order by id desc limit 1", (prefix + "%",)).fetchone()
    return prefix + f"{int(last[0].rsplit('-', 1)[1]) + 1 if last else 1:03d}"


def document_text(kind, number, client, rows, c, notes):
    sub = sum(q * p for _, q, p in rows)
    tax = round(sub * c["tax"] / 100, 2)
    cur = c["currency"]
    today = datetime.date.today()
    lines = [f"# {'Invoice' if kind == 'invoice' else 'Quotation'} {number}", ""]
    if c["name"]:
        lines += [f"**{c['name']}**"] + [x for x in (c["address"], c["email"]) if x] + [""]
    lines += [f"**To:** {client[0]}" + (f" ({client[1]})" if client[1] else ""), f"**Date:** {today:%d %B %Y}"]
    if kind == "invoice":
        lines.append(f"**Due:** {today + datetime.timedelta(days=c['days_to_pay']):%d %B %Y}")
    else:
        lines.append(f"**Valid until:** {today + datetime.timedelta(days=30):%d %B %Y}")
    lines += ["", "## Items", ""]
    lines += [f"- {d}" + (f" × {q}" if q > 1 else "") + f": {money(q * p, cur)}" for d, q, p in rows]
    lines += ["", f"**Subtotal:** {money(sub, cur)}"]
    if c["tax"]:
        lines.append(f"**{c['tax_name']} ({c['tax']}%):** {money(tax, cur)}")
    lines.append(f"**Total:** {money(sub + tax, cur)}")
    if notes:
        lines += ["", notes]
    return "\n".join(lines), sub + tax


def business(action: str, client: str = "", items: str = "", email: str = "", notes: str = "", number: str = "",
             path: str = ""):
    """The user's clients, quotations and invoices. action: clients, add_client (client, email, notes),
    quote or invoice (for client; items like "Website design: 25000; Hosting x2: 3000"; makes a .docx or .pdf,
    path optional; asks first), unpaid (open invoices), paid (number), list (all documents).
    Totals and tax are worked out here (Settings: BUSINESS in local_settings.py)."""
    action = action.strip().lower()
    with closing(tasks.connect()) as con:
        if action == "clients":
            rows = con.execute("select name, email, notes from clients order by name").fetchall()
            return "\n".join(f"- {n}" + (f" <{e}>" if e else "") + (f": {x}" if x else "") for n, e, x in rows) or "No clients yet."
        if action == "add_client":
            if not client.strip():
                return "error: add_client needs client (the name)"
            con.execute("insert into clients(name, email, notes, created) values (?,?,?,?) on conflict(name) do update "
                        "set email = coalesce(nullif(excluded.email, ''), email), notes = coalesce(nullif(excluded.notes, ''), notes)",
                        (" ".join(client.split())[:80], email.strip(), notes.strip()[:500], tasks.now_text()))
            return f"Saved the client {client.strip()}."
        if action in ("unpaid", "list"):
            rows = con.execute("select number, client, total, currency, status, due, path from invoices" +
                               (" where kind = 'invoice' and status = 'open'" if action == "unpaid" else "") +
                               " order by id desc limit 50").fetchall()
            late = f"{datetime.date.today()}"
            return "\n".join(f"- {n} {cl}: {money(t, cur)} ({s}" + (f", due {d}" + (" — OVERDUE" if s == "open" and d and d < late else "")
                                                                     if d else "") + f") {p}"
                             for n, cl, t, cur, s, d, p in rows) or ("No unpaid invoices." if action == "unpaid" else "No documents yet.")
        if action == "paid":
            n = con.execute("update invoices set status = 'paid' where number = ? and kind = 'invoice'", (number.strip(),)).rowcount
            return f"Marked {number} paid." if n else f"error: there's no invoice {number}"
        if action not in ("quote", "invoice"):
            return "error: action is clients, add_client, quote, invoice, unpaid, paid or list"
        row = con.execute("select name, email from clients where name = ? collate nocase", (client.strip(),)).fetchone()
        if not row:
            return f"error: {client} isn't a saved client yet: add_client first (name and email)"
        try:
            rows = parse_items(items)
        except ValueError as e:
            return f"error: {e}"
        kind = "invoice" if action == "invoice" else "quote"
        num = next_number(con, kind)
    c = company()
    text, total = document_text(kind, num, row, rows, c, notes.strip())
    path = path or str(plans.out_dir() / f"{num} {row[0]}.docx")
    if not path.lower().endswith((".docx", ".pdf")):
        return "error: a quotation or invoice is a .docx or .pdf"
    import execution
    out = execution.run_tool("write_file", {"path": path, "text": text})
    if out.status != "allowed":
        return str(out)
    due = f"{datetime.date.today() + datetime.timedelta(days=c['days_to_pay'])}" if kind == "invoice" else None
    with closing(tasks.connect()) as con:
        con.execute("insert into invoices(number, kind, client, total, currency, path, created, due) values (?,?,?,?,?,?,?,?)",
                    (num, kind, row[0], total, c["currency"], path, tasks.now_text(), due))
    return f"Made {kind} {num} for {row[0]}: total {money(total, c['currency'])} — {path}"
