"""Controllo di finestre, tastiera e mouse (Windows consigliato). Ogni azione di input richiede conferma."""
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "window_control"; category = "computer"; version = "1.0.0"
    description = "Elenco/gestione finestre, digitazione, scorciatoie e click"
    permissions = ["windows.read", "windows.control", "input.control"]
    dependencies = {"python": [("pyautogui", "pyautogui"), ("pygetwindow", "PyGetWindow")], "plugins": []}
    docs = "FAILSAFE attivo: porta il mouse in un angolo dello schermo per interrompere tutto. Richiede una sessione grafica."

    def _gw(self):
        try: import pygetwindow as gw; return gw
        except Exception as e: raise PluginError(f"pygetwindow non utilizzabile qui: {e}")

    def _pg(self):
        try:
            import pyautogui; pyautogui.FAILSAFE = True; pyautogui.PAUSE = 0.1; return pyautogui
        except Exception as e: raise PluginError(f"pyautogui non utilizzabile qui (serve un desktop): {e}")

    @tool("Elenca le finestre aperte", permission="windows.read", external=True)
    def list_windows(self):
        return "\n".join(t for t in self._gw().getAllTitles() if t.strip()) or "nessuna finestra"

    def _find(self, title):
        w = self._gw().getWindowsWithTitle(title)
        if not w: raise PluginError(f"nessuna finestra con titolo '{title}'")
        return w[0]

    @tool("Porta una finestra in primo piano", {"title": {"type": "string"}}, ["title"], permission="windows.control")
    def focus_window(self, title):
        w = self._find(title)
        if w.isMinimized: w.restore()
        w.activate(); return {"focused": w.title}

    @tool("Minimizza/massimizza/ripristina/chiude una finestra", {"title": {"type": "string"}, "action": {"type": "string", "enum": ["minimize", "maximize", "restore", "close"]}},
          ["title", "action"], permission="windows.control", sensitive=True)
    def set_window_state(self, title, action):
        if action not in ("minimize", "maximize", "restore", "close"): raise PluginError("azione non valida")
        getattr(self._find(title), action)(); return {"done": action, "window": title}

    @tool("Digita testo nella finestra attiva", {"text": {"type": "string"}}, ["text"], permission="input.control", sensitive=True)
    def type_text(self, text):
        self._pg().write(text, interval=0.02); return {"typed": len(text)}

    @tool("Premi una scorciatoia (es. ['ctrl','s'])", {"keys": {"type": "array", "items": {"type": "string"}}}, ["keys"], permission="input.control", sensitive=True)
    def press_keys(self, keys):
        self._pg().hotkey(*keys); return {"pressed": keys}

    @tool("Click alle coordinate dello schermo", {"x": {"type": "integer"}, "y": {"type": "integer"}}, ["x", "y"], permission="input.control", sensitive=True)
    def click_at(self, x, y):
        self._pg().click(x, y); return {"clicked": [x, y]}
