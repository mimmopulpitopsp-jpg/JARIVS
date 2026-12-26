import time
from jarvis.plugin_base import BasePlugin, tool


class Plugin(BasePlugin):
    name = "context_awareness"; category = "ai"; version = "1.0.0"
    description = "Istantanea del contesto: ora, finestra attiva, scadenze imminenti, notifiche non lette"
    permissions = ["context.read"]
    docs = "Usa solo i plugin attivi e autorizzati; non osserva nulla in background."

    @tool("Restituisce il contesto attuale dell'utente", permission="context.read", external=True)
    def snapshot(self):
        m, sec, out = self.ctx.manager, self.ctx.security, {"ora": time.strftime("%A %d/%m/%Y %H:%M")}
        if m.is_enabled("tasks") and sec.allowed("tasks", "tasks.read"):
            out["scadenze_24h"] = m.plugins["tasks"].upcoming(24)
        if m.is_enabled("notifications") and sec.allowed("notifications", "notifications.read"):
            out["notifiche_non_lette"] = len(m.plugins["notifications"].list_notifications(True))
        if m.is_enabled("window_control") and sec.allowed("window_control", "windows.read"):
            try:
                w = m.plugins["window_control"]._gw().getActiveWindow(); out["finestra_attiva"] = w.title if w else None
            except Exception as e:
                out["finestra_attiva"] = f"non disponibile ({e})"
        return out
