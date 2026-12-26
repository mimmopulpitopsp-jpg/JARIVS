"""
plugins/spotify_control.py — Real Spotify Web API v1 plugin for JARVIS.
Reads credentials from config/jarvis_integrations.env (or DPAPI store):
  SPOTIFY_ACCESS_TOKEN  OR  SPOTIFY_CLIENT_ID + SPOTIFY_CLIENT_SECRET + SPOTIFY_REFRESH_TOKEN
"""
from __future__ import annotations

import base64
import os
import time
import requests

from core.integrations_env import get_key

_API = "https://api.spotify.com/v1"

PLUGIN = {
    "name": "spotify_control",
    "category": "media",
    "version": "1.0.0",
    "api": "Spotify Web API v1",
    "permissions": ["media.read", "media.control"],
    "dependencies": ["requests"],
    "brief": "Spotify playback, search, playlists, volume, and devices via official Web API.",
    "description": (
        "Controls Spotify via the official Web API: now playing, search tracks/artists/playlists, "
        "play/pause/next/previous, set volume, list playlists, and list devices. "
        "For a request to play music without a specific track or artist, call action='play' with no query; "
        "it selects and starts music automatically. "
        "Requires credentials in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["status", "now_playing", "search", "play", "resume", "pause", "next", "previous", "volume", "playlists", "devices"],
            },
            "query": {"type": "STRING", "description": "Track, artist, or playlist search query."},
            "volume_percent": {"type": "INTEGER", "description": "Volume 0..100."},
            "uri": {"type": "STRING", "description": "Optional Spotify URI to play."},
        },
        "required": ["action"],
    },
}


def _get_token() -> str:
    direct = get_key("SPOTIFY_ACCESS_TOKEN")
    if direct:
        return direct
    cid = get_key("SPOTIFY_CLIENT_ID")
    sec = get_key("SPOTIFY_CLIENT_SECRET")
    ref = get_key("SPOTIFY_REFRESH_TOKEN")
    if not (cid and sec and ref):
        return ""
    basic = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    r = requests.post(
        "https://accounts.spotify.com/api/token",
        headers={"Authorization": f"Basic {basic}"},
        data={"grant_type": "refresh_token", "refresh_token": ref},
        timeout=10,
    )
    if r.ok:
        return str(r.json().get("access_token") or "")
    return ""


def _open_desktop_app() -> None:
    if os.name == "nt":
        try:
            os.startfile("spotify:")
        except Exception:
            pass


def _wait_for_device(hdr: dict[str, str], timeout_seconds: float = 8.0, *, desktop_only=False) -> dict | None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        r = requests.get(f"{_API}/me/player/devices", headers=hdr, timeout=8)
        if r.ok:
            devices = r.json().get("devices") or []
            if desktop_only:
                devices = [d for d in devices if d.get("type") == "Computer"
                           and d.get("id") and not d.get("is_restricted")]
                if len(devices) > 1:
                    devices = [d for d in devices if d.get("name", "").casefold()
                               == os.getenv("COMPUTERNAME", "").casefold()]
            active = [d for d in devices if d.get("is_active")]
            if active:
                return active[0]
            if devices:
                return devices[0]
        time.sleep(1)
    return None


def play_desktop_track(uri: str) -> bool:
    """Target Spotify Desktop directly without transferring playback to a phone."""
    try:
        token = _get_token()
        if not token:
            return False
        hdr = {"Authorization": f"Bearer {token}"}
        _open_desktop_app()
        device = _wait_for_device(hdr, desktop_only=True)
        if not device:
            return False
        response = requests.put(
            f"{_API}/me/player/play", headers=hdr, params={"device_id": device["id"]},
            json={"uris": [uri]}, timeout=8,
        )
        return response.status_code in (200, 202, 204)
    except requests.RequestException:
        return False


def _find_track_uri(hdr: dict[str, str], query: str) -> tuple[str | None, str]:
    r = requests.get(
        f"{_API}/search",
        headers=hdr,
        params={"q": query, "type": "track", "limit": 1},
        timeout=8,
    )
    if not r.ok:
        return None, f"Ricerca Spotify fallita ({r.status_code})."
    tracks = ((r.json().get("tracks") or {}).get("items") or [])
    if not tracks:
        return None, f"Nessun risultato su Spotify per '{query}'."
    track = tracks[0]
    name = track.get("name") or query
    artists = ", ".join(a.get("name", "") for a in track.get("artists") or [])
    return track.get("uri"), f"{name} di {artists}" if artists else name


