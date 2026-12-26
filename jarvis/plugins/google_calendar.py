import time, datetime as dt
from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool

API = "https://www.googleapis.com/calendar/v3"


class Plugin(BasePlugin):
    name = "google_calendar"; category = "produttivita"; version = "1.0.0"
    description = "Google Calendar: eventi, appuntamenti, conflitti"
    permissions = ["calendar.read", "calendar.write"]
    apis = {"google_calendar": ["client_id", "client_secret", "refresh_token"]}
    docs = "Serve un OAuth client (Desktop) con scope calendar e il refresh token ottenuto una volta."
    _tok = ("", 0.0)

    def _token(self):
        if time.time() < self._tok[1] - 30:
            return self._tok[0]
        g = lambda k: self.cfg.get("google_calendar", k)
        r = request("POST", "https://oauth2.googleapis.com/token", form={"client_id": g("client_id"), "client_secret": g("client_secret"),
                    "refresh_token": g("refresh_token"), "grant_type": "refresh_token"})
        self._tok = (r["access_token"], time.time() + int(r.get("expires_in", 3600))); return self._tok[0]

    def _cal(self):
        return self.cfg.get("google_calendar", "calendar_id", "primary")

    def self_test(self):
        try:
            self._token(); return True, "token OAuth valido"
        except Exception as e:
            return False, str(e)

    @tool("Elenca gli eventi dei prossimi giorni", {"days_ahead": {"type": "integer"}}, permission="calendar.read", external=True)
    def list_events(self, days_ahead=1):
        now = dt.datetime.now(dt.timezone.utc)
        r = request("GET", f"{API}/calendars/{self._cal()}/events", headers={"Authorization": f"Bearer {self._token()}"},
                    params={"timeMin": now.isoformat(), "timeMax": (now + dt.timedelta(days=days_ahead)).isoformat(),
                            "singleEvents": "true", "orderBy": "startTime", "maxResults": 50})
        ev = [f"{e['start'].get('dateTime', e['start'].get('date'))} -> {e['end'].get('dateTime', e['end'].get('date'))} | {e.get('summary','(senza titolo)')}" for e in r.get("items", [])]
        return "\n".join(ev) or "nessun evento"

    @tool("Crea un evento (date ISO 8601 con fuso, es. 2026-12-20T15:00:00+01:00)", {"summary": {"type": "string"}, "start": {"type": "string"}, "end": {"type": "string"}, "description": {"type": "string"}},
          ["summary", "start", "end"], permission="calendar.write", sensitive=True)
    def create_event(self, summary, start, end, description=""):
        r = request("POST", f"{API}/calendars/{self._cal()}/events", headers={"Authorization": f"Bearer {self._token()}"},
                    json_body={"summary": summary, "description": description, "start": {"dateTime": start}, "end": {"dateTime": end}})
        return {"id": r["id"], "link": r.get("htmlLink")}
