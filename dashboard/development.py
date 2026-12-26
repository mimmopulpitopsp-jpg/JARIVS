"""Human-only dashboard commands, shared by paired devices and the authenticated bridge."""
import secrets
import threading
import time

from core import inputlock
from core.development import release
from core.tasks import desktop

TYPES = ("codex", "development", "audit")
_desktop_tickets = {}
_ticket_lock = threading.Lock()


def _connection(ticket=None):
    """Short-lived capability issued only on an explicit Connect action. No remote session."""
    with _ticket_lock:
        now = time.monotonic()
        for key in list(_desktop_tickets):
            if _desktop_tickets[key] <= now:
                del _desktop_tickets[key]
        if ticket is not None:
            return isinstance(ticket, str) and ticket in _desktop_tickets
        if len(_desktop_tickets) >= 16:
            del _desktop_tickets[next(iter(_desktop_tickets))]
        key = secrets.token_urlsafe(24)
        _desktop_tickets[key] = now + 300
        return key


FIELDS = ("id", "task", "agent", "model", "status", "changed", "tests", "error", "test_error", "plan",
          "result", "version", "restored", "health", "used", "budget", "created", "endpoint", "target", "summary")


def summary(task):
    row = {k: task[k] for k in FIELDS if k in task}
    row["progress"] = [e["text"] for e in task["events"][-6:]]
    if row["status"] == "approval":
        row["approval"] = release.fingerprint([row["id"], row["task"], row["endpoint"], task.get("coding")])
    return row


def dispatch(body, engine=None, *, service=False):
    if not isinstance(body, dict):
        raise ValueError("Richiesta non valida.")
    action = body.get("action", "list")
    if not service and inputlock.held() and action != "sky_stop":
        raise ValueError("Sblocca il PC per continuare.")
    eng = engine or desktop.ensure()
    if action == "audit_schedule" and not service and type(body.get("enabled")) is bool:
        return eng.audit_schedule(body["enabled"])
    if action == "architecture" and not service:
        from core.development.index import describe
        question = str(body.get("task") or "Componenti di JARVIS")[:500]
        return {"message": describe(eng.project, question, getattr(eng, "registry", None))}
    if action == "list":
        tasks = [summary(t) for t in reversed(eng.store.all()) if t.get("connector") in TYPES]
        result = dict(tasks=tasks, service=service)
        if not service:
            from plugins import openskydive
            result["sky"] = openskydive.public_status()
            result["schedule"] = eng.audit_schedule()
        return result
    if action == "sky_connect" and not service:
        return {"ticket": _connection()}
    if not service and action in ("sky_start", "sky_stop", "sky_pause", "sky_resume", "sky_models", "sky_benchmark"):
        from plugins import openskydive
        if action != "sky_stop" and (body.get("connected") is not True or not _connection(body.get("ticket") or "")):
            raise ValueError("Premi Collegati al PC per usare il desktop.")
        if action == "sky_benchmark":
            return {"message": openskydive.benchmark(desktop.player())}
        if action == "sky_models":
            from plugins import _sky_benchmark
            _, selected, supported = openskydive._settings()
            return {"message": openskydive.models() + "\n" + _sky_benchmark.inventory(selected, supported)}
        params = dict(action=action[4:], from_phone=True, task=body.get("task", ""), mode=body.get("mode", "act"),
                      engine=body.get("engine", "openskydive"), window=body.get("window", ""))
        return {"message": openskydive.run(params, desktop.player())}
    if action == "start":
        goal = body.get("task")
        kind = body.get("agent", "development")
        if kind not in ("development", "audit") or not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 4000:
            raise ValueError("Obiettivo non valido.")
        if sum(t.get("connector") in TYPES and t["status"] in ("queued", "approval", "running", "review")
               for t in eng.list(150)) >= 10:
            raise ValueError("Completa o rifiuta prima le attività in attesa.")
        task = eng.start(goal, kind, deliver="silent", origin="phone")
        return {"id": task["id"]}
    tid = body.get("id")
    task = eng.get(tid)
    if not task or task.get("connector") not in TYPES:
        raise ValueError("Attività di sviluppo non trovata.")
    if action == "cancel":
        if task["status"] in ("approval", "review"):
            eng.decide(tid, False)
        elif not eng.cancel(tid):
            raise ValueError("Attività non annullabile.")
    elif action == "export" and service and task["status"] == "review":
        if not body.get("reviewed") or body["reviewed"] != task.get("reviewed"):
            raise ValueError("Confronto Cloud cambiato.")
        return dict(package=eng.preview(tid), model=task["model"], task=task["task"], reviewed=task["reviewed"])
    elif action == "authorize" and task["status"] == "approval":
        if body.get("approval") != summary(task)["approval"]:
            raise ValueError("Destinazione non confermata.")
        eng.decide(tid, True)
    elif action == "preview" and task["status"] == "review":
        proposal = eng.preview(tid)
        if not proposal or not proposal.get("diff"):
            raise ValueError("Confronto non disponibile o demo locale.")
        return dict(diff=proposal["diff"], reason=proposal["reason"], risks=proposal["impact"],
                    reviewed=task["reviewed"])
    elif action == "install" and task["status"] == "review" and not service:
        if not body.get("reviewed") or body["reviewed"] != task.get("reviewed"):
            raise ValueError("Apri e conferma il confronto aggiornato.")
        eng.decide(tid, True, eng.preview(tid))
    elif action == "rollback" and not service:
        eng.rollback(tid, body.get("version"))
    else:
        raise ValueError("Azione non consentita o stato cambiato.")
    return {"ok": True}
