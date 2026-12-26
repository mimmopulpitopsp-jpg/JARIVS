"""
plugins/social_media_hub.py — Unified official-API plugin for Twitch, Reddit, X, and eBay search.
Reads keys from config/jarvis_integrations.env (or DPAPI store).
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

PLUGIN = {
    "name": "social_media_hub",
    "category": "media",
    "version": "1.0.0",
    "api": "Twitch Helix / Reddit / X v2 / eBay Browse REST APIs",
    "permissions": ["social.read"],
    "dependencies": ["requests"],
    "brief": "Read-only Twitch streams, Reddit hot posts, X recent posts, and eBay search.",
    "description": (
        "Queries official read-only APIs for Twitch, Reddit, X (Twitter), and eBay "
        "when credentials are set in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["twitch_live", "reddit_hot", "x_search", "ebay_search"]},
            "query": {"type": "STRING", "description": "Channel/subreddit/search term."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "").strip().lower()
        q = str(p.get("query") or "").strip()

        if action == "twitch_live":
            cid = get_key("TWITCH_CLIENT_ID")
            tok = get_key("TWITCH_ACCESS_TOKEN")
            if not (cid and tok):
                return "Twitch non configurato: inserisci TWITCH_CLIENT_ID e TWITCH_ACCESS_TOKEN in config/jarvis_integrations.env."
            params = {"user_login": q} if q else {"first": 5}
            r = requests.get("https://api.twitch.tv/helix/streams", headers={"Client-Id": cid, "Authorization": f"Bearer {tok}"}, params=params, timeout=8)
            if not r.ok:
                return f"Errore Twitch ({r.status_code})."
            items = r.json().get("data") or []
            if not items:
                return f"Nessuna live attiva su Twitch{' per ' + q if q else ''}."
            return "Live Twitch: " + ", ".join(f"{x['user_name']} ({x['viewer_count']} spettatori)" for x in items[:5]) + "."

        if action == "reddit_hot":
            sub = q.lstrip("r/").strip() or "technology"
            tok = get_key("REDDIT_ACCESS_TOKEN")
            hdr = {"User-Agent": "JARVIS-Ultimate/1.0"}
            if tok:
                hdr["Authorization"] = f"Bearer {tok}"
                url = f"https://oauth.reddit.com/r/{sub}/hot"
            else:
                url = f"https://www.reddit.com/r/{sub}/hot.json"
            r = requests.get(url, headers=hdr, params={"limit": 5}, timeout=8)
            if not r.ok:
                return f"Errore Reddit ({r.status_code})."
            posts = ((r.json().get("data") or {}).get("children") or [])
            titles = [c["data"]["title"] for c in posts if isinstance(c, dict) and c.get("data")]
            return f"Post su r/{sub}: " + "; ".join(titles[:4]) + "." if titles else f"Nessun post trovato su r/{sub}."

        if action == "x_search":
            tok = get_key("X_BEARER_TOKEN")
            if not tok:
                return "X non configurato: inserisci X_BEARER_TOKEN in config/jarvis_integrations.env."
            if not q:
                return "Specifica cosa cercare su X."
            r = requests.get("https://api.twitter.com/2/tweets/search/recent", headers={"Authorization": f"Bearer {tok}"}, params={"query": q, "max_results": 10}, timeout=8)
            if not r.ok:
                return f"Errore X API ({r.status_code})."
            tweets = r.json().get("data") or []
            return f"Post recenti su X per '{q}': " + "; ".join(t.get("text", "")[:90] for t in tweets[:3]) + "." if tweets else "Nessun post trovato."

        if action == "ebay_search":
            tok = get_key("EBAY_ACCESS_TOKEN")
            if not tok:
                return "eBay non configurato: inserisci EBAY_ACCESS_TOKEN in config/jarvis_integrations.env."
            if not q:
                return "Specifica cosa cercare su eBay."
            r = requests.get("https://api.ebay.com/buy/browse/v1/item_summary/search", headers={"Authorization": f"Bearer {tok}"}, params={"q": q, "limit": 5}, timeout=8)
            if not r.ok:
                return f"Errore eBay ({r.status_code})."
            items = r.json().get("itemSummaries") or []
            return "Risultati eBay: " + ", ".join(f"{x.get('title','')[:45]} ({(x.get('price') or {}).get('value','?')} {(x.get('price') or {}).get('currency','')})" for x in items[:4]) + "." if items else "Nessun risultato su eBay."

        return f"Azione non supportata: {action}."
    except Exception as exc:
        return f"Errore Social/Media Hub: {exc}"
