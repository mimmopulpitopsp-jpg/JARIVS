"""Disposable offline test process. No mounts, Docker socket, host keys or model commands."""
import io
import json
import re
import subprocess
import tarfile
import tempfile
import threading
import time
import uuid

from core.integrations_env import get_key

# The existing local Hermes distribution includes Python and JARVIS dependencies.
# Overridable by the owner, never by a task. Never pull at runtime.
_DEFAULT = "nousresearch/hermes-agent:latest"
_TEST = r"""
import sys, tarfile, pathlib, os, unittest, json, importlib, resource
resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))
os.dup2(1, 2)
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|gz') as archive:
    for member in archive:
        path=pathlib.Path(member.name)
        assert member.isfile() and not path.is_absolute() and '..' not in path.parts
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(archive.extractfile(member).read())
sys.path.insert(0, os.getcwd())
for entry in ('main.py','ui.py','core/plugin_loader.py','core/voice_state.py'):
    path=pathlib.Path(entry)
    if path.exists(): compile(path.read_bytes(),entry,'exec')
for plugin in json.loads(sys.argv[2]):
    from core.plugin_loader import _validate
    module = importlib.import_module('plugins.'+plugin)
    if pathlib.Path(module.__file__).resolve() != (pathlib.Path.cwd() / 'plugins' / (plugin+'.py')):
        raise ValueError('Import del plugin esterno alla copia di prova.')
    rec = _validate(module, plugin+'.py')
    if not rec.valid: raise ValueError(rec.error)
    if hasattr(module, 'PLUGIN_SETTINGS') and not getattr(rec, 'settings', None):
        raise ValueError('Schema PLUGIN_SETTINGS non valido.')
for test in json.loads(sys.argv[1]):
    suite = unittest.defaultTestLoader.discover('tests',pattern=test)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
    if not result.wasSuccessful() or result.testsRun <= len(result.skipped):
        raise SystemExit('Test falliti o non eseguiti: '+test)
print('JARVIS_TESTS_OK')
"""


def verify(files, changed, remaining):
    tests = [n.split("/")[-1] for n in changed if re.fullmatch(r"tests/test_\w+\.py", n)]
    for name in ("test_confirm_voice.py", "test_task_serialization.py"):
        if "tests/" + name in files and name not in tests:
            tests.append(name)
    plugins = [n[8:-3] for n in changed if n.startswith("plugins/") and not n.startswith("plugins/_")]
    image = get_key("JARVIS_DEV_IMAGE") or _DEFAULT
    if not re.fullmatch(r"[a-z0-9][a-z0-9./:@_-]+", image):
        raise ValueError("Immagine di test non valida.")
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz", compresslevel=1) as archive:
        for name, raw in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(raw)
            archive.addfile(entry, io.BytesIO(raw))
    cid = "jarvis-test-" + uuid.uuid4().hex
    cmd = ["docker", "run", "--rm", "-i", "--name", cid, "--pull=never", "--network=none", "--log-driver=none",
           "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
           "--pids-limit=64", "--memory=512m", "--cpus=1", "--tmpfs=/tmp:rw,noexec,size=32m",
           "--tmpfs=/work:rw,noexec,size=64m,mode=1777", "-w", "/work", "-e", "HOME=/tmp",
           "--entrypoint=python", image, "-I", "-B", "-c", _TEST, json.dumps(tests), json.dumps(plugins)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = time.monotonic()
    # Drain potentially noisy candidate output into a bounded tail. Avoid
    # communicate() accumulating arbitrary output in the desktop process.
    output = bytearray()
    with tempfile.TemporaryFile() as archive_file:
        archive_file.write(data.getbuffer())
        archive_file.seek(0)
        proc = subprocess.Popen(cmd, stdin=archive_file, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=flags)
    def drain():
        with proc.stdout as pipe:
            for block in iter(lambda: pipe.read(8192), b""):
                output.extend(block)
                del output[:-4096]
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        while True:
            if time.monotonic() - started > 60:
                raise TimeoutError("Test oltre 60 secondi.")
            try:
                proc.wait(timeout=min(remaining(), 1))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
            cleanup = subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=10,
                                     creationflags=flags)
            if cleanup.returncode:
                print("[Development] Docker cleanup", cleanup.stderr[:200])
        reader.join(2)
    log = output[-2500:].decode(errors="replace").strip()
    if proc.returncode in (125, 126, 127):
        raise RuntimeError(f"Docker non disponibile o immagine locale mancante · {image} · {log[:320]}")
    if proc.returncode or "JARVIS_TESTS_OK" not in log.splitlines():
        raise ValueError(f"Test isolati falliti · {', '.join(tests)}\n{log}")
    return ["Compilazione Python", f"Docker offline · {image}", *tests,
            *("Plugin validato · " + p for p in plugins)]
