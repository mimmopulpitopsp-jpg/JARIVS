"""Shared Gmail OAuth and API transport for JARVIS Gmail plugins."""

from __future__ import annotations

import base64
import json
from email.mime.text import MIMEText
from pathlib import Path

NS = "gmail_control"
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
TOKEN_KEY = "gmail_oauth_token"
ROOT = Path(__file__).resolve().parent.parent


def credentials_path() -> Path:
    from memory.config_manager import get_plugin_setting

    configured = get_plugin_setting(
        NS, "credentials_path", "config/gmail_oauth_client.json"
    )
    path = Path(str(configured)).expanduser()
    return path if path.is_absolute() else ROOT / path


def authorize() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_file = credentials_path()
    if not client_file.is_file():
        raise FileNotFoundError(
            f"OAuth client file not found: {client_file}. Download a Google "
            "OAuth Desktop app client JSON and configure its path in plugin settings."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    credentials = flow.run_local_server(
        port=0, open_browser=True, access_type="offline", prompt="consent"
    )
    save_token(credentials)


def save_token(credentials) -> None:
    from core import secretstore
    from memory.config_manager import save_plugin_config

    token = credentials.to_json()
    protected = secretstore.protect(token, TOKEN_KEY)
    if protected == token:
        raise RuntimeError("Secure token storage is unavailable on this computer")
    save_plugin_config(NS, {TOKEN_KEY: protected})


def load_credentials():
    from core import secretstore
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from memory.config_manager import get_plugin_setting

    stored = get_plugin_setting(NS, TOKEN_KEY, "")
    token = secretstore.reveal(stored, TOKEN_KEY) if stored else ""
    if not token:
        raise RuntimeError("Gmail is not connected; run the authorize action first")
    credentials = Credentials.from_authorized_user_info(json.loads(token), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        save_token(credentials)
    if not credentials.valid:
        raise RuntimeError("Gmail authorization expired; run authorize again")
    return credentials


def build_service():
    from googleapiclient.discovery import build

    return build("gmail", "v1", credentials=load_credentials(), cache_discovery=False)


def search(query: str, max_results: int) -> str:
    service = build_service()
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


def _message(to: str, subject: str, body: str) -> dict:
    if not to or "@" not in to:
        raise ValueError("A valid recipient email address is required.")
    if not subject:
        raise ValueError("A subject is required.")
    if not body:
        raise ValueError("The email body is required.")
    mime = MIMEText(body, "plain", "utf-8")
    mime["To"] = to
    mime["Subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode("ascii")
    return {"raw": raw}


def send(to: str, subject: str, body: str) -> str:
    service = build_service()
    created = service.users().messages().send(
        userId="me", body=_message(to, subject, body)
    ).execute()
    return f"Gmail sent to {to}. Message ID: {created.get('id', '(unknown)')}."


def draft(to: str, subject: str, body: str) -> str:
    service = build_service()
    created = service.users().drafts().create(
        userId="me", body={"message": _message(to, subject, body)}
    ).execute()
    draft_id = created.get("id", "(unknown)")
    return f"Gmail draft saved for {to}. Draft ID: {draft_id}."
