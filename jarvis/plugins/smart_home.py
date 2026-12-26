"""Smart Home: Home Assistant (REST API ufficiale). Luci, clima, tapparelle, sensori, energia, scenari.
Sicurezza: serrature, allarmi, garage/cancelli e servizi generici passano SOLO da call_service (conferma obbligatoria);
servizi pericolosi (riavvio, shell, script Python...) sono bloccati in ogni caso."""
import json, re, threading
from jarvis.http import request, HttpError
from jarvis.plugin_base import BasePlugin, tool, PluginError

ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
BLOCKED_DOMAINS = {"shell_command", "python_script", "hassio", "rest_command", "pyscript"}
BLOCKED_SERVICES = {"homeassistant.restart", "homeassistant.stop", "homeassistant.reload_all", "homeassistant.set_location",
                    "persistent_notification.dismiss_all"}
SECURE_DOMAINS = {"lock", "alarm_control_panel", "camera"}      # niente tool diretti: solo call_service con conferma
SECURE_COVERS = {"garage", "gate", "door"}
CONTROLLABLE = {"light", "climate", "cover", "switch", "input_boolean", "scene", "script", "lock"}
VIEW_DOMAINS = CONTROLLABLE | {"sensor", "binary_sensor"}
_REG_LOCK = threading.Lock()


