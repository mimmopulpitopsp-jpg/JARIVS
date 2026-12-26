"""Controllo del computer con confinamento rigoroso: cartelle, app e script in allowlist."""
import os, shutil, subprocess, sys, webbrowser
from pathlib import Path
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "computer_control"; category = "computer"; version = "1.0.0"
    description = "File, cartelle, app, browser, screenshot e script controllati"
    permissions = ["files.read", "files.write", "apps.launch", "scripts.run", "screen.capture"]
    dependencies = {"python": [], "plugins": []}
    docs = "Accesso solo alle cartelle in [computer_control].allowed_roots e agli script in allowed_scripts."

    def _roots(self):
        return [Path(r).expanduser().resolve() for r in self.cfg.get("computer_control", "allowed_roots", [])]

    def _safe(self, p: str) -> Path:
        path = Path(p).expanduser().resolve()
        if not any(path == r or r in path.parents for r in self._roots()):
            raise PluginError(f"percorso fuori dalle cartelle autorizzate: {path}")
        return path

    @tool("Elenca una cartella", {"path": {"type": "string"}}, ["path"], permission="files.read", external=True)
    def list_dir(self, path):
        return "\n".join(f"{'[D]' if e.is_dir() else '[F]'} {e.name}" for e in sorted(self._safe(path).iterdir()))

    @tool("Legge un file di testo (max 100 KB)", {"path": {"type": "string"}}, ["path"], permission="files.read", external=True)
    def read_file(self, path):
        return self._safe(path).read_text("utf-8", "replace")[:100_000]

    @tool("Scrive un file (sovrascrive)", {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"], permission="files.write", sensitive=True)
    def write_file(self, path, content):
        p = self._safe(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, "utf-8"); return {"written": str(p)}

    @tool("Crea una cartella", {"path": {"type": "string"}}, ["path"], permission="files.write")
    def make_dir(self, path):
        p = self._safe(path); p.mkdir(parents=True, exist_ok=True); return {"created": str(p)}

    @tool("Sposta o rinomina un file/cartella", {"src": {"type": "string"}, "dst": {"type": "string"}}, ["src", "dst"], permission="files.write", sensitive=True)
    def move(self, src, dst):
        return {"moved": shutil.move(str(self._safe(src)), str(self._safe(dst)))}

    @tool("Elimina un file o cartella", {"path": {"type": "string"}}, ["path"], permission="files.write", sensitive=True)
    def delete(self, path):
        p = self._safe(path)
        shutil.rmtree(p) if p.is_dir() else p.unlink(); return {"deleted": str(p)}

    @tool("Apre un'applicazione dalla lista autorizzata", {"app": {"type": "string"}}, ["app"], permission="apps.launch", sensitive=True)
    def open_app(self, app):
        apps = self.cfg.get("computer_control", "apps", {})
        if app not in apps:
            raise PluginError(f"app non in allowlist: {app}. Disponibili: {list(apps)}")
        if sys.platform == "win32":
            subprocess.Popen(["cmd", "/c", "start", "", apps[app]])
        else:
            subprocess.Popen([apps[app]])
        return {"opened": app}

    @tool("Chiude un'app dalla lista autorizzata", {"app": {"type": "string"}}, ["app"], permission="apps.launch", sensitive=True)
    def close_app(self, app):
        apps = self.cfg.get("computer_control", "apps", {})
        if app not in apps:
            raise PluginError(f"app non in allowlist: {app}")
        exe = Path(apps[app]).name
        cmd = ["taskkill", "/IM", exe if exe.endswith(".exe") else exe + ".exe", "/F"] if sys.platform == "win32" else ["pkill", "-x", exe]
        r = subprocess.run(cmd, capture_output=True, text=True); return {"returncode": r.returncode}

    @tool("Apre un URL http/https nel browser", {"url": {"type": "string"}}, ["url"], permission="apps.launch")
    def open_url(self, url):
        if not url.startswith(("http://", "https://")):
            raise PluginError("solo http/https")
        webbrowser.open(url); return {"opened": url}

    @tool("Esegue uno script dalla lista autorizzata", {"name": {"type": "string"}, "args": {"type": "array", "items": {"type": "string"}}}, ["name"], permission="scripts.run", sensitive=True)
    def run_script(self, name, args=None):
        if name not in self.cfg.get("computer_control", "allowed_scripts", []):
            raise PluginError(f"script non in allowlist: {name}")
        path = Path(self.cfg.get("computer_control", "scripts_dir", "scripts")).expanduser() / name
        cmd = [sys.executable, str(path)] if path.suffix == ".py" else [str(path)]
        r = subprocess.run(cmd + list(args or []), capture_output=True, text=True, timeout=60)
        return {"returncode": r.returncode, "stdout": r.stdout[-3000:], "stderr": r.stderr[-1000:]}

    @tool("Cattura uno screenshot e lo salva in data/screenshots", permission="screen.capture", sensitive=True)
    def screenshot(self):
        try:
            import mss, mss.tools
        except ImportError:
            raise PluginError("installa 'mss' (pip install mss)")
        out = self.cfg.data_dir / "screenshots"; out.mkdir(exist_ok=True)
        import time; f = out / f"shot_{int(time.time())}.png"
        with mss.mss() as s:
            img = s.grab(s.monitors[0]); mss.tools.to_png(img.rgb, img.size, output=str(f))
        return {"file": str(f)}
