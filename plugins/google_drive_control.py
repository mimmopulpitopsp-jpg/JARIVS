"""
plugins/google_drive_control.py — Real Google Drive REST API v3 plugin.
Reads GOOGLE_DRIVE_ACCESS_TOKEN from config/jarvis_integrations.env.
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

_API = "https://www.googleapis.com/drive/v3"

PLUGIN = {
    "name": "google_drive_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "Google Drive REST API v3",
    "permissions": ["drive.read", "drive.write"],
    "dependencies": ["requests"],
    "brief": "List/search Google Drive files and create folders via official API.",
    "description": (
        "Connects to Google Drive via official REST API v3: recent files, search by name, "
        "storage quota status, and create folder. Requires GOOGLE_DRIVE_ACCESS_TOKEN in "
        "config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "recent", "search", "create_folder"]},
            "query": {"type": "STRING"},
            "name": {"type": "STRING", "description": "Folder name."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        tok = get_key("GOOGLE_DRIVE_ACCESS_TOKEN")
        if not tok:
            return "Google Drive non configurato: inserisci GOOGLE_DRIVE_ACCESS_TOKEN in config/jarvis_integrations.env."
        hdr = {"Authorization": f"Bearer {tok}"}
        p = parameters or {}
        action = str(p.get("action") or "recent").strip().lower()

        if action == "status":
            r = requests.get(f"{_API}/about", headers=hdr, params={"fields": "user,storageQuota"}, timeout=8)
            if not r.ok:
                return f"Errore Google Drive ({r.status_code})."
            user = (r.json().get("user") or {}).get("displayName") or "utente"
            return f"Google Drive connesso come {user}."

        if action in ("recent", "search"):
            params = {"pageSize": 10, "fields": "files(id,name,mimeType)", "orderBy": "modifiedTime desc"}
            if action == "search":
                q = str(p.get("query") or "").replace("'", "\\'")
                if not q:
                    return "Specifica cosa cercare su Google Drive."
                params["q"] = f"name contains '{q}' and trashed = false"
            else:
                params["q"] = "trashed = false"
            r = requests.get(f"{_API}/files", headers=hdr, params=params, timeout=8)
            if not r.ok:
                return f"Errore Drive ({r.status_code})."
            files = r.json().get("files") or []
            return "File Drive: " + ", ".join(f.get("name", "?") for f in files[:8]) + "." if files else "Nessun file trovato."

        if action == "create_folder":
            name = str(p.get("name") or "").strip()
            if not name:
                return "Specifica il nome della cartella."
            r = requests.post(
                f"{_API}/files",
                headers={**hdr, "Content-Type": "application/json"},
                json={"name": name, "mimeType": "application/vnd.google-apps.folder"},
                timeout=8,
            )
            return f"Cartella '{name}' creata su Google Drive." if r.ok else f"Errore creazione cartella ({r.status_code})."

        return f"Azione Google Drive non supportata: {action}."
    except Exception as exc:
        return f"Errore Google Drive: {exc}"
