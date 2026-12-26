"""Independent installer and recovery console. Standard library only, runs with python -I.

No tools, network, git hooks, imports from the candidate or model-defined commands.
The external copy and backups survive a broken JARVIS installation.
"""
import base64
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

# Positive list. Never grant the generator access to policy, secrets, agent
# instructions, deployment, build scripts, migrations or the remote bridge.
_ALLOWED = re.compile(
    r"(?:main\.py|ui\.py|(?:actions|gui|plugins|tests|providers|core|memory)/[a-zA-Z_]\w*\.py"
    r"|docs/[\w-]+\.md|dashboard/static/(?:app|mobile)\.html"
    r"|hosted_dashboard/src/[\w-]+\.(?:js|css))", re.ASCII)
_PROTECTED = re.compile(
    r"(auth|permission|secret|security|confirm|credential|config|token|keyring|inputlock"
    r"|plugin_loader|action_loader|integrations_env|dev_agent|background_tasks|openskydive|oskey"
    r"|_sky_|_screen_agent|_template\.py|activity\.py|test_development|test_autonomous_desktop"
    r"|dashboard\.py|__init__|migration|installer|recovery|permissions|approval)", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True).encode())


def home(root):
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share")
    return base / "JarvisDevelopment" / digest(str(root.resolve()).encode())[:16]


def allowed(name):
    return (isinstance(name, str) and _ALLOWED.fullmatch(name) is not None
            and not _PROTECTED.search(name) and not Path(name).is_reserved())


def comparison(originals, updates):
    """Rebuild the human-readable comparison from the exact payload on both sides."""
    chunks = []
    for name, data in updates.items():
        old = originals.get(name)
        if old is not None and old.startswith(b"\xef\xbb\xbf") != data.startswith(b"\xef\xbb\xbf"):
            raise ValueError("Cambio di codifica non consentito.")
        before, after = [(raw or b"").decode("utf-8-sig").replace("\r\n", "\n") for raw in (old, data)]
        if before == after or "\x00" in after or re.search(r"[\u202a-\u202e\u2066-\u2069]", after):
            raise ValueError("Confronto vuoto o caratteri non visualizzabili.")
        rows = difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                    fromfile="a/" + name if old is not None else "/dev/null", tofile="b/" + name)
        chunks.extend(row.rstrip("\n") if row.endswith("\n") else row + "\n\\ No newline at end of file"
                      for row in rows)
    return "\n".join(chunks)


def target(root, name):
    if not allowed(name):
        raise ValueError(f"Percorso protetto o non consentito · {name}")
    path = root / name
    for part in [path, *path.parents]:
        if part == root:
            break
        if part.is_symlink() or getattr(part, "is_junction", lambda: False)():
            raise ValueError("Collegamento non consentito.")
    if path.resolve() != path or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("Percorso non regolare.")
    return path


def read(path):
    if not path.exists():
        return None
    if path.stat().st_size > 600_000:
        raise ValueError("File troppo grande.")
    return path.read_bytes()


def checksum(data):
    return digest(data) if data is not None else None


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=1).encode())


def load(path):
    return json.loads(path.read_bytes())


def check_id(tid):
    if not re.fullmatch(r"t[0-9a-f]{10}", tid):
        raise ValueError("Identificativo attività non valido.")
    return tid


def versions(base):
    records = [load(p) for p in (base / "versions").glob("t*/manifest.json")]
    return sorted(records, key=lambda x: x["time"], reverse=True)


