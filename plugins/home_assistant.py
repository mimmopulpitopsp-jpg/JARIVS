"""
plugins/home_assistant.py — Unified Home Assistant & Smart Plug Manager plugin.

Single central plugin for ALL smart plugs, lights, switches, roller blinds,
climate devices, sensors, scenes, and automations through Home Assistant.
Do NOT add one plugin per plug brand — Home Assistant handles Tapo, Shelly,
Sonoff, IKEA, Meross, Aqara, Tuya, SwitchBot, Eve, Hue, ESPHome, Zigbee,
Z-Wave, and Wi-Fi devices through this single connector.
"""
from __future__ import annotations

from core import confirm
from plugins import _ha_core as ha

PLUGIN = {
    "name": "home_assistant",
    "category": "smart_home",
    "version": "1.0.0",
    "tier": "core",
    "permissions": ["smart_home.read", "smart_home.control", "smart_home.schedule"],
    "dependencies": ["requests", "websocket-client"],
    "api": "Home Assistant REST + WebSocket API",
    "docs": "Configure URL and Long-Lived Access Token in Smart Home settings.",
    "brief": "Use for every smart-home request; accepts device names, models, and entity IDs.",
    "description": (
        "Unified Smart Home and Smart Plug Manager via Home Assistant (REST + WebSocket). "
        "Invoke this tool for every request to inspect or control a smart-home device; "
        "never claim an entity is missing without checking. Targets may be friendly names, "
        "device models, or entity IDs. "
        "Controls smart plugs (Tapo, Shelly, Sonoff, IKEA, Meross, Aqara, Tuya, Hue, ESPHome, "
        "Zigbee, Z-Wave, Wi-Fi), lights, switches, roller blinds/covers, climate, sensors, "
        "battery levels, energy consumption (W/kWh), scenes, automations, groups, timers, and schedules. "
        "Never powers off essential/critical plugs in bulk or without confirmation."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": [
                    "status", "connect", "overview", "list_plugs", "list_devices",
                    "turn_on", "turn_off", "toggle", "turn_off_non_essential",
                    "set_color", "set_brightness",
                    "room_action", "group_action", "cover_action", "activate_scene",
                    "trigger_automation", "energy_report", "sensors_report",
                    "battery_report", "offline_devices", "set_device_meta",
                    "create_group", "timer_plug", "schedule_plug", "list_schedules",
                    "cancel_schedule", "history", "summary",
                ],
                "description": "Home Assistant action to perform.",
            },
            "target": {"type": "STRING", "description": "Entity ID or natural Italian/English name (e.g. 'presa scrivania', 'televisione', 'switch.pc')."},
            "room": {"type": "STRING", "description": "Room/area name (e.g. 'soggiorno', 'cucina', 'bagno')."},
            "group": {"type": "STRING", "description": "Custom group name or ID."},
            "category": {"type": "STRING", "description": "Device category override: plug, heater, appliance, light_switch, valve, pc, speaker, other."},
            "custom_name": {"type": "STRING", "description": "Custom friendly name for the device."},
            "color": {"type": "STRING", "description": "Light color: Italian/English name or hex code, for example rosso, blue, #00ff00."},
            "brightness": {"type": "INTEGER", "description": "Brightness percentage from 1 to 100."},
            "essential": {"type": "BOOLEAN", "description": "Mark device as essential/critical so bulk turn-off protects it."},
            "cover_command": {"type": "STRING", "enum": ["open", "close", "stop"], "description": "Command for roller blinds / covers."},
            "seconds": {"type": "INTEGER", "description": "Timer delay in seconds."},
            "time": {"type": "STRING", "description": "Schedule time in HH:MM format."},
            "days": {"type": "ARRAY", "items": {"type": "INTEGER"}, "description": "Days of week (0=Mon..6=Sun)."},
            "hours": {"type": "INTEGER", "description": "History lookback window in hours."},
            "entities": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "List of entity IDs for group creation."},
            "service": {"type": "STRING", "description": "Service for timer/schedule: turn_on or turn_off."},
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": ha.NAMESPACE,
    "title": "Home Assistant (Smart Home & Prese)",
    "fields": [
        {"key": "url", "label": "URL Home Assistant", "type": "text", "default": "",
         "placeholder": "http://homeassistant.local:8123"},
        {"key": "token", "label": "Long-Lived Access Token", "type": "password", "default": "",
         "placeholder": "Incolla il token di Home Assistant (crittografato)"},
        {"key": "verify_ssl", "label": "Verifica certificato SSL", "type": "toggle", "default": True},
    ],
}


