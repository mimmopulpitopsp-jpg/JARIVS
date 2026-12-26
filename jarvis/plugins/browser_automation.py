"""Automazione browser (Playwright) con allowlist di domini. Un thread dedicato possiede il browser."""
import queue, threading, urllib.parse
from jarvis.plugin_base import BasePlugin, tool, PluginError


class _Worker:
    def __init__(self, headless):
        self.q, self.headless, self.page = queue.Queue(), headless, None
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        pw = br = None
        while True:
            fn, box, ev = self.q.get()
            try:
                if fn is None:
                    if br: br.close()
                    if pw: pw.stop()
                    pw = br = self.page = None; box["r"] = True
                else:
                    if self.page is None:
                        from playwright.sync_api import sync_playwright
                        pw = sync_playwright().start(); br = pw.chromium.launch(headless=self.headless); self.page = br.new_page()
                    box["r"] = fn(self.page)
            except Exception as e:
                box["e"] = e
            ev.set()

    def run(self, fn, timeout=60):
        box, ev = {}, threading.Event(); self.q.put((fn, box, ev))
        if not ev.wait(timeout): raise TimeoutError("browser: timeout")
        if "e" in box: raise box["e"]
        return box["r"]


class Plugin(BasePlugin):
    name = "browser_automation"; category = "computer"; version = "1.0.0"
    description = "Navigazione e interazione con pagine web (solo domini autorizzati)"
    permissions = ["browser.read", "browser.interact"]
    dependencies = {"python": [("playwright", "playwright")], "plugins": []}
    docs = "pip install playwright && playwright install chromium. Imposta [browser_automation].allowed_domains. Click e compilazione richiedono conferma."
    _w = None

    def _worker(self):
        if not self._w: self._w = _Worker(bool(self.cfg.get("browser_automation", "headless", True)))
        return self._w

    def _check(self, url):
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        ok = any(host == d or host.endswith("." + d) for d in self.cfg.get("browser_automation", "allowed_domains", []))
        if not ok: raise PluginError(f"dominio non autorizzato: {host or url}. Aggiungilo a [browser_automation].allowed_domains")

    def _guard_after(self, page):
        try: self._check(page.url)
        except PluginError:
            page.goto("about:blank"); raise

    @tool("Apre una pagina e ne restituisce il testo", {"url": {"type": "string"}}, ["url"], permission="browser.read", external=True)
    def open_page(self, url):
        self._check(url)
        def f(p): p.goto(url, timeout=30000); self._guard_after(p); return p.inner_text("body")[:8000]
        return self._worker().run(f)

    @tool("Testo di un elemento della pagina corrente", {"selector": {"type": "string"}}, ["selector"], permission="browser.read", external=True)
    def get_text(self, selector):
        return self._worker().run(lambda p: p.inner_text(selector, timeout=10000)[:8000])

    @tool("Clicca un elemento", {"selector": {"type": "string"}}, ["selector"], permission="browser.interact", sensitive=True)
    def click(self, selector):
        def f(p): p.click(selector, timeout=10000); self._guard_after(p); return p.url
        return {"url": self._worker().run(f)}

    @tool("Compila un campo", {"selector": {"type": "string"}, "text": {"type": "string"}}, ["selector", "text"], permission="browser.interact", sensitive=True)
    def fill(self, selector, text):
        self._worker().run(lambda p: p.fill(selector, text, timeout=10000)); return {"filled": selector}

    @tool("Screenshot della pagina corrente (salvato in data/screenshots)", permission="browser.read")
    def screenshot(self):
        out = self.cfg.data_dir / "screenshots"; out.mkdir(exist_ok=True)
        import time; f = out / f"web_{int(time.time())}.png"
        self._worker().run(lambda p: p.screenshot(path=str(f))); return {"file": str(f)}

    @tool("Chiude il browser", permission="browser.read")
    def close(self):
        if self._w: self._w.run(None); return {"closed": True}
        return {"closed": False}

    def on_disable(self):
        if self._w:
            try: self._w.run(None, 10)
            except Exception: pass
