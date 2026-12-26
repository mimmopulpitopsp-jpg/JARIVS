import sqlite3, threading, time
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "tasks"; category = "produttivita"; version = "1.0.0"
    description = "Task manager, promemoria e scadenze (SQLite locale)"
    permissions = ["tasks.read", "tasks.write"]
    docs = "Attivita' con scadenza opzionale (ISO 8601, es. 2026-12-20 18:00) e priorita'."

    def __init__(self, ctx):
        super().__init__(ctx)
        self.db = sqlite3.connect(ctx.config.data_dir / "tasks.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row; self.lock = threading.Lock()
        self.db.execute("""CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT, due TEXT,
                           priority INTEGER DEFAULT 3, status TEXT DEFAULT 'open', notified INTEGER DEFAULT 0, created REAL)""")

    def _q(self, sql, a=()):
        with self.lock:
            c = self.db.execute(sql, a); self.db.commit(); return c

    @tool("Aggiunge un'attivita' o promemoria", {"title": {"type": "string"}, "due": {"type": "string", "description": "scadenza 'YYYY-MM-DD HH:MM' (opzionale)"},
          "priority": {"type": "integer", "description": "1 alta - 5 bassa"}}, ["title"], permission="tasks.write")
    def add_task(self, title, due=None, priority=3):
        c = self._q("INSERT INTO tasks(title,due,priority,created) VALUES(?,?,?,?)", (title, due, priority, time.time()))
        return {"id": c.lastrowid, "title": title, "due": due}

    @tool("Elenca le attivita'", {"status": {"type": "string", "enum": ["open", "done", "all"]}}, permission="tasks.read")
    def list_tasks(self, status="open"):
        sql = "SELECT id,title,due,priority,status FROM tasks" + ("" if status == "all" else " WHERE status=?") + " ORDER BY COALESCE(due,'9999'), priority"
        return [dict(r) for r in self._q(sql, () if status == "all" else (status,)).fetchall()]

    @tool("Segna un'attivita' come completata", {"id": {"type": "integer"}}, ["id"], permission="tasks.write")
    def complete_task(self, id):
        return {"updated": self._q("UPDATE tasks SET status='done' WHERE id=?", (id,)).rowcount}

    @tool("Elimina un'attivita'", {"id": {"type": "integer"}}, ["id"], permission="tasks.write", sensitive=True)
    def delete_task(self, id):
        return {"deleted": self._q("DELETE FROM tasks WHERE id=?", (id,)).rowcount}

    @tool("Scadenze nelle prossime ore (e notifica quelle non ancora notificate)", {"hours": {"type": "integer"}}, permission="tasks.read")
    def due_soon(self, hours=24):
        now = time.strftime("%Y-%m-%d %H:%M"); lim = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + hours * 3600))
        rows = [dict(r) for r in self._q("SELECT * FROM tasks WHERE status='open' AND due IS NOT NULL AND due<=? ORDER BY due", (lim,)).fetchall()]
        for r in rows:
            if not r["notified"]:
                self.ctx.notify("Scadenza", f"{r['title']} ({r['due']})", "warning" if r["due"] < now else "info")
                self._q("UPDATE tasks SET notified=1 WHERE id=?", (r["id"],))
        return rows

    # ---- promemoria in background ------------------------------------------
    def upcoming(self, hours=24):
        """Sola lettura (non notifica)."""
        lim = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + hours * 3600))
        return [dict(r) for r in self._q("SELECT * FROM tasks WHERE status='open' AND due IS NOT NULL AND due<=? ORDER BY due", (lim,)).fetchall()]

    def tick(self):
        """Controlla le scadenze scadute/imminenti (entro 15 min), notifica una volta sola e pubblica l'evento task.due."""
        fired = []
        for r in self.upcoming(0.25):
            if not r["notified"]:
                self.ctx.notify("Promemoria", f"{r['title']} ({r['due']})", "warning")
                self._q("UPDATE tasks SET notified=1 WHERE id=?", (r["id"],))
                if self.ctx.manager: self.ctx.manager.publish("task.due", r)
                fired.append(r["id"])
        return fired

    def on_enable(self):
        self._stop = threading.Event()
        def loop():
            while not self._stop.wait(float(self.cfg.get("tasks", "reminder_interval", 30))):
                try: self.tick()
                except Exception as e: self.ctx.security.audit("tasks", "reminder_error", {"error": str(e)}, ok=False)
        threading.Thread(target=loop, daemon=True).start()

    def on_disable(self):
        if getattr(self, "_stop", None): self._stop.set()
