"""Skills (v2.4) and signed skill files (v3.0): a multi-step plan that worked, saved under a name, run again later,
and shared as a .luckyskill file.

A skill is only data: a plan in the same form the planner makes (plans.py), never code. So a skill can do only what
a generated plan can (read, compose, write a new file on this PC, make local drafts), it is checked again by
plans.validate every time it runs, shown, and approved; each action in it still asks.

Sharing: an exported skill is signed with this PC's own key (made once, kept in the private memory folder). On import
the signature is checked against the publishers the owner trusts (TRUSTED_SKILL_KEYS in local_settings.py, name ->
public key). An unsigned or unknown publisher's skill can still be imported, but its card says so in capitals.
This is a local "trusted catalogue", not a hosted store: there is no download from the internet.
"""
import base64
import json
from contextlib import closing
from pathlib import Path

import permissions
import plans
import settings
import tasks

FORMAT = "luckyskill/1"


def key_files():
    folder = settings.MEMORY_DB.parent
    return folder / "skill_key.pem", folder / "skill_key.pub.pem"


def own_keys():
    """(public, private) RSA keys of this PC, made on first use."""
    import rsa
    priv_f, pub_f = key_files()
    if not priv_f.exists():
        priv_f.parent.mkdir(parents=True, exist_ok=True)
        pub, priv = rsa.newkeys(2048)
        priv_f.write_bytes(priv.save_pkcs1())
        pub_f.write_bytes(pub.save_pkcs1())
    return rsa.PublicKey.load_pkcs1(pub_f.read_bytes()), rsa.PrivateKey.load_pkcs1(priv_f.read_bytes())


def body(d):
    return json.dumps({k: d[k] for k in ("format", "name", "goal", "plan", "publisher")}, sort_keys=True,
                      ensure_ascii=False).encode()


def signer(d):
    """Who signed this skill file: a trusted publisher's name, "this PC", or "" (unsigned or not trusted)."""
    import rsa
    sig = d.get("signature")
    if not sig:
        return ""
    keys = {"this PC": own_keys()[0]} if key_files()[0].exists() else {}
    for who, pem in getattr(settings, "TRUSTED_SKILL_KEYS", {}).items():
        try:
            keys[who] = rsa.PublicKey.load_pkcs1(pem.encode() if isinstance(pem, str) else pem)
        except ValueError:
            continue
    for who, key in keys.items():
        try:
            rsa.verify(body(d), base64.b64decode(sig), key)
            return who
        except (rsa.VerificationError, ValueError):
            continue
    return ""


def last_plan():
    with closing(tasks.connect()) as con:
        row = con.execute("select target, goal from workflows where template = 'plan' and status = 'succeeded' "
                          "order by id desc limit 1").fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)


