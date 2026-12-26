"""
plugins/gitlab_control.py — Real GitLab REST API v4 plugin for JARVIS.
Reads GITLAB_TOKEN (and optional GITLAB_URL) from config/jarvis_integrations.env.
"""
from __future__ import annotations

import urllib.parse
import requests

from core import confirm
from core.integrations_env import get_key

PLUGIN = {
    "name": "gitlab_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "GitLab REST API v4",
    "permissions": ["gitlab.read", "gitlab.write_confirm"],
    "dependencies": ["requests"],
    "brief": "GitLab projects, issues, merge requests, and confirmed issue creation.",
    "description": (
        "Connects to GitLab (gitlab.com or self-hosted) via REST API v4. "
        "Requires GITLAB_TOKEN in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "projects", "issues", "merge_requests", "create_issue"]},
            "project": {"type": "STRING", "description": "Project ID or namespace/path."},
            "title": {"type": "STRING"},
            "description": {"type": "STRING"},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        token = get_key("GITLAB_TOKEN")
        if not token:
            return "GitLab non configurato: inserisci GITLAB_TOKEN in config/jarvis_integrations.env."
        base = (get_key("GITLAB_URL", "https://gitlab.com") or "https://gitlab.com").rstrip("/") + "/api/v4"
        hdr = {"PRIVATE-TOKEN": token}
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        proj = urllib.parse.quote(str(p.get("project") or "").strip(), safe="")

        if action == "status":
            r = requests.get(f"{base}/user", headers=hdr, timeout=8)
            return f"GitLab connesso come {r.json().get('username')}." if r.ok else f"Errore GitLab ({r.status_code})."

        if action == "projects":
            r = requests.get(f"{base}/projects", headers=hdr, params={"membership": "true", "per_page": 10}, timeout=8)
            if not r.ok:
                return f"Errore progetti GitLab ({r.status_code})."
            items = r.json() or []
            return "Progetti GitLab: " + ", ".join(x.get("path_with_namespace", "") for x in items) + "." if items else "Nessun progetto trovato."

        if action in ("issues", "merge_requests"):
            if not proj:
                return "Specifica project (ID o namespace/nome)."
            r = requests.get(f"{base}/projects/{proj}/{action}", headers=hdr, params={"state": "opened", "per_page": 8}, timeout=8)
            if not r.ok:
                return f"Errore GitLab ({r.status_code})."
            items = r.json() or []
            return f"{action.replace('_', ' ').title()} aperti: " + ", ".join(f"!{i.get('iid')} {i.get('title')}" for i in items[:6]) + "." if items else "Nessun elemento aperto."

        if action == "create_issue":
            title = str(p.get("title") or "").strip()
            if not proj or not title:
                return "Specifica project e title."

            def _do():
                res = requests.post(f"{base}/projects/{proj}/issues", headers=hdr, json={"title": title, "description": str(p.get("description") or "")}, timeout=10)
                return f"Issue GitLab creata (#{res.json().get('iid')})." if res.ok else f"Errore ({res.status_code})."

            return confirm.request(key=f"gl_{title[:16]}", title="Creare issue GitLab", detail=f"Titolo: {title}", run=_do)

        return f"Azione GitLab non supportata: {action}."
    except Exception as exc:
        return f"Errore GitLab: {exc}"
