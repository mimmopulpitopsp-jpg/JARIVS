import sqlite3, threading, time
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "notifications"; category = "comunicazione"; version = "1.0.0"
    description = "Centro notifiche di JARVIS (mostrato nella dashboard)"
    permissions = ["notifications.read", "notifications.write"]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.db = sqlite3.connect(ctx.config.data_dir / "notifications.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row; self.lock = threading.Lock()
        self.db.execute("CREATE TABLE IF NOT EXISTS n(id INTEGER PRIMARY KEY, ts REAL, level TEXT, title TEXT, body TEXT, read INTEGER DEFAULT 0)")

    def push(self, title, body="", level="info"):
        with self.lock:
            self.db.execute("INSERT INTO n(ts,level,title,body) VALUES(?,?,?,?)", (time.time(), level, title, body)); self.db.commit()

    @tool("Crea una notifica", {"title": {"type": "string"}, "body": {"type": "string"}, "level": {"type": "string", "enum": ["info", "warning", "error"]}},
          ["title"], permission="notifications.write")
    def notify(self, title, body="", level="info"):
        self.push(title, body, level); return {"ok": True}

    @tool("Elenca le notifiche", {"unread_only": {"type": "boolean"}}, permission="notifications.read")
    def list_notifications(self, unread_only=False):
        with self.lock:
            rows = self.db.execute("SELECT * FROM n" + (" WHERE read=0" if unread_only else "") + " ORDER BY id DESC LIMIT 50").fetchall()
        return [dict(r) for r in rows]

    @tool("Segna tutte le notifiche come lette", permission="notifications.write")
    def mark_all_read(self):
        with self.lock:
            self.db.execute("UPDATE n SET read=1"); self.db.commit()
        return {"ok": True}
