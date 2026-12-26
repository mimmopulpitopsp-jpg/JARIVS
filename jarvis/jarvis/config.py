"""Caricamento del file unico delle API (config/apis.toml) con override da ambiente."""
from __future__ import annotations
import os, tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDERS = ("", "INSERISCI")


def _is_set(v) -> bool:
    if isinstance(v, bool):
        return True
    if isinstance(v, (list, dict)):
        return bool(v)
    return bool(v) and not str(v).upper().startswith("INSERISCI")


class Config:
    def __init__(self, path: str | Path | None = None, data: dict | None = None):
        self.path = Path(path or os.environ.get("JARVIS_CONFIG", ROOT / "config" / "apis.toml"))
        if data is not None:
            self._d = data
        elif self.path.exists():
            with open(self.path, "rb") as f:
                self._d = tomllib.load(f)
        else:
            self._d = {}
        self.data_dir = Path(os.environ.get("JARVIS_DATA", ROOT / "data"))
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def section(self, name: str) -> dict:
        return dict(self._d.get(name, {}))

    def get(self, section: str, key: str, default=None):
        env = os.environ.get(f"JARVIS_{section}_{key}".upper())
        if env is not None:
            return env
        return self._d.get(section, {}).get(key, default)

    def is_set(self, section: str, key: str) -> bool:
        return _is_set(self.get(section, key))

    def missing(self, apis: dict[str, list[str]]) -> list[str]:
        """apis = {"telegram": ["bot_token"]} -> ["telegram.bot_token", ...] se mancanti."""
        out = []
        for sec, keys in apis.items():
            for k in keys:
                if not self.is_set(sec, k):
                    out.append(f"{sec}.{k}")
        return out

    def secrets(self) -> list[str]:
        """Valori sensibili (per la redazione dei log)."""
        vals = []
        for sec, items in self._d.items():
            for k, v in items.items():
                if isinstance(v, str) and len(v) >= 6 and any(
                        s in k for s in ("key", "token", "secret", "password", "sid")):
                    vals.append(v)
        return vals
