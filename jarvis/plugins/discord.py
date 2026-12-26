from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "discord"; category = "comunicazione"; version = "1.0.0"
    description = "Invio messaggi in un canale Discord tramite webhook"
    permissions = ["discord.send"]
    apis = {"discord": ["webhook_url"]}

    @tool("Invia un messaggio nel canale Discord", {"text": {"type": "string"}}, ["text"], permission="discord.send", sensitive=True)
    def send_message(self, text):
        request("POST", self.cfg.get("discord", "webhook_url"), json_body={"content": text[:1900], "username": "JARVIS (AI)"}, raw=True)
        return {"sent": True}