def _log(player, text: str) -> None:
    if player:
        try:
            player.write_log(f"[HA] {text}")
        except Exception:
            pass


def _ensure_ready(mgr: ha.HomeAssistantManager) -> str | None:
    cfg = mgr.get_config()
    if not cfg["configured"]:
        return (
            "Home Assistant non e ancora configurato. Inserisci URL e Long-Lived Access Token "
            "nella sezione Smart Home della dashboard oppure nelle impostazioni plugin."
        )
    if not mgr.connection_status()["connected"]:
        res = mgr.test_connection()
        if not res.get("ok"):
            return f"Non riesco a collegarmi a Home Assistant: {res.get('error', 'errore sconosciuto')}."
    return None


def _color_rgb(value: str) -> list[int] | None:
    text = str(value or "").strip().lower()
    colors = {
        "rosso": (255, 0, 0), "red": (255, 0, 0),
        "verde": (0, 255, 0), "green": (0, 255, 0),
        "blu": (0, 0, 255), "blue": (0, 0, 255),
        "azzurro": (64, 196, 255), "ciano": (0, 255, 255), "cyan": (0, 255, 255),
        "giallo": (255, 220, 0), "yellow": (255, 220, 0),
        "arancio": (255, 128, 0), "orange": (255, 128, 0),
        "viola": (160, 32, 255), "purple": (160, 32, 255),
        "rosa": (255, 64, 160), "pink": (255, 64, 160),
        "bianco": (255, 255, 255), "white": (255, 255, 255),
        "caldo": (255, 180, 100), "warm": (255, 180, 100),
        "freddo": (180, 220, 255), "cold": (180, 220, 255),
    }
    if text in colors:
        return list(colors[text])
    hex_value = text.lstrip("#")
    if len(hex_value) == 3:
        hex_value = "".join(ch * 2 for ch in hex_value)
    if len(hex_value) == 6:
        try:
            return [int(hex_value[i:i + 2], 16) for i in (0, 2, 4)]
        except ValueError:
            pass
    return None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        mgr = ha.get_manager()
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()
        target = str(params.get("target") or "").strip()
        room = str(params.get("room") or "").strip()

        if action in ("status", "connect"):
            if action == "connect":
                res = mgr.test_connection()
                if res.get("ok"):
                    mgr.start_background()
                    return (
                        f"Home Assistant collegato ({res.get('location_name') or 'casa'}, "
                        f"v{res.get('version')}, {res.get('entities')} entita rilevate)."
                    )
                return f"Connessione a Home Assistant fallita: {res.get('error')}."
            st = mgr.connection_status()
            if not st["configured"]:
                return "Home Assistant non configurato. Serve URL e token nelle impostazioni Smart Home."
            if not st["connected"]:
                return f"Home Assistant configurato ({st['url']}) ma non raggiungibile: {st['last_error'] or 'offline'}."
            ws_lbl = "WebSocket attivo" if st["ws_connected"] else "modalita REST"
            return f"Home Assistant connesso ({st['entities_count']} entita, {ws_lbl})."

        err = _ensure_ready(mgr)
        if err:
            return err

        if action == "list_plugs":
            plugs = mgr.list_smart_plugs()
            if not plugs:
                return "Nessuna presa o interruttore trovato in Home Assistant."
            on_list = [p for p in plugs if p["state"] == "on"]
            summary = ", ".join(
                f"{p['name']} ({p['room']}" + (f", {p['power_w']} W" if p.get("power_w") is not None else "") + ")"
                for p in on_list[:12]
            )
            if not on_list:
                return f"Ho trovato {len(plugs)} prese/interruttori; nessuno e acceso al momento."
            return f"Ci sono {len(on_list)} prese/interruttori accesi su {len(plugs)}: {summary}."

        if action == "list_devices":
            ov = mgr.overview()
            s = ov["stats"]
            return (
                f"Home Assistant rileva {s['total_entities']} entita: "
                f"{s['plugs_on']}/{s['plugs_total']} prese/interruttori accesi, "
                f"{s['lights_on']}/{s['lights_total']} luci accese, "
                f"{s['covers_total']} tapparelle, {s['offline_count']} offline."
            )

        if action in ("overview", "summary"):
            ov = mgr.overview()
            s = ov["stats"]
            parts = [
                f"{s['plugs_on']} prese accese su {s['plugs_total']}",
                f"{s['lights_on']} luci accese su {s['lights_total']}",
            ]
            if s["total_power_w"] > 0:
                parts.append(f"potenza istantanea rilevata {s['total_power_w']} W")
            if s["offline_count"] > 0:
                parts.append(f"{s['offline_count']} dispositivi non disponibili")
            return "Riepilogo casa: " + ", ".join(parts) + "."

        if action in ("turn_on", "turn_off", "toggle"):
            ent = mgr.resolve_entity(target, domains=("switch", "light", "fan", "input_boolean", "media_player"))
            if not ent:
                return f"Non ho trovato un dispositivo corrispondente a '{target}' in Home Assistant."
            domain = ent["domain"]
            service = action
            if action == "turn_on" and ent["domain"] == "light":
                data = {"entity_id": ent["entity_id"]}
                rgb = _color_rgb(str(params.get("color") or ""))
                if rgb:
                    data["rgb_color"] = rgb
                if params.get("brightness") is not None:
                    try:
                        pct = max(1, min(100, int(params["brightness"])))
                        data["brightness_pct"] = pct
                    except (TypeError, ValueError):
                        return "Luminosita non valida: usa un valore da 1 a 100."
                res = mgr.call_service(domain, service, data)
                if not res.get("ok"):
                    return f"Errore nel comando su {ent['name']}: {res.get('error')}."
                if rgb:
                    return f"Fatto: {ent['name']} acceso con colore richiesto."
                if params.get("brightness") is not None:
                    return f"Fatto: luminosita di {ent['name']} impostata."
                return f"Fatto: {ent['name']} acceso."
            if action == "turn_off" and ent.get("essential"):
                eid = ent["entity_id"]
                name = ent["name"]
                return confirm.request(
                    key=f"ha_off_{eid}",
                    title=f"Spegnere dispositivo essenziale: {name}",
                    detail=f"'{name}' ({eid}) e marcato come essenziale/critico. Confermi lo spegnimento?",
                    run=lambda: (
                        f"Ho spento {name}."
                        if mgr.call_service(domain, "turn_off", {"entity_id": eid}).get("ok")
                        else f"Errore spegnendo {name}."
                    ),
                )
            res = mgr.call_service(domain, service, {"entity_id": ent["entity_id"]})
            if not res.get("ok"):
                return f"Errore nel comando su {ent['name']}: {res.get('error')}."
            _log(player, f"{service} -> {ent['entity_id']}")
            verb = {"turn_on": "acceso", "turn_off": "spento", "toggle": "commutato"}[action]
            return f"Fatto: {ent['name']} {verb}."

        if action in ("set_color", "set_brightness"):
            ent = mgr.resolve_entity(target, domains=("light",))
            if not ent:
                return f"Non ho trovato una luce corrispondente a '{target}' in Home Assistant."
            data = {"entity_id": ent["entity_id"]}
            if action == "set_brightness":
                try:
                    pct = int(params.get("brightness"))
                except (TypeError, ValueError):
                    return "Luminosita non valida: usa un valore da 1 a 100."
                if not 1 <= pct <= 100:
                    return "Luminosita fuori limite: usa un valore da 1 a 100."
                data["brightness_pct"] = pct
            else:
                rgb = _color_rgb(str(params.get("color") or ""))
                if rgb is None:
                    return "Colore non valido: usa un nome, per esempio rosso, blu, verde, oppure #00ff00."
                data["rgb_color"] = rgb
            res = mgr.call_service("light", "turn_on", data)
            if not res.get("ok"):
                return f"Errore su {ent['name']}: {res.get('error')}."
            if action == "set_brightness":
                return f"Fatto: luminosita di {ent['name']} impostata al {pct} per cento."
            return f"Fatto: {ent['name']} impostata al colore richiesto."

        if action == "turn_off_non_essential":
            res = mgr.turn_off_non_essential(room=room or None)
            if not res["turned_off"] and not res["skipped_essential"]:
                return f"Nessuna presa non essenziale era accesa{' in ' + room if room else ''}."
            msg = f"Spente {len(res['turned_off'])} prese non essenziali"
            if res["turned_off"]:
                msg += f": {', '.join(res['turned_off'][:10])}"
            if res["skipped_essential"]:
                msg += f". Protette (essenziali): {', '.join(res['skipped_essential'][:6])}"
            return msg + "."

        if action == "room_action":
            svc = str(params.get("service") or "turn_off").strip().lower()
            if svc == "turn_off":
                res = mgr.turn_off_non_essential(room=room)
                return f"Stanza {room}: spente {len(res['turned_off'])}, protette {len(res['skipped_essential'])}."
            plugs = [p for p in mgr.list_smart_plugs() if room.lower() in p["room"].lower()]
            done = 0
            for p in plugs:
                if mgr.call_service("switch", svc, {"entity_id": p["entity_id"]}).get("ok"):
                    done += 1
            return f"Comando '{svc}' eseguito su {done} prese in {room}."

        if action == "group_action":
            grp_q = str(params.get("group") or target).strip().lower()
            svc = str(params.get("service") or "turn_off").strip().lower()
            groups = mgr.overview().get("groups", {})
            match = None
            for gid, g in groups.items():
                if grp_q == gid.lower() or grp_q in str(g.get("name", "")).lower():
                    match = g
                    break
            if not match:
                return f"Gruppo '{grp_q}' non trovato."
            done = 0
            for eid in match.get("entities", []):
                dom = eid.split(".", 1)[0]
                if mgr.call_service(dom, svc, {"entity_id": eid}).get("ok"):
                    done += 1
            return f"Gruppo '{match.get('name')}': comando '{svc}' inviato a {done} dispositivi."

        if action == "cover_action":
            ent = mgr.resolve_entity(target, domains=("cover",))
            if not ent:
                return f"Tapparella '{target}' non trovata."
            cmd = str(params.get("cover_command") or "stop").lower()
            svc = {"open": "open_cover", "close": "close_cover", "stop": "stop_cover"}.get(cmd, "stop_cover")
            res = mgr.call_service("cover", svc, {"entity_id": ent["entity_id"]})
            return f"Tapparella {ent['name']}: {cmd}." if res.get("ok") else f"Errore tapparella: {res.get('error')}."

        if action == "activate_scene":
            ent = mgr.resolve_entity(target, domains=("scene",))
            if not ent:
                return f"Scena '{target}' non trovata in Home Assistant."
            res = mgr.call_service("scene", "turn_on", {"entity_id": ent["entity_id"]})
            return f"Scena '{ent['name']}' attivata." if res.get("ok") else f"Errore scena: {res.get('error')}."

        if action == "trigger_automation":
            ent = mgr.resolve_entity(target, domains=("automation",))
            if not ent:
                return f"Automazione '{target}' non trovata."
            res = mgr.call_service("automation", "trigger", {"entity_id": ent["entity_id"]})
            return f"Automazione '{ent['name']}' avviata." if res.get("ok") else f"Errore automazione: {res.get('error')}."

        if action == "energy_report":
            rep = mgr.energy_report()
            if not rep["top_power"] and not rep["top_energy"]:
                return "Nessun sensore di potenza (W) o energia (kWh) disponibile sulle prese rilevate."
            top = ", ".join(f"{x['name']}: {x['power_w']} W" for x in rep["top_power"][:5])
            return f"Potenza totale misurata: {rep['total_power_w']} W (energia cumulata {rep['total_energy_kwh']} kWh). Maggiori consumi: {top}."

        if action == "sensors_report":
            ov = mgr.overview()
            sens = ov["sensors"]
            if room:
                sens = [s for s in sens if room.lower() in s["room"].lower()]
            if not sens:
                return f"Nessun sensore ambientale trovato{' in ' + room if room else ''}."
            lines = ", ".join(f"{s['name']} ({s['room']}): {s['state']} {s['unit']}".strip() for s in sens[:8])
            return f"Sensori: {lines}."

        if action == "battery_report":
            bats = mgr.overview()["batteries"]
            if not bats:
                return "Nessun sensore batteria trovato in Home Assistant."
            low = [b for b in bats if b["level"] <= 25]
            if low:
                return "Batterie basse: " + ", ".join(f"{b['name']} {b['level']}%" for b in low[:8]) + "."
            return f"Tutte le {len(bats)} batterie sono sopra il 25% (minima: {bats[0]['name']} {bats[0]['level']}%)."

        if action == "offline_devices":
            off = mgr.overview()["offline"]
            if not off:
                return "Nessun dispositivo risulta offline o non disponibile."
            return f"Ci sono {len(off)} entita non disponibili: " + ", ".join(o["name"] for o in off[:10]) + "."

        if action == "set_device_meta":
            ent = mgr.resolve_entity(target)
            if not ent:
                return f"Entita '{target}' non trovata."
            res = mgr.update_device_meta(
                ent["entity_id"],
                custom_name=params.get("custom_name"),
                room=room or None,
                category=params.get("category"),
                essential=params.get("essential"),
            )
            return f"Configurazione aggiornata per {ent['entity_id']}." if res.get("ok") else f"Errore: {res.get('error')}."

        if action == "create_group":
            gname = str(params.get("group") or target).strip()
            res = mgr.save_group(gname, gname, params.get("entities") or [])
            return f"Gruppo '{gname}' salvato." if res.get("ok") else f"Errore: {res.get('error')}."

        if action == "timer_plug":
            ent = mgr.resolve_entity(target, domains=("switch", "light"))
            if not ent:
                return f"Dispositivo '{target}' non trovato."
            svc = str(params.get("service") or "turn_off")
            secs = int(params.get("seconds") or 60)
            res = mgr.add_timer(ent["entity_id"], svc, secs)
            return f"Timer impostato: {svc} su {ent['name']} tra {secs} secondi." if res.get("ok") else "Errore timer."

        if action == "schedule_plug":
            ent = mgr.resolve_entity(target, domains=("switch", "light"))
            if not ent:
                return f"Dispositivo '{target}' non trovato."
            svc = str(params.get("service") or "turn_off")
            hhmm = str(params.get("time") or "")
            res = mgr.add_schedule(ent["entity_id"], svc, hhmm, days=params.get("days"))
            return f"Programmazione creata: {svc} su {ent['name']} alle {hhmm}." if res.get("ok") else f"Errore: {res.get('error')}."

        if action == "list_schedules":
            ov = mgr.overview()
            return f"Programmazioni attive: {len(ov['schedules'])}. Timer attivi: {len(ov['timers'])}."

        if action == "cancel_schedule":
            res = mgr.cancel_schedule_or_timer(target)
            return f"Elemento '{target}' rimosso." if res.get("ok") else f"Elemento '{target}' non trovato."

        if action == "history":
            ent = mgr.resolve_entity(target)
            if not ent:
                return f"Entita '{target}' non trovata."
            hist = mgr.get_history(ent["entity_id"], hours=int(params.get("hours") or 24))
            if not hist.get("ok"):
                return f"Storico non disponibile: {hist.get('error')}."
            return f"Storico per {ent['name']}: {len(hist['points'])} variazioni nelle ultime {hist['hours']} ore."

        return f"Azione Home Assistant non riconosciuta: {action}."
    except Exception as exc:
        return f"Errore Home Assistant: {exc}"
