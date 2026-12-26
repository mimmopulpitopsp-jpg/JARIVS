"""Interfaccia standard dei plugin."""
from __future__ import annotations
import importlib.util
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolSpec:
    name: str
    description: str
    properties: dict = field(default_factory=dict)
    required: list = field(default_factory=list)
    sensitive: bool = False          # richiede conferma esplicita dell'utente
    permission: str | None = None    # permesso necessario
    external: bool = False           # restituisce contenuto non attendibile (web/email/file)
    needs_api: bool = True           # False = strumento solo locale: non richiede le chiavi del plugin
    func: Callable | None = None

    def schema(self, plugin: str) -> dict:
        return {"name": f"{plugin}__{self.name}",
                "description": self.description + (" [RICHIEDE CONFERMA UTENTE]" if self.sensitive else ""),
                "input_schema": {"type": "object", "properties": self.properties, "required": self.required}}


def tool(description: str, properties: dict | None = None, required: list | None = None,
         sensitive: bool = False, permission: str | None = None, external: bool = False, name: str | None = None,
         needs_api: bool = True):
    def deco(fn):
        fn._tool = ToolSpec(name or fn.__name__, description, properties or {}, required or [],
                            sensitive, permission, external, needs_api)
        return fn
    return deco


class PluginError(Exception):
    pass


class Context:
    """Servizi messi a disposizione di ogni plugin."""
    def __init__(self, config, security, memory, manager=None, bus=None):
        self.config, self.security, self.memory, self.manager, self.bus = config, security, memory, manager, bus
        self.brain = None  # impostato dal bootstrap

    def call(self, plugin: str, tool_name: str, args: dict | None = None, caller: str = "plugin"):
        """Comunicazione tra plugin: passa SEMPRE dal controllo permessi."""
        return self.manager.call(plugin, tool_name, args or {}, origin=f"plugin:{caller}")

    def notify(self, title: str, body: str = "", level: str = "info"):
        if self.manager and "notifications" in self.manager.plugins:
            self.manager.plugins["notifications"].push(title, body, level)


class BasePlugin:
    name = "base"
    description = ""
    category = "generale"
    version = "1.0.0"
    permissions: list[str] = []
    dependencies: dict = {"python": [], "plugins": []}   # python: [(modulo, pacchetto-pip)]
    apis: dict[str, list[str]] = {}                      # {"telegram": ["bot_token"]}
    docs = ""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.cfg = ctx.config

    def tools(self) -> list[ToolSpec]:
        out = []
        for attr in dir(self):
            fn = getattr(self, attr, None)
            spec = getattr(fn, "_tool", None)
            if spec is not None:
                s = ToolSpec(**{**spec.__dict__, "func": fn})
                out.append(s)
        return out

    def health(self) -> dict:
        """Verifica statica: dipendenze python/plugin e chiavi API mancanti."""
        missing_py = []
        for mod, pkg in self.dependencies.get("python", []):
            if importlib.util.find_spec(mod) is None:
                missing_py.append(pkg)
        missing_keys = self.cfg.missing(self.apis)
        missing_plugins = [p for p in self.dependencies.get("plugins", [])
                           if not self.ctx.manager or p not in self.ctx.manager.plugins]
        ok = not (missing_py or missing_keys or missing_plugins)
        return {"ok": ok, "missing_python": missing_py, "missing_keys": missing_keys,
                "missing_plugins": missing_plugins}

    def self_test(self) -> tuple[bool, str]:
        """Test di raggiungibilita' reale (override nei plugin con API)."""
        h = self.health()
        return h["ok"], "configurazione completa" if h["ok"] else f"manca: {h}"

    def needs_confirmation(self, tool: str, args: dict) -> bool:
        """Conferma dinamica (oltre a sensitive): es. dispositivi che l'utente ha marcato 'chiedi conferma'."""
        return False

    def on_enable(self): ...
    def on_disable(self): ...

    def manifest(self) -> dict:
        return {"name": self.name, "description": self.description, "category": self.category,
                "version": self.version, "permissions": self.permissions,
                "dependencies": self.dependencies, "apis": self.apis, "docs": self.docs}
