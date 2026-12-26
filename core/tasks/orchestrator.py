"""Development, diagnostic and external jobs. Only a human can authorize installation."""
from __future__ import annotations

from pathlib import Path
import re
import time

from core.tasks import connectors, upgrades
from core.tasks.engine import TaskEngine
from core.tasks.store import read_json, write_json
from core.development import build, index, providers, release

ROOT = Path(__file__).resolve().parents[2]


class Stopped(Exception):
    pass


class AgentOrchestrator(TaskEngine):
    def __init__(self, *args, project=ROOT, **kwargs):
        self.project = Path(project).resolve()
        self._audit_check = 0
        super().__init__(*args, **kwargs)

    def audit_schedule(self, enabled=None):
        """Only the human dashboard can opt in. Never schedule an edit or a model call."""
        with self._lock:
            path = self.store.root / "diagnostics.json"
            if enabled is not None:
                if type(enabled) is not bool:
                    raise ValueError("Selezione della diagnosi non valida.")
                write_json(path, {"daily": enabled, "next": self._clock() + 86400 if enabled else 0})
                self._audit_check = 0
            return read_json(path, {"daily": False, "next": 0})

    def _dispatch(self):
        with self._lock:
            now = self._clock()
            if now >= self._audit_check:
                self._audit_check = now + 60
                schedule = self.audit_schedule()
                if schedule.get("daily") is True and now >= schedule["next"]:
                    if not any(t["agent"] == "audit" and t["status"] in ("queued", "running", "scheduled")
                               for t in self.store.activity()):
                        self.start("Diagnosi giornaliera di JARVIS", "audit", origin="schedule", deliver="silent")
                    self.audit_schedule(True)
        super()._dispatch()

    def _agent_name(self, requested, profile):
        return requested if requested in ("hermes", "codex", "development", "audit") else profile.name

    def start(self, task, agent="general", **kwargs):
        if agent == "skyvern":
            raise ValueError("Agente desktop disattivato. Per le attività desktop usa OpenSkydive.")
        if agent == "general" and not kwargs.get("files"):
            agent = connectors.development_intent(task) or agent
        if agent not in ("auto", "hermes", "codex", "development", "audit"):
            return super().start(task, agent, **kwargs)
        if kwargs.get("files"):
            raise ValueError("Gli agenti esterni non ricevono allegati.")
        automatic = agent == "auto"
        agent = connectors.route(task, agent)
        if agent in ("development", "codex", "audit"):
            if not isinstance(task, str) or not 1 <= len(task.strip()) <= 4000:
                raise ValueError("Obiettivo non valido o troppo lungo.")
            if index.sensitive(task):
                raise ValueError("Rimuovi le credenziali dalla richiesta.")
        if automatic and agent == "codex" and not re.search(r"\bcodex\b", task, re.I):
            agent = "development"
        target = ""
        if agent == "audit":
            kwargs["extra"] = dict(connector="audit", endpoint="", target="")
            return super().start(task, agent, **kwargs)
        if agent == "codex":
            match = re.search(r"(?<![\w./\\:])(?:\w+[/\\])*\w+\.py\b", task)
            if match:
                target = match.group().replace("\\", "/")
                upgrades.source(self.project, target)
        if agent == "development" or (agent == "codex" and not target):
            spec = providers.configured(task, agent == "codex")
            kwargs["extra"] = dict(connector="development", endpoint=providers.label(spec), coding=spec,
                                   model=providers.label(spec), target="", force_codex=agent == "codex")
            kwargs["minutes"] = min(15, int(kwargs.get("minutes") or 10))
            kwargs["rounds"] = 12
            return super().start(task, "development", **kwargs)
        kwargs["minutes"] = min(10, int(kwargs.get("minutes") or 3))
        kwargs["rounds"] = max(1, min(30, int(kwargs.get("rounds") or 12)))
        kwargs["extra"] = dict(connector=agent, endpoint=connectors.endpoint(agent), target=target)
        return super().start(task, agent, **kwargs)

    def activity(self):
        return self.store.activity()

    def receive(self, body):
        package = body["package"]
        if (not isinstance(package, dict) or not isinstance(package.get("changes"), list)
                or not 1 <= len(package["changes"]) <= 12 or index.sensitive(str(body.get("task", "")))
                or not body.get("reviewed") or release.fingerprint(package) != body["reviewed"]):
            raise ValueError("Pacchetto Cloud cambiato.")
        with self._lock:
            for existing in self.store.all():
                if existing.get("transfer") == body["reviewed"]:
                    return existing["id"]
            spec = dict(adapter="cloud", model=str(body["model"])[:100])
            task = super().start(str(body["task"])[:4000], "development", origin="cloud", deliver="silent",
                                 minutes=5, rounds=12, extra=dict(connector="development", endpoint="Cloud",
                                 coding=spec, target="", authorized=True, transfer=body["reviewed"]))
            write_json(self.store.workdir(task["id"]) / "cloud.json", package)
            return task["id"]

    def steer(self, tid, note):
        if (self.get(tid) or {}).get("connector"):
            # A change in scope must be reviewed again.
            return False
        return super().steer(tid, note)

    def _recover(self):
        for t in self.store.all():
            if t.get("version") and t["status"] in ("applying", "done") and not t.get("restored"):
                manifest = release.home(self.project) / "versions" / t["id"] / "manifest.json"
                rec = read_json(manifest, {})
                if rec.get("version") == t["version"] and rec.get("status") == "restored":
                    self.store.update(t["id"], status="done", restored=True, health="restored",
                                      result="Ripristino esterno rilevato.")
                    self._refresh_index()
                    continue
                if t["status"] == "applying" and rec.get("version") == t["version"] and rec.get("status") == "installed":
                    self.store.update(t["id"], status="done", health="pending", result="Installazione rilevata su disco.")
                    self._refresh_index()
                    continue
            if t.get("connector") and t["status"] in ("running", "applying"):
                self._finish(t["id"], "failed", error="Interruzione. Verifica l'esito prima di riprovare.")
        super()._recover()

    def startup_check(self, registry):
        """A loaded UI, session and registry are stronger evidence than compile alone."""
        for task in self.store.all():
            if task.get("health") != "pending" or task["status"] != "done" or task.get("restored"):
                continue
            folder = release.home(self.project) / "versions" / task["id"]
            rec = read_json(folder / "manifest.json", {})
            if rec.get("status") == "restored":
                self.store.update(task["id"], restored=True, health="restored")
                continue
            plugins = {p["file"] for p in registry.list_for_ui() if p["valid"]}
            failures = []
            for entry in rec.get("files", []):
                name = entry["path"]
                try:
                    actual = release.checksum(release.read(release.target(self.project, name)))
                except (OSError, ValueError):
                    actual = None
                if actual != entry["digest"]:
                    failures.append(name + " cambiato")
                elif name.startswith("plugins/") and not name.startswith("plugins/_") and Path(name).name not in plugins:
                    failures.append(name + " non caricato")
            if rec.get("status") != "installed" or rec.get("version") != task["version"] or not rec.get("files"):
                failures.append("manifest assente o incoerente")
            msg = ("Controlli all'avvio · " + ", ".join(failures) if failures else
                   "Avvio verificato · UI, sessione e caricamento plugin.")
            self.store.update(task["id"], health="warning" if failures else "ready",
                              result=task["result"] + "\n" + msg)
            self._event(task["id"], "state", msg)
            if failures:
                self._notify("failed", task["id"], msg)

    def _proposal(self, tid):
        return self.store.workdir(tid) / "proposal.json"

    def preview(self, tid):
        t = self.get(tid)
        if t and t["status"] == "review":
            proposal = read_json(self._proposal(tid), None)
            if proposal and release.fingerprint(proposal) == t.get("reviewed"):
                return proposal

    def rollback(self, tid, version):
        with self._lock:
            t = self.get(tid)
            if not t or t["status"] != "done" or not version or t.get("version") != version or t.get("restored"):
                raise ValueError("Ripristino non disponibile.")
            build.control(self.project, "rollback", tid)
            self.store.update(tid, restored=True, health="restored", result="Versione precedente ripristinata. Riavvia JARVIS.")
            self._event(tid, "state", "Ripristino verificato")
            self._refresh_index()

    def cancel(self, tid, finish=False):
        with self._lock:
            t = self.get(tid)
            if t and t.get("connector") and t["status"] in ("approval", "review"):
                self.decide(tid, False)
                return True
            return super().cancel(tid, finish)

    def _refresh_index(self):
        try:
            release.save(release.home(self.project) / "index.json", index.outline(index.scan(self.project)))
        except Exception as exc:
            self._log(f"Indice da rigenerare · {exc}")

    def decide(self, tid, accept, shown=None):
        """Only explicit decisions from the desktop or authenticated dashboard. Never an AI tool."""
        with self._lock:
            t = self.get(tid)
            if not t or t["status"] not in ("approval", "review"):
                raise ValueError("Richiesta non più in attesa.")
            if not accept:
                self._proposal(tid).unlink(missing_ok=True)
                self._finish(tid, "cancelled")
                return
            if t["status"] == "approval":
                self.store.update(tid, status="queued", authorized=True)
                self._event(tid, "state", "Esecuzione autorizzata")
                self._wake.set()
                return
            if not shown or shown != self.preview(tid):
                raise ValueError("Anteprima cambiata. Riapri la richiesta.")
            self.store.update(tid, status="applying")
        try:
            if not t["endpoint"]:
                # Exercise the identical write path on a disposable copy.
                raw = upgrades.source(self.project, shown["name"]).read_bytes()
                folder = self.store.workdir(tid).resolve() / "demo"
                copy = folder / shown["name"]
                copy.parent.mkdir(parents=True, exist_ok=True)
                with copy.open("xb") as handle:
                    handle.write(raw)
                upgrades.apply(folder, shown, folder / "backup")
                self._complete(tid, f"DEMO · Modifica verificata su una copia. Sorgente invariato.\n{copy}")
                return
            build.control(self.project, "install", tid, shown, t["reviewed"])
        except Exception as exc:
            self._finish(tid, "failed", error=str(exc))
            raise
        base = release.home(self.project)
        backup = base / "versions" / tid
        if t["target"]:
            # Retain the old single-file backup location for existing installations.
            try:
                legacy = self.project / ".jarvis_backup" / tid / (Path(t["target"]).name + ".bak")
                if legacy.resolve() == legacy:
                    release.write(legacy, (backup / t["target"]).read_bytes())
            except OSError as exc:
                self._log(str(exc))
        self._refresh_index()
        self.store.update(tid, health="pending")
        self._complete(tid, f"Versione {t['version'][:12]} installata e verificata su disco. Riavvia JARVIS.\n"
                       f"{shown['reason']}\nBackup · {backup}\nRipristino · python -I \"{base / 'recovery.py'}\" rollback {tid}")

    def _run(self, tid):
        task = self.get(tid)
        if not task.get("connector"):
            return super()._run(tid)
        agent = task["connector"]
        if agent == "skyvern":
            return self._finish(
                tid, "failed",
                error="Agente desktop disattivato. Per le attività desktop usa OpenSkydive.",
            )
        flags = self._flags[tid]
        if flags["cancel"] or flags["finish"]:
            return self._finish(tid, "cancelled")
        if task["endpoint"] and not task.get("authorized"):
            with self._lock:
                if flags["cancel"] or flags["finish"] or flags["halt"]:
                    return self._finish(tid, "cancelled")
                self.store.update(tid, status="approval")
            self._event(tid, "state", "In attesa di autorizzazione locale")
            self._notify("approval", tid, "")
            return
        started = time.monotonic()
        limit = task["budget"]
        self.store.update(tid, status="running", started=self._clock(), authorized=False)
        self._notify("started", tid, "")
        rounds = 0

        def remaining():
            if flags["cancel"] or flags["finish"] or flags["halt"]:
                raise Stopped()
            left = limit["minutes"] * 60 - (time.monotonic() - started)
            if left <= 0:
                raise TimeoutError("Tempo esaurito. Verifica eventuali azioni esterne.")
            return left

        def step(label):
            nonlocal rounds
            remaining()
            if rounds >= limit["rounds"]:
                raise TimeoutError("Limite di passaggi raggiunto.")
            rounds += 1
            self._account(tid, time.monotonic() - started, rounds)
            self._event(tid, "progress", label)

        try:
            step("Osservazione · verifica configurazione")
            if agent == "audit":
                from core.diagnostics import system_metrics
                files = index.scan(self.project)
                step("Analisi di moduli, test, dipendenze e registro errori")
                sample = system_metrics()
                self.store.update(tid, sample={k: sample[k] for k in ("rss_mb", "process_started", "cpu_percent",
                                  "ram_percent") if k in sample})
                result = index.audit(files, index.outline(files), getattr(self, "registry", None), self.list(50),
                                     metrics=sample, goal=task["task"] if task["origin"] != "schedule" else "")
                remaining()
                return self._complete(tid, result)
            package = None
            if task.get("transfer"):
                package = read_json(self.store.workdir(tid) / "cloud.json", None)
                if not package or release.fingerprint(package) != task["transfer"]:
                    raise ValueError("Pacchetto Cloud mancante o cambiato.")
            elif agent == "development":
                if providers.configured(task["task"], task["force_codex"]) != task["coding"]:
                    raise ValueError("Provider cambiato. Crea una nuova attività.")
            elif connectors.endpoint(agent) != task["endpoint"]:
                raise ValueError("Configurazione cambiata. Crea una nuova attività.")
            step("Analisi · " + agent.title())
            if agent in ("development", "codex"):
                patch = None
                if agent == "codex":
                    step("Codex · preparazione proposta")
                    patch = upgrades.propose(self.project, task["target"], task["task"],
                                             not task["endpoint"], remaining)
                    task["coding"] = dict(adapter="codex", model="predefinito CLI")
                if task["endpoint"]:
                    patch = build.prepare(self.project, task, step, remaining,
                                          lambda **kw: self.store.update(tid, **kw), patch, package)
                step("Verifica · confronto pronto")
                write_json(self._proposal(tid), patch)
                with self._lock:
                    remaining()
                    self.store.update(tid, status="review", reviewed=release.fingerprint(patch),
                                      summary=patch["reason"][:1500])
                self._notify("review", tid, "")
            else:
                step("Piano · analizza e sintetizza")
                result = connectors.execute(task, step, remaining)
                if not isinstance(result, str) or not result.strip():
                    raise ValueError("Risposta vuota.")
                step("Verifica · risposta finale" if task["endpoint"] else "Prova locale completata")
                self._complete(tid, result[:40_000])
        except Stopped:
            self._finish(tid, "cancelled")
        finally:
            self._account(tid, time.monotonic() - started, rounds)
