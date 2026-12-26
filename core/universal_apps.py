"""
core/universal_apps.py — Honest catalog & safe launcher for Universal Apps.

Maps requested integrations to REAL JARVIS plugins/actions/URLs without ever
fabricating simulated APIs. Status values:
  - active_plugin : backed by a real loaded JARVIS plugin/action
  - needs_auth    : real plugin/provider exists, requires user API key or OAuth
  - local_control : launches official desktop app or web URL in browser
  - planned       : no API plugin yet (web launcher only if URL provided)
"""
from __future__ import annotations

import shutil
import webbrowser
from dataclasses import dataclass
from typing import Any

from core.security_center import audit_event
from memory import config_manager


@dataclass(frozen=True)
class AppEntry:
    id: str
    name: str
    category: str
    url: str = ""
    plugin: str = ""
    auth_hint: str = ""
    capabilities: tuple[str, ...] = ("open",)


CATALOG: tuple[AppEntry, ...] = (
    # Musica e Intrattenimento
    AppEntry("spotify", "Spotify", "Musica e Intrattenimento", "https://open.spotify.com", plugin="spotify_control", auth_hint="SPOTIFY_ACCESS_TOKEN in .env", capabilities=("open", "playback", "search", "playlists", "volume")),
    AppEntry("youtube", "YouTube", "Musica e Intrattenimento", "https://www.youtube.com", plugin="youtube_controller", capabilities=("open", "search", "summarize")),
    AppEntry("youtube_music", "YouTube Music", "Musica e Intrattenimento", "https://music.youtube.com", plugin="youtube_controller", capabilities=("open", "search")),
    AppEntry("netflix", "Netflix", "Musica e Intrattenimento", "https://www.netflix.com", capabilities=("open",)),
    AppEntry("twitch", "Twitch", "Musica e Intrattenimento", "https://www.twitch.tv", plugin="social_media_hub", auth_hint="TWITCH_CLIENT_ID + TOKEN in .env", capabilities=("open", "live_status")),
    AppEntry("soundcloud", "SoundCloud", "Musica e Intrattenimento", "https://soundcloud.com", capabilities=("open",)),
    AppEntry("apple_music", "Apple Music", "Musica e Intrattenimento", "https://music.apple.com", capabilities=("open",)),
    AppEntry("disney_plus", "Disney+", "Musica e Intrattenimento", "https://www.disneyplus.com", capabilities=("open",)),
    AppEntry("prime_video", "Prime Video", "Musica e Intrattenimento", "https://www.primevideo.com", capabilities=("open",)),

    # Comunicazione
    AppEntry("whatsapp", "WhatsApp", "Comunicazione", "https://web.whatsapp.com", capabilities=("open", "chat")),
    AppEntry("telegram", "Telegram", "Comunicazione", "https://web.telegram.org", plugin="telegram_remote", auth_hint="Bot Token", capabilities=("open", "remote_commands")),
    AppEntry("discord", "Discord", "Comunicazione", "https://discord.com/app", plugin="discord_messenger", auth_hint="Discord Token/Webhook", capabilities=("open", "messages")),
    AppEntry("instagram", "Instagram", "Comunicazione", "https://www.instagram.com", capabilities=("open",)),
    AppEntry("facebook", "Facebook", "Comunicazione", "https://www.facebook.com", capabilities=("open",)),
    AppEntry("messenger", "Messenger", "Comunicazione", "https://www.messenger.com", capabilities=("open",)),
    AppEntry("snapchat", "Snapchat", "Comunicazione", "https://web.snapchat.com", capabilities=("open",)),
    AppEntry("tiktok", "TikTok", "Comunicazione", "https://www.tiktok.com", capabilities=("open",)),
    AppEntry("x", "X", "Comunicazione", "https://x.com", plugin="social_media_hub", auth_hint="X_BEARER_TOKEN in .env", capabilities=("open", "search_recent")),
    AppEntry("reddit", "Reddit", "Comunicazione", "https://www.reddit.com", plugin="social_media_hub", auth_hint="Opzionale: REDDIT_ACCESS_TOKEN", capabilities=("open", "read_hot")),
    AppEntry("gmail", "Gmail", "Comunicazione", "https://mail.google.com", plugin="gmail_control", auth_hint="Google OAuth", capabilities=("open", "read", "draft", "send_confirm")),
    AppEntry("outlook", "Outlook", "Comunicazione", "https://outlook.live.com", plugin="microsoft_graph", auth_hint="MS_GRAPH_ACCESS_TOKEN in .env", capabilities=("open", "read_mail")),

    # Google Workspace
    AppEntry("google_calendar", "Google Calendar", "Google Workspace", "https://calendar.google.com", plugin="calendar_control", auth_hint="Google OAuth", capabilities=("open", "read", "create_events")),
    AppEntry("google_drive", "Google Drive", "Google Workspace", "https://drive.google.com", plugin="google_drive_control", auth_hint="GOOGLE_DRIVE_ACCESS_TOKEN in .env", capabilities=("open", "list", "search", "create_folder")),
    AppEntry("google_docs", "Google Docs", "Google Workspace", "https://docs.google.com", capabilities=("open",)),
    AppEntry("google_sheets", "Google Sheets", "Google Workspace", "https://sheets.google.com", capabilities=("open",)),
    AppEntry("google_slides", "Google Slides", "Google Workspace", "https://slides.google.com", capabilities=("open",)),
    AppEntry("google_maps", "Google Maps", "Google Workspace", "https://maps.google.com", capabilities=("open",)),
    AppEntry("google_photos", "Google Photos", "Google Workspace", "https://photos.google.com", capabilities=("open",)),
    AppEntry("google_meet", "Google Meet", "Google Workspace", "https://meet.google.com", capabilities=("open",)),
    AppEntry("google_contacts", "Google Contacts", "Google Workspace", "https://contacts.google.com", capabilities=("open",)),

    # Microsoft
    AppEntry("word", "Microsoft Word", "Microsoft", "https://www.office.com/launch/word", capabilities=("open",)),
    AppEntry("excel", "Microsoft Excel", "Microsoft", "https://www.office.com/launch/excel", plugin="excel_writer", capabilities=("open", "write_xlsx")),
    AppEntry("powerpoint", "Microsoft PowerPoint", "Microsoft", "https://www.office.com/launch/powerpoint", capabilities=("open",)),
    AppEntry("onedrive", "OneDrive", "Microsoft", "https://onedrive.live.com", plugin="microsoft_graph", auth_hint="MS_GRAPH_ACCESS_TOKEN in .env", capabilities=("open", "list_files")),
    AppEntry("teams", "Microsoft Teams", "Microsoft", "https://teams.microsoft.com", plugin="microsoft_graph", auth_hint="MS_GRAPH_ACCESS_TOKEN in .env", capabilities=("open", "list_teams")),
    AppEntry("onenote", "OneNote", "Microsoft", "https://www.onenote.com", capabilities=("open",)),

    # Produttività e Sviluppo
    AppEntry("github", "GitHub", "Produttività e Sviluppo", "https://github.com", plugin="github_control", auth_hint="GITHUB_TOKEN in .env", capabilities=("open", "repos", "issues", "prs")),
    AppEntry("gitlab", "GitLab", "Produttività e Sviluppo", "https://gitlab.com", plugin="gitlab_control", auth_hint="GITLAB_TOKEN in .env", capabilities=("open", "projects", "issues", "mrs")),
    AppEntry("vscode", "Visual Studio Code", "Produttività e Sviluppo", "vscode://", capabilities=("open", "local_desktop")),
    AppEntry("docker", "Docker", "Produttività e Sviluppo", "", capabilities=("local_cli",)),
    AppEntry("notion", "Notion", "Produttività e Sviluppo", "https://www.notion.so", plugin="notion_control", auth_hint="NOTION_API_KEY in .env", capabilities=("open", "search", "query", "create_page")),
    AppEntry("trello", "Trello", "Produttività e Sviluppo", "https://trello.com", plugin="trello_control", auth_hint="TRELLO_API_KEY + TOKEN in .env", capabilities=("open", "boards", "cards", "create_card")),
    AppEntry("asana", "Asana", "Produttività e Sviluppo", "https://app.asana.com", capabilities=("open",)),
    AppEntry("clickup", "ClickUp", "Produttività e Sviluppo", "https://app.clickup.com", capabilities=("open",)),
    AppEntry("jira", "Jira", "Produttività e Sviluppo", "https://www.atlassian.com/software/jira", plugin="jira_control", auth_hint="JIRA_URL + EMAIL + TOKEN in .env", capabilities=("open", "projects", "jql", "create_issue")),
    AppEntry("figma", "Figma", "Produttività e Sviluppo", "https://www.figma.com", capabilities=("open",)),
    AppEntry("canva", "Canva", "Produttività e Sviluppo", "https://www.canva.com", capabilities=("open",)),
    AppEntry("obsidian", "Obsidian", "Produttività e Sviluppo", "obsidian://", plugin="obsidian_brain", capabilities=("open", "notes", "vault")),
    AppEntry("dropbox", "Dropbox", "Produttività e Sviluppo", "https://www.dropbox.com", capabilities=("open",)),

    # Shopping e Servizi
    AppEntry("amazon", "Amazon", "Shopping e Servizi", "https://www.amazon.it", capabilities=("open",)),
    AppEntry("ebay", "eBay", "Shopping e Servizi", "https://www.ebay.it", plugin="social_media_hub", auth_hint="EBAY_ACCESS_TOKEN in .env", capabilities=("open", "search")),
    AppEntry("paypal", "PayPal", "Shopping e Servizi", "https://www.paypal.com", auth_hint="Solo apertura — pagamenti bloccati senza conferma", capabilities=("open",)),
    AppEntry("booking", "Booking", "Shopping e Servizi", "https://www.booking.com", capabilities=("open",)),
    AppEntry("airbnb", "Airbnb", "Shopping e Servizi", "https://www.airbnb.it", capabilities=("open",)),
    AppEntry("uber", "Uber", "Shopping e Servizi", "https://www.uber.com", capabilities=("open",)),
    AppEntry("trainline", "Trainline", "Shopping e Servizi", "https://www.thetrainline.com", capabilities=("open",)),
    AppEntry("deliveroo", "Deliveroo", "Shopping e Servizi", "https://deliveroo.it", capabilities=("open",)),
    AppEntry("glovo", "Glovo", "Shopping e Servizi", "https://glovoapp.com", capabilities=("open",)),
    AppEntry("just_eat", "Just Eat", "Shopping e Servizi", "https://www.justeat.it", capabilities=("open",)),

    # AI e Ricerca
    AppEntry("gemini", "Google Gemini", "AI e Ricerca", "https://gemini.google.com", capabilities=("api_core",)),
    AppEntry("openai", "OpenAI", "AI e Ricerca", "https://platform.openai.com", auth_hint="API Key in Providers", capabilities=("provider_supported",)),
    AppEntry("claude", "Anthropic Claude", "AI e Ricerca", "https://claude.ai", auth_hint="API Key in Providers", capabilities=("provider_supported",)),
    AppEntry("perplexity", "Perplexity", "AI e Ricerca", "https://www.perplexity.ai", capabilities=("open",)),
    AppEntry("groq", "Groq", "AI e Ricerca", "https://console.groq.com", auth_hint="API Key in Providers", capabilities=("provider_supported",)),
    AppEntry("deepseek", "DeepSeek", "AI e Ricerca", "https://platform.deepseek.com", auth_hint="API Key in Providers", capabilities=("provider_supported",)),
    AppEntry("huggingface", "Hugging Face", "AI e Ricerca", "https://huggingface.co", capabilities=("open",)),
    AppEntry("elevenlabs", "ElevenLabs", "AI e Ricerca", "https://elevenlabs.io", auth_hint="API Key in Providers", capabilities=("tts_provider",)),
    AppEntry("whisper", "Whisper", "AI e Ricerca", "", auth_hint="pip install faster-whisper", capabilities=("stt_provider",)),
    AppEntry("ollama", "Ollama", "AI e Ricerca", "http://localhost:11434", auth_hint="Local server", capabilities=("provider_supported",)),
)

