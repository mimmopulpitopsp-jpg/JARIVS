from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "translation"; category = "ai"; version = "1.0.0"
    description = "Traduzione AI (usa il modello configurato)"
    permissions = ["ai.use"]
    apis = {"anthropic": ["api_key"]}

    @tool("Traduce un testo nella lingua indicata", {"text": {"type": "string"}, "target": {"type": "string", "description": "es. inglese"}}, ["text", "target"], permission="ai.use")
    def translate(self, text, target):
        return self.ctx.brain.llm.complete("Traduci fedelmente. Rispondi solo con la traduzione.",
                [{"role": "user", "content": f"Lingua di destinazione: {target}\n\n{text}"}], [])["content"][0]["text"]
