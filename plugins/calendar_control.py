"""Google Calendar access using the user's own Google OAuth desktop client."""

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLUGIN = {
    "name": "calendar_control",
    "description": (
        "Connects to Google Calendar with the user's Google OAuth Desktop app "
        "client. Use action='authorize' once, 'list' to show upcoming events, "
        "or 'create' to prepare an event for confirmation before it is added."
    ),
    "behavior": "NON_BLOCKING",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'authorize', 'list', or 'create'.",
            },
            "max_results": {
                "type": "INTEGER",
                "description": "For 'list', maximum events to show, from 1 to 15.",
            },
            "summary": {
                "type": "STRING",
                "description": "For 'create', the event title.",
            },
            "start": {
                "type": "STRING",
                "description": "For 'create', start datetime in ISO 8601 with timezone offset.",
            },
            "end": {
                "type": "STRING",
                "description": "For 'create', end datetime in ISO 8601 with timezone offset.",
            },
            "description": {
                "type": "STRING",
                "description": "Optional event details.",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "calendar_control",
    "title": "Google Calendar access",
    "fields": [{
        "key": "credentials_path",
        "label": "Google OAuth desktop client JSON path",
        "type": "text",
        "default": "config/gmail_oauth_client.json",
        "placeholder": "config/gmail_oauth_client.json",
    }],
}

_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
_TOKEN_KEY = "google_calendar_oauth_token"
_ROOT = Path(__file__).resolve().parent.parent
_background_lock = threading.Lock()


def _credentials_path() -> Path:
    from memory.config_manager import get_plugin_setting

    configured = get_plugin_setting(
        "calendar_control", "credentials_path", "config/gmail_oauth_client.json"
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
    save_plugin_config("calendar_control", {_TOKEN_KEY: protected})


def _authorize() -> str:
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_file = _credentials_path()
    if not client_file.is_file():
        raise FileNotFoundError(
            f"OAuth client file not found: {client_file}. Add a Google OAuth "
            "Desktop app client JSON and configure this path in plugin settings."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), _SCOPES)
    credentials = flow.run_local_server(
        port=0, open_browser=True, access_type="offline", prompt="consent"
    )
    _save_token(credentials)
    return "Google Calendar is connected."


