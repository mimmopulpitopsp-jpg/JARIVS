"""Server HTTP (solo stdlib): dashboard + API JSON + webhook. Autenticazione con token Bearer."""
from __future__ import annotations
import hmac, json, re, secrets, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from .diagnostics import run_diagnostics

WEB = Path(__file__).resolve().parent.parent / "web"


def get_token(j) -> str:
    t = j.config.get("dashboard", "token")
    if t:
        return t
    f = j.config.data_dir / "auth_token"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(24)); 
        try: f.chmod(0o600)
        except OSError: pass
    return f.read_text().strip()


def make_handler(j, token):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)).encode()
            self.send_response(code); self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data))); self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

        def _auth(self) -> bool:
            sent = self.headers.get("Authorization", "").removeprefix("Bearer ")
            return hmac.compare_digest(sent, token)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(min(n, 1_000_000)) if n else b""

        def do_GET(self): self._route("GET")
        def do_POST(self): self._route("POST")
        def do_DELETE(self): self._route("DELETE")

        def _route(self, method):
            u = urlparse(self.path); path = u.path.rstrip("/") or "/"
            if method == "GET" and path == "/":
                return self._send(200, (WEB / "dashboard.html").read_bytes(), "text/html")
            # webhook Twilio (firma verificata, niente token)
            if path in ("/twilio/voice", "/twilio/gather") and method == "POST":
                return self._twilio(path)
            if path.startswith("/webhook/") and method == "POST":
                return self._webhook(path.split("/")[2])
            if not self._auth():
                return self._send(401, {"error": "non autorizzato"})
            try:
                self._api(method, path, parse_qs(u.query))
            except KeyError as e:
                self._send(404, {"error": f"non trovato: {e}"})
            except Exception as e:
                j.security.audit("server", path, {"error": str(e)}, "dashboard", ok=False)
                self._send(400, {"error": str(e)})

        def _api(self, method, path, q):
            m, parts = j.manager, path.split("/")[1:]
            body = json.loads(self._body() or b"{}") if method == "POST" else {}
            if path.startswith("/api/home"):
                return self._home(method, parts, body, q)
            if path == "/api/status":
                st = m.status()
                return self._send(200, {"plugins_total": len(st), "plugins_enabled": sum(1 for p in st if p.get("enabled")),
                                        "pending": len(j.security.pending), "killed": j.security.killed,
                                        "runs_active": sum(1 for r in j.autopilot.runs.values() if r.status == "running"),
                                        "anthropic_configured": j.config.is_set("anthropic", "api_key")})
            if path == "/api/plugins": return self._send(200, m.status())
            if parts[:2] == ["api", "plugins"] and len(parts) == 4 and method == "POST":
                if parts[3] == "enable": return self._send(200, m.enable(parts[2]))
                if parts[3] == "disable": m.disable(parts[2]); return self._send(200, {"ok": True})
                if parts[3] == "revoke": j.security.revoke(parts[2]); return self._send(200, {"ok": True})
            if path == "/api/chat" and method == "POST":
                return self._send(200, {"reply": j.brain.ask(body["message"], body.get("session", "dashboard"))})
            if path == "/api/pending": return self._send(200, list(j.security.pending.values()))
            if parts[:2] == ["api", "pending"] and len(parts) == 4 and method == "POST":
                return self._send(200, m.approve(parts[2]) if parts[3] == "approve" else m.deny(parts[2]))
            if path == "/api/audit": return self._send(200, j.security.read_audit(int(q.get("limit", [100])[0])))
            if path == "/api/killswitch" and method == "POST":
                j.security.killed = bool(body.get("on")); j.security.audit("security", "killswitch", body); return self._send(200, {"killed": j.security.killed})
            if path == "/api/workflows": return self._send(200, j.autopilot.list_workflows())
            if parts[:2] == ["api", "workflows"] and len(parts) == 4 and parts[3] == "run" and method == "POST":
                return self._send(200, j.autopilot.run(parts[2], body.get("inputs"), origin="dashboard").to_dict())
            if path == "/api/runs": return self._send(200, [r.to_dict() for r in j.autopilot.runs.values()])
            if parts[:2] == ["api", "runs"] and len(parts) == 4 and parts[3] == "cancel": return self._send(200, {"cancelled": j.autopilot.cancel(parts[2])})
            if path == "/api/memory": return self._send(200, j.memory.facts())
            if parts[:2] == ["api", "memory"] and method == "DELETE": return self._send(200, {"deleted": j.memory.forget(parts[2])})
            if path == "/api/notifications" and "notifications" in m.plugins:
                return self._send(200, m.plugins["notifications"].list_notifications())
            if path == "/api/tasks" and "tasks" in m.plugins: return self._send(200, m.plugins["tasks"].list_tasks("open"))
            if path == "/api/diagnostics": return self._send(200, run_diagnostics(m, check_apis=q.get("apis") == ["1"], run_tests=q.get("tests") == ["1"]))
            raise KeyError(path)

        def _home(self, method, parts, body, q):
            """Pannello Casa: dispositivi, configurazione, comandi a click, energia, scenari."""
            sh = j.manager.plugins.get("smart_home")
            if not sh or not j.manager.is_enabled("smart_home"):
                raise ValueError("plugin smart_home non attivo: attivalo dalla sezione Plugin")
            miss = j.config.missing(sh.apis)
            if miss:
                raise ValueError("configurazione mancante in config/apis.toml: " + ", ".join(miss))
            sub = parts[2:]                                   # dopo ["api", "home"]
            if sub and sub[0] in ("devices", "energy") and method == "GET" and not j.security.allowed("smart_home", "home.read"):
                raise ValueError("permesso home.read revocato o kill switch attivo")
            if sub == ["devices"] and method == "GET":
                return self._send(200, sh.devices_view())
            if len(sub) == 3 and sub[0] == "devices" and sub[2] == "config" and method == "POST":
                return self._send(200, sh.set_device(sub[1], body.get("name"), body.get("room"), body.get("enabled"), body.get("confirm")))
            if sub == ["strict"] and method == "POST":
                sh.set_strict(bool(body.get("on"))); return self._send(200, {"strict": bool(body.get("on"))})
            if sub == ["control"] and method == "POST":
                tool, args = sh.plan_action(body.get("entity_id"), body.get("action"), body.get("value"))
                return self._send(200, j.manager.call("smart_home", tool, args, origin="dashboard"))
            if sub == ["energy"] and method == "GET":
                return self._send(200, sh.energy_data())
            if sub == ["scenes"] and method == "GET":
                return self._send(200, [w for w in j.autopilot.list_workflows() if w["name"].startswith("casa_")])
            if sub == ["scenes"] and method == "POST":
                label = str(body.get("label", "")).strip()[:40]
                if not label: raise ValueError("dai un nome allo scenario")
                steps, skipped = sh.build_scene_steps(body.get("entity_ids") or [])
                if not steps: raise ValueError("nessun dispositivo valido selezionato (serrature, garage e sensori non entrano negli scenari)")
                name = "casa_" + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:30] or "scena")
                j.autopilot.save_workflow({"name": name, "description": label, "trigger": {"type": "manual"}, "steps": steps})
                return self._send(200, {"name": name, "label": label, "steps": len(steps), "skipped": skipped})
            if len(sub) == 2 and sub[0] == "scenes" and method == "DELETE":
                if not sub[1].startswith("casa_"): raise ValueError("si possono eliminare solo gli scenari Casa")
                j.autopilot.delete_workflow(sub[1]); return self._send(200, {"deleted": sub[1]})
            raise KeyError("/".join(parts))

        def _webhook(self, name):
            """Trigger esterno di un workflow: header X-Webhook-Secret = token."""
            if not hmac.compare_digest(self.headers.get("X-Webhook-Secret", ""), token):
                return self._send(401, {"error": "segreto non valido"})
            try:
                wf = j.autopilot.get(name)
                if wf.get("trigger", {}).get("type") != "webhook":
                    return self._send(403, {"error": "workflow non abilitato ai webhook"})
                inputs = json.loads(self._body() or b"{}")
                self._send(200, {"run": j.autopilot.run(name, inputs, origin="webhook").id})
            except KeyError:
                self._send(404, {"error": "workflow inesistente"})

        def _twilio(self, path):
            cm = j.manager.plugins.get("call_manager")
            if not cm or not j.manager.is_enabled("call_manager"):
                return self._send(503, "<Response/>", "text/xml")
            params = {k: v[0] for k, v in parse_qs(self._body().decode()).items()}
            url = j.config.get("twilio", "public_base_url", "").rstrip("/") + path
            if not cm.verify_signature(url, params, self.headers.get("X-Twilio-Signature", "")):
                j.security.audit("call_manager", "webhook_bad_signature", {}, "twilio", ok=False)
                return self._send(403, "<Response/>", "text/xml")
            self._send(200, cm.inbound_twiml(params) if path.endswith("voice") else cm.gather_twiml(params), "text/xml")
    return H


def serve(j, host=None, port=None):
    host = host or j.config.get("dashboard", "host", "127.0.0.1"); port = int(port or j.config.get("dashboard", "port", 8787))
    token = get_token(j)
    j.autopilot.start_scheduler()
    from .alexa import maybe_start
    maybe_start(j)
    srv = ThreadingHTTPServer((host, port), make_handler(j, token))
    print(f"JARVIS dashboard: http://{host}:{port}   token: {token}")
    srv.serve_forever()
