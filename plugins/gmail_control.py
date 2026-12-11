"""Read-only Gmail search using the user's own Google OAuth desktop client."""

import json
import threading
from pathlib import Path

PLUGIN = {
    "name": "gmail_control",
    "description": (
        "Checks Gmail connection status, authorizes read-only Gmail access, then searches recent messages and "
        "shows sender, subject, date, and preview. Use action='authorize' once "
        "to connect, then 'search' with a Gmail search query such as "
        "'from:alice@example.com is:unread'. This plugin cannot send, modify, "
        "archive, or delete messages. Use action='status' to diagnose setup."
    ),
    "behavior": "NON_BLOCKING",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'status', 'authorize', or 'search'.",
            },
            "query": {
                "type": "STRING",
                "description": "Optional Gmail search query; empty means newer_than:7d.",
            },
            "max_results": {
                "type": "INTEGER",
                "description": "Maximum messages to show, from 1 to 10 (default 5).",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "gmail_control",
    "title": "Gmail read-only access",
    "fields": [{
        "key": "credentials_path",
        "label": "Google OAuth desktop client JSON path",
        "type": "text",
        "default": "config/gmail_oauth_client.json",
        "placeholder": "config/gmail_oauth_client.json",
    }],
}

_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
_TOKEN_KEY = "gmail_oauth_token"
_ROOT = Path(__file__).resolve().parent.parent
_background_lock = threading.Lock()


def _credentials_path() -> Path:
    from memory.config_manager import get_plugin_setting

    configured = get_plugin_setting(
        "gmail_control", "credentials_path", "config/gmail_oauth_client.json"
    )
    path = Path(str(configured)).expanduser()
    return path if path.is_absolute() else _ROOT / path


def _save_token(credentials) -> None:
    from core import secretstore
    from memory.config_manager import save_plugin_config

    token = credentials.to_json()
    protected = secretstore.protect(token, _TOKEN_KEY)
    if protected == token:
        raise RuntimeError("secure token storage is unavailable on this computer")
    save_plugin_config("gmail_control", {_TOKEN_KEY: protected})


def _authorize():
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_file = _credentials_path()
    if not client_file.is_file():
        raise FileNotFoundError(
            f"OAuth client file not found: {client_file}. Download a Google "
            "OAuth Desktop app client JSON and configure its path in plugin settings."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), _SCOPES)
    credentials = flow.run_local_server(
        port=0, open_browser=True, access_type="offline", prompt="consent"
    )
    _save_token(credentials)


def _load_credentials():
    from core import secretstore
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from memory.config_manager import get_plugin_setting

    stored = get_plugin_setting("gmail_control", _TOKEN_KEY, "")
    token = secretstore.reveal(stored, _TOKEN_KEY) if stored else ""
    if not token:
        raise RuntimeError("Gmail is not connected; run the authorize action first")
    credentials = Credentials.from_authorized_user_info(json.loads(token), _SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        _save_token(credentials)
    if not credentials.valid:
        raise RuntimeError("Gmail authorization expired; run the authorize action again")
    return credentials


def _search(query: str, max_results: int) -> str:
    from googleapiclient.discovery import build

    service = build("gmail", "v1", credentials=_load_credentials(), cache_discovery=False)
    response = service.users().messages().list(
        userId="me", q=query or "newer_than:7d", maxResults=max_results
    ).execute()
    messages = response.get("messages", [])
    if not messages:
        return "No Gmail messages matched that search."

    rows = []
    for item in messages:
        message = service.users().messages().get(
            userId="me",
            id=item["id"],
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {
            header["name"].lower(): header["value"]
            for header in message.get("payload", {}).get("headers", [])
        }
        rows.append(
            f"From: {headers.get('from', '(unknown)')}\n"
            f"Subject: {headers.get('subject', '(no subject)')}\n"
            f"Date: {headers.get('date', '(unknown)')}\n"
            f"{message.get('snippet', '')}"
        )
    return "\n\n".join(rows)


def _status() -> str:
    client_file = _credentials_path()
    if not client_file.is_file():
        return (
            "Gmail is not configured: the Google OAuth Desktop app client JSON "
            f"was not found at {client_file}. Set its path in Gmail plugin settings."
        )
    try:
        import googleapiclient.discovery  # noqa: F401
        import google_auth_oauthlib.flow  # noqa: F401
    except ImportError as exc:
        return f"Gmail dependencies are missing: {exc}. Install the project requirements."
    try:
        _load_credentials()
    except Exception as exc:
        return f"Gmail is not ready: {exc}"
    return "Gmail is connected with read-only access."


def _execute(parameters: dict) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action == "status":
        return _status()
    if action == "authorize":
        _authorize()
        return "Gmail is connected with read-only access."
    if action != "search":
        return "Choose 'authorize' or 'search' for Gmail."

    query = str(parameters.get("query") or "").strip()
    requested_max = parameters.get("max_results")
    try:
        max_results = 5 if requested_max is None else int(requested_max)
    except (TypeError, ValueError):
        return "max_results must be a whole number from 1 to 10."
    if not 1 <= max_results <= 10:
        return "max_results must be from 1 to 10."
    return _search(query, max_results)


def _show_result(player, result: str) -> None:
    if player is None:
        return
    try:
        player.show_content("GMAIL — READ ONLY", result)
        player.write_log("JARVIS: Gmail request completed.")
    except Exception as exc:
        print(f"[gmail_control] Could not display Gmail result: {exc}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action not in ("status", "authorize", "search"):
        return "Choose 'status', 'authorize', or 'search' for Gmail."
    if player is None:
        try:
            return _execute(parameters)
        except Exception as exc:
            return f"Gmail request failed: {exc}"

    if not _background_lock.acquire(blocking=False):
        return "A Gmail request is already in progress."

    def worker() -> None:
        try:
            result = _execute(parameters)
        except Exception as exc:
            result = f"Gmail request failed: {exc}"
        finally:
            _background_lock.release()
        _show_result(player, result)

    try:
        threading.Thread(target=worker, daemon=True, name="gmail-request").start()
    except Exception as exc:
        _background_lock.release()
        return f"Could not start the Gmail request: {exc}"

    if action == "authorize":
        return "Starting Gmail authorization. Complete the Google sign-in in your browser."
    if action == "status":
        return "Checking Gmail setup and connection status."
    return "Searching Gmail. I'll show the read-only results in the JARVIS panel."
