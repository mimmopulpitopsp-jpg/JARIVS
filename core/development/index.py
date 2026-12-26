"""Index the files actually present, including uncommitted changes. Never import them."""
import ast
from collections import Counter
import importlib.metadata
import re
from pathlib import Path

from . import release

_DIRECTORIES = {"core", "gui", "actions", "plugins", "memory", "tests", "docs",
                "providers", "dashboard", "agents", "remote", "cloud", "hosted_dashboard", "tools"}
_EXTENSIONS = {".md", ".py", ".js", ".css", ".html", ".mjs"}
_SECRET = re.compile(
    r"(?i)(?:AIza[\w-]{25,}|sk-[\w-]{20,}|gh[pousr]_[\w-]{20,}|-----BEGIN [\w ]*PRIVATE KEY"
    r"""|(?:password|api[_-]?key|access[_-]?token|secret|authorization)\s*['"]?\s*[:=]\s*['"][^'">\s]{8,}['"]"""
    r"|Bearer [a-z0-9._-]{18,})")


def sensitive(text):
    return bool(_SECRET.search(text))


def scan(root):
    import os
    result = {}
    for here, dirs, names in os.walk(root):
        directory = Path(here)
        dirs[:] = sorted(d for d in dirs if directory != root / "memory" and (directory != root or d in _DIRECTORIES)
                         and d not in {"node_modules", "dist", "build", "__pycache__", "fonts", "runtime"}
                         and not d.startswith(".") and (directory / d).resolve() == directory / d)
        for file in sorted(names):
            p = directory / file
            rel = p.relative_to(root).as_posix()
            if directory == root and file not in {"main.py", "ui.py", "AGENTS.md", "readme.md", "requirements.txt"}:
                continue
            if (directory == root / "memory" and p.suffix != ".py"
                    or p.suffix not in _EXTENSIONS and file != "requirements.txt" or p.resolve() != p
                    or p.is_symlink() or p.stat().st_nlink != 1 or p.stat().st_size > 600_000
                    or not re.fullmatch(r"[\w./-]+", rel, re.ASCII)):
                continue
            try:
                raw = p.read_bytes()
                text = raw.decode("utf-8-sig")
            except (OSError, UnicodeError):
                continue
            if "\0" not in text:
                result[rel] = raw
    return result


