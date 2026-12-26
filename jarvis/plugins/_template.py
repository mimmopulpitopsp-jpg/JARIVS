"""TEMPLATE plugin. Copia questo file (senza "_") e adattalo. Usalo anche per integrare il tuo plugin domotica:
espone una classe `Plugin(BasePlugin)` e i metodi decorati con @tool diventano strumenti di JARVIS.
Il file va in plugins/ oppure: PluginManager.install_plugin("percorso/domotica.py")."""
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "esempio"
    description = "Plugin di esempio"
    category = "altro"
    version = "1.0.0"
    permissions = ["esempio.read"]
    dependencies = {"python": [], "plugins": []}
    apis = {}   # es. {"home_assistant": ["base_url", "long_lived_token"]}

    @tool("Restituisce ciao", {"nome": {"type": "string"}}, ["nome"], permission="esempio.read")
    def saluta(self, nome: str):
        return f"Ciao {nome}"
