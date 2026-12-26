"""Local personal workspace. Incoming text is data, never a command."""
from contextlib import contextmanager
from hashlib import sha256
import re
import sqlite3
import time
from core.paths import data_dir

DB = data_dir() / "data" / "personal.sqlite3"
SOURCES = ("gmail", "windows", "away")


@contextmanager
def database():
    DB.parent.mkdir(exist_ok=True, parents=True)
    conn = sqlite3.connect(DB, timeout=4)
    try:
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS options (name TEXT PRIMARY KEY, enabled INTEGER)")
            conn.execute("CREATE TABLE IF NOT EXISTS ideas (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, added REAL)")
            conn.execute("CREATE TABLE IF NOT EXISTS decisions (key TEXT PRIMARY KEY, state TEXT, stamp REAL)")
            yield conn
    finally:
        conn.close()


def options():
    with database() as db:
        return {name: bool(value) for name, value in db.execute("SELECT name,enabled FROM options")}


def configure(key, enabled):
    if key not in SOURCES:
        raise ValueError("Origine sconosciuta")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO options VALUES (?,?)", (key, int(bool(enabled))))


def add_idea(text):
    text = text.strip()
    if not text or len(text) > 4000:
        raise ValueError("Scrivi da 1 a 4000 caratteri.")
    with database() as db:
        db.execute("INSERT INTO ideas(text,added) VALUES(?,?)", (text, time.time()))


def decide(key, state):
    if state not in ("open", "done", "review"):
        raise ValueError("Stato sconosciuto")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?)", (key, state, time.time()))


def gmail():
    from plugins._gmail_core import build_service
    messages = build_service().users().messages()
    raw = messages.list(userId="me", q="in:inbox is:unread", maxResults=15).execute()
    for ref in raw.get("messages", []):
        data = messages.get(userId="me", id=ref["id"], format="metadata",
                            metadataHeaders=["From", "Subject"]).execute()
        head = {h["name"].lower(): h["value"] for h in data.get("payload", {}).get("headers", [])}
        yield entry("Mail", ref["id"], head.get("subject", "Senza oggetto"),
                    head.get("from", "Gmail"), int(data.get("internalDate", 0))/1000)


def windows():
    from plugins import notification_reader as reader
    items, status = reader._run_async(reader._get_notifications())
    if not items and "ALLOWED" not in status:
        raise PermissionError("Notifiche non autorizzate")
    for item in items[-60:]:
        app = item["app"]
        kind = "Messaggi" if re.search("whatsapp|telegram|signal|messenger|discord|teams|slack|messaggi", app, re.I) else "Avvisi"
        yield entry(kind, f"{app}:{item['id']}:{item['ts']}", item["title"],
                    f"{app}   ·   {item['body']}", item["ts"])


def entry(kind, uid, title, detail, stamp):
    key = sha256(f"{kind}:{uid}".encode()).hexdigest()
    text = f"{title} {detail}"
    priority = bool(re.search(r"\b(urgent[ei]?|scadenza|scade|entro oggi|ritardo|annullat[ao]|deadline|failed|errore|asap)\b", text, re.I))
    return dict(key=key, kind=kind, title=str(title)[:250], detail=str(detail)[:550],
                stamp=stamp, priority=priority)


def collect(scan=False, previous=()):
    """Only store user-authored ideas and opaque disposition keys on disk."""
    from memory.config_manager import get_plugin_enabled
    from core import notch
    settings = options()
    rows, issues = [], []
    for name, plugin, fetch, kinds, label in (
        ("gmail", "gmail_control", gmail, ("Mail",), "Gmail"),
        ("windows", "notification_reader", windows, ("Messaggi", "Avvisi"), "Notifiche Windows"),
    ):
        if not settings.get(name):
            continue
        if not get_plugin_enabled(plugin):
            issues.append(label + " · plugin spento")
            continue
        if scan:
            try:
                rows.extend(list(fetch()))
                continue
            except Exception:
                issues.append(label + " · verifica connessione e permessi")
        rows.extend(r.copy() for r in previous if r["kind"] in kinds)
    with database() as db:
        for i, text, stamp in db.execute("SELECT id,text,added FROM ideas ORDER BY added DESC"):
            idea = entry("Idee", str(i), text.splitlines()[0], "", stamp)
            idea["detail"] = text
            rows.append(idea)
        files = notch.items()
        for f in files:
            rows.append(entry("File", f["id"], f["name"], f"Notch   ·   {f['size']:,} byte", f["created"]/1000))
        if settings.get("away"):
            # Never undo an explicit dismissal, even on a later refresh.
            db.executemany("INSERT OR IGNORE INTO decisions VALUES(?, 'review', ?)",
                           [(r["key"], time.time()) for r in rows if r["priority"]])
        decisions = dict(db.execute("SELECT key,state FROM decisions"))
        for r in rows:
            r["state"] = decisions.get(r["key"], "open")
    rows.sort(key=lambda r: (r["state"] == "done", r["state"] != "review", not r["priority"], -r["stamp"]))
    return dict(rows=rows, settings=settings, issues=issues)


def reply(item):
    """Editable local suggestions, never sent or persisted automatically."""
    if item["priority"]:
        return "Ho ricevuto la richiesta. Puoi confermarmi la scadenza e il risultato atteso?"
    if "?" in item["detail"] or "?" in item["title"]:
        return "Grazie per la domanda. Verifico i dettagli e ti rispondo appena possibile."
    return "Grazie per l’aggiornamento. Ti ricontatto se servono altri dettagli."
