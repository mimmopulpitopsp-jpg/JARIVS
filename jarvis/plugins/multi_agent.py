"""Sistema multi-agente: ruoli specializzati con strumenti limitati, esecuzione parallela e sintesi."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from jarvis.plugin_base import BasePlugin, tool, PluginError

ROLES = {
    "ricercatore": ("Sei un ricercatore: cerca, verifica e riporta fatti con le fonti.", ["web_research", "documents"]),
    "pianificatore": ("Sei un pianificatore: organizza tempi, priorita' e conflitti usando attivita' e calendario.", ["tasks", "google_calendar"]),
    "programmatore": ("Sei un programmatore senior: analizza il codice e proponi soluzioni concrete (mai applicarle).", ["code_assistant"]),
    "revisore": ("Sei un revisore critico: individua errori, lacune e rischi nel lavoro prodotto.", []),
}


class Plugin(BasePlugin):
    name = "multi_agent"; category = "ai"; version = "1.0.0"
    description = "Team di agenti specializzati (ricercatore, pianificatore, programmatore, revisore)"
    permissions = ["agents.run"]
    apis = {"anthropic": ["api_key"]}
    docs = ("Ogni agente puo' usare solo i plugin del suo ruolo; gli agenti NON possono richiamare multi_agent (niente ricorsione) "
            "e restano soggetti a permessi e conferme come JARVIS.")

    def _run_role(self, role, task, session):
        prompt, plugins = ROLES[role]
        return self.ctx.brain.ask(task, session=session, system_extra=f"\nRUOLO: {prompt}\n", plugins=plugins)

    @tool("Affida un compito a un singolo agente", {"role": {"type": "string", "enum": list(ROLES)}, "task": {"type": "string"}}, ["role", "task"], permission="agents.run")
    def delegate(self, role, task):
        if role not in ROLES: raise PluginError(f"ruolo sconosciuto: {role}")
        return self._run_role(role, task, f"agent-{role}-{uuid.uuid4().hex[:6]}")

    @tool("Un team lavora in parallelo sullo stesso obiettivo; poi JARVIS sintetizza", {"goal": {"type": "string"}, "roles": {"type": "array", "items": {"type": "string"}}}, ["goal"], permission="agents.run")
    def team_run(self, goal, roles=None):
        roles = roles or ["ricercatore", "pianificatore", "revisore"]
        bad = [r for r in roles if r not in ROLES]
        if bad: raise PluginError(f"ruoli sconosciuti: {bad}")
        tag = uuid.uuid4().hex[:6]
        with ThreadPoolExecutor(max_workers=len(roles)) as ex:
            futs = {r: ex.submit(self._run_role, r, goal, f"agent-{r}-{tag}") for r in roles}
            outs = {}
            for r, f in futs.items():
                try: outs[r] = f.result(timeout=180)
                except Exception as e: outs[r] = f"(agente fallito: {e})"
        report = "\n\n".join(f"### {r}\n{t}" for r, t in outs.items())
        final = self.ctx.brain.ask(f"Obiettivo: {goal}\n\nContributi del team:\n{report}\n\nSintetizza una risposta unica, segnalando eventuali contraddizioni e agenti falliti.",
                                   session=f"agent-synth-{tag}", use_tools=False)
        return {"sintesi": final, "contributi": outs}
