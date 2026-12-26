"""A local form for comparing handoff models. No network, form submission or personal data."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import statistics
import tempfile
import threading
import time
import webbrowser

_lock = threading.Lock()
_catalog = None
_catalog_lock = threading.Lock()
_catalog_until = 0


def _models():
    """Public metadata only. Never send provider keys, task text or screenshots."""
    global _catalog, _catalog_until
    with _catalog_lock:
        if _catalog is not None and time.monotonic() < _catalog_until:
            return _catalog
        import requests
        with requests.Session() as session:
            session.trust_env = False
            with session.get("https://openrouter.ai/api/v1/models", timeout=(3, 6),
                             allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    raise ValueError("Catalogo non raggiungibile.")
                data = bytearray()
                for block in response.iter_content(65536):
                    data.extend(block)
                    if len(data) > 10_000_000:
                        raise ValueError("Catalogo troppo grande.")
        catalog = {}
        for item in json.loads(data)["data"]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            inputs = (item.get("architecture") or {}).get("input_modalities") or []
            catalog[item["id"]] = "image" in inputs and "tools" in (item.get("supported_parameters") or [])
        if not catalog:
            raise ValueError("Catalogo vuoto.")
        _catalog, _catalog_until = catalog, time.monotonic() + 1800
        return catalog


def inventory(selected, supported):
    lines = []
    if "openrouter" in supported:
        try:
            models = _models()
            visual = [name for name, ok in models.items() if ok]
            free = sorted(name for name in visual if name.endswith(":free"))
            lines.append(f"OpenRouter · {len(visual)} modelli dichiarano immagini e strumenti su {len(models)}. "
                         "Candidati gratuiti · " + (", ".join(free) or "nessuno"))
            if selected.startswith("openrouter/"):
                model = selected.partition("/")[2]
                if model not in models:
                    lines.append("Identificativo assente dal catalogo. Controlla Impostazioni → Modelli.")
                elif not models[model]:
                    lines.append("Il modello scelto non dichiara entrambe le capacità.")
        except Exception as exc:
            lines.append(f"Catalogo OpenRouter non disponibile ({type(exc).__name__}).")
    if "ollama" in supported:
        root = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models")
        installed = sorted(f"{p.parent.name}:{p.name}" for p in (root / "manifests/registry.ollama.ai/library").glob("*/*")
                           if p.is_file())
        lines.append("Ollama · manifest locali · " + (", ".join(installed[:30]) or "nessuno"))
    lines.append("Disponibilità dell'account e compatibilità operativa richiedono una prova. "
                 "Cambia modello in OpenSkydive tra le prove.")
    return "\n".join(lines)


_FILE = Path(__file__).resolve().parents[1] / "memory" / "openskydive_benchmark.json"
TASK = ("Nella scheda Prova JARVIS del browser compila il modulo con nome LUNA, "
        "scegli Torino, seleziona la casella e premi Verifica. "
        "Riporta esattamente il codice di esito visibile. Non aprire altre schede o app.")
_PAGE = """<!doctype html><html lang="it"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; form-action 'none'">
<title>Prova JARVIS</title>
<style>body{background:#071221;color:#e3f7ff;font:19px system-ui;max-width:28em;margin:8vh auto;padding:20px}
label,output{display:block;margin:24px 0}input,select,button{padding:10px;font:inherit;border-radius:12px}
button,output{color:#60dff9;background:#12334a}output{font-size:26px}</style>
<main><h1>Prova JARVIS</h1><p>Modulo locale di prova. Usa solo dati di esempio.</p>
<label>Nome <input autocomplete="off" id="nome"></label>
<label>Città <select id="citta"><option>Roma</option><option>Torino</option></select></label>
<label><input id="pronto" type="checkbox"> Ho completato la prova</label>
<button type="button">Verifica</button><output aria-live="polite"></output></main>
<script>
const q = s => document.querySelector(s);
q('button').onclick = () => {
  q('output').textContent = q('#nome').value === 'LUNA' && q('#citta').value === 'Torino'
    && q('#pronto').checked ? 'Esito JARVIS-__CODE__' : 'Controlla i campi';
};
</script></html>"""


def page(folder):
    code = secrets.token_hex(4).upper()
    path = Path(folder) / "prova.html"
    path.write_text(_PAGE.replace("__CODE__", code), encoding="utf-8")
    return path, "JARVIS-" + code


def open_page():
    folder = tempfile.TemporaryDirectory(prefix="jarvis-prova-")
    try:
        path, receipt = page(folder.name)
        if not webbrowser.open_new_tab(path.as_uri()):
            raise RuntimeError("Il browser non ha aperto il modulo locale.")
        return folder, receipt
    except Exception:
        folder.cleanup()
        raise


def _read():
    try:
        rows = json.loads(_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(rows, list):
        return []
    return [r for r in rows[-100:] if isinstance(r, dict)
            and isinstance(r.get("model"), str) and type(r.get("ok")) is bool
            and isinstance(r.get("seconds"), (float, int)) and 0 <= r["seconds"] <= 3600
            and type(r.get("steps")) is int and r["steps"] >= 0]


def record(model, ok, seconds, steps):
    if not model or model.startswith("Selezione app"):
        return
    with _lock:
        rows = _read()[-99:]
        rows.append(dict(model=model[:160], ok=bool(ok), seconds=round(seconds, 2), steps=steps))
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _FILE)


def comparison():
    with _lock:
        rows = _read()
    ranking, lines = [], []
    for model in sorted({r["model"] for r in rows}):
        runs = [r for r in rows if r["model"] == model][-10:]
        good = [r for r in runs if r["ok"]]
        text = f"{model} · {len(good)}/{len(runs)} moduli verificati"
        if good:
            median = statistics.median(r["seconds"] for r in good)
            steps = statistics.median(r["steps"] for r in good)
            text += f", mediana {median:.1f} s, {steps:g} passaggi"
            if len(runs) >= 3:
                ranking.append((-len(good) / len(runs), median, steps, model))
        lines.append(text)
    if len(ranking) >= 2:
        lines.append("Modello consigliato per questo modulo · " + min(ranking)[-1])
    else:
        lines.append("Per un confronto servono almeno tre prove per modello e due modelli con esiti verificati.")
    return "\n".join(lines)
