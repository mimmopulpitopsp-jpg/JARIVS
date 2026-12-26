"""
plugins/github_control.py — Real GitHub REST API v3 plugin for JARVIS.
Reads GITHUB_TOKEN from config/jarvis_integrations.env (or DPAPI store).
"""
from __future__ import annotations

import requests

from core import confirm
from core.integrations_env import get_key

_API = "https://api.github.com"

PLUGIN = {
    "name": "github_control",
    "category": "productivity",
    "version": "1.0.0",
    "api": "GitHub REST API v3",
    "permissions": ["github.read", "github.write_confirm"],
    "dependencies": ["requests"],
    "brief": "GitHub repos, issues, PRs, notifications, and confirmed issue creation.",
    "description": (
        "Connects to GitHub via official REST API v3: profile status, list/search repositories, "
        "list issues/PRs, unread notifications, and create issues (with confirmation). "
        "Requires GITHUB_TOKEN in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "repos", "search_repos", "issues", "pulls", "notifications", "create_issue"]},
            "repo": {"type": "STRING", "description": "Repository in owner/name format."},
            "query": {"type": "STRING", "description": "Search query."},
            "title": {"type": "STRING", "description": "Issue title."},
            "body": {"type": "STRING", "description": "Issue body."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        token = get_key("GITHUB_TOKEN")
        if not token:
            return "GitHub non configurato: inserisci GITHUB_TOKEN in config/jarvis_integrations.env."
        hdr = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        repo = str(p.get("repo") or "").strip()

        if action == "status":
            r = requests.get(f"{_API}/user", headers=hdr, timeout=8)
            return f"GitHub connesso come @{r.json().get('login')}." if r.ok else f"Errore GitHub ({r.status_code})."

        if action == "repos":
            r = requests.get(f"{_API}/user/repos", headers=hdr, params={"sort": "updated", "per_page": 10}, timeout=8)
            if not r.ok:
                return f"Errore repos GitHub ({r.status_code})."
            names = [x.get("full_name", "") for x in r.json()]
            return "Repository recenti: " + ", ".join(names) + "." if names else "Nessun repository trovato."

        if action == "search_repos":
            q = str(p.get("query") or "").strip()
            r = requests.get(f"{_API}/search/repositories", headers=hdr, params={"q": q, "per_page": 5}, timeout=8)
            if not r.ok:
                return f"Ricerca GitHub fallita ({r.status_code})."
            items = r.json().get("items") or []
            return "Risultati GitHub: " + ", ".join(f"{x['full_name']} ({x.get('stargazers_count',0)}★)" for x in items) + "." if items else "Nessun repository trovato."

        if action in ("issues", "pulls"):
            if "/" not in repo:
                return "Specifica repo nel formato owner/nome."
            ep = "issues" if action == "issues" else "pulls"
            r = requests.get(f"{_API}/repos/{repo}/{ep}", headers=hdr, params={"state": "open", "per_page": 8}, timeout=8)
            if not r.ok:
                return f"Errore {ep} GitHub ({r.status_code})."
            items = r.json() or []
            return f"{ep.title()} aperti su {repo}: " + ", ".join(f"#{i['number']} {i['title']}" for i in items[:6]) + "." if items else f"Nessun {ep} aperto su {repo}."

        if action == "notifications":
            r = requests.get(f"{_API}/notifications", headers=hdr, params={"per_page": 10}, timeout=8)
            if not r.ok:
                return f"Errore notifiche GitHub ({r.status_code})."
            items = r.json() or []
            return f"Hai {len(items)} notifiche GitHub non lette." if items else "Nessuna notifica GitHub non letta."

        if action == "create_issue":
            title = str(p.get("title") or "").strip()
            body = str(p.get("body") or "").strip()
            if "/" not in repo or not title:
                return "Specifica repo (owner/nome) e title per creare la issue."

            def _do():
                res = requests.post(f"{_API}/repos/{repo}/issues", headers=hdr, json={"title": title, "body": body}, timeout=10)
                if res.ok:
                    num = res.json().get("number")
                    return f"Issue #{num} creata su {repo}."
                return f"Errore creazione issue ({res.status_code})."

            return confirm.request(
                key=f"gh_issue_{repo}_{title[:20]}",
                title=f"Creare issue GitHub su {repo}",
                detail=f"Titolo: {title}",
                run=_do,
            )

        return f"Azione GitHub non supportata: {action}."
    except Exception as exc:
        return f"Errore GitHub: {exc}"
