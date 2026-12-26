"""JARVIS remoto: un solo server, due modi di usarlo.

  python -m remote.server --mode gateway   su un dispositivo SEMPRE ACCESO in casa (Raspberry, NAS, telefono vecchio...).
        È lui il "sito": un link fisso, la password, il pulsante «Accendi PC» (Wake-on-LAN) e, quando il PC è su,
        passa i comandi a Jarvis.
  python -m remote.server --mode pc        dentro Jarvis sul PC (lo avvia remote/integration.py). Espone solo l'API di Jarvis.
  python -m remote.server --mode direct    PC con il sito diretto (niente accensione: il PC deve già essere acceso).

Solo libreria standard di Python: niente da installare.
"""
from __future__ import annotations

import argparse, getpass, hashlib, hmac, http.client, json, mimetypes, os, re, secrets, socket, sys, threading, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
CFG_PATH = Path(os.environ.get("JARVIS_REMOTE_CONFIG", HERE / "remote_config.json"))
SESS_PATH = HERE / ".sessions.json"
COOKIE = "jv_session"
SESSION_DAYS = 30
PASSWORD_MIN_LENGTH = 16

DEFAULTS = {
    "port": 8080,                   # porta del sito (gateway/direct)
    "pc_api_port": 8765,            # porta dell'API di Jarvis sul PC
    "pc_host": "192.168.1.50",      # IP del PC in casa (meglio se fisso: prenotalo nel router)
    "pc_mac": "AA:BB:CC:DD:EE:FF",  # MAC della scheda di rete del PC (lo scrive setup_pc.ps1)
    "broadcast": "192.168.1.255",   # indirizzo broadcast della rete di casa
    "public_url": "",               # il tuo link fisso, solo per mostrarlo in Jarvis
}

# ───────────────────────────── configurazione e password ─────────────────────────────
def _hash(pw: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000).hex()

def load_cfg() -> dict:
    try:
        cfg = json.loads(CFG_PATH.read_text("utf-8-sig"))
    except FileNotFoundError:
        cfg = {}
    except (OSError, ValueError) as exc:
        raise RuntimeError("Impossibile leggere remote_config.json; correggi o ripristina il file.") from exc
    if not isinstance(cfg, dict):
        raise RuntimeError("remote_config.json deve contenere un oggetto JSON.")
    changed = False
    for k, v in DEFAULTS.items():
        if k not in cfg:
            cfg[k] = v; changed = True
    if "link_secret" not in cfg:                       # segreto condiviso fra gateway e PC
        cfg["link_secret"] = secrets.token_hex(24); changed = True
    if changed:
        CFG_PATH.write_text(json.dumps(cfg, indent=2), "utf-8")
        try: os.chmod(CFG_PATH, 0o600)
        except OSError: pass
    return cfg

def check_password(cfg: dict, pw: str) -> bool:
    return hmac.compare_digest(_hash(pw, bytes.fromhex(cfg["pw_salt"])), cfg["pw_hash"])

def password_is_configured(cfg: dict) -> bool:
    if cfg.get("password_configured") is not True:
        return False
    try:
        return len(bytes.fromhex(cfg["pw_salt"])) == 16 and len(bytes.fromhex(cfg["pw_hash"])) == 32
    except (KeyError, TypeError, ValueError):
        return False

def set_password(pw: str) -> None:
    if len(pw) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"La password deve contenere almeno {PASSWORD_MIN_LENGTH} caratteri.")
    cfg = load_cfg(); salt = secrets.token_bytes(16)
    cfg["pw_salt"], cfg["pw_hash"] = salt.hex(), _hash(pw, salt)
    cfg["password_configured"] = True
    CFG_PATH.write_text(json.dumps(cfg, indent=2), "utf-8")
    try: os.chmod(CFG_PATH, 0o600)
    except OSError: pass

# ───────────────────────────── sessioni e blocco tentativi ─────────────────────────────
class Sessions:
    def __init__(self):
        self.lock = threading.Lock()
        try: self.data = json.loads(SESS_PATH.read_text("utf-8"))
        except (OSError, ValueError): self.data = {}
    def _save(self):
        try: SESS_PATH.write_text(json.dumps(self.data), "utf-8")
        except OSError: pass
    def new(self) -> str:
        tok = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.data = {h: e for h, e in self.data.items() if e > now}
            self.data[hashlib.sha256(tok.encode()).hexdigest()] = now + SESSION_DAYS * 86400
            self._save()
        return tok
    def valid(self, tok: str) -> bool:
        if not tok: return False
        h = hashlib.sha256(tok.encode()).hexdigest()
        with self.lock: return self.data.get(h, 0) > time.time()
    def drop(self, tok: str):
        with self.lock:
            self.data.pop(hashlib.sha256(tok.encode()).hexdigest(), None); self._save()

