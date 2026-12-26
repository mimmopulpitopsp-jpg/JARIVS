from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "memory_manager"; category = "ai"; version = "1.0.0"
    description = "Memoria a lungo termine: fatti e preferenze dell'utente"
    permissions = ["memory.read", "memory.write"]

    @tool("Ricorda un fatto o una preferenza", {"key": {"type": "string"}, "value": {"type": "string"}, "kind": {"type": "string", "enum": ["fact", "preference"]}},
          ["key", "value"], permission="memory.write")
    def remember(self, key, value, kind="fact"):
        self.ctx.memory.remember(key, value, kind); return {"saved": key}

    @tool("Cerca nella memoria", {"query": {"type": "string"}}, ["query"], permission="memory.read")
    def recall(self, query):
        return self.ctx.memory.search(query)

    @tool("Dimentica un elemento", {"key": {"type": "string"}}, ["key"], permission="memory.write", sensitive=True)
    def forget(self, key):
        return {"deleted": self.ctx.memory.forget(key)}
