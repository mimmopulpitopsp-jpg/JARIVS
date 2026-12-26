"""Plugin Manager: scoperta, attivazione, permessi, esecuzione controllata, comunicazione."""
from __future__ import annotations
import importlib.util, json, shutil, subprocess, sys, threading, time, traceback
from pathlib import Path
from .plugin_base import BasePlugin, Context, ToolSpec, PluginError
from .security import wrap_untrusted

PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


class PluginManager:
    def __init__(self, ctx: Context, plugins_dir: Path = PLUGINS_DIR):
        self.ctx, self.dir = ctx, Path(plugins_dir)
        ctx.manager = self
        self.plugins: dict[str, BasePlugin] = {}
        self.errors: dict[str, str] = {}
        self.state_file = ctx.config.data_dir / "plugins_state.json"
        self.state: dict = json.loads(self.state_file.read_text("utf-8")) if self.state_file.exists() else {}
        self.subs: dict[str, list] = {}
        self._tools: dict[str, tuple[BasePlugin, ToolSpec]] = {}

    # ---- scoperta / registrazione automatica ----------------------------
    def discover(self):
        self.plugins.clear(); self.errors.clear()
        for f in sorted(self.dir.glob("*.py")):
            if f.name.startswith("_"):
                continue
            self._load_file(f)
        self._rebuild_tools()
        return list(self.plugins)

    def _load_file(self, f: Path):
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{f.stem}", f)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            cls = getattr(mod, "Plugin")
            inst = cls(self.ctx)
            self.plugins[inst.name] = inst
        except Exception as e:  # plugin rotto: non blocca gli altri
            self.errors[f.stem] = f"{type(e).__name__}: {e}"
            self.ctx.security.audit("plugin_manager", "load_failed", {"file": f.name, "error": str(e)}, ok=False)

    def _rebuild_tools(self):
        self._tools = {}
        for p in self.plugins.values():
            if self.is_enabled(p.name):
                for t in p.tools():
                    self._tools[f"{p.name}__{t.name}"] = (p, t)

    def _save_state(self):
        self.state_file.write_text(json.dumps(self.state, indent=2), "utf-8")

    def is_enabled(self, name: str) -> bool:
        return bool(self.state.get(name, {}).get("enabled"))

    # ---- ciclo di vita -----------------------------------------------------
    def enable(self, name: str, grant: bool = True) -> dict:
        p = self.plugins.get(name)
        if not p:
            raise PluginError(f"plugin sconosciuto: {name}")
        h = p.health()
        if h["missing_python"] or h["missing_plugins"]:
            raise PluginError(f"dipendenze mancanti: {h}. Usa install_dependencies('{name}')")
        if grant:
            self.ctx.security.grant(name, p.permissions)
        self.state[name] = {"enabled": True, "version": p.version}
        self._save_state(); p.on_enable(); self._rebuild_tools()
        self.ctx.security.audit(name, "enable")
        return {"enabled": True, "missing_keys": h["missing_keys"]}

    def disable(self, name: str):
        p = self.plugins[name]
        self.state.setdefault(name, {})["enabled"] = False
        self._save_state(); p.on_disable(); self._rebuild_tools()
        self.ctx.security.audit(name, "disable")

    def install_dependencies(self, name: str) -> str:
        pk = [pkg for mod, pkg in self.plugins[name].dependencies.get("python", [])
              if importlib.util.find_spec(mod) is None]
        if not pk:
            return "nessuna dipendenza da installare"
        r = subprocess.run([sys.executable, "-m", "pip", "install", *pk], capture_output=True, text=True, timeout=300)
        self.ctx.security.audit(name, "install_dependencies", {"pkgs": pk, "rc": r.returncode})
        return r.stdout[-500:] + r.stderr[-500:]

    def install_plugin(self, src: str) -> str:
        """Installa un plugin da file .py (es. il tuo plugin domotica)."""
        s = Path(src)
        if not s.is_file() or s.suffix != ".py":
            raise PluginError("indica un file .py che definisce la classe Plugin")
        dst = self.dir / s.name
        shutil.copy(s, dst)
        self._load_file(dst); self._rebuild_tools()
        self.ctx.security.audit("plugin_manager", "install", {"file": s.name})
        return f"installato {s.name}"

    def update(self, name: str):
        """Ricarica il codice del plugin dal disco."""
        for f in self.dir.glob("*.py"):
            before = set(self.plugins)
            self._load_file(f)
        self._rebuild_tools()

    # ---- stato ----------------------------------------------------------------
    def status(self) -> list[dict]:
        out = []
        for n, p in self.plugins.items():
            out.append({**p.manifest(), "enabled": self.is_enabled(n), "health": p.health(),
                        "tools": [t.name for t in p.tools()],
                        "permissions_granted": {k: v for k, v in self.ctx.security.permissions().get(n, {}).items()}})
        for n, e in self.errors.items():
            out.append({"name": n, "enabled": False, "error": e, "health": {"ok": False}})
        return out

    def tool_schemas(self) -> list[dict]:
        return [t.schema(p.name) for p, t in self._tools.values()]

    # ---- esecuzione controllata ----------------------------------------------
    def call(self, plugin: str, tool_name: str, args: dict, origin: str = "user", confirmed: bool = False):
        key = f"{plugin}__{tool_name}"
        sec = self.ctx.security
        if key not in self._tools:
            raise PluginError(f"strumento non disponibile (plugin spento?): {key}")
        p, t = self._tools[key]
        if not sec.allowed(p.name, t.permission):
            sec.audit(p.name, f"{t.name}:denied", {"permission": t.permission}, origin, ok=False)
            raise PluginError(f"permesso negato: {t.permission}")
        # conferma dinamica: non si applica ai click diretti dell'utente dalla dashboard
        dynamic = origin != "dashboard" and p.needs_confirmation(t.name, args)
        if (t.sensitive or dynamic) and not confirmed:
            cid = sec.request_confirmation(p.name, t.name, args, origin)
            return {"status": "confirmation_required", "id": cid,
                    "message": f"Operazione sensibile {key}: serve l'approvazione dell'utente (id {cid})."}
        missing = self.ctx.config.missing(p.apis) if t.needs_api else []
        if missing:
            raise PluginError(f"configurazione mancante in config/apis.toml: {', '.join(missing)}")
        try:
            res = t.func(**args)
            sec.audit(p.name, t.name, {"args": args}, origin)
        except Exception as e:
            sec.audit(p.name, t.name, {"args": args, "error": str(e)}, origin, ok=False)
            raise
        if t.external:
            return wrap_untrusted(res if isinstance(res, str) else json.dumps(res, ensure_ascii=False, default=str), f"{p.name}.{t.name}")
        return res

    def approve(self, cid: str):
        req = self.ctx.security.pending.pop(cid, None)
        if not req:
            raise PluginError("richiesta inesistente o gia' gestita")
        self.ctx.security.audit(req["plugin"], f"{req['tool']}:approved", {"id": cid}, "user")
        return self.call(req["plugin"], req["tool"], req["args"], origin="user", confirmed=True)

    def deny(self, cid: str):
        req = self.ctx.security.pending.pop(cid, None)
        if req:
            self.ctx.security.audit(req["plugin"], f"{req['tool']}:denied_by_user", {"id": cid}, "user")
        return {"denied": bool(req)}

    # ---- bus eventi tra plugin -------------------------------------------------
    def subscribe(self, event: str, fn):
        self.subs.setdefault(event, []).append(fn)

    def publish(self, event: str, payload: dict):
        for fn in self.subs.get(event, []):
            try:
                fn(payload)
            except Exception:
                self.ctx.security.audit("bus", event, {"error": traceback.format_exc()[-300:]}, ok=False)