class Plugin(BasePlugin):
    name = "smart_home"; category = "smart_home"; version = "1.0.0"
    description = "Home Assistant: luci, climatizzazione, tapparelle, sensori, consumi energetici e scenari"
    permissions = ["home.read", "home.control"]
    apis = {"home_assistant": ["base_url", "long_lived_token"]}
    docs = ("In Home Assistant: Profilo -> Sicurezza -> 'Token di accesso a lunga durata'. Inseriscilo in config/apis.toml "
            "[home_assistant] con base_url (es. http://homeassistant.local:8123). Serrature, allarmi, garage e cancelli "
            "richiedono sempre la tua conferma. Gli scenari automatici si creano come workflow (vedi README).")

    # ---- comunicazione con Home Assistant ---------------------------------------
    def _api(self, method, path, body=None):
        base = self.cfg.get("home_assistant", "base_url").rstrip("/")
        try:
            return request(method, f"{base}/api{path}", json_body=body, timeout=15,
                           headers={"Authorization": f"Bearer {self.cfg.get('home_assistant', 'long_lived_token')}"})
        except HttpError as e:
            if e.status == 401: raise PluginError("Home Assistant: token non valido o scaduto")
            if e.status == 404: raise PluginError("Home Assistant: entita' o servizio inesistente")
            raise PluginError(f"Home Assistant non raggiungibile o in errore: {e}")

    def self_test(self):
        try:
            return True, str(self._api("GET", "/").get("message", "ok"))
        except Exception as e:
            return False, str(e)

    def _entity(self, entity_id, domains):
        entity_id = (entity_id or "").strip().lower()
        if not ENTITY.match(entity_id): raise PluginError(f"entity_id non valido: {entity_id!r}")
        if entity_id.split(".")[0] not in domains: raise PluginError(f"{entity_id} non e' del tipo richiesto ({', '.join(sorted(domains))})")
        if not self._allowed_device(entity_id):
            raise PluginError(f"{entity_id} non e' abilitato per JARVIS (pannello Casa -> Configura)")
        return entity_id

    def _call(self, domain, service, data):
        return self._api("POST", f"/services/{domain}/{service}", data)

    def _fmt(self, s):
        a, d = s.get("attributes", {}), self.registry()["devices"].get(s["entity_id"], {})
        unit = a.get("unit_of_measurement", "")
        room = f" [{d['room']}]" if d.get("room") else ""
        return f"{s['entity_id']} | {d.get('name') or a.get('friendly_name', '')}{room} | {s['state']}{(' ' + unit) if unit else ''}"

    # ---- lettura ------------------------------------------------------------------
    @tool("Elenca i dispositivi/entita' (filtra per tipo: light, climate, cover, sensor, switch, scene...)", {"domain": {"type": "string"}, "limit": {"type": "integer"}},
          permission="home.read", external=True)
    def list_devices(self, domain=None, limit=60):
        st = self._api("GET", "/states")
        rows = [self._fmt(s) for s in st if (not domain or s["entity_id"].startswith(domain + ".")) and self._allowed_device(s["entity_id"])]
        return "\n".join(rows[:limit]) + (f"\n... altri {len(rows)-limit}" if len(rows) > limit else "") if rows else "nessun dispositivo"

    @tool("Stato dettagliato di un dispositivo", {"entity_id": {"type": "string"}}, ["entity_id"], permission="home.read", external=True)
    def get_state(self, entity_id):
        s = self._api("GET", f"/states/{self._entity(entity_id, {entity_id.split('.')[0]})}")
        return f"{self._fmt(s)}\nattributi: { {k: v for k, v in s.get('attributes', {}).items() if k not in ('entity_picture', 'icon')} }"

    @tool("Sensori (temperatura, umidita', porte/finestre, movimento...)", {"kind": {"type": "string", "description": "temperature, humidity, motion, door, window, ... (opzionale)"}},
          permission="home.read", external=True)
    def list_sensors(self, kind=None):
        rows = [self._fmt(s) for s in self._api("GET", "/states")
                if s["entity_id"].split(".")[0] in ("sensor", "binary_sensor") and self._allowed_device(s["entity_id"]) and (not kind or s.get("attributes", {}).get("device_class") == kind)]
        return "\n".join(rows[:80]) or "nessun sensore"

    def energy_data(self):
        power, energy = [], []
        for st in self._api("GET", "/states"):
            a = st.get("attributes", {}); dc = a.get("device_class")
            try: v = float(st["state"])
            except (ValueError, TypeError): continue
            name = self.registry()["devices"].get(st["entity_id"], {}).get("name") or a.get("friendly_name", st["entity_id"])
            if dc == "power":
                power.append({"name": name, "watts": v * (1000 if a.get("unit_of_measurement") == "kW" else 1)})
            elif dc == "energy":
                energy.append({"name": name, "value": v, "unit": a.get("unit_of_measurement", "")})
        power.sort(key=lambda x: -x["watts"])
        return {"power": power[:10], "energy": energy[:10]}

    @tool("Monitoraggio energetico: maggiori consumi istantanei e contatori di energia", permission="home.read", external=True)
    def energy_report(self):
        d = self.energy_data()
        if not d["power"] and not d["energy"]: return "nessun sensore di potenza/energia trovato"
        return ("CONSUMI ISTANTANEI (W)\n" + "\n".join(f"{x['name']}: {x['watts']:.0f} W" for x in d["power"]) +
                "\n\nCONTATORI ENERGIA\n" + "\n".join(f"{x['name']}: {x['value']} {x['unit']}" for x in d["energy"]))

    @tool("Trova dispositivi per nome, stanza o descrizione (es. 'luce salotto')", {"query": {"type": "string"}}, ["query"], permission="home.read", external=True)
    def find_device(self, query):
        words = [w for w in re.split(r"\s+", (query or "").lower()) if w]
        rows = []
        for s in self._api("GET", "/states"):
            e = s["entity_id"]
            if e.split(".")[0] not in VIEW_DOMAINS or not self._allowed_device(e): continue
            d = self.registry()["devices"].get(e, {})
            hay = " ".join([e, d.get("name", ""), d.get("room", ""), s.get("attributes", {}).get("friendly_name", "")]).lower()
            if words and all(w in hay for w in words): rows.append(self._fmt(s))
        return "\n".join(rows[:20]) or "nessun dispositivo trovato"

    @tool("Elenca scenari e script disponibili", permission="home.read", external=True)
    def list_scenes(self):
        rows = [self._fmt(s) for s in self._api("GET", "/states") if s["entity_id"].split(".")[0] in ("scene", "script") and self._allowed_device(s["entity_id"])]
        return "\n".join(rows) or "nessuno scenario"

    # ---- controllo -----------------------------------------------------------------
    @tool("Accende/spegne una luce, con luminosita' (0-100) e temperatura colore opzionali",
          {"entity_id": {"type": "string"}, "on": {"type": "boolean"}, "brightness_pct": {"type": "integer"}, "kelvin": {"type": "integer"}},
          ["entity_id", "on"], permission="home.control")
    def control_light(self, entity_id, on, brightness_pct=None, kelvin=None):
        e = self._entity(entity_id, {"light"})
        if not on: self._call("light", "turn_off", {"entity_id": e}); return {"entity": e, "on": False}
        data = {"entity_id": e}
        if brightness_pct is not None:
            if not 0 <= int(brightness_pct) <= 100: raise PluginError("brightness_pct deve essere 0-100")
            data["brightness_pct"] = int(brightness_pct)
        if kelvin is not None:
            if not 1500 <= int(kelvin) <= 9000: raise PluginError("kelvin deve essere 1500-9000")
            data["kelvin"] = int(kelvin)
        self._call("light", "turn_on", data); return {"entity": e, "on": True, **{k: v for k, v in data.items() if k != "entity_id"}}

    @tool("Imposta climatizzatore/termostato (temperatura 5-35 e/o modalita')", {"entity_id": {"type": "string"}, "temperature": {"type": "number"},
          "hvac_mode": {"type": "string", "enum": ["off", "heat", "cool", "auto", "heat_cool", "dry", "fan_only"]}}, ["entity_id"], permission="home.control")
    def set_climate(self, entity_id, temperature=None, hvac_mode=None):
        e = self._entity(entity_id, {"climate"})
        if temperature is None and hvac_mode is None: raise PluginError("indica temperature e/o hvac_mode")
        if temperature is not None:
            if not 5 <= float(temperature) <= 35: raise PluginError("temperatura fuori dai limiti di sicurezza (5-35 gradi)")
            self._call("climate", "set_temperature", {"entity_id": e, "temperature": float(temperature)})
        if hvac_mode is not None:
            if hvac_mode not in ("off", "heat", "cool", "auto", "heat_cool", "dry", "fan_only"): raise PluginError("hvac_mode non valido")
            self._call("climate", "set_hvac_mode", {"entity_id": e, "hvac_mode": hvac_mode})
        return {"entity": e, "temperature": temperature, "hvac_mode": hvac_mode}

    @tool("Comanda una tapparella/tenda: open, close, stop o posizione 0-100 (garage/cancelli/porte: usa call_service)",
          {"entity_id": {"type": "string"}, "action": {"type": "string", "enum": ["open", "close", "stop", "position"]}, "position": {"type": "integer"}},
          ["entity_id", "action"], permission="home.control")
    def control_cover(self, entity_id, action, position=None):
        e = self._entity(entity_id, {"cover"})
        if self._api("GET", f"/states/{e}").get("attributes", {}).get("device_class") in SECURE_COVERS:
            raise PluginError(f"{e} e' un accesso (garage/cancello/porta): richiede conferma, usa smart_home.call_service")
        if action == "position":
            if position is None or not 0 <= int(position) <= 100: raise PluginError("position deve essere 0-100")
            self._call("cover", "set_cover_position", {"entity_id": e, "position": int(position)})
        elif action in ("open", "close", "stop"):
            self._call("cover", {"open": "open_cover", "close": "close_cover", "stop": "stop_cover"}[action], {"entity_id": e})
        else: raise PluginError("azione non valida")
        return {"entity": e, "action": action, "position": position}

    @tool("Accende/spegne un interruttore o una presa (switch, input_boolean)", {"entity_id": {"type": "string"}, "on": {"type": "boolean"}}, ["entity_id", "on"], permission="home.control")
    def control_switch(self, entity_id, on):
        e = self._entity(entity_id, {"switch", "input_boolean"})
        self._call(e.split(".")[0], "turn_on" if on else "turn_off", {"entity_id": e}); return {"entity": e, "on": on}

    @tool("Attiva uno scenario o uno script", {"entity_id": {"type": "string"}}, ["entity_id"], permission="home.control")
    def activate_scene(self, entity_id):
        e = self._entity(entity_id, {"scene", "script"})
        self._call(e.split(".")[0], "turn_on", {"entity_id": e}); return {"activated": e}

    @tool("Servizio generico di Home Assistant (serrature, allarmi, garage, ecc.). Servizi di sistema bloccati.",
          {"domain": {"type": "string"}, "service": {"type": "string"}, "data": {"type": "object"}}, ["domain", "service"], permission="home.control", sensitive=True)
    def call_service(self, domain, service, data=None):
        if not re.fullmatch(r"[a-z_]+", domain) or not re.fullmatch(r"[a-z_]+", service): raise PluginError("domain/service non validi")
        if domain in BLOCKED_DOMAINS or f"{domain}.{service}" in BLOCKED_SERVICES:
            self.ctx.security.audit("smart_home", "blocked_service", {"service": f"{domain}.{service}"}, ok=False)
            raise PluginError(f"servizio {domain}.{service} bloccato per sicurezza")
        data = data or {}
        eid = data.get("entity_id")
        for e in ([eid] if isinstance(eid, str) else eid or []):
            if not ENTITY.match(str(e)): raise PluginError(f"entity_id non valido: {e!r}")
        self._call(domain, service, data); return {"called": f"{domain}.{service}", "data": data}

    # ---- registro: nomi, stanze, abilitazioni (gestito dal pannello Casa) -------------
    def _reg_path(self):
        return self.cfg.data_dir / "smart_home_devices.json"

    def registry(self) -> dict:
        try:
            r = json.loads(self._reg_path().read_text("utf-8"))
            r.setdefault("strict", False); r.setdefault("devices", {}); return r
        except (OSError, ValueError):
            return {"strict": False, "devices": {}}

    def _save_registry(self, reg):
        self._reg_path().write_text(json.dumps(reg, indent=2, ensure_ascii=False), "utf-8")

    def _allowed_device(self, e) -> bool:
        reg = self.registry(); d = reg["devices"].get(e, {})
        return bool(d["enabled"]) if "enabled" in d else not reg["strict"]

    def set_device(self, entity_id, name=None, room=None, enabled=None, confirm=None):
        e = (entity_id or "").strip().lower()
        if not ENTITY.match(e): raise PluginError(f"entity_id non valido: {e!r}")
        with _REG_LOCK:
            reg = self.registry(); d = reg["devices"].setdefault(e, {})
            if name is not None: d["name"] = str(name).strip()[:60]
            if room is not None: d["room"] = str(room).strip()[:40]
            if enabled is not None: d["enabled"] = bool(enabled)
            if confirm is not None: d["confirm"] = bool(confirm)
            self._save_registry(reg)
        self.ctx.security.audit("smart_home", "device_config", {"entity": e, **d}, "dashboard"); return d

    def set_strict(self, on: bool):
        with _REG_LOCK:
            reg = self.registry(); reg["strict"] = bool(on); self._save_registry(reg)
        self.ctx.security.audit("smart_home", "strict_mode", {"on": bool(on)}, "dashboard")

    def needs_confirmation(self, tool, args):
        if tool in ("control_light", "set_climate", "control_cover", "control_switch", "activate_scene"):
            return bool(self.registry()["devices"].get(str(args.get("entity_id", "")).lower(), {}).get("confirm"))
        return False

    # ---- viste e azioni per il pannello (click) --------------------------------------
    def _is_secure(self, dom, attrs):
        return dom == "lock" or (dom == "cover" and attrs.get("device_class") in SECURE_COVERS)

    def devices_view(self):
        reg, out = self.registry(), []
        for s in self._api("GET", "/states"):
            e = s["entity_id"]; dom = e.split(".")[0]
            if dom not in VIEW_DOMAINS: continue
            a, d = s.get("attributes", {}), reg["devices"].get(e, {})
            br = a.get("brightness")
            out.append({"entity_id": e, "domain": dom, "name": d.get("name") or a.get("friendly_name") or e, "friendly": a.get("friendly_name", ""),
                        "room": d.get("room", ""), "enabled": self._allowed_device(e), "confirm": bool(d.get("confirm")),
                        "secure": self._is_secure(dom, a), "state": s["state"], "unit": a.get("unit_of_measurement", ""),
                        "device_class": a.get("device_class"), "brightness_pct": round(br * 100 / 255) if isinstance(br, (int, float)) else None,
                        "temperature": a.get("temperature"), "current_temperature": a.get("current_temperature"),
                        "hvac_modes": a.get("hvac_modes"), "min_temp": a.get("min_temp"), "max_temp": a.get("max_temp"),
                        "position": a.get("current_position")})
        return {"devices": sorted(out, key=lambda x: (x["room"] or "~", x["domain"], x["name"].lower())), "strict": reg["strict"]}

    def plan_action(self, entity_id, action, value=None):
        """Traduce un click del pannello in (strumento, argomenti). Serrature/garage/cancelli -> call_service (conferma obbligatoria)."""
        e = (entity_id or "").strip().lower()
        if not ENTITY.match(e): raise PluginError(f"entity_id non valido: {e!r}")
        dom = e.split(".")[0]
        if dom == "light":
            if action == "off": return "control_light", {"entity_id": e, "on": False}
            if action in ("on", "brightness"):
                args = {"entity_id": e, "on": True}
                if value is not None: args["brightness_pct"] = int(value)
                return "control_light", args
        elif dom == "climate":
            if action == "temperature": return "set_climate", {"entity_id": e, "temperature": float(value)}
            if action == "mode": return "set_climate", {"entity_id": e, "hvac_mode": str(value)}
        elif dom == "cover" and action in ("open", "close", "stop", "position"):
            attrs = self._api("GET", f"/states/{e}").get("attributes", {})
            if self._is_secure(dom, attrs):
                if action not in ("open", "close", "stop"): raise PluginError("per garage/cancelli/porte sono ammessi solo apri/chiudi/stop")
                return "call_service", {"domain": "cover", "service": {"open": "open_cover", "close": "close_cover", "stop": "stop_cover"}[action], "data": {"entity_id": e}}
            return "control_cover", {"entity_id": e, "action": action, **({"position": int(value)} if action == "position" else {})}
        elif dom in ("switch", "input_boolean") and action in ("on", "off"):
            return "control_switch", {"entity_id": e, "on": action == "on"}
        elif dom in ("scene", "script") and action == "activate":
            return "activate_scene", {"entity_id": e}
        elif dom == "lock" and action in ("lock", "unlock"):
            return "call_service", {"domain": "lock", "service": action, "data": {"entity_id": e}}
        raise PluginError(f"azione '{action}' non supportata per {dom}")

    def build_scene_steps(self, entity_ids):
        """Fotografa lo stato attuale dei dispositivi scelti e lo trasforma in passaggi di workflow. Accessi (serrature/garage) esclusi."""
        steps, skipped = [], []
        for e in entity_ids:
            e = str(e).lower()
            if not ENTITY.match(e) or not self._allowed_device(e): skipped.append(e); continue
            s = self._api("GET", f"/states/{e}"); a = s.get("attributes", {}); dom = e.split(".")[0]; st = s["state"]
            tool = args = None
            if dom == "light":
                tool, args = "control_light", {"entity_id": e, "on": st == "on"}
                if st == "on" and isinstance(a.get("brightness"), (int, float)): args["brightness_pct"] = max(1, round(a["brightness"] * 100 / 255))
            elif dom == "climate":
                args = {"entity_id": e}
                if a.get("temperature") is not None and st != "off": args["temperature"] = float(a["temperature"])
                if st in (a.get("hvac_modes") or []): args["hvac_mode"] = st
                tool = "set_climate" if len(args) > 1 else None
            elif dom == "cover" and not self._is_secure(dom, a):
                if a.get("current_position") is not None: tool, args = "control_cover", {"entity_id": e, "action": "position", "position": int(a["current_position"])}
                elif st in ("open", "closed"): tool, args = "control_cover", {"entity_id": e, "action": "open" if st == "open" else "close"}
            elif dom in ("switch", "input_boolean") and st in ("on", "off"):
                tool, args = "control_switch", {"entity_id": e, "on": st == "on"}
            elif dom in ("scene", "script"):
                tool, args = "activate_scene", {"entity_id": e}
            if tool: steps.append({"tool": f"smart_home.{tool}", "args": args})
            else: skipped.append(e)
        return steps, skipped
