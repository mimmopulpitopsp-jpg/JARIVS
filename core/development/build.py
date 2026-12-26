"""Build a versioned proposal from exact source edits in a private Git repository."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys

from . import index, providers, release, sandbox

_PLAN = """Prepara un piano tecnico verificabile e individua file, test e dipendenze.
Nel JSON descrivi in plan i passi specifici per risolvere la richiesta e in read elenca i percorsi da leggere.
I file grandi sono frammenti. Leggi solo quelli necessari."""
_EDIT = """Implementa il piano. Oggetto {"summary":"risultato","risks":"impatti e limiti",
"edits":[{"path":"...","before":"blocco esatto univoco","after":"sostituzione"}]}.
Usa before vuoto esclusivamente per creare un file. Max 12 file. Niente glob.
Per il codice aggiungi un nuovo tests/test_*.py con unittest significativi
e documenta in docs/*.md. Non modificare test esistenti. Quando correggi
riparti dagli originali e restituisci tutte le modifiche, anche quelle già corrette."""


def git(work, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                             "-c", "user.name=JARVIS", "-c", "user.email=local@jarvis.invalid", *args],
                            cwd=work, capture_output=True, env=env, timeout=30,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("Git · " + result.stderr.decode(errors="replace")[:400])
    return result.stdout.decode().strip()


def snapshot(work, files):
    for name, raw in files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def edits(root, files, answer):
    result = {}
    seen = set()
    rows = answer.get("edits")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 40:
        raise ValueError("Proposta vuota o troppo estesa.")
    for row in rows:
        name, before, after = row["path"], row["before"], row["after"]
        path = release.target(root, name)
        if name not in result and name.lower() in seen:
            raise ValueError("Percorso duplicato.")
        seen.add(name.lower())
        if len(seen) > 12 or not isinstance(before, str) or not isinstance(after, str) or not after.strip():
            raise ValueError("Eliminazione o proposta non consentita.")
        if path.exists() and name not in files or name.startswith("tests/") and name in files:
            raise ValueError("File escluso o test di regressione protetto · " + name)
        raw = result.get(name, files.get(name))
        content = (raw or b"").decode("utf-8-sig").replace("\r\n", "\n")
        if index.sensitive(content) or index.sensitive(after):
            raise ValueError("Possibile segreto nel file · " + name)
        if raw is None:
            if before:
                raise ValueError("Sorgente mancante · " + name)
            text = after
        else:
            if not before or content.count(before) != 1 or before == after:
                raise ValueError("Blocco non univoco o invariato · " + name)
            text = content.replace(before, after, 1)
        if index.sensitive(text):
            raise ValueError("Possibile segreto nel risultato · " + name)
        if raw and b"\r\n" in raw:
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        data = text.encode("utf-8-sig" if raw and raw.startswith(b"\xef\xbb\xbf") else "utf-8")
        if len(data) > 600000:
            raise ValueError("File troppo grande.")
        result[name] = data
    for name, data in result.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    if sum(map(len, result.values())) > 1600000:
        raise ValueError("Proposta troppo estesa.")
    return result


def imported(files, package):
    """Reconstruct edits locally. Never rely on a remote diff, tests or file paths."""
    rows = []
    for change in package["changes"]:
        name = change["path"]
        raw = files.get(name)
        if not release.allowed(name) or release.checksum(raw) != change["original"]:
            raise ValueError(f"Base Cloud non corrispondente · {name}")
        data = base64.b64decode(change["data"], validate=True)
        if release.digest(data) != change["digest"]:
            raise ValueError("Trasferimento non valido.")
        rows.append(dict(path=name, before=(raw or b"").decode("utf-8-sig").replace("\r\n","\n"),
                         after=data.decode("utf-8-sig").replace("\r\n","\n")))
    return dict(edits=rows, summary=package["reason"], risks=package["impact"])


def prepare(root, task, step, remaining, record, single=None, package=None):
    tid = release.check_id(task["id"])
    spec = task["coding"]
    base = release.home(root)
    base.mkdir(parents=True, exist_ok=True)
    step("Indicizzazione della copia di lavoro")
    files = index.scan(root)
    info = index.outline(files)
    release.save(base / "index.json", info)
    # Keep suspect source literals out of the bundle, container and any captured test output.
    files = {path: raw for path, raw in files.items() if not index.sensitive(raw.decode("utf-8-sig"))}
    goal = task["task"]
    if index.sensitive(goal):
        raise ValueError("Rimuovi le credenziali dalla richiesta.")
    names = index.ranked(info, goal)
    rules = ["AGENTS.md"] + (["plugins/_template.py"] if "plugin" in goal.lower() else [])
    small = spec.get("provider") == "openai_compat@ollama"
    context = dict(goal=goal, files=names[:60 if small else 450],
                   dependencies={n: info[n]["dependencies"][:8] for n in names[:10] if info[n]["dependencies"]},
                   source=index.context(files, info, rules + names[:5], goal, 10000 if small else 40000))
    if package:
        plan = {"plan": "Confronto con il PC e ripetizione dei test Cloud", "read": []}
    elif single:
        if release.checksum(files.get(single["name"])) != single["original"]:
            raise ValueError("Il sorgente è cambiato durante la generazione.")
        plan = {"plan": single["reason"], "read": [single["name"]]}
    else:
        step("Piano · " + providers.label(spec))
        plan = providers.ask(spec, _PLAN, context, remaining)
    if (not isinstance(plan.get("plan"), str) or not plan["plan"].strip() or not isinstance(plan.get("read"), list)
            or any(not isinstance(n, str) for n in plan["read"]) or index.sensitive(plan["plan"])):
        raise ValueError("Il provider non ha restituito un piano.")
    record(plan=plan["plan"][:4000], model=spec.get("actual", providers.label(spec)))
    context["plan"] = plan["plan"][:4000]
    selected = [n for n in plan["read"][:12] if n in info]
    deps = [dep for n in selected for dep in info[n]["dependencies"][:3]]
    context["source"] = index.context(files, info, rules + selected + deps + names[:6],
                                      goal + " " + context["plan"], 12000 if small else 90000)
    step("Branch isolato · jarvis/" + tid)
    work = base / "builds" / tid
    work.mkdir(parents=True, exist_ok=False)
    git(work, "init", "-q", "-b", "stable")
    snapshot(work, files)
    git(work, "add", "-f", ".")
    git(work, "commit", "-qm", "Base locale")
    git(work, "switch", "-qc", "jarvis/" + tid)
    for attempt in range(2):
        step("Correzione dopo i controlli" if attempt else "Implementazione")
        answer = {}
        try:
            if package:
                answer = imported(files, package)
            elif single:
                answer = dict(summary=single["reason"], risks=single["impact"],
                              edits=[dict(path=single["name"], before=single["before"], after=single["after"])])
            else:
                answer = providers.ask(spec, _EDIT, context, remaining)
            if not all(isinstance(answer.get(k), str) and answer[k].strip() and not index.sensitive(answer[k])
                       for k in ("summary","risks")):
                raise ValueError("Specificare riepilogo e impatto.")
            updated = edits(root, files, answer)
            if not single and any(not name.endswith(".md") for name in updated):
                if not any(n.startswith("tests/test_") for n in updated) or not any(n.startswith("docs/") for n in updated):
                    raise ValueError("Aggiungi test unittest e documentazione.")
            patch = release.comparison(files, updated)
            if not patch or len(patch) > 150000:
                raise ValueError("Diff vuoto o troppo grande per la revisione.")
            record(changed=list(updated), model=spec.get("actual", providers.label(spec)))
            step("Test automatici isolati · tentativo " + str(attempt + 1))
            checks = sandbox.verify({**files, **updated}, updated, remaining)
            break
        except (ValueError, SyntaxError, KeyError) as exc:
            if attempt or single or package:
                raise
            error = str(exc)[:2500]
            if index.sensitive(error) or index.sensitive(json.dumps(answer, ensure_ascii=False)):
                raise ValueError("Possibili credenziali nel tentativo. Invio della correzione bloccato.") from None
            record(test_error=error)
            context.update(previous=json.dumps(answer, ensure_ascii=False)[:24000],
                           error="Correggi questo errore nel tentativo precedente. " + error)
    step("Controllo finale e creazione versione")
    snapshot(work, updated)
    git(work, "add", "-f", ".")
    git(work, "commit", "-qm", tid)
    version = git(work, "rev-parse", "HEAD")
    git(work, "bundle", "create", str(work.parent / (tid + ".bundle")), "--all")
    changes = [dict(path=n, original=release.checksum(files.get(n)), digest=release.digest(data),
                    data=base64.b64encode(data).decode()) for n, data in updated.items()]
    record(tests=checks, version=version)
    return dict(name=", ".join(updated), reason=str(answer["summary"])[:3000],
                impact=str(answer["risks"])[:3000], diff=patch, version=version, changes=changes, tests=checks)


def control(root, action, tid, proposal=None, reviewed=""):
    """Run the protected copy in a fresh interpreter, independent of imports in the project."""
    base = release.home(root)
    base.mkdir(parents=True, exist_ok=True)
    program = base / "recovery.py"
    source = Path(release.__file__).read_bytes()
    if not program.exists() and action == "install":
        release.write(program, source)
    if action == "install" and program.read_bytes() != source:
        raise ValueError("Installatore esterno differente. Verifica recovery.py prima di procedere.")
    args = [sys.executable, "-I", str(program), action]
    args.extend([str(root), tid, reviewed] if action == "install" else [tid])
    proc = subprocess.run(args, cwd=base, input=json.dumps(proposal).encode(), capture_output=True,
                          timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace").strip()[:500])
    return json.loads(proc.stdout)
