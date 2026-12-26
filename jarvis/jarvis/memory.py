"""Memoria a breve termine (conversazione) e lungo termine (fatti/preferenze) su SQLite."""
from __future__ import annotations
import sqlite3, threading, time
from pathlib import Path


class Memory:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "jarvis.db"
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, session TEXT, role TEXT, content TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, kind TEXT, key TEXT UNIQUE, value TEXT, ts REAL);
        """)

    def q(self, sql, args=()):
        with self._lock:
            cur = self.db.execute(sql, args); self.db.commit(); return cur

    # breve termine
    def add_message(self, session, role, content):
        self.q("INSERT INTO messages(session,role,content,ts) VALUES(?,?,?,?)", (session, role, content, time.time()))

    def history(self, session, limit=20):
        rows = self.q("SELECT role,content FROM messages WHERE session=? ORDER BY id DESC LIMIT ?", (session, limit)).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def clear_session(self, session):
        self.q("DELETE FROM messages WHERE session=?", (session,))

    # lungo termine
    def remember(self, key, value, kind="fact"):
        self.q("INSERT INTO facts(kind,key,value,ts) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, ts=excluded.ts",
               (kind, key, value, time.time()))

    def forget(self, key):
        return self.q("DELETE FROM facts WHERE key=?", (key,)).rowcount

    def facts(self, kind=None):
        sql, a = ("SELECT * FROM facts" + (" WHERE kind=?" if kind else "") + " ORDER BY ts DESC", (kind,) if kind else ())
        return [dict(r) for r in self.q(sql, a).fetchall()]

    def search(self, text, limit=10):
        like = f"%{text}%"
        return [dict(r) for r in self.q("SELECT * FROM facts WHERE key LIKE ? OR value LIKE ? LIMIT ?", (like, like, limit)).fetchall()]
