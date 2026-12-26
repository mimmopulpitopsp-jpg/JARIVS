"""Ponte Alexa -> JARVIS (skill personalizzata, endpoint HTTPS).
Sicurezza a strati: segreto nel percorso URL, firma Amazon verificata (fail-closed), timestamp, applicationId e
allowlist dell'utente Alexa. Le operazioni sensibili da voce NON si eseguono: diventano richieste da approvare nella dashboard."""
from __future__ import annotations
import base64, datetime as dt, hmac, json, posixpath, re, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DEADLINE = 6.0            # Alexa chiude la richiesta dopo ~8 secondi
VOICE_RULES = ("\nCANALE: stai parlando tramite un altoparlante Alexa. Rispondi in italiano con 1-2 frasi brevi, parlate, "
               "senza elenchi, markdown, link o simboli. Le operazioni sensibili richiedono l'approvazione nella dashboard: dillo in breve.")
ARTICLES = {"il", "lo", "la", "l", "i", "gli", "le", "un", "uno", "una", "del", "dello", "della", "dei", "degli", "delle", "di", "in", "nel", "nella", "sul", "sulla", "al", "alla", "alle", "ai"}


class AlexaError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg); self.status = status


# ------------------------------------------------------------------ verifica firma Amazon
def check_cert_url(url: str):
    u = urlparse(url or "")
    if (u.scheme.lower() != "https" or (u.hostname or "").lower() != "s3.amazonaws.com" or u.port not in (None, 443)
            or ".." in u.path or not posixpath.normpath(u.path).startswith("/echo.api/")):
        raise AlexaError(400, "SignatureCertChainUrl non valido")


def _h(headers, name):
    for k in headers.keys():
        if k.lower() == name.lower():
            return headers[k]
    return None


def system_roots():
    from cryptography import x509
    try:
        import certifi
        return x509.load_pem_x509_certificates(open(certifi.where(), "rb").read())
    except ImportError:
        import ssl
        return [x509.load_der_x509_certificate(d) for d in ssl.create_default_context().get_ca_certs(binary_form=True)]


class Verifier:
    """Valida catena e firma come richiesto da Amazon (SHA-256, certificato per echo-api.amazon.com)."""
    def __init__(self, trusted_roots=None, fetch=None, now=time.time):
        self.roots, self.fetch, self.now, self._cache = trusted_roots, fetch, now, {}

    @staticmethod
    def available() -> bool:
        try:
            from cryptography.x509.verification import PolicyBuilder, Store  # noqa
            return True
        except Exception:
            return False

    def _certs(self, url):
        from cryptography import x509
        hit = self._cache.get(url)
        if hit and hit[0] > self.now(): return hit[1]
        if self.fetch: pem = self.fetch(url)
        else:
            from .http import request
            pem = request("GET", url, raw=True, timeout=10)
        certs = x509.load_pem_x509_certificates(pem)
        self._cache[url] = (self.now() + 3600, certs); return certs

    def verify(self, headers, body: bytes):
        if not self.available(): raise AlexaError(500, "libreria 'cryptography' (>=42) mancante")
        from cryptography import x509
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.x509.verification import PolicyBuilder, Store, VerificationError
        url, sig = _h(headers, "SignatureCertChainUrl"), _h(headers, "Signature-256")
        if not url or not sig: raise AlexaError(400, "intestazioni di firma mancanti")
        check_cert_url(url)
        try:
            certs = self._certs(url)
            leaf, inter = certs[0], certs[1:]
            roots = self.roots if self.roots is not None else system_roots()
            when = dt.datetime.fromtimestamp(self.now(), dt.timezone.utc)
            PolicyBuilder().store(Store(roots)).time(when).build_server_verifier(x509.DNSName("echo-api.amazon.com")).verify(leaf, inter)
            leaf.public_key().verify(base64.b64decode(sig), body, padding.PKCS1v15(), hashes.SHA256())
        except (VerificationError, InvalidSignature, ValueError, TypeError) as e:
            raise AlexaError(400, f"firma non valida: {type(e).__name__}")
        except AlexaError: raise
        except Exception as e:
            raise AlexaError(400, f"verifica firma fallita: {type(e).__name__}")


