"""Server locale condiviso (solo 127.0.0.1) per Holo Desk, God Eye e Body Lab."""
import json, threading, time, traceback, webbrowser
from collections import Counter, deque
from urllib.parse import parse_qsl, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import psutil, requests

ROOT, PORT = Path(__file__).parent, 8765
LOG = ROOT / "workouts.json"
_server, _flights = None, {"t": 0, "d": {"live": False, "f": []}}
focus = {"muscle": "", "answer": "", "n": 0}
remote, _cond = {
    "n": 0, "frame": None, "fn": 0, "cmds": deque(maxlen=60), "desk_state": None
}, threading.Condition()

def from_phone(msg: dict):
    """Chiamata dal controllo remoto (dashboard) con i dati del telefono."""
    if msg.get("cmd") == "launch":
        return open_page("desk.html")
    with _cond:
        if "hands" in msg or "img" in msg:
            frame = dict(remote["frame"] or {})
            if "hands" in msg:
                frame.update(a=msg.get("a", frame.get("a", 1)), hands=msg["hands"])
            if "img" in msg:
                frame.update(img=msg["img"], imageSeq=msg.get("imageSeq", 0))
            remote.update(frame=frame, fn=remote["fn"] + 1)
        else:  # i comandi invece non vanno persi
            remote["n"] += 1
            remote["cmds"].append((remote["n"], msg))
        _cond.notify_all()

def from_desk(state: dict):
    """Share the Holo Desk window layout with every open desk client."""
    if not isinstance(state, dict) or not isinstance(state.get("windows"), list):
        return False
    with _cond:
        remote["desk_state"] = state
        remote["n"] += 1
        remote["cmds"].append((remote["n"], {"deskState": state}))
        _cond.notify_all()
    return True

def stream_events():
    """Yield the shared phone commands, frames, and latest Holo Desk layout."""
    with _cond:
        seen, fseen = remote["n"], remote["fn"]
        initial = remote["desk_state"]
    image_seen = None
    if initial is not None:
        yield f"data: {json.dumps({'deskState': initial})}\n\n".encode()
    while True:
        with _cond:
            _cond.wait_for(
                lambda: remote["n"] != seen or remote["fn"] != fseen,
                timeout=10,
            )
            out = [m for i, m in remote["cmds"] if i > seen]
            if remote["fn"] != fseen:
                frame = dict(remote["frame"] or {})
                if frame.get("imageSeq") == image_seen:
                    frame.pop("img", None)
                else:
                    image_seen = frame.get("imageSeq")
                out.append(frame)
            seen, fseen = remote["n"], remote["fn"]
        yield "".join(
            f"data: {json.dumps(m)}\n\n" for m in out
        ).encode() or b": ok\n\n"

def save_workout(muscle: str, reps: int, kg: float):
    row = {
        "exercise": muscle, "muscle": muscle, "sets": 1, "reps": reps,
        "weight_kg": kg, "heart_rate": 0, "time": time.time(),
    }
    append_workout(row)
    focus.update(muscle=muscle)

def control_media(action: str):
    key = {
        "play": "playpause", "next": "nexttrack", "prev": "prevtrack",
        "up": "volumeup", "down": "volumedown",
    }.get(action)
    if key:
        import pyautogui
        pyautogui.press(key)

def workouts():
    try: return json.loads(LOG.read_text("utf-8"))
    except Exception: return []

def append_workout(row: dict):
    if not isinstance(row, dict):
        raise TypeError("workout entry must be an object")
    LOG.write_text(json.dumps(workouts() + [row]), "utf-8")

_token = {"v": "", "exp": 0}

def auth():
    """Con credentials.json (account OpenSky gratuito) i dati si aggiornano molto più spesso."""
    f = ROOT / "credentials.json"
    if not f.is_file():
        return {}
    try:
        if time.time() > _token["exp"]:
            c = json.loads(f.read_text("utf-8"))
            r = requests.post("https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token",
                              data={"grant_type": "client_credentials", "client_id": c.get("clientId") or c.get("client_id"),
                                    "client_secret": c.get("clientSecret") or c.get("client_secret")}, timeout=10).json()
            _token.update(v=r["access_token"], exp=time.time() + r.get("expires_in", 1800) - 60)
        return {"Authorization": "Bearer " + _token["v"]}
    except Exception:
        return {}

