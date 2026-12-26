"""
plugins/notion_control.py — Real Notion REST API v1 plugin for JARVIS.
Reads NOTION_API_KEY (and optional NOTION_DEFAULT_DATABASE_ID) from config/jarvis_integrations.env.
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

_API = "https://api.notion.com/v1"
_VER = "2022-06-28"

PLUGIN = {
    "name": "notion_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "Notion API v1",
    "permissions": ["notion.read", "notion.write"],
    "dependencies": ["requests"],
    "brief": "Notion search, query databases, and create pages/notes via official API.",
    "description": (
        "Connects to Notion via official REST API: search pages/databases, query a database, "
        "and create a new page/note. Requires NOTION_API_KEY in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "search", "query_database", "create_page"]},
            "query": {"type": "STRING"},
            "database_id": {"type": "STRING"},
            "title": {"type": "STRING"},
            "content": {"type": "STRING"},
        },
        "required": ["action"],
    },
}


def _extract_title(obj: dict) -> str:
    props = obj.get("properties") or {}
    for v in props.values():
        if isinstance(v, dict) and v.get("type") == "title":
            parts = v.get("title") or []
            if parts:
                return "".join(t.get("plain_text", "") for t in parts)
    tlist = obj.get("title") or []
    if isinstance(tlist, list) and tlist:
        return "".join(t.get("plain_text", "") for t in tlist)
    return obj.get("id", "Senza titolo")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        key = get_key("NOTION_API_KEY")
        if not key:
            return "Notion non configurato: inserisci NOTION_API_KEY in config/jarvis_integrations.env."
        hdr = {"Authorization": f"Bearer {key}", "Notion-Version": _VER, "Content-Type": "application/json"}
        p = parameters or {}
        action = str(p.get("action") or "search").strip().lower()

        if action == "status":
            r = requests.get(f"{_API}/users/me", headers=hdr, timeout=8)
            return f"Notion connesso ({r.json().get('name') or 'integration'})." if r.ok else f"Errore Notion ({r.status_code})."

        if action == "search":
            r = requests.post(f"{_API}/search", headers=hdr, json={"query": str(p.get("query") or ""), "page_size": 8}, timeout=8)
            if not r.ok:
                return f"Ricerca Notion fallita ({r.status_code})."
            items = r.json().get("results") or []
            return "Notion: " + ", ".join(_extract_title(i) for i in items[:6]) + "." if items else "Nessun elemento Notion trovato."

        if action == "query_database":
            db_id = str(p.get("database_id") or get_key("NOTION_DEFAULT_DATABASE_ID")).strip()
            if not db_id:
                return "Specifica database_id o imposta NOTION_DEFAULT_DATABASE_ID."
            r = requests.post(f"{_API}/databases/{db_id}/query", headers=hdr, json={"page_size": 10}, timeout=8)
            if not r.ok:
                return f"Errore database Notion ({r.status_code})."
            items = r.json().get("results") or []
            return "Voci database: " + ", ".join(_extract_title(i) for i in items[:8]) + "." if items else "Database vuoto."

        if action == "create_page":
            db_id = str(p.get("database_id") or get_key("NOTION_DEFAULT_DATABASE_ID")).strip()
            title = str(p.get("title") or "").strip()
            content = str(p.get("content") or "").strip()
            if not db_id or not title:
                return "Specifica database_id (o NOTION_DEFAULT_DATABASE_ID) e title."
            payload = {
                "parent": {"database_id": db_id},
                "properties": {"Name": {"title": [{"text": {"content": title}}]}},
            }
            if content:
                payload["children"] = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": content[:1900]}}]}}]
            r = requests.post(f"{_API}/pages", headers=hdr, json=payload, timeout=10)
            return f"Pagina Notion '{title}' creata." if r.ok else f"Errore creazione pagina ({r.status_code})."

        return f"Azione Notion non supportata: {action}."
    except Exception as exc:
        return f"Errore Notion: {exc}"
