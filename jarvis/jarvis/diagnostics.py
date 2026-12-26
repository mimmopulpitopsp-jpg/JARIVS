"""Auto-diagnostica: controlla plugin, dipendenze, chiavi, API e test. PROPONE soltanto: non modifica mai il codice."""
from __future__ import annotations
import json, subprocess, sys, time
from pathlib import Path


def run_diagnostics(manager, check_apis: bool = False, run_tests: bool = False) -> dict:
    ctx = manager.ctx
    report = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "plugins": [], "proposals": [], "tests": None}
    for p in manager.plugins.values():
        h = p.health()
        entry = {"name": p.name, "enabled": manager.is_enabled(p.name), "health": h}
        if check_apis and entry["enabled"] and h["ok"]:
            try:
                ok, msg = p.self_test()
            except Exception as e:
                ok, msg = False, f"errore self_test: {e}"
            entry["api_check"] = {"ok": ok, "msg": msg}
            if not ok:
                report["proposals"].append(f"{p.name}: API non raggiungibile -> {msg}")
        if h["missing_keys"]:
            report["proposals"].append(f"{p.name}: inserisci in config/apis.toml -> {', '.join(h['missing_keys'])}")
        if h["missing_python"]:
            report["proposals"].append(f"{p.name}: pip install {' '.join(h['missing_python'])}")
        report["plugins"].append(entry)
    for n, e in manager.errors.items():
        report["proposals"].append(f"plugin '{n}' non caricabile: {e}")
    if run_tests:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                           capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent, timeout=300)
        report["tests"] = {"returncode": r.returncode, "output": (r.stderr or r.stdout)[-1500:]}
        if r.returncode:
            report["proposals"].append("test automatici falliti: controlla l'output in report.tests")
    out = ctx.config.data_dir / "reports"; out.mkdir(exist_ok=True)
    (out / f"diag_{time.strftime('%Y%m%d_%H%M%S')}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
    ctx.security.audit("diagnostics", "report", {"proposals": len(report["proposals"])})
    return report
