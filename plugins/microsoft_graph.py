"""
plugins/microsoft_graph.py — Unified Microsoft 365 plugin (Outlook, OneDrive, Teams, Calendar).
Reads MS_GRAPH_ACCESS_TOKEN from config/jarvis_integrations.env.
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

_API = "https://graph.microsoft.com/v1.0"

PLUGIN = {
    "name": "microsoft_graph",
    "category": "productivity",
    "version": "1.0.0",
    "api": "Microsoft Graph API v1.0",
    "permissions": ["ms365.read", "ms365.draft"],
    "dependencies": ["requests"],
    "brief": "Unified Outlook mail, OneDrive files, Teams, and Calendar via Microsoft Graph.",
    "description": (
        "Connects to Microsoft 365 via official Microsoft Graph API: Outlook recent emails, "
        "OneDrive files, Teams list, and upcoming Calendar events. "
        "Requires MS_GRAPH_ACCESS_TOKEN in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "emails", "onedrive_files", "calendar_events", "teams"]},
            "limit": {"type": "INTEGER"},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        tok = get_key("MS_GRAPH_ACCESS_TOKEN")
        if not tok:
            return "Microsoft 365 non configurato: inserisci MS_GRAPH_ACCESS_TOKEN in config/jarvis_integrations.env."
        hdr = {"Authorization": f"Bearer {tok}"}
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        top = max(1, min(15, int(p.get("limit") or 6)))

        if action == "status":
            r = requests.get(f"{_API}/me", headers=hdr, timeout=8)
            return f"Microsoft 365 connesso come {r.json().get('displayName')}." if r.ok else f"Errore Microsoft Graph ({r.status_code})."

        if action == "emails":
            r = requests.get(f"{_API}/me/messages", headers=hdr, params={"$top": top, "$select": "subject,from,isRead"}, timeout=8)
            if not r.ok:
                return f"Errore Outlook ({r.status_code})."
            items = r.json().get("value") or []
            return "Email Outlook: " + "; ".join(f"{m.get('subject','(senza oggetto)')}" for m in items) + "." if items else "Nessuna email trovata."

        if action == "onedrive_files":
            r = requests.get(f"{_API}/me/drive/root/children", headers=hdr, params={"$top": top, "$select": "name,size"}, timeout=8)
            if not r.ok:
                return f"Errore OneDrive ({r.status_code})."
            items = r.json().get("value") or []
            return "File OneDrive: " + ", ".join(x.get("name", "?") for x in items) + "." if items else "OneDrive vuoto."

        if action == "calendar_events":
            r = requests.get(f"{_API}/me/events", headers=hdr, params={"$top": top, "$select": "subject,start"}, timeout=8)
            if not r.ok:
                return f"Errore calendario Microsoft ({r.status_code})."
            items = r.json().get("value") or []
            return "Eventi Microsoft: " + "; ".join(f"{e.get('subject','?')} ({(e.get('start') or {}).get('dateTime','')[:16]})" for e in items) + "." if items else "Nessun evento."

        if action == "teams":
            r = requests.get(f"{_API}/me/joinedTeams", headers=hdr, timeout=8)
            if not r.ok:
                return f"Errore Teams ({r.status_code})."
            items = r.json().get("value") or []
            return "Teams: " + ", ".join(t.get("displayName", "?") for t in items) + "." if items else "Nessun team trovato."

        return f"Azione Microsoft Graph non supportata: {action}."
    except Exception as exc:
        return f"Errore Microsoft 365: {exc}"
