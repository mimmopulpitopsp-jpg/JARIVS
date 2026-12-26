import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jarvis.config import Config
from jarvis.app import Jarvis


class FakeLLM:
    """LLM finto per testare il ciclo di tool-use senza rete."""
    def __init__(self, script): self.script, self.calls = list(script), []
    def complete(self, system, messages, tools):
        self.calls.append((system, messages, tools)); return self.script.pop(0)


def make_jarvis(cfg: dict | None = None, llm=None):
    tmp = tempfile.mkdtemp(); os.environ["JARVIS_DATA"] = tmp
    cfg = cfg if cfg is not None else {"computer_control": {"allowed_roots": [tmp]}}
    cfg.setdefault("anthropic", {"api_key": "test-key-000000"})
    c = Config(data=cfg)
    return Jarvis(c, llm=llm), tmp
