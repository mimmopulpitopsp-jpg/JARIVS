"""
plugins/trello_control.py — Real Trello REST API v1 plugin for JARVIS.
Reads TRELLO_API_KEY and TRELLO_TOKEN from config/jarvis_integrations.env.
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

_API = "https://api.trello.com/1"

PLUGIN = {
    "name": "trello_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "Trello REST API v1",
    "permissions": ["trello.read", "trello.write"],
    "dependencies": ["requests"],
    "brief": "Trello boards, lists, cards, and creating new cards via official REST API.",
    "description": (
        "Connects to Trello via official REST API v1. "
        "Requires TRELLO_API_KEY and TRELLO_TOKEN in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["boards", "lists", "cards", "create_card"]},
            "board_id": {"type": "STRING"},
            "list_id": {"type": "STRING"},
            "name": {"type": "STRING", "description": "Card title."},
            "desc": {"type": "STRING", "description": "Card description."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        key = get_key("TRELLO_API_KEY")
        tok = get_key("TRELLO_TOKEN")
        if not (key and tok):
            return "Trello non configurato: inserisci TRELLO_API_KEY e TRELLO_TOKEN in config/jarvis_integrations.env."
        auth = {"key": key, "token": tok}
        p = parameters or {}
        action = str(p.get("action") or "boards").strip().lower()

        if action == "boards":
            r = requests.get(f"{_API}/members/me/boards", params={**auth, "fields": "name,id"}, timeout=8)
            if not r.ok:
                return f"Errore Trello ({r.status_code})."
            items = r.json() or []
            return "Bacheche Trello: " + ", ".join(f"{b['name']} ({b['id']})" for b in items[:8]) + "." if items else "Nessuna bacheca trovata."

        if action == "lists":
            bid = str(p.get("board_id") or "").strip()
            r = requests.get(f"{_API}/boards/{bid}/lists", params=auth, timeout=8)
            if not r.ok:
                return f"Errore liste Trello ({r.status_code})."
            items = r.json() or []
            return "Liste: " + ", ".join(f"{l['name']} ({l['id']})" for l in items[:10]) + "." if items else "Nessuna lista."

        if action == "cards":
            lid = str(p.get("list_id") or "").strip()
            bid = str(p.get("board_id") or "").strip()
            url = f"{_API}/lists/{lid}/cards" if lid else f"{_API}/boards/{bid}/cards"
            r = requests.get(url, params=auth, timeout=8)
            if not r.ok:
                return f"Errore schede Trello ({r.status_code})."
            items = r.json() or []
            return "Schede: " + ", ".join(c.get("name", "?") for c in items[:10]) + "." if items else "Nessuna scheda."

        if action == "create_card":
            lid = str(p.get("list_id") or "").strip()
            name = str(p.get("name") or "").strip()
            if not (lid and name):
                return "Specifica list_id e name."
            r = requests.post(f"{_API}/cards", params={**auth, "idList": lid, "name": name, "desc": str(p.get("desc") or "")}, timeout=8)
            return f"Scheda Trello '{name}' creata." if r.ok else f"Errore creazione scheda ({r.status_code})."

        return f"Azione Trello non supportata: {action}."
    except Exception as exc:
        return f"Errore Trello: {exc}"