class Throttle:
    """5 errori = blocco di 1 minuto, che raddoppia a ogni serie (fino a 1 ora)."""
    def __init__(self): self.fails, self.until, self.lock = {}, {}, threading.Lock()
    def wait(self, ip: str) -> int:
        with self.lock: return max(0, int(self.until.get(ip, 0) - time.time()))
    def fail(self, ip: str):
        with self.lock:
            n = self.fails[ip] = self.fails.get(ip, 0) + 1
            if n % 5 == 0: self.until[ip] = time.time() + min(3600, 60 * 2 ** (n // 5 - 1))
    def ok(self, ip: str):
        with self.lock: self.fails.pop(ip, None); self.until.pop(ip, None)

# ───────────────────────────── ponte con Jarvis (modo pc / direct) ─────────────────────────────
class Bridge:
    """Quello che Jarvis fornisce: integration.py chiama questi metodi."""
    def __init__(self):
        self.lock = threading.Lock()
        self.log: list = []
        self.seq = 0
        self.state = {"epoch": int(time.time()), "state": "IDLE", "speaking": False, "muted": False, "amp": 0.0, "cpu": 0.0, "mem": 0.0,
                      "name": "J.A.R.V.I.S", "style": "arc"}
        self.on_text = None          # callable(str)
        self.on_action = None        # callable(name) -> str
        self.on_style = None         # callable(style)
        self.clients = 0
        self.on_client = None        # callable(n) chiamato quando cambia il numero di collegati
    def push(self, kind: str, text: str):
        with self.lock:
            self.seq += 1
            self.log.append({"id": self.seq, "kind": kind, "text": str(text)[:4000], "t": time.time()})
            del self.log[:-200]
    def update(self, **kw):
        with self.lock: self.state.update(kw)
    def snapshot(self):
        with self.lock: return dict(self.state), self.seq
    def since(self, last: int):
        with self.lock: return [m for m in self.log if m["id"] > last]

BRIDGE = Bridge()

# ───────────────────────────── Wake-on-LAN ─────────────────────────────
def magic_packet(mac: str) -> bytes:
    raw = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", mac))
    if len(raw) != 6: raise ValueError("MAC non valido (servono 6 byte, es. AA:BB:CC:DD:EE:FF)")
    return b"\xff" * 6 + raw * 16

def wake(cfg: dict) -> None:
    pkt = magic_packet(cfg["pc_mac"])
    targets = {(cfg.get("broadcast") or "255.255.255.255", 9), ("255.255.255.255", 9), (cfg.get("broadcast") or "255.255.255.255", 7)}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        for t in targets:
            for _ in range(3):
                try: s.sendto(pkt, t)
                except OSError: pass
                time.sleep(.05)
    finally: s.close()

def port_open(host: str, port: int, timeout=1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout): return True
    except OSError: return False

# ───────────────────────────── HTTP ─────────────────────────────
class App:
    def __init__(self, mode: str):
        self.mode, self.cfg = mode, load_cfg()
        if mode in ("gateway", "direct") and not password_is_configured(self.cfg):
            raise RuntimeError(
                "Password gateway non configurata. Esegui `python -m remote.server --set-password`."
            )
        self.sessions, self.throttle = Sessions(), Throttle()
        self.last_wake = 0.0
        self.pc_cache = (0.0, None)

class Handler(BaseHTTPRequestHandler):
    app: App
    server_version = "JarvisRemote"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    # utilità
    def ip(self) -> str:
        peer = self.client_address[0]
        if peer in ("127.0.0.1", "::1"):                      # dietro a un tunnel locale: l'IP vero è nell'intestazione
            return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or peer)
        return peer
    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def body_json(self) -> dict:
        n = min(int(self.headers.get("Content-Length") or 0), 65536)
        try: return json.loads(self.rfile.read(n) or b"{}")
        except ValueError: return {}
    def token(self) -> str:
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[COOKIE].value if COOKIE in c else ""
    def authed(self) -> bool:
        if self.app.mode == "pc":                              # sul PC entra solo il gateway, col segreto condiviso
            return hmac.compare_digest(self.headers.get("X-Link", ""), self.app.cfg["link_secret"])
        return self.app.sessions.valid(self.token())

    # routing
    def do_GET(self): self.route("GET")
    def do_POST(self): self.route("POST")
    def route(self, method):
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/"): return self.api(method, path)
            if self.app.mode == "pc": return self.send_json({"error": "not found"}, 404)
            return self.static(path)
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception as e:
            try: self.send_json({"error": str(e)}, 500)
            except Exception: pass

    def static(self, path):
        if path in ("/", ""): path = "/index.html"
        f = (WEB / path.lstrip("/")).resolve()
        if WEB not in f.parents or not f.is_file(): return self.send_json({"error": "not found"}, 404)
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache" if f.suffix == ".html" else "public, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers(); self.wfile.write(data)

    def api(self, method, path):
        app = self.app
        if path == "/api/login" and method == "POST" and app.mode != "pc":
            ip = self.ip(); w = app.throttle.wait(ip)
            if w: return self.send_json({"ok": False, "error": f"Troppi tentativi. Riprova tra {w} secondi.", "wait": w}, 429)
            pw = str(self.body_json().get("password", ""))
            if check_password(app.cfg, pw):
                app.throttle.ok(ip); tok = app.sessions.new()
                ck = f"{COOKIE}={tok}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict" + ("; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else "")
                return self.send_json({"ok": True}, headers={"Set-Cookie": ck})
            app.throttle.fail(ip); time.sleep(.6)
            return self.send_json({"ok": False, "error": "Password sbagliata."}, 401)
        if path == "/api/logout" and method == "POST":
            app.sessions.drop(self.token())
            return self.send_json({"ok": True}, headers={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly"})
        if path == "/api/session": return self.send_json({"authed": self.authed(), "mode": app.mode})
        if not self.authed(): return self.send_json({"error": "non autorizzato"}, 401)

        if app.mode == "gateway":
            if path == "/api/pc": return self.send_json(self.pc_status())
            if path == "/api/wake" and method == "POST":
                if time.time() - app.last_wake < 8: return self.send_json({"ok": True, "note": "già inviato da poco"})
                app.last_wake = time.time(); wake(app.cfg)
                return self.send_json({"ok": True})
            return self.proxy(method, path)
        if path == "/api/pc": return self.send_json({"mode": "direct", "online": True, "jarvis": True, "stage": "ready"})
        return self.jarvis_api(method, path)

    # stato del PC visto dal gateway
    def pc_status(self) -> dict:
        app, cfg = self.app, self.app.cfg
        t, cached = app.pc_cache
        if cached and time.time() - t < 1.5: return cached
        host, jport = cfg["pc_host"], int(cfg["pc_api_port"])
        jarvis = False
        if port_open(host, jport, .8):
            try:
                c = http.client.HTTPConnection(host, jport, timeout=2)
                c.request("GET", "/api/state", headers={"X-Link": cfg["link_secret"]})
                jarvis = c.getresponse().status == 200; c.close()
            except OSError: jarvis = False
        win = jarvis or any(port_open(host, p, .6) for p in (445, 135, 3389))
        waking = time.time() - app.last_wake < 240
        stage = "ready" if jarvis else "jarvis" if win else "waking" if waking else "off"
        res = {"mode": "gateway", "online": win, "jarvis": jarvis, "stage": stage, "since_wake": int(time.time() - app.last_wake) if waking else None}
        app.pc_cache = (time.time(), res)
        return res

    def proxy(self, method, path):
        cfg = self.app.cfg
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(n, 65536)) if n else None
        try:
            c = http.client.HTTPConnection(cfg["pc_host"], int(cfg["pc_api_port"]), timeout=15)
            c.request(method, self.path, body=body, headers={"X-Link": cfg["link_secret"], "Content-Type": "application/json"})
            r = c.getresponse()
        except OSError:
            return self.send_json({"error": "PC non raggiungibile", "stage": "off"}, 503)
        if "text/event-stream" in (r.getheader("Content-Type") or ""):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close"); self.send_header("X-Accel-Buffering", "no"); self.end_headers()
            self.close_connection = True
            try:
                while True:
                    chunk = r.fp.readline()
                    if not chunk: break
                    self.wfile.write(chunk); self.wfile.flush()
            finally: c.close()
            return
        data = r.read(); c.close()
        self.send_response(r.status)
        self.send_header("Content-Type", r.getheader("Content-Type") or "application/json")
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(data)

    # API di Jarvis (modo pc / direct)
    def jarvis_api(self, method, path):
        b = BRIDGE
        if path == "/api/state":
            st, seq = b.snapshot(); return self.send_json({**st, "seq": seq})
        if path == "/api/history": return self.send_json({"log": b.since(0)[-80:]})
        if path == "/api/say" and method == "POST":
            text = str(self.body_json().get("text", "")).strip()[:2000]
            if not text: return self.send_json({"ok": False}, 400)
            b.push("you", text)
            if b.on_text: threading.Thread(target=b.on_text, args=(text,), daemon=True).start()
            return self.send_json({"ok": True})
        if path == "/api/action" and method == "POST":
            name = str(self.body_json().get("name", ""))
            if name not in ("stop", "mute", "unmute", "sleep", "wake"): return self.send_json({"ok": False}, 400)
            msg = b.on_action(name) if b.on_action else ""
            return self.send_json({"ok": True, "msg": msg})
        if path == "/api/style" and method == "POST":
            s = str(self.body_json().get("style", ""))
            if b.on_style: b.on_style(s)
            return self.send_json({"ok": True})
        if path == "/api/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close"); self.send_header("X-Accel-Buffering", "no"); self.end_headers()
            self.close_connection = True
            last = int((parse_qs(urlparse(self.path).query).get("last") or ["0"])[0] or 0)
            b.clients += 1
            if b.on_client: b.on_client(b.clients)
            prev, tick = None, 0
            try:
                while True:
                    for m in b.since(last):
                        last = m["id"]; self.wfile.write(f"event: log\ndata: {json.dumps(m)}\n\n".encode())
                    st, _ = b.snapshot()
                    if st != prev or tick % 40 == 0:
                        self.wfile.write(f"event: state\ndata: {json.dumps(st)}\n\n".encode()); prev = dict(st)
                    elif tick % 20 == 0: self.wfile.write(b": ping\n\n")
                    self.wfile.flush(); tick += 1; time.sleep(.12)
            except (BrokenPipeError, ConnectionResetError, OSError): pass
            finally:
                b.clients = max(0, b.clients - 1)
                if b.on_client: b.on_client(b.clients)
            return
        self.send_json({"error": "not found"}, 404)

def make_server(mode: str, host="0.0.0.0", port=None) -> ThreadingHTTPServer:
    app = App(mode)
    h = type("H", (Handler,), {"app": app})
    p = port or (int(app.cfg["pc_api_port"]) if mode == "pc" else int(app.cfg["port"]))
    srv = ThreadingHTTPServer((host, p), h); srv.daemon_threads = True
    srv.app = app
    return srv

def start_in_thread(mode="pc", host="0.0.0.0", port=None) -> ThreadingHTTPServer:
    srv = make_server(mode, host, port)
    threading.Thread(target=srv.serve_forever, daemon=True, name="jarvis-remote").start()
    return srv

def main(argv=None):
    ap = argparse.ArgumentParser(description="JARVIS remoto")
    ap.add_argument("--mode", choices=("gateway", "pc", "direct"), default="gateway")
    ap.add_argument("--host", default="0.0.0.0"); ap.add_argument("--port", type=int)
    ap.add_argument("--set-password", action="store_true", help="configura la password in modo interattivo")
    ap.add_argument("--wake", action="store_true", help="invia subito il pacchetto di accensione ed esce")
    a = ap.parse_args(argv)
    if a.set_password:
        password = getpass.getpass("Nuova password (almeno 16 caratteri): ")
        confirmation = getpass.getpass("Ripeti la password: ")
        if password != confirmation:
            ap.error("Le password non coincidono.")
        try:
            set_password(password)
        except ValueError as exc:
            ap.error(str(exc))
        print("Password configurata.")
        return
    if a.wake: wake(load_cfg()); print("Pacchetto di accensione inviato."); return
    srv = make_server(a.mode, a.host, a.port)
    print(f"[JARVIS remoto] modo={a.mode}  porta={srv.server_address[1]}  config={CFG_PATH}")
    try: srv.serve_forever()
    except KeyboardInterrupt: print("\nChiuso.")

if __name__ == "__main__":
    main()