def skill(action: str, name: str = "", path: str = ""):
    """Reusable skills: a multi-step plan that worked, saved under a name and run again later.
    action: save (name: saves the last plan that ran), run (name: checked again and shown before it runs), list,
    remove (name), export (name: to a signed .luckyskill file), import (path of a .luckyskill file: shown first),
    catalogue (the skill files in the owner's catalogue folder, with who signed each)."""
    action, name = action.strip().lower(), " ".join(name.split())[:60]
    with closing(tasks.connect()) as con:
        if action == "list":
            rows = con.execute("select name, goal, publisher from skills order by name").fetchall()
            return "\n".join(f"- {n}: {g}" + (f" (from {p})" if p != "you" else "") for n, g, p in rows) or "No skills saved yet."
        if action == "import":
            return import_file(path)
        if action == "catalogue":
            return catalogue()
        if not name:
            return "error: say which skill"
        row = con.execute("select goal, plan, publisher from skills where name = ? collate nocase", (name,)).fetchone()
        if action == "save":
            plan, goal = last_plan()
            if not plan:
                return "error: no plan has finished yet: run a multi-step request first, then save it"
            con.execute("insert into skills(name, goal, plan, created) values (?,?,?,?) on conflict(name) do update set "
                        "goal = excluded.goal, plan = excluded.plan, publisher = 'you'", (name, goal, json.dumps(plan), tasks.now_text()))
            return f"Saved the skill “{name}” ({goal}). Say “run the {name} skill” to do it again."
        if not row:
            return f"error: there's no skill called {name}"
        if action == "remove":
            con.execute("delete from skills where name = ? collate nocase", (name,))
            return f"Removed the skill {name}."
    goal, plan, publisher = row[0], json.loads(row[1]), row[2]
    if action == "run":
        import audit
        import workflows
        errs, plan = plans.validate(plan, goal)
        if errs:
            return f"The skill {name} can't run as things are now: {'; '.join(errs)[:400]}."
        ok = bool(permissions.CONFIRM(f"run the skill “{name}”" + (f" (from {publisher})" if publisher != "you" else "")
                                      + " — each action in it still asks you:\n\n" + plans.describe(plan) + "\n"))
        audit.audit("skill", "allowed" if ok else "denied", [(f"run the skill {name}", ok)])
        if not ok:
            return permissions.NO
        return workflows.start_plan(plan, goal)
    if action == "export":
        out = Path(path) if path else plans.out_dir() / f"{name}.luckyskill"
        if out.exists():
            return f"error: {out} already exists"
        import rsa
        d = {"format": FORMAT, "name": name, "goal": goal, "plan": plan, "publisher": "this PC"}
        d["signature"] = base64.b64encode(rsa.sign(body(d), own_keys()[1], "SHA-256")).decode()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        return (f"Exported {name} to {out}, signed by this PC. Others can trust it by adding this PC's public key "
                f"({key_files()[1]}) to TRUSTED_SKILL_KEYS.")
    return "error: action is save, run, list, remove, export or import"


def catalogue():
    """The .luckyskill files in SKILL_CATALOGUE (a folder the owner chose, e.g. one a team shares), with who signed
    each: the local "trusted catalogue". Installing one is import (shown and approved first)."""
    folder = getattr(settings, "SKILL_CATALOGUE", "")
    if not folder or not Path(folder).is_dir():
        return "No skill catalogue folder is set (SKILL_CATALOGUE in local_settings.py)."
    out = []
    for f in sorted(Path(folder).glob("*.luckyskill"))[:100]:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            who = signer(d)
            out.append(f"- {d.get('name', f.stem)}: {str(d.get('goal', ''))[:100]} — " + (f"signed by {who}" if who else "NOT from a trusted publisher") + f" ({f})")
        except (OSError, ValueError):
            out.append(f"- {f.name}: not a readable skill file")
    return "\n".join(out) or "The catalogue folder has no .luckyskill files."


def import_file(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        assert d.get("format") == FORMAT and isinstance(d.get("plan"), dict) and d.get("name") and d.get("goal")
    except (OSError, ValueError, AssertionError):
        return f"error: {path} isn't a LuckyLook skill file"
    errs, plan = plans.validate(d["plan"], d["goal"])
    if errs:
        return f"refused: that skill's plan doesn't pass LuckyLook's checks: {'; '.join(errs)[:400]}"
    who = signer(d)
    trust = f"Signed by {who}." if who else "NOT SIGNED BY ANYONE YOU TRUST: only import it if you know where it came from."
    name = " ".join(str(d["name"]).split())[:60]
    if not permissions.CONFIRM(f"import the skill “{name}” ({d['goal'][:120]}). {trust}\nIt can only do these steps, "
                               f"and each action in them still asks:\n\n{plans.describe(plan)}\n"):
        return permissions.NO
    with closing(tasks.connect()) as con:
        con.execute("insert into skills(name, goal, plan, publisher, created) values (?,?,?,?,?) on conflict(name) do update "
                    "set goal = excluded.goal, plan = excluded.plan, publisher = excluded.publisher",
                    (name, d["goal"], json.dumps(plan), who or "unknown", tasks.now_text()))
    return f"Imported the skill {name} ({'signed by ' + who if who else 'unsigned'})."