_BY_ID = {e.id: e for e in CATALOG}


def list_apps(plugin_registry=None) -> list[dict[str, Any]]:
    from core import integrations_env
    cfg = config_manager.load_api_keys()
    pc = cfg.get("plugin_config") if isinstance(cfg.get("plugin_config"), dict) else {}
    providers = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else {}
    creds = providers.get("creds") if isinstance(providers.get("creds"), dict) else {}
    loaded = set(plugin_registry._plugins.keys()) if plugin_registry is not None else set()
    gmail_oauth = (config_manager.CONFIG_DIR / "gmail_oauth_client.json").exists()

    env_req = {
        "twitch": ("TWITCH_CLIENT_ID", "TWITCH_ACCESS_TOKEN"),
        "x": ("X_BEARER_TOKEN",),
        "reddit": (),
        "ebay": ("EBAY_ACCESS_TOKEN",),
        "google_drive": ("GOOGLE_DRIVE_ACCESS_TOKEN",),
        "outlook": ("MS_GRAPH_ACCESS_TOKEN",),
        "onedrive": ("MS_GRAPH_ACCESS_TOKEN",),
        "teams": ("MS_GRAPH_ACCESS_TOKEN",),
        "github": ("GITHUB_TOKEN",),
        "gitlab": ("GITLAB_TOKEN",),
        "notion": ("NOTION_API_KEY",),
        "trello": ("TRELLO_API_KEY", "TRELLO_TOKEN"),
        "jira": ("JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"),
        "perplexity": ("PERPLEXITY_API_KEY",),
        "huggingface": ("HUGGINGFACE_API_KEY",),
    }

    def _prov_configured(needle: str) -> bool:
        if integrations_env.has_key(f"{needle.upper()}_API_KEY") or (needle == "claude" and integrations_env.has_key("ANTHROPIC_API_KEY")):
            return True
        return any(
            needle in pid.lower() and isinstance(b, dict) and bool(b.get("api_key") or b.get("base_url"))
            for pid, b in creds.items()
        )

    out = []
    for e in CATALOG:
        if e.id == "gemini":
            status = "active_api" if cfg.get("gemini_api_key") else "needs_auth"
        elif e.id in ("openai", "claude", "groq", "deepseek", "elevenlabs", "ollama", "perplexity", "huggingface"):
            status = "active_api" if _prov_configured(e.id) else "needs_auth"
        elif e.id == "whisper":
            import importlib.util
            status = "active_local" if importlib.util.find_spec("faster_whisper") else "needs_install"
        elif e.id in env_req and e.plugin in loaded:
            reqs = env_req[e.id]
            ok = all(integrations_env.has_key(k) for k in reqs) if reqs else True
            status = "active_plugin" if ok else "needs_auth"
        elif e.id == "spotify" and e.plugin in loaded:
            ok = integrations_env.has_key("SPOTIFY_ACCESS_TOKEN") or (
                integrations_env.has_key("SPOTIFY_CLIENT_ID") and integrations_env.has_key("SPOTIFY_CLIENT_SECRET") and integrations_env.has_key("SPOTIFY_REFRESH_TOKEN")
            )
            status = "active_plugin" if ok else "needs_auth"
        elif e.id in ("gmail", "google_calendar") and e.plugin in loaded:
            status = "active_plugin" if gmail_oauth else "needs_auth"
        elif e.id == "telegram" and e.plugin in loaded:
            tcfg = pc.get("telegram") or pc.get("telegram_remote") or {}
            status = "active_plugin" if (tcfg.get("bot_token") or integrations_env.has_key("TELEGRAM_BOT_TOKEN")) else "needs_auth"
        elif e.id == "docker":
            status = "local_control" if shutil.which("docker") else "unavailable"
        elif e.plugin and e.plugin in loaded:
            status = "active_plugin"
        elif e.url:
            status = "launcher_only"
        else:
            status = "unavailable"

        out.append({
            "id": e.id,
            "name": e.name,
            "category": e.category,
            "url": e.url,
            "plugin": e.plugin,
            "status": status,
            "auth_hint": e.auth_hint,
            "capabilities": list(e.capabilities),
        })
    return out


def launch_app(app_id: str) -> dict[str, Any]:
    entry = _BY_ID.get(str(app_id or "").strip().lower())
    if entry is None:
        return {"ok": False, "error": f"Unknown app '{app_id}'"}
    if not entry.url:
        return {"ok": False, "error": f"'{entry.name}' has no launch URL configured."}
    if not entry.url.startswith(("https://", "http://", "vscode://", "obsidian://")):
        return {"ok": False, "error": "Unsupported URL scheme."}
    try:
        opened = webbrowser.open(entry.url)
        audit_event("app_launched", entry.id, actor="user", extra={"url": entry.url})
        return {"ok": bool(opened), "app": entry.name, "url": entry.url}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
