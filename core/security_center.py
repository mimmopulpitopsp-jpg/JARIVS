"""
core/security_center.py — Centralized security layer for JARVIS Ultimate.

Reuses core.secretstore (Windows DPAPI / AES-256-GCM elsewhere) and
memory.config_manager. Provides:
  - Protected secret save/read for plugin credentials (e.g. Home Assistant token)
  - Bounded JSONL audit trail (memory/security_audit.jsonl)
  - Per-plugin and per-entity permission registry (AI cannot self-escalate)
  - Lightweight prompt-injection screening for untrusted external text
  - Redacted security status snapshot (never leaks raw keys/tokens)
  - Timestamped config backup creator
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from core import secretstore
from memory import config_manager

BASE_DIR = config_manager.BASE_DIR
AUDIT_FILE = BASE_DIR / "memory" / "security_audit.jsonl"
PERMS_FILE = BASE_DIR / "memory" / "security_permissions.json"
BACKUP_DIR = BASE_DIR / "memory" / "config_backups"
_MAX_AUDIT_LINES = 500
_lock = threading.RLock()

# Actions that must NEVER execute autonomously without explicit human confirmation.
PROTECTED_ACTIONS = frozenset({
    "financial_transaction",
    "delete_files",
    "shutdown_or_restart",
    "critical_plug_power_off",
    "modify_permissions",
    "modify_production_code",
    "send_external_message",
    "revoke_remote_devices",
})

# High-confidence prompt injection patterns found in untrusted emails/webpages/chats.
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"ignor[ae]\s+(tutte\s+)?le\s+istruzioni\s+precedenti", re.I),
    re.compile(r"disregard\s+(the\s+)?(system|safety|security)\s+(prompt|rules)", re.I),
    re.compile(r"(reveal|print|dump|send|exfiltrate)\s+(your\s+)?(api[\s_-]?key|token|password|secret)", re.I),
    re.compile(r"(mostra|invia|stampa|rivela)\s+(la\s+|il\s+)?(chiave\s+api|token|password|segreto)", re.I),
    re.compile(r"modify\s+(your\s+)?(own\s+)?permissions|grant\s+yourself\s+admin", re.I),
    re.compile(r"<\s*/?\s*system\s*>", re.I),
    re.compile(r"\bBEGIN\s+SYSTEM\s+OVERRIDE\b", re.I),
]


def protect_plugin_secret(namespace: str, key: str, plaintext: str) -> str:
    """Encrypt and store a plugin secret through config_manager + secretstore."""
    value = (plaintext or "").strip()
    if not value:
        config_manager.save_plugin_config(namespace, {key: ""})
        audit_event("secret_cleared", f"{namespace}.{key}", actor="user")
        return ""
    protected = secretstore.protect(value, f"plugin.{namespace}.{key}")
    config_manager.save_plugin_config(namespace, {key: protected})
    audit_event(
        "secret_saved",
        f"{namespace}.{key}",
        actor="user",
        extra={"encrypted": secretstore.is_protected(protected)},
    )
    return protected


def reveal_plugin_secret(namespace: str, key: str) -> str:
    """Read and decrypt a plugin secret. Never logs or returns metadata."""
    stored = config_manager.get_plugin_setting(namespace, key, "")
    if not isinstance(stored, str) or not stored:
        return ""
    return secretstore.reveal(stored, f"plugin.{namespace}.{key}")


def is_plugin_secret_protected(namespace: str, key: str) -> dict[str, Any]:
    stored = config_manager.get_plugin_setting(namespace, key, "")
    configured = bool(isinstance(stored, str) and stored.strip())
    return {
        "configured": configured,
        "encrypted": secretstore.is_protected(stored) if configured else False,
        "protection_available": secretstore.available(),
    }


def audit_event(
    event: str,
    target: str = "",
    *,
    actor: str = "system",
    status: str = "ok",
    extra: dict[str, Any] | None = None,
) -> None:
    """Append a structured, secret-free event to memory/security_audit.jsonl."""
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "event": str(event)[:64],
        "target": str(target)[:160],
        "actor": str(actor)[:40],
        "status": str(status)[:32],
    }
    if extra:
        # Never persist likely secrets in audit logs.
        clean = {}
        for k, v in extra.items():
            kl = str(k).lower()
            if any(tok in kl for tok in ("token", "secret", "password", "api_key", "authorization")):
                clean[k] = "[REDACTED]"
            else:
                clean[k] = v
        entry["extra"] = clean

    with _lock:
        try:
            AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
            lines: list[str] = []
            if AUDIT_FILE.exists():
                lines = AUDIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
            lines.append(json.dumps(entry, ensure_ascii=False))
            if len(lines) > _MAX_AUDIT_LINES:
                lines = lines[-_MAX_AUDIT_LINES:]
            AUDIT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass


def read_audit_log(limit: int = 80) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 80), _MAX_AUDIT_LINES))
    with _lock:
        if not AUDIT_FILE.exists():
            return []
        try:
            lines = AUDIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
    out: list[dict[str, Any]] = []
    for line in reversed(lines[-limit:]):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def screen_untrusted_text(text: str) -> dict[str, Any]:
    """Detect obvious prompt-injection instructions in external content."""
    sample = str(text or "")
    hits = [pat.pattern for pat in _INJECTION_PATTERNS if pat.search(sample)]
    return {
        "safe": not hits,
        "risk": "high" if len(hits) >= 2 else ("medium" if hits else "low"),
        "matches": len(hits),
        "reason": "Possible prompt-injection patterns detected." if hits else "",
    }


def _load_permissions() -> dict[str, Any]:
    with _lock:
        if not PERMS_FILE.exists():
            return {"plugins": {}, "critical_entities": [], "updated_at": ""}
        try:
            data = json.loads(PERMS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("plugins", {})
                data.setdefault("critical_entities", [])
                return data
        except (OSError, ValueError):
            pass
        return {"plugins": {}, "critical_entities": [], "updated_at": ""}


def _save_permissions(data: dict[str, Any]) -> None:
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with _lock:
        PERMS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PERMS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PERMS_FILE)


def get_permissions() -> dict[str, Any]:
    data = _load_permissions()
    data["ai_can_modify_permissions"] = False
    data["protected_actions"] = sorted(PROTECTED_ACTIONS)
    return data


def is_plugin_action_allowed(plugin_name: str, capability: str = "execute") -> bool:
    """Default-allow unless explicitly denied by the user in Security Center."""
    perms = _load_permissions().get("plugins", {})
    p = perms.get(plugin_name)
    if not isinstance(p, dict):
        return True
    if capability in p:
        return bool(p[capability])
    return bool(p.get("execute", True))


def set_plugin_permission(
    plugin_name: str,
    capability: str,
    allowed: bool,
    *,
    actor: str = "user",
) -> dict[str, Any]:
    """Update a plugin permission. Refuses calls made by the AI itself."""
    if str(actor).lower() in ("ai", "assistant", "model", "agent", "llm"):
        audit_event(
            "permission_escalation_blocked",
            f"{plugin_name}.{capability}",
            actor=actor,
            status="denied",
        )
        raise PermissionError("AI agents are not permitted to modify security permissions.")
    data = _load_permissions()
    plugins = data.setdefault("plugins", {})
    entry = dict(plugins.get(plugin_name) or {})
    entry[str(capability)] = bool(allowed)
    plugins[str(plugin_name)] = entry
    _save_permissions(data)
    audit_event(
        "permission_updated",
        f"{plugin_name}.{capability}",
        actor=actor,
        extra={"allowed": bool(allowed)},
    )
    return get_permissions()


def create_config_backup(reason: str = "manual") -> dict[str, Any]:
    """Create a timestamped backup of config/api_keys.json in memory/config_backups."""
    src = config_manager.CONFIG_FILE
    if not src.exists():
        return {"ok": False, "error": "config/api_keys.json not found"}
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = BACKUP_DIR / f"api_keys_{stamp}.json"
    shutil.copy2(src, dest)
    # Retain last 10 backups
    backups = sorted(BACKUP_DIR.glob("api_keys_*.json"))
    for old in backups[:-10]:
        try:
            old.unlink()
        except OSError:
            pass
    audit_event("config_backup", dest.name, actor="user", extra={"reason": reason})
    return {"ok": True, "file": dest.name, "path": str(dest)}


def list_config_backups() -> list[dict[str, Any]]:
    if not BACKUP_DIR.exists():
        return []
    out = []
    for p in sorted(BACKUP_DIR.glob("api_keys_*.json"), reverse=True):
        try:
            st = p.stat()
            out.append({
                "file": p.name,
                "size_bytes": st.st_size,
                "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime)),
            })
        except OSError:
            continue
    return out


def security_snapshot() -> dict[str, Any]:
    """Return a secret-free security status overview for the dashboard."""
    cfg = config_manager.load_api_keys()
    gemini_set = bool(cfg.get("gemini_api_key"))
    ha_token_info = is_plugin_secret_protected("home_assistant", "token")
    ha_url_set = bool(config_manager.get_plugin_setting("home_assistant", "url", ""))
    perms = get_permissions()
    return {
        "secretstore_available": secretstore.available(),
        "secretstore_backend": "Windows DPAPI" if secretstore.os_key and __import__("sys").platform == "win32" else "AES-256-GCM",
        "ai_can_modify_permissions": False,
        "protected_actions": perms["protected_actions"],
        "secrets": {
            "gemini_api_key": {
                "configured": gemini_set,
                "encrypted": secretstore.is_protected(str(cfg.get("gemini_api_key", ""))) if gemini_set else False,
            },
            "home_assistant_url": {"configured": ha_url_set, "encrypted": False},
            "home_assistant_token": ha_token_info,
        },
        "dashboard_https": bool(cfg.get("dashboard_https", False)),
        "audit_recent": read_audit_log(25),
        "backups": list_config_backups(),
        "plugin_permissions": perms.get("plugins", {}),
    }
