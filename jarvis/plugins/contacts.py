import sqlite3, threading
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "contacts"; category = "comunicazione"; version = "1.0.0"
    description = "Rubrica con flag 'autorizzato' (usato da telefonia e messaggistica)"
    permissions = ["contacts.read", "contacts.write"]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.db = sqlite3.connect(ctx.config.data_dir / "contacts.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row; self.lock = threading.Lock()
        self.db.execute("""CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY, name TEXT UNIQUE, phone TEXT,
                           email TEXT, telegram TEXT, authorized INTEGER DEFAULT 0, notes TEXT)""")

    def _q(self, sql, a=()):
        with self.lock:
            c = self.db.execute(sql, a); self.db.commit(); return c

    def find(self, name_or_phone):
        r = self._q("SELECT * FROM contacts WHERE lower(name)=lower(?) OR phone=?", (name_or_phone, name_or_phone)).fetchone()
        return dict(r) if r else None

    @tool("Aggiunge o aggiorna un contatto", {"name": {"type": "string"}, "phone": {"type": "string"}, "email": {"type": "string"},
          "telegram": {"type": "string"}, "authorized": {"type": "boolean", "description": "consenso a essere contattato da JARVIS"}, "notes": {"type": "string"}},
          ["name"], permission="contacts.write")
    def save_contact(self, name, phone=None, email=None, telegram=None, authorized=False, notes=None):
        self._q("""INSERT INTO contacts(name,phone,email,telegram,authorized,notes) VALUES(?,?,?,?,?,?)
                   ON CONFLICT(name) DO UPDATE SET phone=COALESCE(excluded.phone,phone), email=COALESCE(excluded.email,email),
                   telegram=COALESCE(excluded.telegram,telegram), authorized=excluded.authorized, notes=COALESCE(excluded.notes,notes)""",
                (name, phone, email, telegram, int(authorized), notes))
        return {"saved": name}

    @tool("Cerca contatti", {"query": {"type": "string"}}, permission="contacts.read")
    def search_contacts(self, query=""):
        like = f"%{query}%"
        return [dict(r) for r in self._q("SELECT * FROM contacts WHERE name LIKE ? OR phone LIKE ? OR email LIKE ?", (like,) * 3).fetchall()]

    @tool("Elimina un contatto", {"name": {"type": "string"}}, ["name"], permission="contacts.write", sensitive=True)
    def delete_contact(self, name):
        return {"deleted": self._q("DELETE FROM contacts WHERE lower(name)=lower(?)", (name,)).rowcount}
