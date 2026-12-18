"""Encrypted backup, restore and sync between PCs (v3.0).

One .llbackup file holds memories, to-dos, reminders, automations, decks, clients, skills and preferences (not the
file index, not account sign-ins or tokens: those stay with each PC). It's encrypted with a passphrase the user types
(never stored): PBKDF2-SHA256 (600,000 rounds) makes two keys; AES-256-CTR hides it and HMAC-SHA256 proves it wasn't
changed. Put the file in a folder that syncs (OneDrive, Google Drive, a USB stick) and restore it on the other PC.
Restoring keeps the current stores as *.before-restore copies first.
"""
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import settings

MAGIC = b"LLBK1"
ROUNDS = 600_000
PREFS = settings.HERE / "prefs.json"  # (lucky.py's)


def stores():
    return {"memory.db": settings.MEMORY_DB, "tasks.db": settings.TASKS_DB, "prefs.json": PREFS}


def keys(passphrase, salt):
    k = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, ROUNDS, 64)
    return k[:32], k[32:]


def ctr(key, nonce, data):
    import pyaes
    return pyaes.AESModeOfOperationCTR(key, pyaes.Counter(int.from_bytes(nonce, "big"))).encrypt(data)


def snapshot(path):
    """A consistent copy of a SQLite store, even while LuckyLook uses it (SQLite's own backup)."""
    out = io.BytesIO()
    tmp = Path(str(path) + ".backup-tmp")
    with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(tmp)) as dst:
        src.backup(dst)
    out.write(tmp.read_bytes())
    tmp.unlink()
    return out.getvalue()


def make(path, passphrase):
    """Writes an encrypted backup to path. Returns what's in it."""
    if len(passphrase) < 8:
        raise ValueError("use a passphrase of at least 8 characters")
    buf, names = io.BytesIO(), []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in stores().items():
            if Path(p).exists():
                z.writestr(name, snapshot(p) if name.endswith(".db") else Path(p).read_bytes())
                names.append(name)
        z.writestr("about.json", json.dumps({"format": 1, "files": names}))
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    enc, mac = keys(passphrase, salt)
    body = ctr(enc, nonce, buf.getvalue())
    tag = hmac.new(mac, MAGIC + salt + nonce + body, hashlib.sha256).digest()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".part")
    tmp.write_bytes(MAGIC + salt + nonce + tag + body)
    os.replace(tmp, path)
    return names


def open_backup(path, passphrase):
    raw = Path(path).read_bytes()
    if not raw.startswith(MAGIC):
        raise ValueError("that isn't a LuckyLook backup")
    salt, nonce, tag, body = raw[5:21], raw[21:37], raw[37:69], raw[69:]
    enc, mac = keys(passphrase, salt)
    if not hmac.compare_digest(tag, hmac.new(mac, MAGIC + salt + nonce + body, hashlib.sha256).digest()):
        raise ValueError("wrong passphrase, or the file was changed")
    return zipfile.ZipFile(io.BytesIO(ctr(enc, nonce, body)))


def restore(path, passphrase):
    """Replaces this PC's stores with the backup's (the current ones are kept as *.before-restore). LuckyLook should
    be restarted afterwards. Returns what was restored."""
    with open_backup(path, passphrase) as z:
        about = json.loads(z.read("about.json"))
        done = []
        for name, p in stores().items():
            if name not in about["files"]:
                continue
            p = Path(p)
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists():
                os.replace(p, str(p) + ".before-restore")
                for side in ("-wal", "-shm"):
                    Path(str(p) + side).unlink(missing_ok=True)
            p.write_bytes(z.read(name))
            done.append(name)
    return done