def playback_info(known=None):
    """Metadata for a connected account when Windows has no local session."""
    from urllib.parse import urlparse
    token=_get_token()
    if not token:
        return "Apri Spotify sul PC o configura il plugin Spotify."
    response=requests.get(_API+"/me/player",headers={"Authorization":"Bearer "+token},timeout=5)
    if response.status_code==204:
        return "Nessun brano in riproduzione."
    if not response.ok:
        return f"Spotify non disponibile ({response.status_code})"
    state=response.json()
    item=state.get("item") or {}
    key=item.get("uri") or item.get("name")
    result=dict(key=key,title=item.get("name") or "Spotify",
                artist=", ".join(a["name"] for a in item.get("artists") or []),
                playing=bool(state.get("is_playing")),position=(state.get("progress_ms") or 0)/1000,
                duration=(item.get("duration_ms") or 0)/1000,stamp=time.monotonic())
    images=(item.get("album") or {}).get("images") or []
    if key!=known and images:
        url=min(images,key=lambda i:abs((i.get("width") or 0)-200))["url"]
        if urlparse(url).scheme=="https" and urlparse(url).hostname in ("i.scdn.co","image-cdn-ak.spotifycdn.com"):
            try:
                with requests.get(url,timeout=4,stream=True,allow_redirects=False) as cover:
                    if cover.status_code==200:
                        result["cover"]=cover.raw.read(1024**2)
            except requests.RequestException:
                pass
    return result


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "now_playing").strip().lower()
        token = _get_token()
        if not token:
            return "Spotify non configurato: inserisci SPOTIFY_ACCESS_TOKEN (o CLIENT_ID/SECRET/REFRESH_TOKEN) in config/jarvis_integrations.env."
        hdr = {"Authorization": f"Bearer {token}"}

        if action == "status":
            r = requests.get(f"{_API}/me", headers=hdr, timeout=8)
            return f"Spotify connesso come {r.json().get('display_name') or 'utente'}." if r.ok else f"Errore Spotify ({r.status_code})."

        if action == "now_playing":
            r = requests.get(f"{_API}/me/player/currently-playing", headers=hdr, timeout=8)
            if r.status_code == 204 or not r.content:
                return "Nessun brano in riproduzione su Spotify."
            if not r.ok:
                return f"Errore Spotify ({r.status_code})."
            item = (r.json() or {}).get("item") or {}
            name = item.get("name") or "?"
            artists = ", ".join(a.get("name", "") for a in item.get("artists") or [])
            return f"In riproduzione su Spotify: {name} di {artists}."

        if action == "search":
            q = str((parameters or {}).get("query") or "").strip()
            if not q:
                return "Specifica cosa cercare su Spotify."
            r = requests.get(f"{_API}/search", headers=hdr, params={"q": q, "type": "track", "limit": 5}, timeout=8)
            if not r.ok:
                return f"Ricerca Spotify fallita ({r.status_code})."
            tracks = ((r.json().get("tracks") or {}).get("items") or [])
            if not tracks:
                return f"Nessun risultato su Spotify per '{q}'."
            lines = ", ".join(f"{t['name']} ({t['artists'][0]['name']})" for t in tracks if t.get("artists"))
            return f"Risultati Spotify: {lines}."

        if action == "play":
            uri = str((parameters or {}).get("uri") or "").strip()
            query = str((parameters or {}).get("query") or "").strip()
            track_label = ""

            _open_desktop_app()

            if not uri and not query:
                query = "top hits"

            if not uri and query:
                if query.lower() in ("random", "casuale", "a caso", "musica"):
                    query = "top hits"
                uri, track_label = _find_track_uri(hdr, query)
                if not uri:
                    return track_label

            device = _wait_for_device(hdr)
            if not device:
                return "Impossibile trovare un dispositivo Spotify. Apri Spotify sul dispositivo selezionato e riprova."

            transfer = requests.put(
                f"{_API}/me/player",
                headers=hdr,
                json={"device_ids": [device["id"]], "play": False},
                timeout=8,
            )
            if transfer.status_code not in (200, 204):
                return f"Impossibile selezionare il dispositivo Spotify ({transfer.status_code})."

            body = {"uris": [uri]} if uri.startswith("spotify:track:") else ({"context_uri": uri} if uri else None)
            r = requests.put(f"{_API}/me/player/play", headers=hdr, json=body, timeout=8)
            if r.status_code in (200, 202, 204):
                return f"Riproduzione avviata su Spotify: {track_label}." if query else "Riproduzione avviata su Spotify."
            return f"Impossibile avviare la riproduzione ({r.status_code})."

        if action == "resume":
            r = requests.put(f"{_API}/me/player/play", headers=hdr, timeout=8)
            return "Riproduzione ripresa." if r.ok else f"Errore Spotify ({r.status_code})."

        if action == "pause":
            r = requests.put(f"{_API}/me/player/pause", headers=hdr, timeout=8)
            return "Spotify in pausa." if r.status_code in (200, 202, 204) else f"Errore pausa ({r.status_code})."

        if action == "next":
            r = requests.post(f"{_API}/me/player/next", headers=hdr, timeout=8)
            return "Brano successivo su Spotify." if r.status_code in (200, 202, 204) else f"Errore skip ({r.status_code})."

        if action == "previous":
            r = requests.post(f"{_API}/me/player/previous", headers=hdr, timeout=8)
            return "Brano precedente su Spotify." if r.status_code in (200, 202, 204) else f"Errore ({r.status_code})."

        if action == "volume":
            vol = max(0, min(100, int((parameters or {}).get("volume_percent", 50))))
            r = requests.put(f"{_API}/me/player/volume", headers=hdr, params={"volume_percent": vol}, timeout=8)
            return f"Volume Spotify impostato al {vol}%." if r.status_code in (200, 202, 204) else f"Errore volume ({r.status_code})."

        if action == "playlists":
            r = requests.get(f"{_API}/me/playlists", headers=hdr, params={"limit": 10}, timeout=8)
            if not r.ok:
                return f"Errore playlist Spotify ({r.status_code})."
            items = r.json().get("items") or []
            return "Playlist Spotify: " + ", ".join(p.get("name", "?") for p in items) + "." if items else "Nessuna playlist trovata."

        if action == "devices":
            r = requests.get(f"{_API}/me/player/devices", headers=hdr, timeout=8)
            if not r.ok:
                return f"Errore dispositivi Spotify ({r.status_code})."
            devs = r.json().get("devices") or []
            return "Dispositivi Spotify: " + ", ".join(f"{d['name']} ({'attivo' if d.get('is_active') else 'standby'})" for d in devs) + "." if devs else "Nessun dispositivo Spotify attivo."

        return f"Azione Spotify non supportata: {action}."
    except Exception as exc:
        return f"Errore Spotify: {exc}"