def restore(base, tid, applied=None):
    folder = base / "versions" / check_id(tid)
    file = folder / "manifest.json"
    rec = load(file)
    if rec["status"] not in ("installed", "installing", "restoring"):
        raise ValueError("Versione già ripristinata.")
    if applied is None:
        latest = next((v for v in versions(base) if v["status"] != "restored"), None)
        if not latest or latest["id"] != tid:
            raise ValueError("Ripristina prima la versione più recente.")
    root = Path(rec["root"]).resolve()
    pending = []
    for item in rec["files"]:
        # If a concurrent editor changed a file we have not touched, leave
        # their work alone and still undo all writes made by this process.
        if applied is not None and item["path"] not in applied:
            continue
        path = target(root, item["path"])
        old = None if item["original"] is None else read(folder / item["path"])
        current = checksum(read(path))
        if checksum(old) != item["original"] or current not in (item["digest"], item["original"]):
            raise ValueError(f"Backup non valido o modifiche successive in {path.name}.")
        if current == item["digest"]:
            pending.append((path, old, current))
    rec["status"] = "restoring"
    save(file, rec)
    for path, old, expected in reversed(pending):
        if checksum(read(path)) != expected:
            raise ValueError("Modifica concorrente durante il ripristino.")
        if old is None:
            path.unlink()
        else:
            write(path, old)
        if read(path) != old:
            raise OSError("Ripristino non verificato.")
    rec["status"] = "restored"
    save(file, rec)
    return rec


def install(base, root, tid, proposal, reviewed):
    if not reviewed or fingerprint(proposal) != reviewed:
        raise ValueError("Confronto cambiato. Riapri la revisione.")
    if (not isinstance(proposal.get("tests"), list) or not proposal["tests"]
            or not re.fullmatch(r"[a-f0-9]{40,64}", proposal.get("version", ""))
            or not 1 <= len(proposal["changes"]) <= 12):
        raise ValueError("Mancano i controlli sulla versione.")
    if any(v["status"] in ("installing", "restoring") for v in versions(base)):
        raise ValueError("Completa prima il ripristino della transazione interrotta.")
    folder = base / "versions" / check_id(tid)
    file = folder / "manifest.json"
    rec = dict(root=str(root), id=tid, version=proposal["version"], time=time.time(),
               status="installing", files=[])
    pending = {}
    seen = set()
    for change in proposal["changes"]:
        name = change["path"]
        path = target(root, name)
        old = read(path)
        if old is not None and name.startswith("tests/"):
            raise ValueError("Test di regressione protetto.")
        data = base64.b64decode(change["data"], validate=True)
        if checksum(old) != change["original"] or name.lower() in seen:
            raise ValueError(f"Sorgente cambiato o duplicato · {name}")
        seen.add(name.lower())
        if not data.strip() or data == old or len(data) > 600_000 or digest(data) != change["digest"]:
            raise ValueError(f"Contenuto non verificato · {name}")
        if name.endswith(".py"):
            compile(data, name, "exec")
        pending[name] = (old, data)
        rec["files"].append(dict(path=name, original=checksum(old), digest=digest(data)))
    actual = comparison({k: v[0] for k, v in pending.items()}, {k: v[1] for k, v in pending.items()})
    if actual != proposal.get("diff") or proposal.get("name") != ", ".join(pending):
        raise ValueError("Il confronto non rappresenta i file da installare.")
    folder.mkdir(parents=True, exist_ok=False)
    for name, (old, _) in pending.items():
        if old is not None:
            write(folder / name, old)
            if read(folder / name) != old:
                raise OSError("Backup non verificato.")
    save(file, rec)
    applied = set()
    try:
        for name, (old, data) in pending.items():
            path = target(root, name)
            if read(path) != old:
                raise ValueError("Modifica concorrente durante l'installazione.")
            write(path, data)
            applied.add(name)
        for name, (_, data) in pending.items():
            payload = read(target(root, name))
            if payload != data:
                raise OSError("Verifica della scrittura fallita.")
            if name.endswith(".py"):
                compile(payload, name, "exec")
        rec["status"] = "installed"
        save(file, rec)
    except Exception:
        restore(base, tid, applied)
        raise
    return rec


def main():
    base = Path(__file__).resolve().parent
    arg = sys.argv[1:]
    if arg == ["list"]:
        print(json.dumps(versions(base)))
        return
    lock = base / "transaction.lock"
    with lock.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if len(arg) == 2 and arg[0] == "rollback":
            result = restore(base, arg[1])
        elif len(arg) == 4 and arg[0] == "install":
            root = Path(arg[1]).resolve()
            if home(root).resolve() != base:
                raise ValueError("Repository non associato a questo installatore.")
            result = install(base, root, arg[2], json.load(sys.stdin.buffer), arg[3])
        else:
            raise ValueError("Uso · python -I recovery.py list | rollback ID")
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(str(exc))
