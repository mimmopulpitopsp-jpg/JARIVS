"""
core/integrations_env.py — Single-file API key & token loader for JARVIS plugins.

Users drop ALL their integration credentials into ONE file:
    config/jarvis_integrations.env

Lookup order for any credential:
  1. OS environment variable (highest priority)
  2. DPAPI / AES-256-GCM encrypted plugin secret (core.security_center)
  3. config/jarvis_integrations.env (single human-editable file)

Also provides:
  - status_summary() -> redacted SET/EMPTY status per service (NEVER exposes values)
  - import_env_to_secretstore() -> migrates set keys into encrypted DPAPI store
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any

from core import security_center
from memory import config_manager

ENV_FILE = config_manager.CONFIG_DIR / "jarvis_integrations.env"
ENV_EXAMPLE = config_manager.CONFIG_DIR / "jarvis_integrations.env.example"

# Canonical registry of supported keys in config/jarvis_integrations.env
# (env_name, service_label, namespace, setting_key, is_secret)
REGISTRY: tuple[tuple[str, str, str, str, bool], ...] = (
    # Smart Home (Home Assistant — unified for ALL plug brands)
    ("HOME_ASSISTANT_URL", "Home Assistant", "home_assistant", "url", False),
    ("HOME_ASSISTANT_TOKEN", "Home Assistant", "home_assistant", "token", True),

    # Musica & Video
    ("SPOTIFY_ACCESS_TOKEN", "Spotify", "spotify", "access_token", True),
    ("SPOTIFY_CLIENT_ID", "Spotify", "spotify", "client_id", False),
    ("SPOTIFY_CLIENT_SECRET", "Spotify", "spotify", "client_secret", True),
    ("SPOTIFY_REFRESH_TOKEN", "Spotify", "spotify", "refresh_token", True),
    ("TWITCH_CLIENT_ID", "Twitch", "social_media", "twitch_client_id", False),
    ("TWITCH_ACCESS_TOKEN", "Twitch", "social_media", "twitch_access_token", True),
    ("SOUNDCLOUD_CLIENT_ID", "SoundCloud", "social_media", "soundcloud_client_id", False),

    # Comunicazione & Social
    ("TELEGRAM_BOT_TOKEN", "Telegram", "telegram", "bot_token", True),
    ("DISCORD_BOT_TOKEN", "Discord", "discord", "token", True),
    ("X_BEARER_TOKEN", "X (Twitter)", "social_media", "x_bearer_token", True),
    ("REDDIT_ACCESS_TOKEN", "Reddit", "social_media", "reddit_access_token", True),

    # Google Workspace & Microsoft 365
    ("GOOGLE_DRIVE_ACCESS_TOKEN", "Google Drive", "google_drive", "access_token", True),
    ("MS_GRAPH_ACCESS_TOKEN", "Microsoft 365 (Outlook/OneDrive/Teams)", "microsoft_graph", "access_token", True),

    # Produttività & Sviluppo
    ("GITHUB_TOKEN", "GitHub", "github", "token", True),
    ("GITLAB_URL", "GitLab", "gitlab", "url", False),
    ("GITLAB_TOKEN", "GitLab", "gitlab", "token", True),
    ("NOTION_API_KEY", "Notion", "notion", "api_key", True),
    ("NOTION_DEFAULT_DATABASE_ID", "Notion", "notion", "database_id", False),
    ("TRELLO_API_KEY", "Trello", "trello", "api_key", True),
    ("TRELLO_TOKEN", "Trello", "trello", "token", True),
    ("JIRA_URL", "Jira", "jira", "url", False),
    ("JIRA_EMAIL", "Jira", "jira", "email", False),
    ("JIRA_API_TOKEN", "Jira", "jira", "api_token", True),

    # AI & Ricerca
    ("HERMES_URL", "Hermes", "hermes", "url", False),
    ("HERMES_API_KEY", "Hermes", "hermes", "api_key", True),
    ("HERMES_MODEL", "Hermes", "hermes", "model", False),
    ("SKYVERN_URL", "Skyvern", "skyvern", "url", False),
    ("SKYVERN_API_KEY", "Skyvern", "skyvern", "api_key", True),
    ("JARVIS_CODEX_ENABLED", "Codex CLI", "codex", "enabled", False),
    ("OPENAI_API_KEY", "OpenAI", "ai_hub", "openai_api_key", True),
    ("ANTHROPIC_API_KEY", "Anthropic Claude", "ai_hub", "anthropic_api_key", True),
    ("PERPLEXITY_API_KEY", "Perplexity", "ai_hub", "perplexity_api_key", True),
    ("GROQ_API_KEY", "Groq", "ai_hub", "groq_api_key", True),
    ("DEEPSEEK_API_KEY", "DeepSeek", "ai_hub", "deepseek_api_key", True),
    ("HUGGINGFACE_API_KEY", "Hugging Face", "ai_hub", "huggingface_api_key", True),
    ("ELEVENLABS_API_KEY", "ElevenLabs", "ai_hub", "elevenlabs_api_key", True),

    # Shopping / Servizi con API pubblica
    ("EBAY_ACCESS_TOKEN", "eBay", "social_media", "ebay_access_token", True),
)

_BY_ENV = {row[0]: row for row in REGISTRY}
_cache_lock = threading.Lock()
_cache_mtime: float = -1.0
_cache_data: dict[str, str] = {}
_LINE_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$")


def parse_env_text(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE_RE.match(line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        out[key] = val
    return out


def load_env_file(path: Path | None = None) -> dict[str, str]:
    target = path or ENV_FILE
    if not target.exists():
        return {}
    if target == ENV_FILE:
        with _cache_lock:
            try:
                mtime = target.stat().st_mtime
            except OSError:
                return {}
            if mtime != _cache_mtime:
                try:
                    _cache_data.clear()
                    _cache_data.update(parse_env_text(target.read_text(encoding="utf-8", errors="replace")))
                    globals()["_cache_mtime"] = mtime
                except OSError:
                    return {}
            return dict(_cache_data)
    try:
        return parse_env_text(target.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def get_key(env_name: str, default: str = "") -> str:
    """Resolve one credential: OS env -> DPAPI plugin store -> jarvis_integrations.env."""
    v = os.environ.get(env_name, "").strip()
    if v:
        return v
    meta = _BY_ENV.get(env_name)
    if meta:
        _, _, ns, skey, is_secret = meta
        if is_secret:
            stored = security_center.reveal_plugin_secret(ns, skey)
        else:
            stored = str(config_manager.get_plugin_setting(ns, skey, "") or "")
        if stored.strip():
            return stored.strip()
    return load_env_file().get(env_name, "").strip() or default


def has_key(env_name: str) -> bool:
    return bool(get_key(env_name))


def import_env_to_secretstore(path: Path | None = None) -> dict[str, Any]:
    """Read non-empty keys from jarvis_integrations.env and store them encrypted (DPAPI/AES-GCM)."""
    values = load_env_file(path)
    imported: list[str] = []
    skipped: list[str] = []
    for env_name, val in values.items():
        if not val:
            continue
        meta = _BY_ENV.get(env_name)
        if not meta:
            skipped.append(env_name)
            continue
        _, _, ns, skey, is_secret = meta
        if is_secret:
            security_center.protect_plugin_secret(ns, skey, val)
        else:
            config_manager.save_plugin_config(ns, {skey: val})
        imported.append(env_name)
    security_center.audit_event(
        "env_imported",
        str((path or ENV_FILE).name),
        actor="user",
        extra={"count": len(imported)},
    )
    return {"ok": True, "imported": imported, "count": len(imported), "skipped": skipped}


def status_summary() -> dict[str, Any]:
    """Return a secret-free status table of every key in the single env file."""
    rows = []
    configured_count = 0
    for env_name, service, ns, skey, is_secret in REGISTRY:
        present = has_key(env_name)
        if present:
            configured_count += 1
        enc = False
        if present and is_secret:
            enc = security_center.is_plugin_secret_protected(ns, skey)["encrypted"]
        rows.append({
            "env_name": env_name,
            "service": service,
            "namespace": ns,
            "configured": present,
            "encrypted": enc,
            "is_secret": is_secret,
        })
    return {
        "env_file": str(ENV_FILE),
        "env_file_exists": ENV_FILE.exists(),
        "total_keys": len(rows),
        "configured_keys": configured_count,
        "keys": rows,
    }