# ------------------------------------------------------------------ utilita'
def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-zàèéìòù0-9]+", (s or "").lower()) if w not in ARTICLES]


def speakable(text: str, limit: int = 600) -> str:
    t = re.sub(r"https?://\S+", "", text or ""); t = re.sub(r"[*#_`>|~\[\]]", "", t); t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        cut = t[:limit]; k = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! ")); t = cut[:k + 1] if k > 150 else cut.rstrip() + "..."
    return t or "Fatto."


def _resp(text, end=True, reprompt=None):
    r = {"outputSpeech": {"type": "PlainText", "text": speakable(text)}, "shouldEndSession": end}
    if reprompt: r["reprompt"] = {"outputSpeech": {"type": "PlainText", "text": reprompt}}
    return {"version": "1.0", "sessionAttributes": {}, "response": r}


# ------------------------------------------------------------------ ponte
class AlexaBridge:
    def __init__(self, jarvis, verifier=None, now=time.time, deadline=DEADLINE):
        self.j, self.verifier, self.now, self.deadline = jarvis, verifier, now, deadline
        self.jobs: dict[str, dict] = {}; self._dev = (0.0, [])

    # -- config
    def cfg(self, key, default=None): return self.j.config.get("alexa", key, default)

    def allowed_users(self) -> list[str]:
        v = self.cfg("allowed_user_ids", [])
        return [x.strip() for x in v.split(",") if x.strip()] if isinstance(v, str) else list(v or [])

    # -- ingresso
    def handle_http(self, headers, body: bytes):
        try:
            if self.verifier: self.verifier.verify(headers, body)
            req = json.loads(body.decode("utf-8"))
            return 200, self.handle(req)
        except AlexaError as e:
            self.j.security.audit("alexa", "rejected", {"reason": str(e)}, "alexa", ok=False); return e.status, {"error": str(e)}
        except (ValueError, KeyError) as e:
            return 400, {"error": "richiesta non valida"}

    def handle(self, req: dict) -> dict:
        r = req.get("request", {}); ts = r.get("timestamp", "")
        try: age = abs(self.now() - dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp())
        except ValueError: raise AlexaError(400, "timestamp mancante o non valido")
        if age > 150: raise AlexaError(400, "timestamp fuori finestra (150 s)")
        app = (req.get("session", {}).get("application") or req.get("context", {}).get("System", {}).get("application") or {}).get("applicationId")
        if not self.cfg("skill_id") or app != self.cfg("skill_id"): raise AlexaError(400, "applicationId non corrispondente")
        user = (req.get("session", {}).get("user") or req.get("context", {}).get("System", {}).get("user") or {}).get("userId", "")
        if r.get("type") == "SessionEndedRequest": return {"version": "1.0", "response": {}}
        if user not in self.allowed_users(): return self._unauthorized(user)
        if self.j.security.killed: return _resp("Il blocco di emergenza di Jarvis e' attivo.")
        t = r.get("type")
        if t == "LaunchRequest": return _resp("Sono Jarvis. Dimmi pure.", False, "Cosa vuoi che faccia?")
        if t == "IntentRequest": return self._intent(r["intent"], user)
        return _resp("Non so gestire questa richiesta.")

    def _unauthorized(self, user):
        paired = bool(self.allowed_users())
        self.j.security.audit("alexa", "unauthorized_user", {"userId": user[:12] + "..."}, "alexa", ok=False)
        if not paired:
            self.j.ctx.notify("Alexa: nuovo dispositivo", f"Per autorizzarlo aggiungi questo userId a [alexa].allowed_user_ids in config/apis.toml: {user}", "warning")
            return _resp("Non sono ancora abbinato a te. Ho inviato un codice nella dashboard di Jarvis: aggiungilo alla configurazione e riprova.")
        return _resp("Non sono autorizzato a rispondere a questo account.")

    # -- intent
    def _intent(self, intent, user):
        name = intent.get("name", ""); slots = {k: (v or {}).get("value") for k, v in (intent.get("slots") or {}).items()}
        try:
            if name in ("AMAZON.StopIntent", "AMAZON.CancelIntent", "AMAZON.NavigateHomeIntent"): return _resp("A presto.")
            if name == "AMAZON.HelpIntent":
                return _resp("Puoi dire: accendi la luce del salotto, imposta il termostato a 21 gradi, avvia lo scenario cinema, oppure: per favore, cosa ho domani.", False, "Cosa vuoi fare?")
            if name == "AMAZON.FallbackIntent":
                return _resp("Non ho capito. Prova: accendi la luce del salotto, oppure: per favore, cosa ho domani.", False, "Riprova pure.")
            if name == "AskJarvisIntent": return self._ask(user, slots.get("query") or "")
            if name == "StatoIntent": return self._status(user)
            if name in ("TurnOnIntent", "TurnOffIntent", "OpenIntent", "CloseIntent"): return self._device_cmd(name, slots.get("target"))
            if name == "SetLevelIntent": return self._level(slots.get("target"), slots.get("level"))
            if name == "SetTemperatureIntent": return self._temperature(slots.get("target"), slots.get("degrees"))
            if name == "SceneIntent": return self._scene(slots.get("scenario"))
        except Exception as e:
            self.j.security.audit("alexa", name, {"error": str(e)}, "alexa", ok=False)
            return _resp(f"Non ci sono riuscito. {str(e)[:120]}")
        return _resp("Non so ancora fare questo.")

    # -- domotica (via rapida, senza modello linguistico)
    def _sh(self):
        sh = self.j.manager.plugins.get("smart_home")
        if not sh or not self.j.manager.is_enabled("smart_home"): raise RuntimeError("La domotica non e' attiva.")
        return sh

    def _devices(self):
        if self.now() - self._dev[0] > 15: self._dev = (self.now(), self._sh().devices_view()["devices"])
        return self._dev[1]

    def _find(self, target, domains):
        words = _words(target)
        if not words: return []
        cands = [d for d in self._devices() if d["enabled"] and d["domain"] in domains]
        def ok(d):
            hw = set(_words(" ".join([d["name"], d["room"], d["friendly"]])))
            return all(any(h == w or h.startswith(w) or (len(h) > 3 and w.startswith(h)) for h in hw) for w in words)
        m = [d for d in cands if ok(d)]
        return [d for d in m if _words(d["name"]) == words] or m

    def _one(self, target, domains):
        m = self._find(target, domains)
        if not m: raise LookupError(f"Non trovo nessun dispositivo chiamato {target}.")
        if len(m) > 1: raise LookupError("Quale intendi: " + ", ".join(d["name"] for d in m[:3]) + "? Sii piu' preciso.")
        return m[0]

    def _do(self, entity, action, value=None):
        tool, args = self._sh().plan_action(entity, action, value)
        res = self.j.manager.call("smart_home", tool, args, origin="alexa")
        if isinstance(res, dict) and res.get("status") == "confirmation_required":
            return False
        return True

    PENDING = "Per sicurezza serve la tua approvazione nella dashboard di Jarvis. Ho preparato la richiesta."

    def _device_cmd(self, intent, target):
        dom = {"TurnOnIntent": ("light", "switch", "input_boolean"), "TurnOffIntent": ("light", "switch", "input_boolean"), "OpenIntent": ("cover",), "CloseIntent": ("cover",)}[intent]
        try: d = self._one(target, dom)
        except LookupError as e: return _resp(str(e), False, "Riprova pure.")
        act = {"TurnOnIntent": "on", "TurnOffIntent": "off", "OpenIntent": "open", "CloseIntent": "close"}[intent]
        if not self._do(d["entity_id"], act): return _resp(self.PENDING)
        return _resp({"on": f"Ok, {d['name']} acceso.", "off": f"Ok, {d['name']} spento.", "open": f"Apro {d['name']}.", "close": f"Chiudo {d['name']}."}[act])

    def _level(self, target, level):
        try: n = int(float(level)); d = self._one(target, ("light", "cover"))
        except (TypeError, ValueError): return _resp("Non ho capito il valore.", False, "Riprova.")
        except LookupError as e: return _resp(str(e), False, "Riprova pure.")
        if not 0 <= n <= 100: return _resp("Il valore deve essere tra zero e cento.")
        if not self._do(d["entity_id"], "brightness" if d["domain"] == "light" else "position", n): return _resp(self.PENDING)
        return _resp(f"Imposto {d['name']} al {n} per cento.")

    def _temperature(self, target, degrees):
        try:
            n = float(degrees)
            d = self._one(target, ("climate",)) if target else None
            if d is None:
                allc = [x for x in self._devices() if x["domain"] == "climate" and x["enabled"]]
                if len(allc) != 1: return _resp("Dimmi quale termostato.", False, "Quale termostato?")
                d = allc[0]
        except (TypeError, ValueError): return _resp("Non ho capito la temperatura.", False, "Riprova.")
        except LookupError as e: return _resp(str(e), False, "Riprova pure.")
        if not self._do(d["entity_id"], "temperature", n): return _resp(self.PENDING)
        return _resp(f"Imposto {d['name']} a {n:g} gradi.")

    def _scene(self, scenario):
        words = _words(scenario); wfs = [w for w in self.j.autopilot.list_workflows() if w["name"].startswith("casa_")]
        m = [w for w in wfs if words and all(x in _words(w.get("description") or w["name"]) for x in words)]
        if len(m) != 1: return _resp("Non trovo quello scenario." if not m else "Ho trovato piu' scenari, sii piu' preciso.", False, "Riprova pure.")
        self.j.autopilot.run(m[0]["name"], origin="alexa")
        return _resp(f"Avvio lo scenario {m[0].get('description') or m[0]['name']}.")

    # -- richieste libere (modello linguistico) con scadenza
    def _ask(self, user, text):
        if not text.strip(): return _resp("Dimmi cosa vuoi sapere.", False, "Cosa vuoi?")
        job = {"state": "running", "text": None}; self.jobs[user] = job
        def run():
            try: job["text"] = self.j.brain.ask(text, session="alexa", system_extra=VOICE_RULES)
            except Exception as e: job["text"] = f"Si e' verificato un errore: {str(e)[:100]}"
            job["state"] = "done"
        th = threading.Thread(target=run, daemon=True); th.start(); th.join(self.deadline)
        if job["state"] == "done":
            self.jobs.pop(user, None); return _resp(job["text"], False, "Serve altro?")
        return _resp("Ci sto lavorando. Chiedimi tra poco: come e' andata?", False, "Chiedimi: come e' andata?")

    def _status(self, user):
        job = self.jobs.get(user)
        if not job: return _resp("Non ho nulla in corso.", False, "Serve altro?")
        if job["state"] == "running": return _resp("Ci sto ancora lavorando.", False, "Chiedimi ancora tra poco.")
        self.jobs.pop(user, None); return _resp(job["text"], False, "Serve altro?")


