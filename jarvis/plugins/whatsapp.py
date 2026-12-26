from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "whatsapp"; category = "comunicazione"; version = "1.0.0"
    description = "WhatsApp Business Cloud API (Meta) - solo contatti autorizzati"
    permissions = ["whatsapp.send"]
    apis = {"whatsapp": ["access_token", "phone_number_id"]}
    dependencies = {"python": [], "plugins": ["contacts"]}
    docs = "Messaggi liberi solo entro 24h dall'ultimo messaggio del cliente; fuori finestra servono template approvati da Meta."

    @tool("Invia un messaggio WhatsApp a un contatto autorizzato in rubrica", {"contact": {"type": "string", "description": "nome o numero"}, "text": {"type": "string"}},
          ["contact", "text"], permission="whatsapp.send", sensitive=True)
    def send_text(self, contact, text):
        c = self.ctx.manager.plugins["contacts"].find(contact)
        if not c or not c["authorized"] or not c["phone"]:
            raise PluginError("contatto non in rubrica, senza telefono o non autorizzato")
        v, pid = self.cfg.get("whatsapp", "graph_version", "v20.0"), self.cfg.get("whatsapp", "phone_number_id")
        r = request("POST", f"https://graph.facebook.com/{v}/{pid}/messages",
                    headers={"Authorization": f"Bearer {self.cfg.get('whatsapp','access_token')}"},
                    json_body={"messaging_product": "whatsapp", "to": c["phone"].lstrip("+"), "type": "text", "text": {"body": text}})
        return {"sent_to": c["name"], "id": r["messages"][0]["id"]}
