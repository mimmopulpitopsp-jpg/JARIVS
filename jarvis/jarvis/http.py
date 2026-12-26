"""Piccolo client HTTP (solo stdlib) con timeout e errori espliciti."""
from __future__ import annotations
import json, urllib.error, urllib.parse, urllib.request


class HttpError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg); self.status = status


def request(method: str, url: str, *, headers: dict | None = None, json_body=None, form: dict | None = None,
            params: dict | None = None, timeout: float = 20, raw: bool = False, auth: tuple | None = None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    data = None
    h = {"User-Agent": "JARVIS/1.0", **(headers or {})}
    if json_body is not None:
        data = json.dumps(json_body).encode(); h["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode(); h["Content-Type"] = "application/x-www-form-urlencoded"
    if auth:
        import base64
        h["Authorization"] = "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        raise HttpError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8','replace')}", e.code)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise HttpError(f"Rete/timeout: {e}")
    if raw:
        return body
    txt = body.decode("utf-8", "replace")
    try:
        return json.loads(txt)
    except ValueError:
        return txt