def _load_credentials():
    from core import secretstore
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from memory.config_manager import get_plugin_setting

    stored = get_plugin_setting("calendar_control", _TOKEN_KEY, "")
    token = secretstore.reveal(stored, _TOKEN_KEY) if stored else ""
    if not token:
        raise RuntimeError("Google Calendar is not connected; authorize it first")
    credentials = Credentials.from_authorized_user_info(json.loads(token), _SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        _save_token(credentials)
    if not credentials.valid:
        raise RuntimeError("Google Calendar authorization expired; authorize again")
    return credentials


def _list_events(max_results: int) -> str:
    from googleapiclient.discovery import build

    service = build(
        "calendar", "v3", credentials=_load_credentials(), cache_discovery=False
    )
    now = datetime.now(timezone.utc)
    response = service.events().list(
        calendarId="primary",
        timeMin=now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        timeMax=(now + timedelta(days=7)).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z"),
        maxResults=max_results,
        singleEvents=True,
        orderBy="startTime",
    ).execute()
    events = response.get("items", [])
    if not events:
        return "No upcoming Google Calendar events in the next 7 days."

    rows = []
    for event in events:
        start = event.get("start", {}).get("dateTime") or event.get("start", {}).get("date", "")
        rows.append(f"{start} — {event.get('summary', '(untitled event)')}")
    return "\n".join(rows)


def _parse_datetime(value: str, field: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO 8601 datetime.") from exc
    if result.tzinfo is None:
        raise ValueError(
            f"{field} must include a timezone offset, such as 2026-12-09T15:00:00+01:00."
        )
    return result


def _create_event(parameters: dict) -> str:
    summary = str(parameters.get("summary") or "").strip()
    if not summary:
        raise ValueError("An event title is required.")
    start = _parse_datetime(str(parameters.get("start") or ""), "start")
    end = _parse_datetime(str(parameters.get("end") or ""), "end")
    if end <= start:
        raise ValueError("The event end must be later than its start.")
    from googleapiclient.discovery import build

    service = build(
        "calendar", "v3", credentials=_load_credentials(), cache_discovery=False
    )
    event = {
        "summary": summary,
        "description": str(parameters.get("description") or "").strip(),
        "start": {"dateTime": start.isoformat(timespec="seconds")},
        "end": {"dateTime": end.isoformat(timespec="seconds")},
    }
    created = service.events().insert(calendarId="primary", body=event).execute()
    result = (
        f"Created Google Calendar event: {created.get('summary', event['summary'])}. "
        f"Starts at {start.isoformat(timespec='minutes')}."
    )
    if created.get("htmlLink"):
        result += f"\n{created['htmlLink']}"
    return result


def _show_result(player, result: str) -> None:
    if player is None:
        return
    try:
        player.show_content("GOOGLE CALENDAR", result)
        if result.startswith((
            "Google Calendar request failed:", "Could not start", "It failed:"
        )):
            player.write_log("ERR: Google Calendar request failed.")
            player.request_say(
                "Tell the user in one short sentence what went wrong with Google "
                "Calendar, without claiming the action succeeded: " + result
            )
        else:
            player.write_log("JARVIS: Google Calendar request completed.")
    except Exception as exc:
        print(f"[calendar_control] Could not display Calendar result: {exc}")


def _report_created(player, result: str) -> None:
    _show_result(player, result)
    if not result.startswith((
        "Google Calendar request failed:", "Could not start", "It failed:"
    )):
        try:
            player.request_say(
                "Tell the user briefly, in their own language, that the confirmed "
                "Google Calendar event was created: " + result
            )
        except Exception as exc:
            print(f"[calendar_control] Could not announce created event: {exc}")


def _run_background(parameters: dict, player) -> str:
    if not _background_lock.acquire(blocking=False):
        return "A Google Calendar request is already in progress."

    def worker() -> None:
        try:
            action = parameters["action"]
            result = _authorize() if action == "authorize" else _list_events(
                parameters["max_results"]
            )
        except Exception as exc:
            result = f"Google Calendar request failed: {exc}"
        finally:
            _background_lock.release()
        _show_result(player, result)

    try:
        threading.Thread(
            target=worker, daemon=True, name="calendar-request"
        ).start()
    except Exception as exc:
        _background_lock.release()
        return f"Could not start the Google Calendar request: {exc}"

    if parameters["action"] == "authorize":
        return "Starting Google Calendar authorization in your browser."
    return "Checking upcoming Google Calendar events."


def run(parameters: dict, player=None, session_memory=None) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action not in {"authorize", "list", "create"}:
        return "Choose 'authorize', 'list', or 'create' for Google Calendar."
    max_results = 5
    if action == "list":
        requested_max = parameters.get("max_results")
        try:
            max_results = 5 if requested_max is None else int(requested_max)
        except (TypeError, ValueError):
            return "max_results must be a whole number from 1 to 15."
        if not 1 <= max_results <= 15:
            return "max_results must be from 1 to 15."
    if action == "create":
        if player is None:
            return "A desktop confirmation is required before creating a Calendar event."
        from core import confirm

        if confirm.pending_title():
            return "Another confirmation is already waiting; answer it before creating an event."

        summary = str(parameters.get("summary") or "").strip()
        if not summary:
            return "An event title is required."
        try:
            start = _parse_datetime(str(parameters.get("start") or ""), "start")
            end = _parse_datetime(str(parameters.get("end") or ""), "end")
            if end <= start:
                return "The event end must be later than its start."
        except ValueError as exc:
            return str(exc)

        detail = (
            f"{summary}\n{start.isoformat(timespec='minutes')} – "
            f"{end.isoformat(timespec='minutes')}\n"
            f"{str(parameters.get('description') or '')[:120]}"
        )
        return confirm.request(
            key="calendar_create",
            title=f"Create Calendar event: {summary}",
            detail=detail,
            run=lambda: _create_event(parameters),
            report=lambda result: _report_created(player, str(result)),
        )

    if player is None:
        try:
            if action == "authorize":
                return _authorize()
            return _list_events(max_results)
        except Exception as exc:
            return f"Google Calendar request failed: {exc}"

    return _run_background({"action": action, "max_results": max_results}, player)
