"""
core/diagnostics.py — Real system, dependency, API, and plugin diagnostics.

Never exposes secret values — reports presence, health, and actionable guidance.
"""
from __future__ import annotations

import importlib.util
import platform
import sys
import threading
import time
from typing import Any

from memory import config_manager

_counts = {"microphone": 0, "audio_queue": 0, "agenda_sync": 0}
_count_lock = threading.Lock()


def incident(kind):
    """Only count known signals in the current process. No audio, messages or error bodies."""
    with _count_lock:
        _counts[kind] += 1


def incident_counts():
    with _count_lock:
        return _counts.copy()

_PACKAGES = (
    ("fastapi", "core", "Web dashboard & REST API"),
    ("uvicorn", "core", "ASGI server"),
    ("requests", "core", "HTTP REST integrations (Home Assistant)"),
    ("httpx", "core", "Async HTTP & AI providers"),
    ("websocket", "core", "Home Assistant real-time WebSocket (websocket-client)"),
    ("cryptography", "core", "TLS & encrypted credentials"),
    ("psutil", "core", "System resource monitor"),
    ("PyQt6", "core", "Desktop HUD GUI"),
    ("googleapiclient", "optional", "Gmail & Google Calendar OAuth"),
    ("openpyxl", "optional", "Excel writer plugin"),
    ("paho", "optional", "MQTT printer control"),
    ("tinytuya", "optional", "Legacy direct Tuya fallback"),
    ("faster_whisper", "optional", "Local Whisper STT"),
    ("piper", "optional", "Local Piper neural TTS"),
    ("openwakeword", "optional", "Local wake word detection"),
)


def system_metrics() -> dict[str, Any]:
    out: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "python": sys.version.split()[0],
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    try:
        import psutil
        process = psutil.Process()
        out["process_started"] = process.create_time()
        out["rss_mb"] = round(process.memory_info().rss / 1024**2, 1)
        out["cpu_percent"] = round(psutil.cpu_percent(interval=0.1), 1)
        out["cpu_cores"] = psutil.cpu_count(logical=True)
        vm = psutil.virtual_memory()
        out["ram_percent"] = round(vm.percent, 1)
        out["ram_used_gb"] = round(vm.used / (1024 ** 3), 2)
        out["ram_total_gb"] = round(vm.total / (1024 ** 3), 2)
        du = psutil.disk_usage(str(config_manager.BASE_DIR.anchor or "/"))
        out["disk_percent"] = round(du.percent, 1)
        out["disk_free_gb"] = round(du.free / (1024 ** 3), 1)
        out["uptime_seconds"] = int(time.time() - psutil.boot_time())
        bat = psutil.sensors_battery()
        if bat is not None:
            out["battery_percent"] = round(bat.percent, 1)
            out["battery_plugged"] = bool(bat.power_plugged)
    except Exception as exc:
        out["psutil_error"] = str(exc)
    return out


def dependency_report() -> list[dict[str, Any]]:
    rows = []
    for mod, kind, purpose in _PACKAGES:
        rows.append({
            "module": mod,
            "kind": kind,
            "installed": importlib.util.find_spec(mod) is not None,
            "purpose": purpose,
        })
    return rows


def api_config_report() -> list[dict[str, Any]]:
    """Honest checklist of configured integrations (redacted)."""
    cfg = config_manager.load_api_keys()
    pc = cfg.get("plugin_config") if isinstance(cfg.get("plugin_config"), dict) else {}
    providers = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else {}
    creds = providers.get("creds") if isinstance(providers.get("creds"), dict) else {}
    gmail_oauth = (config_manager.CONFIG_DIR / "gmail_oauth_client.json").exists()
    ha_cfg = pc.get("home_assistant") if isinstance(pc.get("home_assistant"), dict) else {}

    def _has_provider_key(needle: str) -> bool:
        for pid, block in creds.items():
            if needle in pid.lower() and isinstance(block, dict):
                if any(str(block.get(k) or "").strip() for k in ("api_key", "key", "token")):
                    return True
        return False

    return [
        {"service": "Google Gemini", "configured": bool(cfg.get("gemini_api_key")), "method": "API Key"},
        {"service": "Home Assistant", "configured": bool(ha_cfg.get("url") and ha_cfg.get("token")), "method": "REST + WebSocket Token"},
        {"service": "Gmail / Google Calendar", "configured": gmail_oauth, "method": "OAuth Client JSON"},
        {"service": "Telegram Remote", "configured": bool((pc.get("telegram") or pc.get("telegram_remote") or {}).get("bot_token")), "method": "Bot Token"},
        {"service": "Discord", "configured": bool((pc.get("discord") or {}).get("token")), "method": "Bot/User Config"},
        {"service": "OpenAI / Compat", "configured": _has_provider_key("openai"), "method": "Provider Config"},
        {"service": "Groq", "configured": _has_provider_key("groq"), "method": "Provider Config"},
        {"service": "DeepSeek", "configured": _has_provider_key("deepseek"), "method": "Provider Config"},
        {"service": "Anthropic Claude", "configured": _has_provider_key("anthropic") or _has_provider_key("claude"), "method": "Provider Config"},
        {"service": "ElevenLabs TTS", "configured": _has_provider_key("elevenlabs"), "method": "Provider Config"},
        {"service": "Ollama (Local)", "configured": _has_provider_key("ollama"), "method": "Local HTTP"},
    ]


def full_diagnostics(plugin_registry=None, ha_manager=None) -> dict[str, Any]:
    plugins_summary: dict[str, Any] = {"available": False}
    if plugin_registry is not None:
        items = plugin_registry.list_for_ui()
        plugins_summary = {
            "available": True,
            "total": len(items),
            "valid": sum(1 for i in items if i.get("valid")),
            "enabled": sum(1 for i in items if i.get("enabled")),
            "rejected": sum(1 for i in items if not i.get("valid") and not i.get("builtin")),
            "duplicates": [
                {"file": i.get("file"), "name": i.get("name"), "group": i.get("duplicate_group")}
                for i in items if i.get("duplicate_group")
            ],
            "with_errors": [
                {"name": i.get("name"), "error": i.get("last_error") or i.get("error")}
                for i in items if i.get("last_error") or (not i.get("valid") and not i.get("builtin"))
            ],
        }

    ha_summary = {"configured": False, "connected": False}
    if ha_manager is not None:
        ha_summary = ha_manager.connection_status()

    deps = dependency_report()
    return {
        "system": system_metrics(),
        "dependencies": deps,
        "core_deps_ok": all(d["installed"] for d in deps if d["kind"] == "core"),
        "apis": api_config_report(),
        "plugins": plugins_summary,
        "home_assistant": ha_summary,
        "recommendations": _recommendations(deps, plugins_summary, ha_summary),
    }


def _recommendations(deps, plugins_summary, ha_summary) -> list[str]:
    recs = []
    missing_core = [d["module"] for d in deps if d["kind"] == "core" and not d["installed"]]
    if missing_core:
        recs.append(f"Install missing core packages: {', '.join(missing_core)}")
    if not ha_summary.get("configured"):
        recs.append("Configure Home Assistant URL and Long-Lived Access Token in Smart Home settings.")
    if plugins_summary.get("duplicates"):
        groups = sorted({d["group"] for d in plugins_summary["duplicates"] if d.get("group")})
        recs.append(f"Review overlapping plugin groups: {', '.join(groups)} (kept active, not deleted).")
    return recs
