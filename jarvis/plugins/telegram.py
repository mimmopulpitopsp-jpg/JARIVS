from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "telegram"; category = "comunicazione"; version = "1.0.0"
    description = "Integrazione Telegram tramite Bot API ufficiale"
    permissions = ["telegram.read", "telegram.send"]
    apis = {"telegram": ["bot_token"]}

    def _api(self, method, **kw):
        r = request("POST", f"https://api.telegram.org/bot{self.cfg.get('telegram','bot_token')}/{method}", json_body=kw)
        if not r.get("ok"):
            raise RuntimeError(r)
        return r["result"]

    def self_test(self):
        try:
            return True, f"bot @{self._api('getMe')['username']} raggiungibile"
        except Exception as e:
            return False, str(e)

    @tool("Invia un messaggio Telegram", {"text": {"type": "string"}, "chat_id": {"type": "string", "description": "default: default_chat_id"}}, ["text"], permission="telegram.send", sensitive=True)
    def send_message(self, text, chat_id=None):
        cid = chat_id or self.cfg.get("telegram", "default_chat_id")
        if not cid:
            raise RuntimeError("manca chat_id / telegram.default_chat_id")
        return {"message_id": self._api("sendMessage", chat_id=cid, text=text)["message_id"]}

    @tool("Legge i messaggi recenti ricevuti dal bot", {"limit": {"type": "integer"}}, permission="telegram.read", external=True)
    def get_updates(self, limit=10):
        ups = self._api("getUpdates", limit=limit, timeout=0)
        return "\n".join(f"[{u['message']['chat']['id']}] {u['message'].get('from',{}).get('first_name','?')}: {u['message'].get('text','')}" for u in ups if "message" in u) or "nessun messaggio"