# ------------------------------------------------------------------ server dedicato (espone SOLO /alexa/<segreto>)
def get_secret(j) -> str:
    s = j.config.get("alexa", "endpoint_secret")
    if s: return s
    f = j.config.data_dir / "alexa_secret"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(24))
        try: f.chmod(0o600)
        except OSError: pass
    return f.read_text().strip()


def make_alexa_handler(bridge, secret):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, obj):
            d = json.dumps(obj, ensure_ascii=False).encode(); self.send_response(code)
            self.send_header("Content-Type", "application/json;charset=UTF-8"); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
        def do_POST(self):
            if not hmac.compare_digest(urlparse(self.path).path.rstrip("/"), f"/alexa/{secret}"): return self._send(404, {"error": "non trovato"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 500_000: return self._send(413, {"error": "troppo grande"})
            code, obj = bridge.handle_http(self.headers, self.rfile.read(n)); self._send(code, obj)
        def do_GET(self): self._send(404, {"error": "non trovato"})
    return H


def maybe_start(j):
    """Avvia il listener Alexa (stesso processo della dashboard, cosi' le conferme sono condivise)."""
    if not j.config.is_set("alexa", "skill_id"): return None
    verify = str(j.config.get("alexa", "verify_signature", True)).lower() not in ("false", "0", "no")
    if verify and not Verifier.available():
        print("ALEXA NON AVVIATO: manca la libreria 'cryptography' (pip install cryptography) per verificare le firme Amazon."); return None
    bridge = AlexaBridge(j, Verifier() if verify else None)
    host, port, secret = j.config.get("alexa", "host", "127.0.0.1"), int(j.config.get("alexa", "port", 8788)), get_secret(j)
    srv = ThreadingHTTPServer((host, port), make_alexa_handler(bridge, secret))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Alexa: in ascolto su {host}:{port}  percorso: /alexa/{secret}  (firma verificata: {verify})")
    return srv


# ------------------------------------------------------------------ modello di interazione (it-IT)
def build_interaction_model(device_names=(), scene_names=(), invocation="jarvis") -> dict:
    arts = ["", "la ", "il ", "lo ", "le ", "i ", "l' "]
    def verb(vs, tail="{target}"): return [f"{v} {a}{tail}" for v in vs for a in arts]
    sv = lambda names: [{"name": {"value": n}} for n in sorted(set(names)) if n]
    ask = ["dimmi {query}", "fammi {query}", "vorrei {query}", "per favore {query}", "puoi {query}", "controlla {query}", "cerca {query}",
           "ricordami {query}", "organizza {query}", "scrivi {query}", "leggi {query}", "{query} per favore"]
    seed = ["luce salotto", "luce camera", "luce cucina", "tapparella camera", "tapparella salotto", "garage", "presa tv", "termostato", "condizionatore"]
    seed_scene = ["cinema", "buonanotte", "buongiorno", "fuori casa"]
    intents = [{"name": n, "samples": []} for n in ("AMAZON.CancelIntent", "AMAZON.HelpIntent", "AMAZON.StopIntent", "AMAZON.FallbackIntent", "AMAZON.NavigateHomeIntent")]
    intents += [
        {"name": "AskJarvisIntent", "slots": [{"name": "query", "type": "AMAZON.SearchQuery"}], "samples": ask},
        {"name": "StatoIntent", "samples": ["come e' andata", "com'e' andata", "a che punto sei", "hai finito", "dimmi il risultato"]},
        {"name": "TurnOnIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}], "samples": verb(["accendi", "attiva", "accendimi"])},
        {"name": "TurnOffIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}], "samples": verb(["spegni", "disattiva", "spegnimi"])},
        {"name": "OpenIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}], "samples": verb(["apri", "alza", "solleva"])},
        {"name": "CloseIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}], "samples": verb(["chiudi", "abbassa"])},
        {"name": "SetLevelIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}, {"name": "level", "type": "AMAZON.NUMBER"}],
         "samples": verb(["imposta", "metti", "regola"], "{target} al {level} per cento")},
        {"name": "SetTemperatureIntent", "slots": [{"name": "target", "type": "NOME_DISPOSITIVO"}, {"name": "degrees", "type": "AMAZON.NUMBER"}],
         "samples": verb(["imposta", "metti", "regola"], "{target} a {degrees} gradi") + ["imposta la temperatura a {degrees} gradi", "metti la temperatura a {degrees} gradi"]},
        {"name": "SceneIntent", "slots": [{"name": "scenario", "type": "NOME_SCENARIO"}],
         "samples": ["avvia lo scenario {scenario}", "esegui lo scenario {scenario}", "attiva lo scenario {scenario}", "avvia scenario {scenario}", "metti lo scenario {scenario}"]},
    ]
    return {"interactionModel": {"languageModel": {"invocationName": invocation, "intents": intents, "types": [
        {"name": "NOME_DISPOSITIVO", "values": sv(list(device_names) or seed)}, {"name": "NOME_SCENARIO", "values": sv(list(scene_names) or seed_scene)}]}}}