def summary(f):
    n = len(f) or 1
    top = Counter(x[6] for x in f).most_common(6)
    high, fast = max(f, key=lambda x: x[3], default=None), max(f, key=lambda x: x[4], default=None)
    return {"In volo": len(f), "Quota media (m)": round(sum(x[3] for x in f) / n),
            "Velocità media (km/h)": round(sum(x[4] for x in f) / n * 3.6),
            "Riquadro Italia": sum(35.5 < x[2] < 47.1 and 6.6 < x[1] < 18.5 for x in f),
            "Più alto": f"{high[0]} {round(high[3])} m" if high else "-",
            "Più veloce": f"{fast[0]} {round(fast[4] * 3.6)} km/h" if fast else "-"}, top

def flights():
    head = auth()
    if time.time() - _flights["t"] > (90 if head else 900):
        _flights["t"] = time.time()
        try:
            r = requests.get("https://opensky-network.org/api/states/all", headers=head, timeout=20)
            r.raise_for_status()
            f = [[(x[1] or "").strip(), x[5], x[6], x[7] or 0, x[9] or 0, x[10] or 0, x[2]]
                 for x in r.json()["states"] if x[5] is not None and x[6] is not None and not x[8]]
            stats_, top = summary(f)
            _flights["d"] = {"live": True, "at": time.time(), "every": 90 if head else 900,
                             "f": f[::max(1, len(f) // 4000)], "stats": stats_, "top": top}
        except Exception:
            _flights["d"]["live"] = False
    return _flights["d"]

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, body, kind="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            for event in stream_events():
                self.wfile.write(event)
                self.wfile.flush()
        except OSError:
            pass  # scheda chiusa

    def do_POST(self):
        try:
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, b"vietato")
            if self.path.split("?")[0] != "/api/state" or self.headers.get("X-Holo") != "1":
                return self.reply(404, b"not found")
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                return self.reply(400, b"invalid state size")
            if not from_desk(json.loads(self.rfile.read(length))):
                return self.reply(400, b"invalid state")
            self.reply(204, b"")
        except (ValueError, json.JSONDecodeError):
            self.reply(400, b"invalid state")
        except Exception:
            err = traceback.format_exc()
            try:
                (ROOT / "holo_error.log").write_text(err, "utf-8")
                self.reply(500, b"internal error")
            except Exception:
                pass

    def do_GET(self):
        try:
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, b"vietato")
            p = self.path.split("?")[0]
            if p == "/api/stream":
                return self.stream()
            if p.startswith("/api/media/") and self.headers.get("X-Holo") == "1":
                control_media(Path(p).name)
                return self.reply(200, b"ok")
            if p == "/api/log" and self.headers.get("X-Holo") == "1":
                q = dict(parse_qsl(urlsplit(self.path).query))
                save_workout(q["muscle"], int(q["reps"]), float(q["kg"]))
                return self.reply(200, b"ok")
            api = {"/api/stats": stats, "/api/flights": flights,
                   "/api/body": lambda: {"log": workouts(), "focus": focus}}
            if p in api:
                return self.reply(200, json.dumps(api[p]()).encode(), "application/json")
            f = ROOT / Path(p).name
            if f.suffix not in (".html", ".js") or not f.is_file():
                return self.reply(404, f"File mancante: {f}".encode())
            self.reply(200, f.read_bytes(), "text/html" if f.suffix == ".html" else "text/javascript")
        except Exception:
            err = traceback.format_exc()
            try:
                (ROOT / "holo_error.log").write_text(err, "utf-8")
                self.reply(500, err.encode())
            except Exception:
                pass

def stats():
    return {"CPU": psutil.cpu_percent(), "RAM": psutil.virtual_memory().percent,
            "DISCO": psutil.disk_usage(str(Path.home())).percent}

class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # su Windows evita due server sulla stessa porta
    daemon_threads = True

def open_page(page):
    global _server
    if _server is None:
        try: _server = Server(("127.0.0.1", PORT), Handler)
        except OSError: _server = Server(("127.0.0.1", 0), Handler)  # porta occupata: una libera
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    webbrowser.open(f"http://127.0.0.1:{_server.server_port}/{page}")
