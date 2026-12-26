"""Only files explicitly put in the notch are shared with an unlocked PC session."""
import os
import re
import threading
import uuid
from pathlib import Path
from core.paths import data

ROOT = data("data", "notch")
MAX_SIZE = 8 * 1024**2
_LOCK = threading.RLock()


def _name(value):
    name = re.split(r"[/\\]", value)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip()[:150].rstrip(" .")
    if not name or Path(name).is_reserved():
        raise ValueError("Nome file non valido")
    return name


def locate(key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise FileNotFoundError
    folder = ROOT / key
    if folder.resolve() != ROOT.resolve() / key:
        raise FileNotFoundError
    path = next(folder.iterdir(), None)
    if not path or path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve():
        raise FileNotFoundError
    return path


def _item(key):
    path = locate(key)
    info = path.stat()
    return dict(id=key, name=path.name, size=info.st_size, created=int(info.st_mtime*1000))


def items():
    with _LOCK:
        result = []
        if ROOT.exists():
            for folder in ROOT.iterdir():
                try:
                    result.append(_item(folder.name))
                except OSError:
                    continue
        return sorted(result, key=lambda x: -x["created"])


def put(name, content):
    name = _name(name)
    if len(content) > MAX_SIZE:
        raise ValueError("Limite di 8 MB per file")
    with _LOCK:
        files = items()
        if len(files) >= 100 or sum(f["size"] for f in files) + len(content) > 256*1024**2:
            raise ValueError("Notch pieno. Rimuovi qualche file.")
        key = uuid.uuid4().hex
        folder = ROOT / key
        stage = ROOT / ("." + key)
        stage.mkdir(parents=True)
        try:
            (stage / name).write_bytes(content)
            os.replace(stage, folder)
        except Exception:
            (stage / name).unlink(missing_ok=True)
            stage.rmdir()
            raise
        return _item(key)


def delete(key):
    with _LOCK:
        path = locate(key)
        path.unlink()
        path.parent.rmdir()


def read(key):
    with _LOCK:
        with locate(key).open("rb") as stream:
            content = stream.read(MAX_SIZE+1)
        if len(content) > MAX_SIZE:
            raise ValueError("File troppo grande")
        return content