def outline(files):
    index = {}
    for path, raw in files.items():
        text = raw.decode("utf-8-sig")
        imports, symbols = [], []
        if path.endswith(".py"):
            try:
                module = ast.parse(text, path)
                for node in module.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        symbols.append(node.name)
                    elif isinstance(node, ast.Import):
                        imports.extend(n.name for n in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        prefix = node.module or ""
                        if node.level:
                            package = path.split("/")[:-node.level]
                            prefix = ".".join([*package, prefix]).strip(".")
                        children = [f"{prefix}.{item.name}" for item in node.names]
                        imports.extend([key for key in children if key.replace(".", "/")+".py" in files] or [prefix])
            except SyntaxError as exc:
                symbols = [f"SyntaxError linea {exc.lineno}"]
        index[path] = dict(imports=imports, symbols=symbols, sha256=release.digest(raw),
                           editable=release.allowed(path) and not sensitive(text),
                           dependencies=[], used_by=[])
    for path, item in index.items():
        for module in dict.fromkeys(item["imports"]):
            name = module.replace(".", "/")
            for candidate in (name+".py", name+"/__init__.py"):
                if candidate in index and candidate != path:
                    item["dependencies"].append(candidate)
                    index[candidate]["used_by"].append(path)
                    break
    return index


def ranked(index, goal):
    query = goal.lower()
    words = set(re.findall(r"[\w]{4,}", query))
    for label, alias in [("notch", "island"), ("vocal", "voice audio stt"), ("memoria", "memory"),
                         ("telefono", "mobile"), ("plugin", "plugins _template"), ("prestazioni", "metrics")]:
        if label in query:
            words.update(alias.split())

    def score(p):
        words_in_file = " ".join(index[p]["symbols"]).lower()
        return (1000 * (p.lower() in query)
                + sum(5 * (w in p.lower()) + (w in words_in_file) for w in words))
    return sorted(index, key=score, reverse=True)


def context(files, index, names, goal, budget=90000):
    """Bound excerpts of large modules and omit protected or sensitive sources."""
    selected = {}
    for name in dict.fromkeys(names):
        if name not in files or budget <= 0:
            continue
        text = files[name].decode("utf-8-sig").replace("\r\n", "\n")
        if sensitive(text) or (not index[name]["editable"] and name not in ("AGENTS.md", "readme.md", "requirements.txt")
                               and not name.startswith(("docs/", "agents/"))):
            continue
        size = min(budget, 28000)
        if len(text) > size:
            words = set(re.findall(r"\w{5,}", goal.lower()))
            parts = [text[i:i+4000] for i in range(0, len(text), 4000)]
            order = sorted(range(len(parts)), key=lambda i: sum(w in parts[i].lower() for w in words), reverse=True)
            selected[name] = "\n[...]\n".join(parts[i] for i in sorted(order[:max(1, size // 4000)]))[:size]
        else:
            selected[name] = text
        budget -= len(selected[name])
    return selected


def audit(files, index, registry=None, recent=(), metrics=None, goal=""):
    from core import diagnostics, security_center
    metrics = metrics or diagnostics.system_metrics()
    findings = []
    counts = diagnostics.incident_counts()
    for kind, label, check in (
        ("audio_queue", "saturazioni della coda audio", "Riproduci con audio continuo e misura il ritardo del consumatore."),
        ("microphone", "errori del microfono", "Verifica dispositivo selezionato e riapertura dello stream."),
        ("agenda_sync", "errori di sincronizzazione Agenda", "Verifica la connessione e la coda degli avvisi in sospeso."),
    ):
        if counts[kind]:
            findings.append(f"{counts[kind]} {label} in questa sessione. {check}")
    if "rss_mb" in metrics and metrics.get("process_started"):
        samples = [t.get("sample") or {} for t in recent if t["status"] == "done" and t["agent"] == "audit"]
        rss = [s["rss_mb"] for s in samples if s.get("process_started") == metrics["process_started"] and "rss_mb" in s]
        if len(rss) >= 2 and metrics["rss_mb"] > rss[0] > rss[1] and metrics["rss_mb"] - rss[1] >= 100:
            findings.append(f"RAM di JARVIS da {rss[1]} a {metrics['rss_mb']} MB in tre campioni crescenti. "
                            "Confronta le allocazioni a parità di carico prima di ipotizzare una perdita.")
    if registry:
        for plugin in registry.list_for_ui():
            if not plugin["valid"] and not plugin.get("builtin"):
                findings.append(f"{plugin['file']} · plugin scartato dal caricatore. Verifica dipendenze e firma run.")
            if plugin.get("error_count",0) >= 2:
                findings.append(f"{plugin['name']} · {plugin['error_count']} errori su {plugin['call_count']} chiamate.")
            if plugin.get("last_duration_ms",0) and plugin["last_duration_ms"] >= 5000:
                findings.append(f"{plugin['name']} · ultima esecuzione {plugin['last_duration_ms']} ms. Misura l'attesa.")
    failures = Counter(t["agent"] for t in recent if t["status"]=="failed")
    for agent,count in failures.items():
        if count >= 2:
            findings.append(f"{agent} · {count} attività fallite fra le ultime {len(recent)}. Rivedi i log prima di intervenire.")
    errors = Counter(item["target"] for item in security_center.read_audit_log(300)
                     if item.get("event") == "plugin_error" and re.fullmatch(r"[\w-]+", item.get("target", "")))
    for plugin, count in errors.most_common(10):
        if count >= 2:
            findings.append(f"{plugin} · {count} errori registrati. Riproduci il guasto con un test del plugin.")
    for key in ("ram_percent", "cpu_percent"):
        if metrics.get(key, 0) >= 90:
            findings.append(f"{key} al {metrics[key]}% nel campione. Misura il processo prima di ottimizzarlo.")
    for dep in diagnostics.dependency_report():
        if dep["kind"] == "core" and not dep["installed"]:
            findings.append(f"Modulo richiesto assente · {dep['module']}. Controlla l'ambiente Python.")
    for pkg, minimum in re.findall(r"(?m)^([\w.-]+)\s*>=\s*([\d.]+)", files.get("requirements.txt", b"").decode("utf-8-sig")):
        try:
            actual = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
        if all(re.fullmatch(r"\d+(?:\.\d+)*", v) for v in (actual, minimum)):
            def parts(v):
                return tuple(map(int, v.split("."))) + (0,) * (8 - len(v.split(".")))
            if parts(actual) < parts(minimum):
                findings.append(f"{pkg} {actual} sotto il minimo {minimum}. Verifica la compatibilità.")
    tests = "\n".join(data.decode("utf-8-sig") for name, data in files.items() if name.startswith("tests/"))
    for name, item in index.items():
        if item["symbols"] and item["symbols"][0].startswith("SyntaxError"):
            findings.append(f"{name} · {item['symbols'][0]}. Correggi e ricompila.")
    gaps = [name for name in files if name.startswith("plugins/") and name.endswith(".py")
            and not Path(name).stem.startswith("_") and Path(name).stem not in tests]
    if gaps:
        findings.append("Verifica la copertura. Nessun riferimento testuale nei test per " + ", ".join(gaps[:10]))
    scope = [n for n in ranked(index, goal) if n.endswith(".py") and not n.startswith("tests/")][:3]
    return (f"{len(index)} file analizzati · CPU {metrics.get('cpu_percent','?')}% · RAM {metrics.get('ram_percent','?')}% "
            f"· processo {metrics.get('rss_mb','?')} MB\n"
            + "\n".join(findings or ["Nessuna anomalia osservata con questi controlli."])
            + ("\nComponenti da esaminare per la richiesta · " + ", ".join(scope) if goal and scope else ""))


def describe(root, question, registry=None):
    from . import providers
    from core import gemini
    from core.integrations_env import get_key
    files = scan(root)
    index = outline(files)
    lines = [f"{len(index)} file · coding {providers.label(providers.configured(''))}",
             "Codex CLI · " + ("abilitato per lo sviluppo" if get_key("JARVIS_CODEX_ENABLED") == "1" else "disattivato"),
             f"Modello Live selezionato · {gemini.live_model()}"]
    for label, paths in (("Cloud", ("cloud/src/worker.js", "tools/development_service.py")),
                         ("PC", ("main.py", "dashboard/server.py", "plugins/openskydive.py"))):
        found = [p for p in paths if p in files]
        if found:
            lines.append(label + " · componenti presenti · " + ", ".join(found))
    if registry:
        lines.append("Plugin abilitati · " + ", ".join(p["name"] for p in registry.list_for_ui()
                                                    if p.get("enabled") and p.get("valid")))
    from core.tasks import desktop
    active = desktop.engine()
    if active:
        lines.append("Servizio attività · " + ("attivo" if active._thread and active._thread.is_alive() else "fermo"))
        for task in active.list(8):
            lines.append(f"{task['id']} · {task['agent']} · {task['status']}")
            if task["agent"] == "audit" and task["status"] == "done":
                lines.append("Diagnosi registrata · " + task["result"][:700])
    from remote.cloud_client import get_link
    link = get_link()
    lines.append("Ponte Cloud del PC · " + ("connesso" if link and link.connected else "non connesso"))
    for name in ranked(index, question)[:10]:
        item = index[name]
        lines.append(f"{name} · {', '.join(item['symbols'][:14])} · importa {', '.join(item['imports'][:10])}")
        if item["used_by"]:
            lines.append("Usato da · " + ", ".join(item["used_by"][:8]))
        if item["editable"] and name.endswith(".py"):
            text = files[name].decode("utf-8-sig")
            try:
                doc = ast.get_docstring(ast.parse(text)) or ""
                if doc:
                    lines.append(doc[:360])
            except SyntaxError:
                pass
    for rec in release.versions(release.home(root))[:6]:
        lines.append(f"{rec['id']} · {rec['version']} · {rec['status']}")
    return "\n".join(lines)
