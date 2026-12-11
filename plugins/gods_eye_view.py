"""Launch the standalone God's Eye View app on loopback in the user's browser."""
from __future__ import annotations

import atexit
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_APP_DIR = _ROOT / "apps" / "gods-eye-view"
_LOG_PATH = _ROOT / "memory" / "gods_eye_view.log"
_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")
_LOCK = threading.Lock()
_PROCESS = None
_SERVER_URL = ""
_LOG_HANDLE = None

PLUGIN = {
    "name": "gods_eye_view",
    "description": (
        "Opens God's Eye View, the canonical God Eye 3D globe app in the browser. "
        "Use for the public Earth data globe, aircraft, ships, satellites, "
        "weather and camera layers; this is separate from Holo Desk."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}


def _node_candidates() -> list[Path]:
    candidates: list[Path] = []
    from_path = shutil.which("node.exe") or shutil.which("node")
    if from_path:
        candidates.append(Path(from_path))

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        programs = Path(local_app_data) / "Programs"
        candidates.extend(sorted(
            programs.glob("node-v*-win-x64/node.exe"),
            reverse=True,
        ))

    seen: set[str] = set()
    unique = []
    for candidate in candidates:
        key = str(candidate).casefold()
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def _supported_node(node: Path) -> bool:
    options = {}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            [str(node), "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            **options,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    match = _VERSION_RE.match(result.stdout.strip())
    if result.returncode != 0 or not match:
        return False
    major, minor = int(match.group(1)), int(match.group(2))
    return (major == 24 and minor >= 14) or major == 26


def _node_executable() -> Path | None:
    return next((node for node in _node_candidates() if _supported_node(node)), None)


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        try:
            listener.bind(("127.0.0.1", 4173))
            return 4173
        except OSError:
            listener.bind(("127.0.0.1", 0))
            return int(listener.getsockname()[1])


def _server_ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            page = response.read(8192).decode("utf-8", errors="replace")
            return response.status == 200 and "God's Eye View" in page
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _notify(player, message: str) -> None:
    if player is None:
        return
    try:
        player.write_log(f"SYS: {message}")
    except Exception as exc:
        print(f"[GodsEyeView] Could not write activity log: {exc}", flush=True)


def _clear_process(process) -> None:
    global _PROCESS, _SERVER_URL, _LOG_HANDLE
    with _LOCK:
        if _PROCESS is not process:
            return
        _PROCESS = None
        _SERVER_URL = ""
        log_handle = _LOG_HANDLE
        _LOG_HANDLE = None
    if log_handle is not None:
        log_handle.close()


def _open_when_ready(process, url: str, player) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            _notify(
                player,
                f"God's Eye View exited during startup. Check {_LOG_PATH}.",
            )
            _clear_process(process)
            return
        if _server_ready(url):
            try:
                opened = webbrowser.open(url, new=2)
            except Exception as exc:
                _notify(player, f"God's Eye View is ready at {url}, but the browser failed: {exc}")
            else:
                message = (
                    f"God's Eye View opened at {url}."
                    if opened else
                    f"God's Eye View is ready at {url}, but the browser did not open."
                )
                _notify(player, message)
            return
        time.sleep(0.25)
    _notify(player, f"God's Eye View is still starting. Check {_LOG_PATH} if it does not open.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _PROCESS, _SERVER_URL, _LOG_HANDLE
    try:
        if not (_APP_DIR / "package.json").is_file():
            return f"God's Eye View app files are missing from {_APP_DIR}."

        with _LOCK:
            if _PROCESS is not None and _PROCESS.poll() is None:
                url = _SERVER_URL
                if _server_ready(url):
                    if webbrowser.open(url, new=2):
                        return "God's Eye View is open."
                    return f"God's Eye View is ready at {url}, but the browser did not open."
                return "God's Eye View is already starting."

        vite_cli = _APP_DIR / "node_modules" / "vite" / "bin" / "vite.js"
        if not vite_cli.is_file():
            return "God's Eye View dependencies are missing; run npm ci in apps/gods-eye-view first."

        node = _node_executable()
        if node is None:
            return "God's Eye View needs Node.js 24.14+ or 26.x. Install it, then restart JARVIS."

        with _LOCK:
            if _PROCESS is not None and _PROCESS.poll() is None:
                url = _SERVER_URL
                if _server_ready(url):
                    if webbrowser.open(url, new=2):
                        return "God's Eye View is open."
                    return f"God's Eye View is ready at {url}, but the browser did not open."
                return "God's Eye View is already starting."

            port = _available_port()
            url = f"http://127.0.0.1:{port}"
            env = os.environ.copy()
            env["PATH"] = str(node.parent) + os.pathsep + env.get("PATH", "")
            log_path = _LOG_PATH
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_handle = log_path.open("ab")
            popen_options = {}
            if os.name == "nt":
                popen_options["creationflags"] = subprocess.CREATE_NO_WINDOW
            try:
                process = subprocess.Popen(
                    [
                        str(node),
                        str(vite_cli),
                        "--host", "127.0.0.1",
                        "--port", str(port),
                        "--strictPort",
                    ],
                    cwd=str(_APP_DIR),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    **popen_options,
                )
            except Exception:
                log_handle.close()
                raise
            _PROCESS = process
            _SERVER_URL = url
            _LOG_HANDLE = log_handle
        try:
            threading.Thread(
                target=_open_when_ready,
                args=(process, url, player),
                name="gods-eye-view-startup",
                daemon=True,
            ).start()
        except Exception:
            _stop_server()
            raise
        return "God's Eye View is starting and will open in your browser."
    except Exception as exc:
        return f"Could not start God's Eye View: {exc}"


def _stop_server() -> None:
    global _PROCESS, _SERVER_URL, _LOG_HANDLE
    with _LOCK:
        process, log_handle = _PROCESS, _LOG_HANDLE
        _PROCESS = None
        _SERVER_URL = ""
        _LOG_HANDLE = None
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
    if log_handle is not None:
        log_handle.close()


atexit.register(_stop_server)
