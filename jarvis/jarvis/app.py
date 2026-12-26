"""Bootstrap: costruisce Config, Security, Memory, PluginManager, Brain, Autopilot."""
from __future__ import annotations
from .config import Config
from .security import Security
from .memory import Memory
from .plugin_base import Context
from .plugin_manager import PluginManager
from .brain import Brain
from .autopilot import Autopilot, install_defaults


class Jarvis:
    def __init__(self, config: Config | None = None, plugins_dir=None, llm=None):
        self.config = config or Config()
        self.security = Security(self.config.data_dir, self.config.secrets())
        self.memory = Memory(self.config.data_dir)
        self.ctx = Context(self.config, self.security, self.memory)
        self.manager = PluginManager(self.ctx, *( [plugins_dir] if plugins_dir else [] ))
        self.manager.discover()
        self.brain = Brain(self.ctx, self.manager, llm=llm)
        self.autopilot = Autopilot(self.ctx, self.manager, self.brain)
        install_defaults(self.autopilot)
