"""Gmail search, drafts, and confirmed sending using Google OAuth."""

import threading

from core import confirm
from plugins import _gmail_core as gmail

PLUGIN = {
    "name": "gmail_control",
    "description": (
        "Checks Gmail connection status, searches mail, creates drafts, or sends "
        "email after visible HUD confirmation. Use action='authorize' once to "
        "connect, 'search' with a Gmail query, 'draft' to save a draft, or "
        "'send' with to, subject, and body. Sending is never performed silently."
    ),
    "behavior": "NON_BLOCKING",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'status', 'authorize', 'search', 'draft', or 'send'.",
            },
            "query": {
                "type": "STRING",
                "description": "Optional Gmail search query; empty means newer_than:7d.",
            },
            "max_results": {
                "type": "INTEGER",
                "description": "Maximum messages to show, from 1 to 10 (default 5).",
            },
            "to": {
                "type": "STRING",
                "description": "Recipient email address(es) for draft or send.",
            },
            "subject": {
                "type": "STRING",
                "description": "Email subject for draft or send.",
            },
            "body": {
                "type": "STRING",
                "description": "Plain-text email body for draft or send.",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "gmail_control",
    "title": "Gmail access",
    "fields": [{
        "key": "credentials_path",
        "label": "Google OAuth desktop client JSON path",
        "type": "text",
        "default": "config/gmail_oauth_client.json",
        "placeholder": "config/gmail_oauth_client.json",
    }],
}
_background_lock = threading.Lock()


def _status() -> str:
    client_file = gmail.credentials_path()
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
        gmail.load_credentials()
    except Exception as exc:
        return f"Gmail is not ready: {exc}"
    return "Gmail is connected with read/search/draft/send access."


def _send_with_confirmation(parameters: dict, player) -> str:
    to = str(parameters.get("to") or "").strip()
    subject = str(parameters.get("subject") or "").strip()
    body = str(parameters.get("body") or "").strip()
    if "@" not in to:
        return "A valid recipient email address is required."
    if not subject:
        return "A subject is required."
    if not body:
        return "The email body is required."
    if confirm.pending_title():
        return "Another confirmation is already waiting on the JARVIS HUD."

    def report(result: str) -> None:
        _show_result(player, result)

    return confirm.request(
        key="gmail_control_send",
        title=f"Send Gmail to {to}",
        detail=f"To: {to}\nSubject: {subject}\n\n{body[:2000]}",
        run=lambda: gmail.send(to, subject, body),
        report=report,
    )


def _execute(parameters: dict) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action == "status":
        return _status()
    if action == "authorize":
        gmail.authorize()
        return "Gmail is connected with read/search/draft/send access."
    if action == "search":
        query = str(parameters.get("query") or "").strip()
        requested_max = parameters.get("max_results")
        try:
            max_results = 5 if requested_max is None else int(requested_max)
        except (TypeError, ValueError):
            return "max_results must be a whole number from 1 to 10."
        if not 1 <= max_results <= 10:
            return "max_results must be from 1 to 10."
        return gmail.search(query, max_results)
    if action == "draft":
        return gmail.draft(
            str(parameters.get("to") or "").strip(),
            str(parameters.get("subject") or "").strip(),
            str(parameters.get("body") or "").strip(),
        )
    return "Choose 'authorize', 'search', 'draft', or 'send' for Gmail."


def _show_result(player, result: str) -> None:
    if player is None:
        return
    try:
        player.show_content("GMAIL", result)
        player.write_log("JARVIS: Gmail request completed.")
    except Exception as exc:
        print(f"[gmail_control] Could not display Gmail result: {exc}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action not in ("status", "authorize", "search", "draft", "send"):
        return "Choose 'status', 'authorize', 'search', 'draft', or 'send' for Gmail."
    if action == "send" and player is None:
        return "Gmail sending requires the JARVIS HUD for confirmation."
    if player is None:
        try:
            return _execute(parameters)
        except Exception as exc:
            return f"Gmail request failed: {exc}"

    if not _background_lock.acquire(blocking=False):
        return "A Gmail request is already in progress."

    def worker() -> None:
        try:
            if action == "send":
                result = _send_with_confirmation(parameters, player)
            else:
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
    if action == "search":
        return "Searching Gmail. I'll show the results in the JARVIS panel."
    if action == "draft":
        return "Saving the Gmail draft."
    return "Preparing the Gmail message for confirmation."
