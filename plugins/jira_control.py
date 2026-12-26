"""
plugins/jira_control.py — Real Jira Cloud REST API v3 plugin for JARVIS.
Reads JIRA_URL, JIRA_EMAIL, and JIRA_API_TOKEN from config/jarvis_integrations.env.
"""
from __future__ import annotations

import requests

from core import confirm
from core.integrations_env import get_key

PLUGIN = {
    "name": "jira_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "Jira Cloud REST API v3",
    "permissions": ["jira.read", "jira.write_confirm"],
    "dependencies": ["requests"],
    "brief": "Jira projects, JQL issue search, and confirmed issue creation.",
    "description": (
        "Connects to Jira Cloud via official REST API v3. "
        "Requires JIRA_URL, JIRA_EMAIL, and JIRA_API_TOKEN in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "projects", "search_issues", "create_issue"]},
            "jql": {"type": "STRING", "description": "JQL query string."},
            "project_key": {"type": "STRING"},
            "summary": {"type": "STRING"},
            "issue_type": {"type": "STRING"},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        base = get_key("JIRA_URL").rstrip("/")
        email = get_key("JIRA_EMAIL")
        tok = get_key("JIRA_API_TOKEN")
        if not (base and email and tok):
            return "Jira non configurato: inserisci JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN in config/jarvis_integrations.env."
        auth = (email, tok)
        hdr = {"Accept": "application/json", "Content-Type": "application/json"}
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()

        if action == "status":
            r = requests.get(f"{base}/rest/api/3/myself", auth=auth, headers=hdr, timeout=8)
            return f"Jira connesso come {r.json().get('displayName')}." if r.ok else f"Errore Jira ({r.status_code})."

        if action == "projects":
            r = requests.get(f"{base}/rest/api/3/project/search", auth=auth, headers=hdr, params={"maxResults": 10}, timeout=8)
            if not r.ok:
                return f"Errore progetti Jira ({r.status_code})."
            items = r.json().get("values") or []
            return "Progetti Jira: " + ", ".join(f"{x['key']} ({x['name']})" for x in items) + "." if items else "Nessun progetto."

        if action == "search_issues":
            jql = str(p.get("jql") or "assignee = currentUser() AND statusCategory != Done").strip()
            r = requests.get(f"{base}/rest/api/3/search/jql", auth=auth, headers=hdr, params={"jql": jql, "maxResults": 8, "fields": "summary,status"}, timeout=8)
            if not r.ok:
                return f"Errore ricerca Jira ({r.status_code})."
            issues = r.json().get("issues") or []
            return "Issue Jira: " + ", ".join(f"{i['key']}: {i.get('fields',{}).get('summary','')}" for i in issues[:6]) + "." if issues else "Nessuna issue trovata."

        if action == "create_issue":
            pkey = str(p.get("project_key") or "").strip()
            summary = str(p.get("summary") or "").strip()
            itype = str(p.get("issue_type") or "Task").strip()
            if not (pkey and summary):
                return "Specifica project_key e summary."

            def _do():
                res = requests.post(
                    f"{base}/rest/api/3/issue",
                    auth=auth, headers=hdr,
                    json={"fields": {"project": {"key": pkey}, "summary": summary, "issuetype": {"name": itype}}},
                    timeout=10,
                )
                return f"Issue Jira {res.json().get('key')} creata." if res.ok else f"Errore ({res.status_code})."

            return confirm.request(key=f"jira_{pkey}_{summary[:15]}", title=f"Creare issue Jira ({pkey})", detail=summary, run=_do)

        return f"Azione Jira non supportata: {action}."
    except Exception as exc:
        return f"Errore Jira: {exc}"
