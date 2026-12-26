"""Jarvis sul PC → Cloudflare. Il PC si collega da solo verso il Worker (nessuna porta da aprire, nessun telefono in mezzo).
Serve:  pip install websocket-client
Config in remote/remote_config.json:  "cloud_url": "https://jarvis.TUO.workers.dev",  "cloud_secret": "<PC_SECRET>"
"""
from __future__ import annotations

import base64
from collections import OrderedDict
import random
from urllib.parse import urlsplit
import json, queue, threading, time

from remote import server as S

try:
    import websocket                      # pip install websocket-client
except Exception:                         # pragma: no cover
    websocket = None


class CloudLink(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="jarvis-cloud")
        cfg = S.load_cfg()
        self.url = str(cfg.get("cloud_url", "")).rstrip("/")
        self.secret = str(cfg.get("cloud_secret", ""))
        self.out: "queue.Queue[dict]" = queue.Queue(maxsize=64)
        self.ticket_q: "queue.Queue[str]" = queue.Queue(maxsize=1)
        self._seen = OrderedDict()
        self.connected = False
        self.web_count = 0
        self.stop = False

    @property
    def enabled(self) -> bool:
        try:
            parts = urlsplit(self.url)
            return bool(websocket and parts.hostname and self.secret and parts.username is None
                        and not parts.query and not parts.fragment and
                        (parts.scheme == "https" or (parts.scheme == "http" and
                         parts.hostname in ("localhost", "127.0.0.1", "::1"))))
        except ValueError:
            return False

    def get_ticket(self, timeout=3.5) -> str | None:
        """Biglietto monouso (10 minuti) da mettere nel QR: chi lo scansiona entra collegato a questo PC."""
        if not self.connected:
            return None
        while not self.ticket_q.empty():
            self.ticket_q.get_nowait()
        try:
            self.out.put_nowait({"type": "ticket"})
        except queue.Full:
            return None
        try:
            return self.ticket_q.get(timeout=timeout)
        except queue.Empty:
            return None

    def qr_url(self) -> str | None:
        t = self.get_ticket()
        return f"{self.url}/#t={t}" if t else None

    def run(self):
        B = S.BRIDGE
        delay = 2
        while not self.stop:
            ws = None
            try:
                ws = websocket.create_connection(self.url.replace("https://", "wss://").replace("http://", "ws://") + "/ws/pc",
                                                 header=[f"Authorization: Bearer {self.secret}"],
                                                 redirect_limit=0, timeout=10)
                ws.settimeout(.25)
                from dashboard.remote_control import get_or_create_key
                ws.send(json.dumps({
                    "type": "access_key",
                    "key": get_or_create_key(),
                }))
                self.connected = True
                connected_at = last_ping = last_seen = time.monotonic()
                last_state, last_id = None, B.seq              # la storia vecchia non si rimanda: la tiene già il Worker
                B.push("sys", "Collegato al cloud.")
                while not self.stop:
                    try:
                        op, raw = ws.recv_data(control_frame=True)
                        last_seen = time.monotonic()
                        if op == websocket.ABNF.OPCODE_CLOSE:
                            raise ConnectionError("chiuso")
                        if op == websocket.ABNF.OPCODE_TEXT:
                            if len(raw) > 256_000:
                                raise ValueError("Messaggio troppo grande")
                            self._handle(json.loads(raw))
                    except websocket.WebSocketTimeoutException:
                        pass
                    now = time.monotonic()
                    if now - last_seen > 45:
                        raise TimeoutError("Cloud inattivo")
                    if now - last_ping >= 15:
                        ws.ping()
                        last_ping = now
                    if now - connected_at > 30:
                        delay = 2
                    st, _ = B.snapshot()
                    if st != last_state:
                        ws.send(json.dumps({"type": "state", "state": st})); last_state = dict(st)
                    for m in B.since(last_id):
                        last_id = m["id"]; ws.send(json.dumps({"type": "log", "log": {"id": m["id"], "kind": m["kind"], "text": m["text"]}}))
                    while not self.out.empty():
                        ws.send(json.dumps(self.out.get_nowait()))
            except Exception as exc:
                B.push("sys", f"Cloud disconnesso ({type(exc).__name__}). Riprovo tra circa {delay} s.")
            finally:
                self.connected = False
                self.web_count = 0
                if ws is not None:
                    try:
                        ws.close(timeout=1)
                    except Exception as exc:
                        print(f"[Cloud] Chiusura: {type(exc).__name__}")
                # Never resend a screenshot, access key or ticket across sessions.
                while not self.out.empty():
                    self.out.get_nowait()
            if not self.stop:
                time.sleep(delay * random.uniform(.8, 1.2))
                delay = min(30, delay * 2)

    def _handle(self, m: dict):
        B = S.BRIDGE
        if m.get("type") == "ticket":
            if self.ticket_q.empty():
                self.ticket_q.put_nowait(str(m.get("ticket", "")))
        elif m.get("type") == "say":
            text = str(m.get("text", "")).strip()
            if text:
                B.push("you", text)
                if B.on_text:
                    threading.Thread(target=B.on_text, args=(text,), daemon=True).start()
        elif m.get("type") == "action" and B.on_action:
            B.on_action(str(m.get("name", "")))
        elif m.get("type") == "style" and B.on_style:
            B.on_style(str(m.get("style", "")))
        elif m.get("type") == "web":                      # quanti telefoni/browser sono collegati al cloud
            self.web_count = int(m.get("count", 0) or 0)
            if self.web_count and B.on_client:
                B.on_client(self.web_count)
        elif m.get("type") == "remote_request":
            self._handle_remote_request(m)

    def disconnect_web_clients(self) -> bool:
        if not self.connected:
            return False
        try:
            self.out.put_nowait({"type": "disconnect_web"})
            return True
        except queue.Full:
            return False

    def _handle_remote_request(self, message: dict) -> None:
        request_id = str(message.get("id") or "")
        if not request_id or len(request_id) > 128:
            return
        # A lost response must never turn a retry into a second click.
        if not hasattr(self, "_seen"):
            self._seen = OrderedDict()
        now = time.monotonic()
        while self._seen and next(iter(self._seen.values())) < now - 60:
            self._seen.popitem(last=False)
        try:
            if request_id in self._seen:
                raise ValueError("Richiesta già ricevuta.")
            if len(self._seen) >= 4096:
                raise ValueError("Troppe richieste.")
            self._seen[request_id] = now
            from dashboard import remote_control as rc
            action = message.get("action")
            payload = message.get("payload")
            if action == "info":
                result = rc.info()
            elif action == "development":
                from dashboard.development import dispatch
                result = dispatch(payload)
            elif action == "development_package":
                from core.tasks import desktop
                from core import inputlock
                if inputlock.held():
                    raise ValueError("Sblocca il PC per la verifica.")
                result = {"id": desktop.ensure().receive(payload),
                          "message": "Test avviati. Apri Sviluppo sul PC per il confronto e l'approvazione."}
            elif action == "screen":
                image = rc.screenshot_jpeg(int((payload or {}).get("width", 800)))
                result = {"jpeg": base64.b64encode(image).decode("ascii")}
            elif action == "input":
                if not isinstance(payload, dict):
                    raise ValueError("Request body must be an object.")
                if (payload.get("t") == "power"
                        and payload.get("k") != "cancel"
                        and payload.get("confirmed") is not True):
                    raise ValueError("Power action requires explicit confirmation.")
                result = rc.handle(payload)
            elif action == "access":
                result = {"key": rc.get_or_create_key(), "url": self.url}
            elif action == "characters":
                result = []
            else:
                raise ValueError("Unknown remote action.")
            response = {
                "type": "remote_response",
                "id": request_id,
                "ok": True,
                "result": result,
            }
        except Exception as exc:
            response = {
                "type": "remote_response",
                "id": request_id,
                "ok": False,
                "error": str(exc),
            }
        self.out.put_nowait(response)


_link: CloudLink | None = None
_link_lock = threading.Lock()


def get_link() -> CloudLink | None:
    return _link


def start() -> CloudLink | None:
    global _link
    with _link_lock:
        if _link and _link.is_alive():
            return _link
        link = CloudLink()
        if not link.enabled:
            _link = None
            return None
        _link = link
        link.start()
        return link
