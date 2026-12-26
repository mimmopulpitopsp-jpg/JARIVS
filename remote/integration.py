"""Collega JARVIS (la finestra PyQt) al server remoto.

Fa quattro cose:
  • avvia remote.server in modo «pc» (risponde solo al gateway col segreto condiviso);
  • inoltra i comandi scritti dal sito a window.on_text_command;
  • copia nel sito i messaggi del log e lo stato (parla / ascolta / pensa / muto), il livello della voce, CPU e RAM;
  • collega i pulsanti Ferma / Muto / Sveglia.
Il pulsante «REMOTE CONTROL» di Jarvis mostra il link fisso del sito.
"""
from __future__ import annotations

import time
import hashlib
import json

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from remote import server as S

_bus = None


class _Bus(QObject):
    call = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.call.connect(self._invoke)

    @pyqtSlot(object)
    def _invoke(self, fn):
        fn()


def install(window, public_url: str | None = None):
    global _bus
    B = S.BRIDGE
    cfg = S.load_cfg()
    link = public_url or cfg.get("public_url") or "(imposta public_url in remote_config.json)"
    _bus = _Bus(window)
    gui = _bus.call.emit

    # 1) comandi dal sito → Jarvis
    B.on_text = lambda text: window.on_text_command(text) if window.on_text_command else None

    def action(name: str) -> str:
        if name == "stop":
            gui(lambda: window.on_interrupt and window.on_interrupt()); return "Fermo."
        if name in ("mute", "unmute"):
            gui(lambda: window._set_muted(name == "mute")); return "Fatto."
        if name == "sleep":
            gui(lambda: window.on_remote_sleep and window.on_remote_sleep())
            return "Fatto."
        if name == "wake":
            gui(lambda: window.on_remote_wake and window.on_remote_wake())
            return "Fatto."
        return ""
    B.on_action = action

    desktop_to_remote = {
        "deck": "arc",
        "core": "palla",
        "brain": "sfera",
        "vortice": "vortice",
    }
    remote_to_desktop = {
        "arc": "deck",
        "palla": "core",
        "sfera": "brain",
        "vortice": "vortice",
    }

    def set_style(name: str) -> None:
        name = str(name or "").strip().lower()
        want = remote_to_desktop.get(name)
        if not want:
            return
        def switch():
            from gui.look import LOOK
            if LOOK.get("hybrid", True) and want in ("brain", "vortice") and hasattr(window, "_choose_scene"):
                window._choose_scene(want)
            else:
                window._set_hud_style(want)
        gui(switch)

    B.on_style = set_style

    # 2) log di Jarvis → sito (senza duplicare ciò che il sito stesso ha appena inviato)
    log = window._log
    original = log.append_log

    def append_log(text, *a, **kw):
        try:
            t = str(text)
            if t.startswith("You:"):
                body = t[4:].strip()
                recent = B.log[-3:]
                if not any(m["kind"] == "you" and m["text"] == body and time.time() - m["t"] < 8 for m in recent):
                    B.push("you", body)
            elif t.startswith("SYS:"):
                B.push("sys", t[4:].strip())
            else:
                B.push("jarvis", t.split(":", 1)[1].strip() if t[:12].count(":") and len(t.split(":", 1)[0]) < 16 else t)
        except (KeyError, TypeError, ValueError):
            B.push("sys", "Could not mirror a JARVIS log entry to the remote dashboard.")
        return original(text, *a, **kw)
    log.append_log = append_log

    # 3) stato, voce, CPU e RAM → sito
    try:
        import psutil
    except ImportError:
        psutil = None
    timer = QTimer(window)

    def tick():
        hud = window.hud
        kw = dict(state=str(getattr(hud, "state", "IDLE")), speaking=bool(getattr(hud, "speaking", False)),
                  muted=bool(getattr(hud, "muted", False)), amp=round(float(getattr(hud, "_amp_disp", 0.0) or 0.0), 3),
                  name=str(getattr(hud, "_assistant_name", "J.A.R.V.I.S") or "J.A.R.V.I.S"))
        if psutil:
            kw.update(cpu=psutil.cpu_percent(None), mem=psutil.virtual_memory().percent)
        try:
            from memory.config_manager import load_api_keys, get_voice
            cfg = load_api_keys()
            kw.update(
                accent=str(cfg.get("ui_color") or "#00d4ff"),
                voice=str(get_voice() or ""),
                wake=bool(cfg.get("wake_word_enabled", False)),
            )
        except Exception:
            pass
        try:
            from memory.memory_manager import load_memory
            memory = load_memory()
            count = sum(
                len(items) for items in memory.values()
                if isinstance(items, dict)
            )
            raw = json.dumps(memory, sort_keys=True, ensure_ascii=False).encode("utf-8")
            kw.update(memory_count=count, memory_revision=hashlib.sha256(raw).hexdigest()[:12])
        except Exception:
            pass
        desktop_style = str(getattr(hud, "active_style", None) or getattr(hud, "hud_style", "") or "")
        if not desktop_style:
            try:
                from gui import brain_core
                desktop_style = brain_core.saved() or ""
            except Exception:
                desktop_style = ""
        kw["style"] = desktop_to_remote.get(desktop_style, "arc")
        B.update(**kw)
    timer.timeout.connect(tick); timer.start(250)

    # 4) cloud: il PC si collega da solo a Cloudflare; REMOTE CONTROL mostra il QR (sessione già collegata a questo PC)
    cloud = None
    try:
        from remote import cloud_client
        cloud = cloud_client.start()
    except Exception as exc:
        window._log.append_log(f"SYS: Cloud non avviato: {exc}")
    if cloud:
        link = cfg.get("cloud_url") or link

    def on_remote_clicked():
        if not cloud:
            return (link, "codice non disponibile", "", link,
                    "Cloud non configurato: controlla cloud_url e cloud_secret.",
                    False)
        from dashboard.remote_control import get_or_create_key
        key = get_or_create_key()
        qr = f"{cloud.url}/?key={key}"
        err = "" if cloud.connected else "Cloud relay non collegato: attendi la connessione del PC."
        return (cloud.url, key, qr, cloud.url, err,
                cloud.connected and cloud.web_count > 0)
    if window.on_remote_clicked is None:
        window.on_remote_clicked = on_remote_clicked
    if window.on_remote_disconnect is None:
        window.on_remote_disconnect = lambda: window._log.append_log("SYS: Il sito si scollega quando chiudi la pagina o premi Esci.")
    B.on_client = lambda n: n and window.notify_phone_connected()

    srv = S.start_in_thread("pc")
    window._log.append_log(f"SYS: Remoto pronto. Link: {link}" + (" (cloud attivo)" if cloud else ""))
    return srv
