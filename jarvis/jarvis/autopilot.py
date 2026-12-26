"""Autopilot Engine: workflow multi-step, retry, timeout, trigger, esecuzione in background, interruzione."""
from __future__ import annotations
import json, re, threading, time, uuid
from pathlib import Path

TPL = re.compile(r"\{\{\s*([\w\.]+)\s*\}\}")


def _lookup(path: str, scope: dict):
    cur = scope
    for part in path.split("."):
        cur = cur[part] if isinstance(cur, dict) else getattr(cur, part)
    return cur


def render(obj, scope, lenient=False):
    """lenient=True (prompt AI): i riferimenti a passaggi falliti diventano '(non disponibile)'.
    Per gli argomenti dei tool resta severo: un riferimento mancante e' un errore, non un valore inventato."""
    def look(path):
        try:
            return _lookup(path, scope)
        except (KeyError, AttributeError, TypeError):
            if lenient:
                return "(non disponibile)"
            raise
    if isinstance(obj, str):
        m = TPL.fullmatch(obj.strip())
        if m:
            return look(m.group(1))
        return TPL.sub(lambda m: str(look(m.group(1))), obj)
    if isinstance(obj, dict):
        return {k: render(v, scope, lenient) for k, v in obj.items()}
    if isinstance(obj, list):
        return [render(v, scope, lenient) for v in obj]
    return obj


class Run:
    def __init__(self, name):
        self.id, self.name = uuid.uuid4().hex[:8], name
        self.status, self.steps, self.started = "running", [], time.time()
        self.cancel = threading.Event()
        self.results: dict = {}

    def to_dict(self):
        return {"id": self.id, "name": self.name, "status": self.status, "steps": self.steps,
                "started": self.started, "results": self.results}


class Autopilot:
    def __init__(self, ctx, manager, brain=None):
        self.ctx, self.manager, self.brain = ctx, manager, brain
        self.dir = ctx.config.data_dir / "workflows"; self.dir.mkdir(exist_ok=True)
        self.runs: dict[str, Run] = {}
        self._stop = threading.Event()
        self._last: dict[str, float] = {}

    # ---- definizioni -----------------------------------------------------
    def list_workflows(self) -> list[dict]:
        return [json.loads(f.read_text("utf-8")) for f in sorted(self.dir.glob("*.json"))]

    def save_workflow(self, wf: dict):
        if not wf.get("name") or not wf.get("steps"):
            raise ValueError("workflow senza name/steps")
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,60}", wf["name"]):
            raise ValueError("nome workflow non valido (solo lettere, numeri, _ e -)")
        (self.dir / f"{wf['name']}.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False), "utf-8")

    def delete_workflow(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,60}", name):
            raise ValueError("nome workflow non valido")
        f = self.dir / f"{name}.json"
        if not f.exists():
            raise KeyError(f"workflow inesistente: {name}")
        f.unlink()

    def get(self, name):
        f = self.dir / f"{name}.json"
        if not f.exists():
            raise KeyError(f"workflow inesistente: {name}")
        return json.loads(f.read_text("utf-8"))

    # ---- esecuzione ------------------------------------------------------
    def run(self, name: str, inputs: dict | None = None, background: bool = True, origin: str = "autopilot") -> Run:
        wf = self.get(name)
        run = Run(name); self.runs[run.id] = run
        t = threading.Thread(target=self._execute, args=(wf, run, inputs or {}, origin), daemon=True)
        t.start()
        if not background:
            t.join()
        return run

    def _call_step(self, step, scope, origin):
        if "ai" in step:
            if not self.brain:
                raise RuntimeError("brain non disponibile")
            return self.brain.ask(render(step["ai"], scope, lenient=True), session=f"wf-{scope['run']['id']}", use_tools=step.get("tools", False))
        plugin, _, tool = step["tool"].partition(".")
        return self.manager.call(plugin, tool, render(step.get("args", {}), scope), origin=origin)

    def _execute(self, wf, run, inputs, origin):
        scope = {"input": inputs, "steps": run.results, "run": {"id": run.id}}
        sec = self.ctx.security
        sec.audit("autopilot", f"{wf['name']}:start", {"run": run.id}, origin)
        try:
            for step in wf["steps"]:
                if run.cancel.is_set():
                    run.status = "cancelled"; break
                sid = step.get("id") or f"s{len(run.steps)+1}"
                rec = {"id": sid, "status": "running", "attempts": 0}; run.steps.append(rec)
                ok = False
                for attempt in range(1 + int(step.get("retries", 0))):
                    rec["attempts"] = attempt + 1
                    box: dict = {}
                    def work():
                        try: box["r"] = self._call_step(step, scope, origin)
                        except Exception as e: box["e"] = e
                    th = threading.Thread(target=work, daemon=True); th.start()
                    th.join(float(step.get("timeout", 60)))
                    if th.is_alive():
                        rec["error"] = "timeout"
                    elif "e" in box:
                        rec["error"] = str(box["e"])
                    else:
                        run.results[sid] = {"result": box["r"]}
                        if isinstance(box["r"], dict) and box["r"].get("status") == "confirmation_required":
                            rec["status"] = "awaiting_confirmation"; run.status = "awaiting_confirmation"
                            ok = True; break
                        rec.pop("error", None); rec["status"] = "ok"; ok = True; break
                    time.sleep(min(2 ** attempt, 5))
                if run.status == "awaiting_confirmation":
                    break
                if not ok:
                    rec["status"] = "failed"
                    if step.get("on_error", "stop") == "stop":
                        run.status = "failed"; break
            else:
                run.status = "completed" if run.status == "running" else run.status
            if run.status == "running":
                run.status = "completed"
        except Exception as e:
            run.status = "failed"; run.steps.append({"id": "engine", "status": "failed", "error": str(e)})
        sec.audit("autopilot", f"{wf['name']}:{run.status}", {"run": run.id}, origin, ok=run.status in ("completed", "awaiting_confirmation"))

    def cancel(self, run_id):
        r = self.runs.get(run_id)
        if r: r.cancel.set()
        return bool(r)

    # ---- trigger a intervallo --------------------------------------------
    def start_scheduler(self, tick: float = 5.0):
        def loop():
            while not self._stop.wait(tick):
                now = time.time()
                for wf in self.list_workflows():
                    tr = wf.get("trigger", {})
                    if tr.get("type") == "interval" and wf.get("enabled", True):
                        if now - self._last.get(wf["name"], now if wf["name"] not in self._last else 0) >= float(tr["seconds"]):
                            self._last[wf["name"]] = now
                            self.run(wf["name"], origin="trigger")
                        self._last.setdefault(wf["name"], now)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._stop.set()


DEFAULT_WORKFLOWS = [{
    "name": "organizza_domani",
    "description": "Calendario + attivita' in sospeso -> piano di domani con conflitti",
    "trigger": {"type": "manual"},
    "steps": [
        {"id": "eventi", "tool": "google_calendar.list_events", "args": {"days_ahead": 2}, "retries": 1, "on_error": "continue"},
        {"id": "attivita", "tool": "tasks.list_tasks", "args": {"status": "open"}},
        {"id": "piano", "ai": "Prepara il piano di lavoro per domani. Eventi (potrebbero mancare se il calendario non e' configurato): {{steps.eventi}}. Attivita' aperte: {{steps.attivita}}. Evidenzia conflitti e priorita', presenta un elenco orario.", "timeout": 90}
    ]}]


def install_defaults(ap: Autopilot):
    for wf in DEFAULT_WORKFLOWS:
        if not (ap.dir / f"{wf['name']}.json").exists():
            ap.save_workflow(wf)
