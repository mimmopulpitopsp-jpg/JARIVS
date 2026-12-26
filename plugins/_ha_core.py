"""
plugins/_ha_core.py — Unified Home Assistant Connector & Smart Plug Manager.

ONE central connector for ALL smart home brands (TP-Link Tapo, Shelly, Sonoff,
IKEA, Meross, Aqara, Tuya, SwitchBot, Eve, Philips Hue, ESPHome, Zigbee,
Z-Wave, Wi-Fi) through Home Assistant's official REST & WebSocket APIs.

Never fabricates simulated device states: when Home Assistant is not configured
or unreachable, every readout reports connected=False with the real reason.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable

import requests

from core import security_center
from memory import config_manager

NAMESPACE = "home_assistant"
STATE_FILE = config_manager.BASE_DIR / "memory" / "smart_home_state.json"

DEVICE_CATEGORIES = (
    "plug",
    "heater",
    "appliance",
    "light_switch",
    "valve",
    "pc",
    "speaker",
    "other",
)

# Keywords used only as an initial hint — users can ALWAYS override category.
_CATEGORY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("heater", ("water heater", "scaldabagno", "boiler", "heater", "stufa", "riscald")),
    ("appliance", ("washing", "lavatrice", "dishwasher", "lavastoviglie", "dryer", "asciugatrice", "oven", "forno", "fridge", "frigo", "exhaust", "cappa")),
    ("valve", ("valve", "valvola", "water valve", "gas")),
    ("pc", ("pc", "computer", "workstation", "desktop", "server", "nas", "router", "modem")),
    ("speaker", ("speaker", "cassa", "harman", "sonos", "soundbar", "subwoofer")),
    ("light_switch", ("lamp", "lampad", "light", "luce", "luci", "led", "strip", "abat")),
    ("plug", ("plug", "presa", "socket", "outlet", "power", "ciabatta", "tapo", "shelly", "meross", "sonoff")),
)

_STOP_WORDS = {
    "la", "lo", "il", "i", "gli", "le", "di", "del", "della", "dei", "degli", "delle",
    "in", "nel", "nella", "sul", "sulla", "un", "una", "the", "of", "in", "on", "at",
    "presa", "plug", "socket", "switch", "interruttore", "smart",
}


def _norm(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _tokens(text: str) -> set[str]:
    return {t for t in _norm(text).split() if t and t not in _STOP_WORDS}


def normalize_url(url: str) -> str:
    u = str(url or "").strip().rstrip("/")
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "http://" + u
    return u


def _ws_url(http_url: str) -> str:
    u = normalize_url(http_url)
    if u.startswith("https://"):
        return "wss://" + u[len("https://"):] + "/api/websocket"
    return "ws://" + u[len("http://"):] + "/api/websocket"


def _infer_category(name: str, entity_id: str, attrs: dict[str, Any]) -> str:
    hay = f"{name} {entity_id} {attrs.get('device_class', '')} {attrs.get('icon', '')}".lower()
    if attrs.get("device_class") == "outlet":
        return "plug"
    for cat, kws in _CATEGORY_HINTS:
        if any(k in hay for k in kws):
            return cat
    return "other"


def _safe_float(val: Any) -> float | None:
    if val is None or val in ("unknown", "unavailable", "none", ""):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


class HomeAssistantManager:
    """Thread-safe Home Assistant REST + WebSocket client and Smart Plug Manager."""

    def __init__(self, state_file: Path | None = None):
        self._state_file = state_file or STATE_FILE
        self._lock = threading.RLock()
        self._session = requests.Session()
        # Live cache from HA
        self._states: dict[str, dict[str, Any]] = {}
        self._areas: dict[str, str] = {}          # area_id -> area name
        self._devices: dict[str, dict[str, Any]] = {}  # device_id -> info
        self._entity_reg: dict[str, dict[str, Any]] = {}  # entity_id -> info
        # Connection status
        self._connected = False
        self._ws_connected = False
        self._ha_version = ""
        self._location_name = ""
        self._last_error = ""
        self._last_sync = ""
        # Listeners (e.g. dashboard WS broadcaster)
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        # Background threads
        self._ws_thread: threading.Thread | None = None
        self._ws_stop = threading.Event()
        self._ws_app = None
        self._sched_thread: threading.Thread | None = None
        self._sched_stop = threading.Event()
        self._last_sched_minute = ""
        # Persistent user metadata (overrides, essential flags, groups, timers, schedules)
        self._meta = self._load_meta()

    # ── Config & encrypted token ─────────────────────────────────────────────

    def get_config(self) -> dict[str, Any]:
        from core import integrations_env
        cfg = config_manager.get_plugin_config(NAMESPACE)
        raw_url = str(cfg.get("url") or "").strip() or integrations_env.get_key("HOME_ASSISTANT_URL")
        url = normalize_url(raw_url)
        verify_ssl = bool(cfg.get("verify_ssl", True))
        token_info = security_center.is_plugin_secret_protected(NAMESPACE, "token")
        env_tok = bool(integrations_env.load_env_file().get("HOME_ASSISTANT_TOKEN", "").strip())
        tok_configured = token_info["configured"] or env_tok
        return {
            "url": url,
            "verify_ssl": verify_ssl,
            "token_configured": tok_configured,
            "token_encrypted": token_info["encrypted"],
            "configured": bool(url and tok_configured),
        }

    def _get_token(self) -> str:
        from core import integrations_env
        raw = config_manager.get_plugin_setting(NAMESPACE, "token", "")
        if isinstance(raw, str) and raw.strip():
            info = security_center.is_plugin_secret_protected(NAMESPACE, "token")
            if info["protection_available"] and not info["encrypted"]:
                # Seamlessly upgrade plaintext token saved via generic desktop UI to DPAPI/AES-GCM
                try:
                    security_center.protect_plugin_secret(NAMESPACE, "token", raw)
                except Exception:
                    pass
                return raw.strip()
        revealed = security_center.reveal_plugin_secret(NAMESPACE, "token")
        return revealed or integrations_env.get_key("HOME_ASSISTANT_TOKEN")

    def configure(self, url: str, token: str | None = None, verify_ssl: bool = True) -> dict[str, Any]:
        clean_url = normalize_url(url)
        updates: dict[str, Any] = {
            "url": clean_url,
            "verify_ssl": bool(verify_ssl),
        }
        config_manager.save_plugin_config(NAMESPACE, updates)
        if token is not None and token != "":
            security_center.protect_plugin_secret(NAMESPACE, "token", token)
        security_center.audit_event("ha_configured", clean_url or "cleared", actor="user")
        return self.test_connection()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._get_token()}",
            "Content-Type": "application/json",
        }

    # ── Persistent Smart Home metadata ───────────────────────────────────────

    def _default_meta(self) -> dict[str, Any]:
        return {
            "devices": {},       # entity_id -> {custom_name, room, category, essential, hidden, notes}
            "groups": {},        # group_id -> {name, entities: []}
            "schedules": [],     # [{id, name, entity_id, service, domain, time, days, enabled, last_run}]
            "timers": [],        # [{id, entity_id, domain, service, run_at_ts, label}]
            "automations": [],   # [{id, name, trigger, condition, actions, enabled}]
        }

    def _load_meta(self) -> dict[str, Any]:
        if not self._state_file.exists():
            return self._default_meta()
        try:
            raw = json.loads(self._state_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                base = self._default_meta()
                for k in base:
                    if isinstance(raw.get(k), type(base[k])):
                        base[k] = raw[k]
                return base
        except (OSError, ValueError):
            pass
        return self._default_meta()

    def _save_meta(self) -> None:
        with self._lock:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._state_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._meta, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._state_file)

    # ── Event listeners ──────────────────────────────────────────────────────

    def add_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _emit(self, payload: dict[str, Any]) -> None:
        with self._lock:
            cbs = list(self._listeners)
        for cb in cbs:
            try:
                cb(payload)
            except Exception:
                pass

    # ── REST API ─────────────────────────────────────────────────────────────

    def test_connection(self) -> dict[str, Any]:
        cfg = self.get_config()
        if not cfg["configured"]:
            with self._lock:
                self._connected = False
                self._last_error = "Home Assistant URL or token not configured."
            return {"ok": False, "configured": False, "connected": False, "error": self._last_error}
        try:
            r = self._session.get(
                f"{cfg['url']}/api/",
                headers=self._headers(),
                timeout=8,
                verify=cfg["verify_ssl"],
            )
            if r.status_code == 401:
                raise RuntimeError("Invalid Home Assistant Long-Lived Access Token (401).")
            r.raise_for_status()
            info_r = self._session.get(
                f"{cfg['url']}/api/config",
                headers=self._headers(),
                timeout=8,
                verify=cfg["verify_ssl"],
            )
            info = info_r.json() if info_r.ok else {}
            with self._lock:
                self._connected = True
                self._last_error = ""
                self._ha_version = str(info.get("version") or "")
                self._location_name = str(info.get("location_name") or "")
            self.refresh_states()
            return {
                "ok": True,
                "configured": True,
                "connected": True,
                "version": self._ha_version,
                "location_name": self._location_name,
                "entities": len(self._states),
            }
        except Exception as exc:
            msg = str(exc)
            with self._lock:
                self._connected = False
                self._last_error = msg
            return {"ok": False, "configured": True, "connected": False, "error": msg}

    def refresh_states(self) -> bool:
        cfg = self.get_config()
        if not cfg["configured"]:
            return False
        try:
            r = self._session.get(
                f"{cfg['url']}/api/states",
                headers=self._headers(),
                timeout=30,
                verify=cfg["verify_ssl"],
            )
            if r.status_code == 401:
                raise RuntimeError("Unauthorized (401): check Home Assistant token.")
            r.raise_for_status()
            items = r.json()
            if not isinstance(items, list):
                raise RuntimeError("Unexpected response from /api/states")
            new_map = {str(it["entity_id"]): it for it in items if isinstance(it, dict) and "entity_id" in it}
            with self._lock:
                self._states = new_map
                self._connected = True
                self._last_error = ""
                self._last_sync = time.strftime("%Y-%m-%dT%H:%M:%S")
            return True
        except Exception as exc:
            with self._lock:
                self._connected = False
                self._last_error = str(exc)
            return False

    def call_service(self, domain: str, service: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self.get_config()
        if not cfg["configured"]:
            return {"ok": False, "error": "Home Assistant not configured."}
        domain = str(domain or "").strip().lower()
        service = str(service or "").strip().lower()
        if not domain or not service:
            return {"ok": False, "error": "Domain and service are required."}
        try:
            r = self._session.post(
                f"{cfg['url']}/api/services/{domain}/{service}",
                headers=self._headers(),
                json=data or {},
                timeout=30,
                verify=cfg["verify_ssl"],
            )
            if r.status_code == 401:
                raise RuntimeError("Unauthorized (401): check Home Assistant token.")
            r.raise_for_status()
            changed = r.json() if r.content else []
            if isinstance(changed, list):
                with self._lock:
                    for item in changed:
                        if isinstance(item, dict) and "entity_id" in item:
                            self._states[item["entity_id"]] = item
            security_center.audit_event(
                "ha_service",
                f"{domain}.{service}",
                actor="jarvis",
                extra={"entity_id": (data or {}).get("entity_id")},
            )
            self._emit({"type": "ha_service", "domain": domain, "service": service, "data": data or {}})
            return {"ok": True, "domain": domain, "service": service, "changed": len(changed) if isinstance(changed, list) else 0}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def get_history(self, entity_id: str, hours: int = 24) -> dict[str, Any]:
        cfg = self.get_config()
        if not cfg["configured"]:
            return {"ok": False, "error": "Home Assistant not configured.", "points": []}
        hours = max(1, min(int(hours or 24), 168))
        start = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=hours)).isoformat()
        try:
            r = self._session.get(
                f"{cfg['url']}/api/history/period/{start}",
                headers=self._headers(),
                params={"filter_entity_id": entity_id, "minimal_response": "true"},
                timeout=12,
                verify=cfg["verify_ssl"],
            )
            r.raise_for_status()
            raw = r.json()
            series = raw[0] if isinstance(raw, list) and raw else []
            points = [
                {"state": p.get("state"), "last_changed": p.get("last_changed")}
                for p in series if isinstance(p, dict)
            ]
            return {"ok": True, "entity_id": entity_id, "hours": hours, "points": points[-120:]}
        except Exception as exc:
            return {"ok": False, "entity_id": entity_id, "error": str(exc), "points": []}

    # ── WebSocket real-time client & registries ──────────────────────────────

    def start_background(self) -> None:
        self._start_scheduler()
        cfg = self.get_config()
        if not cfg["configured"]:
            return
        with self._lock:
            if self._ws_thread and self._ws_thread.is_alive():
                return
            self._ws_stop.clear()
            self._ws_thread = threading.Thread(target=self._ws_loop, daemon=True, name="ha-websocket")
            self._ws_thread.start()

    def stop_background(self) -> None:
        self._ws_stop.set()
        self._sched_stop.set()
        try:
            if self._ws_app is not None:
                self._ws_app.close()
        except Exception:
            pass

    def _ws_loop(self) -> None:
        try:
            import websocket  # websocket-client
        except ImportError:
            with self._lock:
                self._last_error = "websocket-client not installed; using REST polling only."
            return

        backoff = 2.0
        while not self._ws_stop.is_set():
            cfg = self.get_config()
            if not cfg["configured"]:
                time.sleep(5)
                continue
            token = self._get_token()
            url = _ws_url(cfg["url"])
            msg_id = 1
            pending: dict[int, str] = {}

            def _next_id() -> int:
                nonlocal msg_id
                cur = msg_id
                msg_id += 1
                return cur

            def _on_message(ws, raw_msg):
                nonlocal backoff
                try:
                    msg = json.loads(raw_msg)
                except ValueError:
                    return
                mtype = msg.get("type")
                if mtype == "auth_required":
                    ws.send(json.dumps({"type": "auth", "access_token": token}))
                elif mtype == "auth_ok":
                    backoff = 2.0
                    with self._lock:
                        self._ws_connected = True
                        self._connected = True
                        self._last_error = ""
                    # Fetch registries for room/brand/model mapping
                    for kind in (
                        "config/area_registry/list",
                        "config/device_registry/list",
                        "config/entity_registry/list",
                    ):
                        cid = _next_id()
                        pending[cid] = kind
                        ws.send(json.dumps({"id": cid, "type": kind}))
                    # Subscribe to live state changes
                    sid = _next_id()
                    pending[sid] = "subscribe_events"
                    ws.send(json.dumps({"id": sid, "type": "subscribe_events", "event_type": "state_changed"}))
                    self._emit({"type": "ha_status", "connected": True, "ws": True})
                elif mtype == "auth_invalid":
                    with self._lock:
                        self._ws_connected = False
                        self._connected = False
                        self._last_error = msg.get("message") or "Home Assistant auth failed."
                    ws.close()
                elif mtype == "result" and msg.get("success"):
                    kind = pending.pop(msg.get("id"), "")
                    res = msg.get("result")
                    if isinstance(res, list):
                        with self._lock:
                            if kind == "config/area_registry/list":
                                self._areas = {str(a.get("area_id")): str(a.get("name") or a.get("area_id")) for a in res if isinstance(a, dict)}
                            elif kind == "config/device_registry/list":
                                self._devices = {str(d.get("id")): d for d in res if isinstance(d, dict) and d.get("id")}
                            elif kind == "config/entity_registry/list":
                                self._entity_reg = {str(e.get("entity_id")): e for e in res if isinstance(e, dict) and e.get("entity_id")}
                elif mtype == "event":
                    ev = msg.get("event") or {}
                    data = ev.get("data") or {}
                    eid = data.get("entity_id")
                    new_state = data.get("new_state")
                    if eid and isinstance(new_state, dict):
                        with self._lock:
                            self._states[eid] = new_state
                            self._last_sync = time.strftime("%Y-%m-%dT%H:%M:%S")
                        self._emit({"type": "ha_state_changed", "entity_id": eid, "state": new_state})

            def _on_error(_ws, error):
                with self._lock:
                    self._ws_connected = False
                    self._last_error = str(error)

            def _on_close(_ws, _code, _reason):
                with self._lock:
                    self._ws_connected = False

            try:
                self._ws_app = websocket.WebSocketApp(
                    url,
                    on_message=_on_message,
                    on_error=_on_error,
                    on_close=_on_close,
                )
                sslopt = None if cfg["verify_ssl"] else {"cert_reqs": 0}
                self._ws_app.run_forever(sslopt=sslopt, ping_interval=30, ping_timeout=10)
            except Exception as exc:
                with self._lock:
                    self._ws_connected = False
                    self._last_error = str(exc)

            if self._ws_stop.is_set():
                break
            time.sleep(min(backoff, 60.0))
            backoff = min(backoff * 1.8, 60.0)

    # ── Timers & Schedules background loop ───────────────────────────────────

    def _start_scheduler(self) -> None:
        with self._lock:
            if self._sched_thread and self._sched_thread.is_alive():
                return
            self._sched_stop.clear()
            self._sched_thread = threading.Thread(target=self._sched_loop, daemon=True, name="ha-scheduler")
            self._sched_thread.start()

    def _sched_loop(self) -> None:
        while not self._sched_stop.wait(5.0):
            try:
                self.tick_schedules()
            except Exception:
                pass

    def tick_schedules(self, now_ts: float | None = None) -> int:
        """Execute any due timers and HH:MM schedules. Safe to call in tests."""
        now_ts = time.time() if now_ts is None else now_ts
        executed = 0
        due_timers = []
        due_scheds = []
        now_dt = _dt.datetime.fromtimestamp(now_ts)
        hm = now_dt.strftime("%H:%M")
        wd = now_dt.weekday()  # 0=Mon .. 6=Sun
        minute_key = now_dt.strftime("%Y-%m-%d %H:%M")

        with self._lock:
            remaining = []
            for t in self._meta.get("timers", []):
                if float(t.get("run_at_ts", 0)) <= now_ts:
                    due_timers.append(t)
                else:
                    remaining.append(t)
            if due_timers:
                self._meta["timers"] = remaining
            if minute_key != self._last_sched_minute:
                self._last_sched_minute = minute_key
                for s in self._meta.get("schedules", []):
                    if not s.get("enabled", True):
                        continue
                    if s.get("time") != hm:
                        continue
                    days = s.get("days")
                    if days and wd not in days:
                        continue
                    if s.get("last_run") == minute_key:
                        continue
                    s["last_run"] = minute_key
                    due_scheds.append(dict(s))

        if due_timers or due_scheds:
            self._save_meta()

        for t in due_timers:
            self.call_service(t["domain"], t["service"], {"entity_id": t["entity_id"]})
            executed += 1
        for s in due_scheds:
            self.call_service(s["domain"], s["service"], {"entity_id": s["entity_id"]})
            executed += 1
        return executed

    # ── Enriched entity / Smart Plug construction ────────────────────────────

    def _enrich_entity(self, entity_id: str, st: dict[str, Any]) -> dict[str, Any]:
        attrs = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
        domain = entity_id.split(".", 1)[0]
        ereg = self._entity_reg.get(entity_id) or {}
        dev_id = str(ereg.get("device_id") or "")
        dev = self._devices.get(dev_id) or {}
        area_id = str(ereg.get("area_id") or dev.get("area_id") or "")
        meta = self._meta.get("devices", {}).get(entity_id) or {}

        friendly = str(attrs.get("friendly_name") or entity_id)
        room = str(meta.get("room") or self._areas.get(area_id) or "Non assegnata")
        manufacturer = str(dev.get("manufacturer") or "")
        model = str(dev.get("model") or "")
        category = str(meta.get("category") or (_infer_category(friendly, entity_id, attrs) if domain == "switch" else domain))

        return {
            "entity_id": entity_id,
            "domain": domain,
            "name": str(meta.get("custom_name") or friendly),
            "friendly_name": friendly,
            "state": str(st.get("state", "unknown")),
            "room": room,
            "area_id": area_id,
            "device_id": dev_id,
            "manufacturer": manufacturer,
            "model": model,
            "category": category,
            "essential": bool(meta.get("essential", False)),
            "hidden": bool(meta.get("hidden", False)),
            "notes": str(meta.get("notes") or ""),
            "device_class": str(attrs.get("device_class") or ""),
            "unit": str(attrs.get("unit_of_measurement") or ""),
            "last_changed": str(st.get("last_changed") or ""),
            "attributes": attrs,
        }

    def _companion_energy(self, dev_id: str, entity_id: str, all_enriched: list[dict[str, Any]]) -> dict[str, Any]:
        """Find real power (W) and energy (kWh) sensors paired to a switch/plug."""
        power_w: float | None = None
        energy_kwh: float | None = None
        power_eid = ""
        energy_eid = ""

        # Direct attribute fallback (some integrations expose current_power_w on switch)
        base_attrs = (self._states.get(entity_id) or {}).get("attributes") or {}
        for k in ("current_power_w", "power"):
            if power_w is None and k in base_attrs:
                power_w = _safe_float(base_attrs.get(k))
        for k in ("total_energy_kwh", "today_energy_kwh", "energy"):
            if energy_kwh is None and k in base_attrs:
                energy_kwh = _safe_float(base_attrs.get(k))

        prefix = entity_id.split(".", 1)[1]
        for s in all_enriched:
            if s["domain"] != "sensor":
                continue
            same_dev = bool(dev_id and s["device_id"] == dev_id)
            slug_match = prefix in s["entity_id"]
            if not (same_dev or slug_match):
                continue
            dc = s["device_class"].lower()
            unit = s["unit"].lower()
            val = _safe_float(s["state"])
            if val is None:
                continue
            if power_w is None and (dc == "power" or unit in ("w", "kw")):
                power_w = round(val * 1000.0, 1) if unit == "kw" else round(val, 1)
                power_eid = s["entity_id"]
            elif energy_kwh is None and (dc == "energy" or unit in ("kwh", "wh")):
                energy_kwh = round(val / 1000.0, 2) if unit == "wh" else round(val, 2)
                energy_eid = s["entity_id"]

        return {
            "power_w": power_w,
            "energy_kwh": energy_kwh,
            "power_entity_id": power_eid,
            "energy_entity_id": energy_eid,
        }

    def list_entities(self, domain: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            out = [
                self._enrich_entity(eid, st)
                for eid, st in sorted(self._states.items())
                if not domain or eid.startswith(f"{domain}.")
            ]
        return out

    def list_smart_plugs(self, only_plugs: bool = False) -> list[dict[str, Any]]:
        """Return all switch.* entities enriched with room, brand, model, essential flag, W & kWh."""
        with self._lock:
            all_e = [self._enrich_entity(eid, st) for eid, st in sorted(self._states.items())]
            plugs = []
            for item in all_e:
                if item["domain"] != "switch":
                    continue
                if only_plugs and item["category"] not in ("plug", "pc", "speaker", "appliance", "heater"):
                    continue
                energy = self._companion_energy(item["device_id"], item["entity_id"], all_e)
                item.update(energy)
                plugs.append(item)
        return plugs

    def overview(self) -> dict[str, Any]:
        """Full Smart Home Control Center snapshot (100% real data)."""
        status = self.connection_status()
        with self._lock:
            all_e = [self._enrich_entity(eid, st) for eid, st in sorted(self._states.items())]
            plugs = []
            lights = []
            covers = []
            climate = []
            sensors = []
            batteries = []
            scenes = []
            automations = []
            offline = []

            for e in all_e:
                if e["state"] in ("unavailable", "unknown"):
                    offline.append({"entity_id": e["entity_id"], "name": e["name"], "room": e["room"], "state": e["state"]})
                d = e["domain"]
                if d == "switch":
                    e.update(self._companion_energy(e["device_id"], e["entity_id"], all_e))
                    plugs.append(e)
                elif d == "light":
                    lights.append(e)
                elif d == "cover":
                    covers.append(e)
                elif d == "climate":
                    climate.append(e)
                elif d == "scene":
                    scenes.append(e)
                elif d == "automation":
                    automations.append(e)
                elif d == "sensor":
                    sensors.append(e)
                    if e["device_class"].lower() == "battery" or (e["unit"] == "%" and "batter" in e["entity_id"].lower()):
                        pct = _safe_float(e["state"])
                        if pct is not None:
                            batteries.append({
                                "entity_id": e["entity_id"],
                                "name": e["name"],
                                "room": e["room"],
                                "level": round(pct),
                            })

            rooms_map: dict[str, dict[str, Any]] = {}
            for e in plugs + lights + covers + climate:
                r = rooms_map.setdefault(e["room"], {"room": e["room"], "on": 0, "total": 0, "power_w": 0.0, "energy_kwh": 0.0})
                r["total"] += 1
                if e["state"] in ("on", "open", "heating", "cooling"):
                    r["on"] += 1
                if e.get("power_w") is not None:
                    r["power_w"] = round(r["power_w"] + e["power_w"], 1)
                if e.get("energy_kwh") is not None:
                    r["energy_kwh"] = round(r["energy_kwh"] + e["energy_kwh"], 2)

            total_w = round(sum(p["power_w"] for p in plugs if p.get("power_w") is not None), 1)
            total_kwh = round(sum(p["energy_kwh"] for p in plugs if p.get("energy_kwh") is not None), 2)
            # Clean attributes from bulky sensor dump in overview
            lite_sensors = [
                {k: s[k] for k in ("entity_id", "name", "room", "state", "unit", "device_class")}
                for s in sensors if s["device_class"].lower() in ("temperature", "humidity", "power", "energy", "illuminance", "co2", "pressure")
            ][:60]

            def _strip(items):
                return [{k: v for k, v in it.items() if k != "attributes"} for it in items]

            return {
                "status": status,
                "stats": {
                    "total_entities": len(all_e),
                    "plugs_total": len(plugs),
                    "plugs_on": sum(1 for p in plugs if p["state"] == "on"),
                    "lights_on": sum(1 for l in lights if l["state"] == "on"),
                    "lights_total": len(lights),
                    "covers_total": len(covers),
                    "offline_count": len(offline),
                    "total_power_w": total_w,
                    "total_energy_kwh": total_kwh,
                },
                "rooms": sorted(rooms_map.values(), key=lambda x: x["room"]),
                "plugs": _strip(plugs),
                "lights": _strip(lights),
                "covers": _strip(covers),
                "climate": _strip(climate),
                "sensors": lite_sensors,
                "batteries": sorted(batteries, key=lambda b: b["level"]),
                "scenes": _strip(scenes),
                "automations": _strip(automations),
                "local_automations": list(self._meta.get("automations", [])),
                "groups": dict(self._meta.get("groups", {})),
                "schedules": list(self._meta.get("schedules", [])),
                "timers": list(self._meta.get("timers", [])),
                "offline": offline[:40],
                "categories": list(DEVICE_CATEGORIES),
            }

    def connection_status(self) -> dict[str, Any]:
        cfg = self.get_config()
        with self._lock:
            return {
                "configured": cfg["configured"],
                "url": cfg["url"],
                "verify_ssl": cfg["verify_ssl"],
                "token_configured": cfg["token_configured"],
                "token_encrypted": cfg["token_encrypted"],
                "connected": self._connected,
                "ws_connected": self._ws_connected,
                "version": self._ha_version,
                "location_name": self._location_name,
                "entities_count": len(self._states),
                "last_sync": self._last_sync,
                "last_error": self._last_error,
            }

    # ── Device metadata, groups, timers, schedules, automations ──────────────

    def update_device_meta(
        self,
        entity_id: str,
        *,
        custom_name: str | None = None,
        room: str | None = None,
        category: str | None = None,
        essential: bool | None = None,
        hidden: bool | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        eid = str(entity_id or "").strip()
        if not eid:
            return {"ok": False, "error": "entity_id is required."}
        with self._lock:
            devs = self._meta.setdefault("devices", {})
            cur = dict(devs.get(eid) or {})
            if custom_name is not None:
                cur["custom_name"] = str(custom_name).strip()
            if room is not None:
                cur["room"] = str(room).strip()
            if category is not None:
                cat = str(category).strip().lower()
                if cat not in DEVICE_CATEGORIES:
                    return {"ok": False, "error": f"Invalid category '{cat}'. Use one of: {', '.join(DEVICE_CATEGORIES)}"}
                cur["category"] = cat
            if essential is not None:
                cur["essential"] = bool(essential)
            if hidden is not None:
                cur["hidden"] = bool(hidden)
            if notes is not None:
                cur["notes"] = str(notes).strip()
            devs[eid] = cur
        self._save_meta()
        security_center.audit_event("ha_device_meta", eid, actor="user", extra={"category": cur.get("category"), "essential": cur.get("essential")})
        return {"ok": True, "entity_id": eid, "meta": cur}

    def save_group(self, group_id: str, name: str, entities: list[str]) -> dict[str, Any]:
        gid = re.sub(r"[^a-z0-9_]+", "_", _norm(group_id or name)).strip("_")
        if not gid:
            return {"ok": False, "error": "Group name is required."}
        clean_entities = [str(e).strip() for e in (entities or []) if str(e).strip()]
        with self._lock:
            self._meta.setdefault("groups", {})[gid] = {"name": name.strip() or gid, "entities": clean_entities}
        self._save_meta()
        return {"ok": True, "group_id": gid, "group": self._meta["groups"][gid]}

    def delete_group(self, group_id: str) -> dict[str, Any]:
        with self._lock:
            existed = self._meta.setdefault("groups", {}).pop(group_id, None) is not None
        if existed:
            self._save_meta()
        return {"ok": existed}

    def add_timer(self, entity_id: str, service: str, seconds: int, label: str = "") -> dict[str, Any]:
        secs = max(5, min(int(seconds), 86400))
        domain = entity_id.split(".", 1)[0] if "." in entity_id else "switch"
        item = {
            "id": uuid.uuid4().hex[:8],
            "entity_id": entity_id,
            "domain": domain,
            "service": service,
            "run_at_ts": time.time() + secs,
            "label": label or f"{service} {entity_id} in {secs}s",
        }
        with self._lock:
            self._meta.setdefault("timers", []).append(item)
        self._save_meta()
        self._start_scheduler()
        return {"ok": True, "timer": item}

    def add_schedule(self, entity_id: str, service: str, hhmm: str, days: list[int] | None = None, name: str = "") -> dict[str, Any]:
        if not re.match(r"^\d{2}:\d{2}$", str(hhmm or "")):
            return {"ok": False, "error": "Time must be in HH:MM format."}
        domain = entity_id.split(".", 1)[0] if "." in entity_id else "switch"
        item = {
            "id": uuid.uuid4().hex[:8],
            "name": name.strip() or f"{service} {entity_id} @ {hhmm}",
            "entity_id": entity_id,
            "domain": domain,
            "service": service,
            "time": hhmm,
            "days": [int(d) for d in days if 0 <= int(d) <= 6] if days else [],
            "enabled": True,
            "last_run": "",
        }
        with self._lock:
            self._meta.setdefault("schedules", []).append(item)
        self._save_meta()
        self._start_scheduler()
        return {"ok": True, "schedule": item}

    def cancel_schedule_or_timer(self, item_id: str) -> dict[str, Any]:
        removed = False
        with self._lock:
            for key in ("schedules", "timers"):
                before = len(self._meta.get(key, []))
                self._meta[key] = [x for x in self._meta.get(key, []) if x.get("id") != item_id]
                if len(self._meta[key]) < before:
                    removed = True
        if removed:
            self._save_meta()
        return {"ok": removed, "id": item_id}

    def save_local_automation(self, auto: dict[str, Any]) -> dict[str, Any]:
        aid = str(auto.get("id") or uuid.uuid4().hex[:8])
        entry = {
            "id": aid,
            "name": str(auto.get("name") or "Automazione").strip(),
            "trigger": str(auto.get("trigger") or "").strip(),
            "condition": str(auto.get("condition") or "").strip(),
            "exception": str(auto.get("exception") or "").strip(),
            "actions": list(auto.get("actions") or []),
            "enabled": bool(auto.get("enabled", True)),
        }
        with self._lock:
            items = self._meta.setdefault("automations", [])
            items = [x for x in items if x.get("id") != aid]
            items.append(entry)
            self._meta["automations"] = items
        self._save_meta()
        return {"ok": True, "automation": entry}

    def delete_local_automation(self, auto_id: str) -> dict[str, Any]:
        with self._lock:
            items = self._meta.setdefault("automations", [])
            before = len(items)
            self._meta["automations"] = [x for x in items if x.get("id") != auto_id]
            removed = len(self._meta["automations"]) < before
        if removed:
            self._save_meta()
        return {"ok": removed, "id": auto_id}

    # ── Natural-language entity & room lookup ────────────────────────────────

    def resolve_entity(self, query: str, domains: tuple[str, ...] | None = None) -> dict[str, Any] | None:
        q_raw = str(query or "").strip()
        if not q_raw:
            return None
        with self._lock:
            # Exact entity_id match
            if q_raw in self._states:
                return self._enrich_entity(q_raw, self._states[q_raw])
            q_norm = _norm(q_raw)
            q_tok = _tokens(q_raw)
            aliases = {
                "led": {"led", "rgb", "rgb strip", "strip", "govee", "camera da letto"},
                "rgb": {"led", "rgb", "rgb strip", "strip", "govee", "camera da letto"},
                "govee": {"led", "rgb", "rgb strip", "strip", "govee", "camera da letto"},
            }
            alias_expansion = set(q_tok)
            for key, values in aliases.items():
                if key in alias_expansion:
                    alias_expansion |= values
            best = None
            best_score = 0
            for eid, st in self._states.items():
                if domains and not any(eid.startswith(f"{d}.") for d in domains):
                    continue
                e = self._enrich_entity(eid, st)
                hay = _norm(
                    f"{e['name']} {e['friendly_name']} {e['room']} "
                    f"{e['manufacturer']} {e['model']} {eid}"
                )
                score = 0
                if q_norm == _norm(e["name"]) or q_norm == _norm(e["friendly_name"]):
                    score = 100
                elif q_norm in hay:
                    score = 70
                else:
                    ht = _tokens(hay)
                    overlap = len((q_tok | alias_expansion) & ht)
                    if overlap:
                        score = overlap * 20
                if score > best_score:
                    best_score = score
                    best = e
            return best if best_score >= 20 else None

    def turn_off_non_essential(self, room: str | None = None) -> dict[str, Any]:
        """Turn off all ON switch.* entities NOT marked essential=True."""
        room_norm = _norm(room or "")
        plugs = self.list_smart_plugs()
        turned_off = []
        skipped_essential = []
        errors = []
        for p in plugs:
            if p["state"] != "on":
                continue
            if room_norm and room_norm not in _norm(p["room"]):
                continue
            if p["essential"]:
                skipped_essential.append(p["name"])
                continue
            res = self.call_service("switch", "turn_off", {"entity_id": p["entity_id"]})
            if res.get("ok"):
                turned_off.append(p["name"])
            else:
                errors.append(f"{p['name']}: {res.get('error')}")
        return {
            "ok": not errors,
            "turned_off": turned_off,
            "skipped_essential": skipped_essential,
            "errors": errors,
        }

    def energy_report(self) -> dict[str, Any]:
        plugs = self.list_smart_plugs()
        with_power = [p for p in plugs if p.get("power_w") is not None]
        with_power.sort(key=lambda x: x["power_w"], reverse=True)
        with_energy = [p for p in plugs if p.get("energy_kwh") is not None]
        with_energy.sort(key=lambda x: x["energy_kwh"], reverse=True)
        return {
            "total_power_w": round(sum(p["power_w"] for p in with_power), 1),
            "total_energy_kwh": round(sum(p["energy_kwh"] for p in with_energy), 2),
            "top_power": [{"entity_id": p["entity_id"], "name": p["name"], "room": p["room"], "power_w": p["power_w"]} for p in with_power[:10]],
            "top_energy": [{"entity_id": p["entity_id"], "name": p["name"], "room": p["room"], "energy_kwh": p["energy_kwh"]} for p in with_energy[:10]],
        }


# Process-wide singleton used by plugin, dashboard, and diagnostics.
_MANAGER: HomeAssistantManager | None = None
_M_LOCK = threading.Lock()


def get_manager() -> HomeAssistantManager:
    global _MANAGER
    with _M_LOCK:
        if _MANAGER is None:
            _MANAGER = HomeAssistantManager()
        return _MANAGER
