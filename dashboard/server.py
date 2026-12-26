"""Local remote control over HTTPS. The PC issues single-use pairing codes.
The phone and the extended console share the same session and audio bridge.
"""
import asyncio
from dashboard.phones import Phones, digest
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import math
import mimetypes
import platform
import re
import secrets
import socket
import string
import subprocess
import threading
import time
from pathlib import Path

_DEPS_OK = False
try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
    from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, Response, StreamingResponse
    import uvicorn
    _DEPS_OK = True
except ImportError:
    pass

# python-multipart is required for file uploads — optional dependency
_UPLOAD_OK = False
try:
    from fastapi import UploadFile, File as FastAPIFile
    _UPLOAD_OK = True
except Exception:
    pass

BASE_DIR    = Path(__file__).resolve().parent.parent
STATIC_DIR  = Path(__file__).parent / "static"
# Local mobile and console clients share one TLS origin.
PORT = 8000  # legacy network diagnostics
SECURE_PORT = 8001      # HTTPS, the dashboard itself
_PHONE_AUDIO_FLUSH = object()
MAX_UPLOAD_MB = 500


def _make_uploads_dir() -> Path:
    """Return (and create) the cross-platform uploads folder."""
    for candidate in [
        Path.home() / "Downloads" / "JARVIS Uploads",
        Path.home() / "Documents" / "JARVIS Uploads",
        BASE_DIR / "uploads",
    ]:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except Exception:
            pass
    return BASE_DIR / "uploads"


UPLOADS_DIR = _make_uploads_dir()

def _get_gemini_key() -> str | None:
    try:
        import json as _json
        with open(BASE_DIR / "config" / "api_keys.json", "r", encoding="utf-8") as f:
            return _json.load(f).get("gemini_api_key")
    except Exception:
        return None


def _remote_screen_bounds() -> dict:
    """Return the virtual desktop bounds in the same physical-pixel space used
    by the dashboard screenshot and pointer actions."""
    from core.screenview import ensure_per_monitor_dpi
    ensure_per_monitor_dpi()
    if platform.system() == "Windows":
        import ctypes
        user32 = ctypes.windll.user32
        return {
            "left": user32.GetSystemMetrics(76),
            "top": user32.GetSystemMetrics(77),
            "width": user32.GetSystemMetrics(78),
            "height": user32.GetSystemMetrics(79),
        }
    import mss

    factory = getattr(mss, "MSS", None) or mss.mss
    with factory() as capture:
        return dict(capture.monitors[0])


def _open_remote_screen_capture():
    from core.screenview import ensure_per_monitor_dpi
    ensure_per_monitor_dpi()
    import mss

    factory = getattr(mss, "MSS", None) or mss.mss
    capture = factory()
    return capture.__enter__()


def _close_remote_screen_capture(capture) -> None:
    capture.__exit__(None, None, None)


def _capture_remote_screen(capture=None, max_size=(1600, 1200),
                           quality=68, optimize=True, fast=False) -> tuple[bytes, dict]:
    """Capture a JPEG view of the full virtual desktop."""
    from core.screenview import ensure_per_monitor_dpi
    ensure_per_monitor_dpi()
    import mss

    def encode(current_capture):
        bounds = dict(current_capture.monitors[0])
        shot = current_capture.grab(bounds)
        if fast:
            import cv2
            import numpy as np

            # MSS exposes its original BGRA buffer. Avoid a full desktop copy.
            frame = np.frombuffer(shot.raw, dtype=np.uint8).reshape(
                (shot.height, shot.width, 4)
            )
            scale = min(max_size[0] / shot.width, max_size[1] / shot.height, 1.0)
            size = (max(1, round(shot.width * scale)),
                    max(1, round(shot.height * scale)))
            if size != (shot.width, shot.height):
                frame = cv2.resize(frame, size, interpolation=cv2.INTER_LINEAR)
            ok, encoded = cv2.imencode(
                ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality]
            )
            if not ok:
                raise RuntimeError("OpenCV could not encode the screen frame.")
            return encoded.tobytes(), bounds

        from PIL import Image
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        image.thumbnail(max_size, Image.Resampling.LANCZOS)
        from io import BytesIO
        output = BytesIO()
        image.save(output, format="JPEG", quality=quality, optimize=optimize)
        return output.getvalue(), bounds

    if capture is not None:
        return encode(capture)

    factory = getattr(mss, "MSS", None) or mss.mss
    with factory() as current_capture:
        return encode(current_capture)


_REMOTE_KEYS = frozenset(("esc", "tab", "enter", "backspace", "space", "left", "right",
                          "up", "down", "pageup", "pagedown", "home", "end"))


def _remote_key(key):
    import pyautogui
    pyautogui.press(key, _pause=False)


def _pointer_args(body):
    """Apply the same coordinate limits to HTTP and streaming input."""
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON object.")
    action = body.get("action")
    if action in ("left", "right"):
        return action, None, None
    if action == "move_relative":
        x, y = body.get("dx"), body.get("dy")
        low, high = -2, 2
    elif action in ("move", "tap"):
        x, y = body.get("x"), body.get("y")
        low, high = 0, 1
    else:
        raise ValueError("Unsupported pointer action.")
    if not all(type(v) in (float, int) and low <= v <= high for v in (x, y)):
        raise ValueError(f"Pointer coordinates must be numbers between {low} and {high}.")
    return action, x, y


def _remote_pointer(action: str, x: float | None = None,
                    y: float | None = None) -> None:
    """Move or click the local desktop pointer; callers validate the session."""
    from core.screenview import ensure_per_monitor_dpi
    ensure_per_monitor_dpi()

    if action in ("move", "move_relative"):
        if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Pointer coordinates must be finite numbers.")
        bounds = _remote_screen_bounds()
        if action == "move":
            if not 0.0 <= x <= 1.0 or not 0.0 <= y <= 1.0:
                raise ValueError("Pointer coordinates must be between 0 and 1.")
            px = round(bounds["left"] + x * max(0, bounds["width"] - 1))
            py = round(bounds["top"] + y * max(0, bounds["height"] - 1))
        else:
            if abs(x) > 2.0 or abs(y) > 2.0:
                raise ValueError("Relative pointer movement must be within two screens.")
            if platform.system() == "Windows":
                import ctypes
                from ctypes.wintypes import POINT
                point = POINT()
                if not ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                    raise OSError("Windows could not read the pointer.")
                current_x, current_y = point.x, point.y
            else:
                import pyautogui
                current_x, current_y = pyautogui.position()
            px = round(current_x + x * bounds["width"])
            py = round(current_y + y * bounds["height"])
            px = min(bounds["left"] + bounds["width"] - 1, max(bounds["left"], px))
            py = min(bounds["top"] + bounds["height"] - 1, max(bounds["top"], py))
        if platform.system() == "Windows":
            import ctypes
            if not ctypes.windll.user32.SetCursorPos(px, py):
                raise OSError("Windows could not move the pointer.")
        else:
            import pyautogui
            pyautogui.moveTo(px, py, duration=0, _pause=False)
        return

    if action not in ("left", "right"):
        raise ValueError("Unsupported pointer action.")
    import pyautogui
    pyautogui.click(button=action, _pause=False)


def _remote_volume_get() -> tuple[int, bool | None]:
    def read():
        from actions.computer_settings import mute_get, volume_get
        level = volume_get()
        if level is None:
            raise RuntimeError("The system volume is unavailable on this device.")
        return int(level), mute_get()
    return _with_remote_com(read)


def _remote_volume_set(level: int) -> tuple[int, bool | None]:
    def write():
        from actions.computer_settings import mute_get, volume_get, volume_set
        volume_set(level)
        current = volume_get()
        if current is None:
            raise RuntimeError("The volume change could not be verified.")
        if abs(current - level) > 2:
            raise RuntimeError(
                f"Volume verification failed (requested {level}%, got {current}%)."
            )
        return int(current), mute_get()
    return _with_remote_com(write)


def _remote_mute_set(muted: bool) -> tuple[int, bool | None]:
    def write():
        from actions.computer_settings import mute_get, mute_set, volume_get
        mute_set(muted)
        current = mute_get()
        if current is None or current != muted:
            raise RuntimeError("The mute change could not be verified.")
        level = volume_get()
        if level is None:
            raise RuntimeError("The system volume is unavailable on this device.")
        return int(level), current
    return _with_remote_com(write)


def _with_remote_com(callback):
    """Run Windows audio COM calls with a correctly scoped worker-thread apartment."""
    comtypes = None
    initialized = False
    if platform.system() == "Windows":
        import comtypes as _comtypes
        comtypes = _comtypes
        try:
            comtypes.CoInitialize()
            initialized = True
        except OSError:
            pass
    try:
        return callback()
    finally:
        if initialized:
            comtypes.CoUninitialize()


def _schedule_remote_power(action: str) -> str:
    """Schedule an explicitly confirmed shutdown/restart without invoking a shell."""
    if action not in ("shutdown", "restart"):
        raise ValueError("Action must be shutdown or restart.")
    if platform.system() == "Windows":
        command = ["shutdown.exe", "/s" if action == "shutdown" else "/r", "/t", "10"]
    elif platform.system() == "Darwin":
        script = ("tell application \"System Events\" to shut down"
                  if action == "shutdown"
                  else "tell application \"System Events\" to restart")
        command = ["osascript", "-e", script]
    elif platform.system() == "Linux":
        command = ["systemctl", "poweroff" if action == "shutdown" else "reboot"]
    else:
        raise RuntimeError(f"Power controls are not supported on {platform.system()}.")

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if platform.system() == "Windows" else 0
    result = subprocess.run(command, capture_output=True, text=True, timeout=10,
                            check=False, creationflags=flags)
    if result.returncode:
        detail = (result.stderr or result.stdout or "the operating system rejected the request").strip()
        raise RuntimeError(detail)
    return "Shutdown scheduled." if action == "shutdown" else "Restart scheduled."


_KEY_CHARS = [c for c in (string.ascii_uppercase + string.digits)
              if c not in ('O', 'I', 'L', '0', '1')]

# ── AES-256-CBC ───────────────────────────────────────────────────────────────
_AES_SALT = b'JARVIS-DASHBOARD-v1'


# Rounds for the pairing key -> AES key derivation.
#
# WHY THIS IS NOT ONE ROUND OF SHA-256, WHICH IS WHAT IT WAS
#     The pairing key is short because a person has to read it off a screen and
#     type it into a phone. Eight characters from a 31-letter alphabet is about
#     forty bits — fine against someone guessing at the login endpoint, which
#     is rate limited below, and NOT fine against someone who captured one
#     encrypted command and can guess offline as fast as their GPU allows.
#
#     At one round of SHA-256 that offline search is seconds. PBKDF2 at 200k
#     rounds makes each guess about five orders of magnitude more expensive
#     while costing this server ~80 ms once per session, at pairing time, where
#     nobody is waiting on a millisecond.
_KDF_ROUNDS = 200_000


def _derive_key(session_key: str) -> bytes:
    """Pairing key → 32-byte AES-256 key, deliberately slowly. See _KDF_ROUNDS."""
    return hashlib.pbkdf2_hmac(
        "sha256", session_key.encode("utf-8"), _AES_SALT, _KDF_ROUNDS, dklen=32
    )


def _decrypt(aes_key: bytes, enc_b64: str) -> str:
    """Decrypt base64(nonce[12] ‖ ciphertext‖tag) with AES-256-GCM.

    GCM RATHER THAN THE CBC THIS REPLACES
        CBC has no authentication. It hides a message and does nothing to stop
        one being CHANGED: an attacker on the same network can flip bits in the
        ciphertext and the server decrypts whatever falls out, with no way to
        tell. For a channel whose whole purpose is carrying commands to an
        assistant that opens applications and sends messages, "the text was
        secret" is the smaller half of what matters — "the text is the one that
        was sent" is the other half, and CBC never provided it.

        GCM authenticates as it decrypts. A single altered byte raises
        InvalidTag and the request is refused rather than obeyed.

    The old CBC path is not kept as a fallback on purpose. An attacker who can
    choose which format the server accepts can simply choose the weak one, and
    a downgrade left available is a downgrade that will be used.
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(enc_b64)
    if len(raw) < 13:
        raise ValueError("ciphertext too short to contain a nonce")
    nonce, payload = raw[:12], raw[12:]
    return AESGCM(aes_key).decrypt(nonce, payload, None).decode("utf-8")


_BLOCK_CACHE = None


def blocking_firewall_rules() -> list:
    """Inbound Windows BLOCK rules aimed at the interpreter running this app.

    Public, read-only and never elevated, so the interface can warn about the
    one failure that is invisible from inside the app: a block rule overrides
    every allow rule, so the server listens correctly and the phone still
    cannot reach it. Empty on every other platform and whenever nothing is
    blocked.

    -> [(rule name, program path), ...]
    """
    import sys
    if sys.platform != "win32":
        return []

    # Cached for the process. Reading every inbound rule costs about a second,
    # and this is called from the Qt thread when the Remote Control panel
    # opens — a second of frozen interface every time, for an answer that only
    # changes when somebody edits their firewall.
    global _BLOCK_CACHE
    if _BLOCK_CACHE is not None:
        return _BLOCK_CACHE
    import os
    import subprocess

    py_exe = sys.executable
    sibling = os.path.join(
        os.path.dirname(py_exe),
        "pythonw.exe" if py_exe.lower().endswith("python.exe") else "python.exe")
    wanted = {py_exe.lower()}
    if os.path.exists(sibling):
        wanted.add(sibling.lower())

    found: list = []
    try:
        r = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule",
             "name=all", "dir=in", "verbose"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=20,
        )
        name = program = None
        for line in r.stdout.splitlines():
            if line.startswith("Rule Name:"):
                name = line.split(":", 1)[1].strip()
                program = None
            elif line.startswith("Program:"):
                program = line.split(":", 1)[1].strip().lower()
            elif line.startswith("Action:"):
                if (name and program and program in wanted
                        and line.split(":", 1)[1].strip().lower() == "block"
                        and (name, program) not in found):
                    found.append((name, program))
    except Exception as exc:
        print(f"[Dashboard] could not read the firewall rules: {exc}")
    _BLOCK_CACHE = found
    return found


_ACCESS_ASKED = False


def report_network_access(*ports: int) -> bool:
    """Read-only, never elevated: can a phone reach the dashboard? Prints why
    not. Called at startup instead of fixing anything.

    WHY STARTUP NO LONGER FIXES IT
        It used to repair the firewall on every launch, and repairing it needs
        administrator rights — so the app greeted people with Windows' "allow
        this app to make changes to your device?" dialog before it had done
        anything. On a machine where a Windows firewall popup had once been
        cancelled, that block rule came back and so did the dialog, every
        single start. For an open-source app that is the worst first
        impression available: an unexplained request for admin. The repair now
        happens only when somebody opens REMOTE CONTROL — the one feature that
        needs it — where the dialog has an obvious reason.
    """
    import sys
    if sys.platform != "win32":
        return True
    try:
        blocked = blocking_firewall_rules()
    except Exception:
        return True
    if blocked:
        print("[Dashboard] Windows Firewall is blocking this Python from the "
              "network — the phone dashboard will not connect until that is "
              "fixed. Open REMOTE CONTROL to fix it (Windows will ask once).")
        return False
    return True


def fix_network_access(*ports: int) -> None:
    """Make the dashboard reachable from the phone — at most once per run,
    and only because the user asked for the phone dashboard."""
    global _ACCESS_ASKED
    if _ACCESS_ASKED:
        return
    _ACCESS_ASKED = True
    _ensure_network_access(*ports)


def _ensure_network_access(*ports: int) -> None:
    """Cross-platform, best-effort: open port in the OS firewall for LAN access.

    Runs in a background thread. Only ever reached through fix_network_access,
    i.e. from the user opening REMOTE CONTROL — never at startup.

    Windows : writes a .bat file, runs it elevated via Windows ShellExecuteW
              (native UAC dialog, guaranteed to appear). One-time setup.
    macOS   : osascript admin dialog if the Application Firewall is on.
    Linux   : pkexec GUI → sudo -n → prints manual command as fallback.
    """
    import sys, subprocess, os, tempfile, threading

    # ── Windows ──────────────────────────────────────────────────────────────
    if sys.platform == "win32":
        import ctypes, time

        # Every port in one pass. Called once per port, this asked for
        # elevation once per port — two UAC dialogs for one dashboard, and two
        # racing .bat files whose output interleaved into contradictory
        # messages on the console.
        port_rules = {pt: f"JARVIS Dashboard Port {pt}" for pt in ports}
        prog_rule  = "JARVIS Dashboard Python"

        # BOTH interpreters, because the app runs under either one.
        #
        # THIS IS THE BUG THAT MADE THE PHONE UNREACHABLE FROM THE SHORTCUT.
        #     Started from an editor the app runs under `python.exe`. The
        #     desktop shortcut targets `pythonw.exe`, so that there is no
        #     console window — a different executable, and Windows Firewall
        #     rules are per-executable. Allowing one said nothing about the
        #     other, and the symptom was a dashboard that worked when launched
        #     one way and "refused to connect" when launched the other, on the
        #     same machine and the same network.
        py_exe = sys.executable
        _sibling = os.path.join(os.path.dirname(py_exe),
                                "pythonw.exe" if py_exe.lower().endswith("python.exe")
                                else "python.exe")
        py_exes = [py_exe] + ([_sibling] if os.path.exists(_sibling) else [])

        def _netsh_rule_exists(name: str) -> bool:
            try:
                r = subprocess.run(
                    ["netsh", "advfirewall", "firewall", "show", "rule", f"name={name}"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
                )
                return r.returncode == 0 and "No rules match" not in r.stdout
            except Exception:
                return False

        def _network_is_public() -> bool:
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                     "(Get-NetConnectionProfile | "
                     "Where-Object {$_.NetworkCategory -eq 'Public'} | "
                     "Measure-Object).Count"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=6,
                )
                return r.stdout.strip() not in ("", "0")
            except Exception:
                return False

        # One implementation, at module scope — see blocking_firewall_rules().
        # There were briefly two, and they disagreed about their return type,
        # which surfaced as 'too many values to unpack' in the error path.
        blocked      = blocking_firewall_rules()
        missing_ports = [pt for pt, nm in port_rules.items()
                         if not _netsh_rule_exists(nm)]
        need_prog    = not _netsh_rule_exists(prog_rule)
        if _network_is_public():
            print("[Dashboard] This network is set to Public in Windows, which "
                  "blocks phones on it. If it is your own network, set it to "
                  "Private in Settings > Network & internet. JARVIS will not "
                  "change that for you — on public Wi-Fi it would expose this "
                  "computer.")
        need_private = False

        if blocked:
            print(f"[Dashboard] Windows is BLOCKING inbound connections to "
                  f"{', '.join(sorted(set(os.path.basename(e) for e in py_exes)))} "
                  f"({len(blocked)} block rule(s)). Your phone cannot reach the "
                  f"dashboard until those are removed — asking for permission "
                  f"to do that now.")

        if not missing_ports and not need_prog and not need_private and not blocked:
            return  # already fully configured

        # Build a .bat file — netsh + powershell, runs fast when elevated
        bat_lines = ["@echo off"]
        if need_private:
            bat_lines.append(
                'powershell -NoProfile -NonInteractive -Command "'
                'Get-NetConnectionProfile | '
                "Where-Object {$_.NetworkCategory -eq 'Public'} | "
                'Set-NetConnectionProfile -NetworkCategory Private"'
            )
        for pt in missing_ports:
            bat_lines.append(
                f'netsh advfirewall firewall add rule '
                f'name="{port_rules[pt]}" protocol=TCP dir=in '
                f'localport={pt} action=allow'
            )
        # Remove the blocks FIRST. Adding an allow rule beside a block rule
        # changes nothing at all — Windows resolves the conflict in the block's
        # favour — so this is the line that actually fixes the connection.
        for rule_name in blocked:
            bat_lines.append(
                f'netsh advfirewall firewall delete rule '
                f'name="{rule_name}" dir=in'
            )

        if need_prog or blocked:
            # One allow rule per interpreter. `add rule` with an existing name
            # appends rather than replacing, so deleting first keeps this from
            # accumulating a new copy on every launch.
            bat_lines.append(
                f'netsh advfirewall firewall delete rule name="{prog_rule}" dir=in'
            )
            for exe in py_exes:
                bat_lines.append(
                    f'netsh advfirewall firewall add rule '
                    f'name="{prog_rule}" dir=in action=allow '
                    f'program="{exe}" enable=yes'
                )

        # Say what will be attempted, so a UAC prompt nobody expected has a
        # reason attached to it in the terminal.
        if blocked:
            print("[Dashboard] The Windows prompt about to appear is JARVIS "
                  "removing those block rules. Declining it leaves the phone "
                  "dashboard unreachable, and nothing else is affected.")

        bat_body = "\r\n".join(bat_lines) + "\r\n"
        fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="jarvis_fw_")
        try:
            os.write(fd, bat_body.encode("mbcs"))   # Windows cmd.exe expects ANSI
            os.close(fd)
        except Exception:
            try:
                os.close(fd)
            except Exception:
                pass
            return

        # ── Try running directly (succeeds when already admin) ────────────────
        try:
            r = subprocess.run(
                [bat_path], capture_output=True, timeout=8, shell=True
            )
            if r.returncode == 0:
                print(f"[Dashboard] Firewall configured for {', '.join(str(pt) for pt in ports)}.")
                try:
                    os.unlink(bat_path)
                except Exception:
                    pass
                return
        except Exception:
            pass

        # ── ShellExecuteW: native UAC elevation (most reliable on Windows) ────
        # ShellExecuteW with verb "runas" always shows the UAC dialog regardless
        # of UAC level settings. Non-blocking — uvicorn is already running.
        print("[Dashboard] One-time network setup required.")
        print("[Dashboard] >>> A Windows security dialog will appear — click 'Yes' <<<")
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None,       # hwnd  (no parent window)
                "runas",    # verb  (request elevation)
                bat_path,   # file  (our .bat)
                None,       # params
                None,       # working dir
                0,          # SW_HIDE (run without a visible cmd window)
            )
            if int(ret) > 32:
                # ShellExecuteW returns immediately; bat finishes in ~1 second.
                # Sleep briefly so the rules are in place before the first retry.
                time.sleep(2)
                # CHECK, DO NOT ASSUME. ShellExecuteW succeeding means the
                # dialog was accepted, not that netsh did what was asked — and
                # the whole point of this release is not to report an outcome
                # nobody looked at.
                still = blocking_firewall_rules()
                if still:
                    print("[Dashboard] ⚠️  Windows is STILL blocking inbound "
                          "connections to this interpreter.")
                    print("[Dashboard] ⚠️  Remove these by hand in Windows "
                          "Defender Firewall > Inbound Rules: "
                          + ", ".join(sorted({n for n, _ in still})))
                else:
                    print(f"[Dashboard] Network setup complete — "
                          f"{', '.join(str(pt) for pt in ports)} open.")
                    print("[Dashboard] Refresh your phone browser to connect.")
            else:
                print("[Dashboard] Setup was not allowed.")
                if blocked:
                    print("[Dashboard] Your phone CANNOT reach the dashboard "
                          "until this is done: Windows has block rules for "
                          + ", ".join(sorted({n for n, _ in blocked}))
                          + " which override every allow rule.")
                    print("[Dashboard] Either restart JARVIS and accept the "
                          "prompt, or delete those rules in Windows Defender "
                          "Firewall > Inbound Rules.")
                else:
                    print("[Dashboard] Phone connections may fail until JARVIS "
                          "is run as Administrator.")
        except Exception as e:
            print(f"[Dashboard] Firewall setup error: {e}")
        finally:
            # Cleanup after the bat has had time to run
            def _cleanup(path: str) -> None:
                time.sleep(5)
                try:
                    os.unlink(path)
                except Exception:
                    pass
            threading.Thread(target=_cleanup, args=(bat_path,), daemon=True).start()
        return

    # ── macOS ─────────────────────────────────────────────────────────────────
    if sys.platform == "darwin":
        fw_ctl = "/usr/libexec/ApplicationFirewall/socketfilterfw"
        try:
            r = subprocess.run(
                [fw_ctl, "--getglobalstate"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            )
            if "disabled" in r.stdout.lower():
                return  # firewall off — nothing to do

            py = sys.executable
            listed = subprocess.run(
                [fw_ctl, "--listapps"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            )
            if py in listed.stdout:
                return  # already allowed

            print("[Dashboard] One-time network setup — enter your password in the macOS dialog.")
            subprocess.run(
                ["osascript", "-e",
                 f'do shell script "{fw_ctl} --add {py} && {fw_ctl} --unblockapp {py}"'
                 f' with administrator privileges'],
                timeout=60,
            )
        except Exception:
            pass  # macOS firewall is off by default — silent failure is fine
        return

    # ── Linux ─────────────────────────────────────────────────────────────────
    def _privileged(cmd: list[str]) -> bool:
        for prefix in (["pkexec"], ["sudo", "-n"]):
            try:
                r = subprocess.run(prefix + cmd, capture_output=True, timeout=30)
                if r.returncode == 0:
                    return True
            except Exception:
                pass
        return False

    try:  # ufw
        r = subprocess.run(["ufw", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        if "active" in r.stdout.lower():
            if _privileged(["ufw", "allow", f"{port}/tcp"]):
                print(f"[Dashboard] ufw: port {port} allowed.")
            else:
                print(f"[Dashboard] Run manually:  sudo ufw allow {port}/tcp")
            return
    except FileNotFoundError:
        pass

    try:  # firewalld
        r = subprocess.run(
            ["firewall-cmd", "--state"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
        )
        if "running" in r.stdout.lower():
            ok = (_privileged(["firewall-cmd", "--add-port", f"{port}/tcp", "--permanent"])
                  and _privileged(["firewall-cmd", "--reload"]))
            if ok:
                print(f"[Dashboard] firewalld: port {port} allowed.")
            else:
                print(f"[Dashboard] Run manually:  sudo firewall-cmd --add-port={port}/tcp --permanent && sudo firewall-cmd --reload")
            return
    except FileNotFoundError:
        pass

    try:  # iptables (not persistent but works until reboot)
        r = subprocess.run(["iptables", "-L", "INPUT", "-n"], capture_output=True, timeout=5)
        if r.returncode == 0:
            if _privileged(["iptables", "-A", "INPUT", "-p", "tcp", "--dport", str(port), "-j", "ACCEPT"]):
                print(f"[Dashboard] iptables: port {port} opened.")
            else:
                print(f"[Dashboard] Run manually:  sudo iptables -A INPUT -p tcp --dport {port} -j ACCEPT")
    except FileNotFoundError:
        pass  # no iptables means firewall is probably off — nothing to do




# ── helpers ───────────────────────────────────────────────────────────────────

def _wake_profile(ip):
    """Use the interface on the active LAN. Keep its addresses off the cloud."""
    import ipaddress
    import psutil
    for addresses in psutil.net_if_addrs().values():
        ipv4 = next((a for a in addresses if a.family == socket.AF_INET and a.address == ip), None)
        mac = next((a.address for a in addresses if a.family == psutil.AF_LINK), "")
        if ipv4 and ipv4.netmask and re.fullmatch(r"(?:[a-fA-F0-9]{2}[:-]){5}[a-fA-F0-9]{2}", mac):
            network = ipaddress.ip_interface(ip + "/" + ipv4.netmask).network
            return dict(name="Jarvis", mac=mac.upper().replace("-", ":"),
                        ip=ip, broadcast=str(network.broadcast_address), port=9)
    raise ValueError("Scheda di rete non disponibile")


def _local_ip() -> str:
    """Return the best LAN-facing IPv4 address, no internet required."""
    # Method 1: route trick (fast, works when internet is available)
    for probe in ("8.8.8.8", "1.1.1.1", "192.168.1.1"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect((probe, 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith(("127.", "169.254.")):
                return ip
        except Exception:
            pass

    # Method 2: hostname resolution (works offline on most systems)
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if not ip.startswith(("127.", "169.254.")):
            return ip
    except Exception:
        pass

    # Method 3: enumerate all interfaces (fully offline, no external deps)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except Exception:
        pass

    return "127.0.0.1"


def local_name():
    return socket.gethostname().split(".")[0].lower() + ".local"


def _ensure_certs() -> bool:
    """Prepare HTTPS before binding. Preserve user-supplied certificates."""
    certs = BASE_DIR / "config" / "certs"
    key_p = certs / "jarvis.key"
    crt_p = certs / "jarvis.crt"

    try:
        import datetime
        import ipaddress
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        print("[Dashboard] cryptography not installed — HTTPS unavailable.")
        print("[Dashboard] For HTTPS run:  pip install cryptography")
        return False

    try:
        certs.mkdir(parents=True, exist_ok=True)
        key = None

        who = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "JARVIS Dashboard"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "JARVIS"),
        ])

        # The SAN has to cover every address the phone might use: the LAN IP the
        # QR code encodes, plus localhost when testing on the machine itself.
        alt = [x509.DNSName("localhost"), x509.DNSName(local_name()),
               x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]
        try:
            lan = _local_ip()
            if not lan.startswith("127."):
                alt.append(x509.IPAddress(ipaddress.IPv4Address(lan)))
        except Exception:
            pass          # no LAN address resolvable — localhost entries still work

        # Timezone-aware UTC: datetime.utcnow() is deprecated from Python 3.12 on,
        # and the builder normalises aware values to UTC itself.
        now = datetime.datetime.now(datetime.timezone.utc)
        if key_p.exists() and crt_p.exists():
            current = x509.load_pem_x509_certificate(crt_p.read_bytes())
            if current.subject != who or current.issuer != who:
                return True  # User-provided certificate
            names = current.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            if all(item in names for item in alt) and current.not_valid_after_utc > now + datetime.timedelta(days=1):
                return True
            key = serialization.load_pem_private_key(key_p.read_bytes(), password=None)
        if key is None:
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cert = (
            x509.CertificateBuilder()
            .subject_name(who)
            .issuer_name(who)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256())
        )

        if not key_p.exists() or not crt_p.exists():
            key_p.write_bytes(key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            ))
        crt_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

        try:
            import os as _os
            _os.chmod(key_p, 0o600)   # best effort — largely a no-op on Windows
        except Exception:
            pass

        print(f"[Dashboard] Generated a self-signed certificate for this machine: {certs}")
        return True
    except Exception as e:
        print(f"[Dashboard] Certificate generation failed ({e}) — HTTPS unavailable.")
        return False


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


# ── DashboardServer ───────────────────────────────────────────────────────────

# How long an auth token stays valid, and how many failed logins an address
# gets before it has to wait.
#
# The old code had neither. A token, once issued, worked until the process
# ended — no expiry, no logout — and /login accepted unlimited guesses at the
# pairing key as fast as a script could send them. Eight characters is a large
# space, but "large" is not the same as "let them try forever": the point of a
# limit is that an attacker's cost grows while a person who mistypes their key
# twice never notices it exists.
_TOKEN_TTL_SECONDS = 12 * 3600
_LOGIN_MAX_TRIES   = 6
_LOGIN_WINDOW      = 300.0      # seconds the counter looks back over
_LOGIN_LOCKOUT     = 300.0      # seconds an address waits after using them up
_PHONE_AUDIO_MIME_TYPE = "audio/pcm;rate=16000"


class _Throttle:
    """Failed-attempt counter, per client address.

    Deliberately tiny and in memory: it protects a pairing key that is itself
    only alive for ten minutes, so nothing here needs to survive a restart.
    Successful logins clear the count, which keeps a household on one address
    from locking itself out because somebody fumbled the code once.
    """

    def __init__(self):
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked_for(self, who: str) -> float:
        """Seconds this address must wait, or 0."""
        now = time.time()
        with self._lock:
            tries = [t for t in self._fails.get(who, []) if now - t < _LOGIN_WINDOW]
            self._fails[who] = tries
            if len(tries) < _LOGIN_MAX_TRIES:
                return 0.0
            return max(0.0, _LOGIN_LOCKOUT - (now - tries[-1]))

    def record_failure(self, who: str) -> None:
        with self._lock:
            self._fails.setdefault(who, []).append(time.time())

    def clear(self, who: str) -> None:
        with self._lock:
            self._fails.pop(who, None)


class DashboardServer:

    def __init__(self):
        self.phones = None
        self._generation = 0
        self._ip = _local_ip()
        self._server = None
        self._interrupt_callback = None
        self._mobile_html = _read("mobile.html")
        # token -> issued-at. A set had no way to expire anything; this does,
        # and `_auth` sweeps as it reads so nothing has to run a timer.
        self._tokens: dict[str, float]    = {}
        self._token_keys: dict[str, str]  = {}   # auth_token → session_key
        self._aes_cache:  dict[str, bytes]= {}   # session_key → AES bytes
        self._clients: set[WebSocket] = set()
        self._chat_tokens = {}
        self._active_websockets: set[WebSocket] = set()
        self._history: list[dict]         = []
        self._command_queue               = asyncio.Queue()
        self._wake_callback               = None
        self._sleep_callback              = None
        self._connect_callback            = None
        self._pending_keys: dict[str, float] = {}
        self._throttle                    = _Throttle()
        self._device_sessions: dict[str, dict] = {}  # device_token → {session_key}
        self._phone_audio_queue: asyncio.Queue    = asyncio.Queue(maxsize=24)
        self._phone_audio_out_queue: asyncio.Queue = asyncio.Queue(maxsize=10)
        self._phone_audio_websocket: WebSocket | None = None
        self.room_writer = None
        self._phone_audio_active = False
        self._screen_stream_active = False
        self._remote_action_lock = threading.Lock()
        self._uploads_dir                 = UPLOADS_DIR
        self._latest_upload_path: Path | None = None
        # Set by serve() when the port could not be taken, so the UI can say
        # why the QR code leads nowhere instead of showing it regardless.
        self._bind_error: str = ""
        self._app_html                    = _read("app.html")
        self._plugin_registry             = None
        self._ha_manager                  = None
        self._event_loop                  = None
        self._ha_listener_attached        = False
        self.app                          = self._build_app()

    def set_plugin_registry(self, registry) -> None:
        self._plugin_registry = registry

    def _on_ha_event(self, payload: dict) -> None:
        loop = self._event_loop
        if loop is None or loop.is_closed() or not self._clients:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(payload), loop)
        except Exception:
            pass

    def set_ha_manager(self, manager) -> None:
        if self._ha_manager is not None and self._ha_listener_attached:
            try:
                self._ha_manager.remove_listener(self._on_ha_event)
            except Exception:
                pass
            self._ha_listener_attached = False
        self._ha_manager = manager
        if manager is not None and hasattr(manager, "add_listener"):
            manager.add_listener(self._on_ha_event)
            self._ha_listener_attached = True

    def _get_ha(self):
        if self._ha_manager is None:
            from plugins._ha_core import get_manager
            self.set_ha_manager(get_manager())
        return self._ha_manager

    # ── one-time key management ───────────────────────────────────────────

    def new_key(self, expiry_secs: int = 600) -> str:
        now = time.time()
        self._pending_keys.clear()  # only the most recent on-screen QR is valid
        key = ''.join(secrets.choice(_KEY_CHARS) for _ in range(8))
        self._pending_keys[key] = now + expiry_secs
        return key

    def latest_upload_path(self) -> str | None:
        path = self._latest_upload_path
        return str(path) if path is not None and path.is_file() else None

    def get_url(self) -> str:
        return f"https://{self._ip}:{SECURE_PORT}"

    def get_manual_url(self) -> str:
        return f"https://{local_name()}:{SECURE_PORT}"

    def remote_info(self):
        """Read-only snapshot for the desktop. No event-loop job or credential needed."""
        if self._bind_error:
            return self._bind_error
        if not self._server or not self._server.started:
            return None
        url = self.get_url()
        return (url, "", url, self.get_manual_url(), "", self.has_connected_clients())

    def pairing(self):
        if self._bind_error or not self._server or not self._server.started:
            raise RuntimeError(self._bind_error or "Avvio del server HTTPS in corso")
        key = self.new_key()
        url = self.get_url()
        return (url, key, f"{url}/#pair={key}", self.get_manual_url(), "",
                self.has_connected_clients())

    def _aes_key(self, session_key: str) -> bytes:
        if session_key not in self._aes_cache:
            self._aes_cache[session_key] = _derive_key(session_key)
        return self._aes_cache[session_key]

    def _decrypt(self, token: str, enc_b64: str) -> str | None:
        sk = self._token_keys.get(token)
        if not sk:
            return None
        try:
            return _decrypt(self._aes_key(sk), enc_b64)
        except Exception:
            return None

    # ── callbacks ────────────────────────────────────────────────────────

    def set_wake_callback(self, fn) -> None:
        self._wake_callback = fn

    def set_sleep_callback(self, fn) -> None:
        self._sleep_callback = fn

    def set_connect_callback(self, fn) -> None:
        self._connect_callback = fn

    def trust_store(self):
        self.phones = Phones(BASE_DIR)
        self._device_sessions = self.phones.load()

    def has_connected_clients(self) -> bool:
        from dashboard import room
        return bool(self._clients or self._device_sessions or (self.phones and room.paired()))

    async def disconnect_clients(self) -> int:
        self._tokens.clear()
        self._token_keys.clear()
        self._aes_cache.clear()
        self._pending_keys.clear()
        self._device_sessions.clear()
        self._generation += 1
        if self.phones:
            self.phones.forget()
            from dashboard import room
            room.revoke()
        if self.room_writer is not None:
            self.room_writer.close()
            self.room_writer = None
        self._phone_audio_active = False
        self._phone_audio_websocket = None
        self._clients.clear()
        self._chat_tokens.clear()
        self._history.clear()

        for queue in (
            self._command_queue,
            self._phone_audio_queue,
            self._phone_audio_out_queue,
        ):
            while not queue.empty():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

        clients = tuple(self._active_websockets)
        self._active_websockets.clear()

        async def close_client(websocket: WebSocket) -> None:
            try:
                await websocket.close(code=4001, reason="Disconnected by PC owner")
            except (RuntimeError, WebSocketDisconnect):
                pass

        results = await asyncio.gather(
            *(close_client(websocket) for websocket in clients),
            return_exceptions=True,
        )
        failure = next((result for result in results if isinstance(result, Exception)), None)
        if failure is not None:
            raise RuntimeError(f"Could not close a remote connection: {failure}") from failure
        return len(clients)

    # ── broadcast ────────────────────────────────────────────────────────

    async def broadcast(self, msg: dict) -> None:
        if msg.get("type")!="agenda_due":
            self._history.append(msg)
        if len(self._history) > 300:
            self._history = self._history[-300:]
        dead: set[WebSocket] = set()
        for ws in list(self._clients):
            try:
                issued = self._tokens.get(self._chat_tokens.get(ws))
                if issued is None or time.time()-issued > _TOKEN_TTL_SECONDS:
                    dead.add(ws)
                    await ws.close(code=4001)
                    continue
                await ws.send_json(msg)
            except Exception:
                dead.add(ws)
        self._clients -= dead

    def queue_phone_audio(self, data: bytes) -> None:
        """Queue one assistant PCM chunk for the explicitly connected phone mic."""
        if self._phone_audio_websocket is None and self.room_writer is None:
            return
        if self._phone_audio_out_queue.full():
            try:
                self._phone_audio_out_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self._phone_audio_out_queue.put_nowait(data)
        except asyncio.QueueFull:
            pass

    def flush_phone_audio(self) -> None:
        """Discard queued assistant audio and tell the phone to stop playback."""
        if self._phone_audio_websocket is None and self.room_writer is None:
            return
        while not self._phone_audio_out_queue.empty():
            try:
                self._phone_audio_out_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        self._phone_audio_out_queue.put_nowait(_PHONE_AUDIO_FLUSH)

    # ── FastAPI app ───────────────────────────────────────────────────────

    def _build_app(self) -> "FastAPI":
        app = FastAPI(docs_url=None, redoc_url=None)

        def _valid(tok: str) -> bool:
            """Is this token live? Expired ones are dropped as they are found,
            which keeps the sweep free and needs no background timer."""
            if not tok:
                return False
            issued = self._tokens.get(tok)
            if issued is None:
                return False
            if time.time() - issued > _TOKEN_TTL_SECONDS:
                self._tokens.pop(tok, None)
                self._token_keys.pop(tok, None)
                return False
            return True

        def _auth(req: Request) -> bool:
            return _valid(req.headers.get("authorization", "")
                          .removeprefix("Bearer ").strip())

        def _who(req: Request) -> str:
            """The client address a throttle counts against."""
            return (getattr(getattr(req, "client", None), "host", "") or "unknown")

        @app.get("/login", response_class=HTMLResponse)
        async def login_page():
            return HTMLResponse(self._mobile_html)

        @app.get("/remote-tools", response_class=HTMLResponse)
        async def remote_tools():
            from core.phone_agenda import ORIGIN
            return HTMLResponse(self._mobile_html, headers={
                "Content-Security-Policy": f"frame-ancestors {ORIGIN}",
                "Cache-Control":"no-store", "Referrer-Policy":"no-referrer"})

        @app.get("/", response_class=HTMLResponse)
        async def mobile():
            return HTMLResponse(self._mobile_html, headers={
                "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY", "Permissions-Policy": "microphone=(self)"})

        @app.get("/manifest.webmanifest")
        async def manifest():
            return JSONResponse({"name":"JARVIS Remote", "short_name":"JARVIS",
                                 "start_url":"/", "display":"standalone", "theme_color":"#040d24",
                                 "background_color":"#040d24",
                                 "icons":[{"src":"/icon.png","sizes":"512x512","type":"image/png"}]},
                                media_type="application/manifest+json")

        @app.get("/icon.png")
        async def icon():
            return FileResponse(STATIC_DIR / "icon.png")

        @app.post("/api/interrupt")
        async def interrupt(req: Request):
            if not _auth(req):
                return JSONResponse({"ok": False}, status_code=401)
            if not self._interrupt_callback:
                return JSONResponse({"ok": False}, status_code=503)
            self._interrupt_callback()
            return {"ok": True}

        @app.get("/console", response_class=HTMLResponse)
        async def index():
            # Auth is handled client-side via sessionStorage bearer token.
            # Server-side header auth can't work here because browser navigations
            # don't send custom headers (location.href doesn't carry Authorization).
            html = (self._app_html
                    .replace("__IP__", self._ip)
                    .replace("__PORT__", str(SECURE_PORT)))
            from core.phone_agenda import ORIGIN
            return HTMLResponse(html, headers={
                "Content-Security-Policy": f"frame-ancestors 'self' {ORIGIN}",
                "Cache-Control":"no-store"})

        def grant(*, remember=True):
            tok,dev,key = (secrets.token_urlsafe(32) for _ in range(3))
            if remember:
                if self.phones:
                    self.phones.remember(digest(dev),key)
                self._pending_keys.clear()
                self._device_sessions[digest(dev)] = {"session_key":key}
            self._tokens[tok] = time.time()
            self._token_keys[tok] = key
            if self._connect_callback:
                self._connect_callback()
            return JSONResponse({"ok":True,"token":tok,"device":dev if remember else None,"key":key},
                                headers={"Cache-Control":"no-store"})

        @app.post("/dashboard-login")
        async def dashboard_login(req: Request):
            from core import phone_agenda, inputlock
            if inputlock.held():
                return JSONResponse({}, 423)
            if req.headers.get("content-type") != "application/json":
                return JSONResponse({}, 400)
            who = _who(req)
            if self._throttle.blocked_for(who) > 0:
                return JSONResponse({}, 429)
            try:
                ticket = (await req.json()).get("ticket")
            except (ValueError, AttributeError):
                return JSONResponse({}, 400)
            if not isinstance(ticket, str) or len(ticket)!=36 or any(c not in "abcdef0123456789-" for c in ticket):
                return JSONResponse({}, 400)
            generation = self._generation
            try:
                result = await asyncio.to_thread(phone_agenda.request,"pc-redeem",{"ticket":ticket})
            except Exception:
                result = {}
            if not result.get("ok") or self._generation!=generation or inputlock.held():
                self._throttle.record_failure(who)
                return JSONResponse({}, 401)
            self._throttle.clear(who)
            return grant(remember=False)

        @app.get("/scene.js")
        async def scene_script():
            return FileResponse(STATIC_DIR/"scene.js", media_type="application/javascript")

        @app.get("/shelf.js")
        async def shelf_script():
            return FileResponse(STATIC_DIR/"shelf.js", media_type="application/javascript")

        @app.get("/shelf.css")
        async def shelf_style():
            return FileResponse(STATIC_DIR/"shelf.css", media_type="text/css")

        @app.post("/api/shelf/{operation}")
        async def shelf(req: Request, operation: str):
            from core import inputlock, notch
            if not _auth(req):
                return JSONResponse({},401)
            if inputlock.held():
                return JSONResponse({},423)
            try:
                if operation=="list":
                    return {"items":await asyncio.to_thread(notch.items)}
                if operation=="put":
                    if not _UPLOAD_OK:
                        return JSONResponse({},503)
                    if not 0 < int(req.headers.get("content-length",0)) <= notch.MAX_SIZE+65536:
                        return JSONResponse({},413)
                    async with req.form(max_files=1, max_fields=1) as form:
                        file = form["file"]
                        content = await file.read(notch.MAX_SIZE+1)
                        if len(content)>notch.MAX_SIZE:
                            return JSONResponse({},413)
                        if inputlock.held() or not _auth(req):
                            return JSONResponse({},423)
                        return await asyncio.to_thread(notch.put,file.filename,content)
                key = (await req.json())["id"]
                if operation=="read":
                    payload = await asyncio.to_thread(notch.read,key)
                    return Response(payload, media_type="application/octet-stream",
                                    headers={"Content-Disposition":"attachment","Cache-Control":"no-store",
                                             "X-Content-Type-Options":"nosniff"})
                if operation=="delete":
                    await asyncio.to_thread(notch.delete,key)
                    return {"ok":True}
                return JSONResponse({},404)
            except FileNotFoundError:
                return JSONResponse({},404)
            except (TypeError,KeyError,AttributeError,ValueError):
                return JSONResponse({"error":"File non valido o notch pieno."},400)

        @app.get("/sw.js")
        async def service_worker():
            return FileResponse(STATIC_DIR/"sw.js",media_type="application/javascript",
                                headers={"Cache-Control":"no-cache"})

        @app.post("/api/push")
        async def push(req: Request):
            if not _auth(req) or not self.phones:
                return JSONResponse({},401)
            key=self._token_keys[req.headers["authorization"].removeprefix("Bearer ").strip()]
            body=await req.json()
            try:
                if "subscription" in body:
                    sub=body["subscription"]
                    self.phones.subscribe(key,sub)
                    if sub:
                        self.phones.enqueue(secrets.token_hex(8),"Jarvis","Notifiche attivate sul telefono.",key)
                return {"key":self.phones.public_key()}
            except (TypeError,KeyError,ValueError,AttributeError):
                return JSONResponse({},400)

        @app.post("/api/agenda")
        async def agenda(req: Request):
            from core import alerts, inputlock
            if not _auth(req) or inputlock.held():
                return JSONResponse({},403)
            body=await req.json()
            try:
                if "cancel" in body:
                    await asyncio.to_thread(alerts.cancel,int(body["cancel"]))
                elif "kind" in body:
                    await asyncio.to_thread(alerts.create,body)
                rows=await asyncio.to_thread(alerts.agenda_rows)
                return {"items":rows, "sync":await asyncio.to_thread(alerts.phone_status)}
            except (ValueError,TypeError,OverflowError):
                return JSONResponse({},400)

        @app.post("/login")
        async def login(req: Request):
            from core import inputlock
            if inputlock.held():
                return JSONResponse({},423)
            who  = _who(req)
            wait = self._throttle.blocked_for(who)
            if wait > 0:
                # 429 rather than 401 on purpose: it tells an honest user why
                # their correct key was refused, and it tells a script that
                # guessing is not working.
                return JSONResponse(
                    {"ok": False,
                     "error": f"Too many attempts. Try again in "
                              f"{int(wait) + 1} seconds."},
                    status_code=429,
                )
            body    = await req.json()
            entered = str(body.get("pin", "")).strip().upper()
            now     = time.time()
            if entered in self._pending_keys and self._pending_keys[entered] > now:
                self._throttle.clear(who)
                del self._pending_keys[entered]          # one-time use
                return grant()
            self._throttle.record_failure(who)
            return JSONResponse({"ok": False, "error": "Invalid or expired key"},
                                status_code=401)

        @app.post("/api/device-login")
        async def device_login_ep(req: Request):
            """Return a fresh auth token for a previously paired device token."""
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"ok": False}, status_code=400)
            dev_tok = digest(str(body.get("device_token") or "").strip())
            if not dev_tok or dev_tok not in self._device_sessions:
                return JSONResponse({"ok": False}, status_code=401)
            session_key = self._device_sessions[dev_tok]["session_key"]
            tok = secrets.token_urlsafe(32)
            self._tokens[tok] = time.time()
            self._token_keys[tok] = session_key
            self._aes_key(session_key)
            asyncio.create_task(self.broadcast(
                {"type": "sys", "text": "Known device reconnected automatically."}
            ))
            return JSONResponse({"ok": True, "token": tok, "key": session_key})

        @app.post("/api/logout")
        async def logout(req: Request):
            if not _auth(req):
                return JSONResponse({"ok": False}, status_code=401)
            token = req.headers["authorization"].removeprefix("Bearer ").strip()
            key = self._token_keys.pop(token, None)
            self._tokens.pop(token, None)
            for device, info in tuple(self._device_sessions.items()):
                if info.get("session_key") == key:
                    del self._device_sessions[device]
                    if self.phones:
                        self.phones.forget(device)
            for other, session in tuple(self._token_keys.items()):
                if session == key:
                    self._tokens.pop(other,None)
                    self._token_keys.pop(other,None)
            return {"ok": True}

        @app.post("/api/revoke-devices")
        async def revoke_devices(req: Request):
            """Invalidate all persistent device tokens (admin action)."""
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            # ALSO drop the live tokens, which this did not do.
            #
            # It cleared the remembered devices and left every session those
            # devices had already opened working until the app restarted — so
            # "revoke all devices" revoked nothing anybody was currently using,
            # which is the one case somebody presses it for.
            #
            # The caller's own token is kept, or pressing the button would log
            # out the person who pressed it.
            mine  = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            count = len(self._device_sessions)
            live  = len(self._tokens) - (1 if mine in self._tokens else 0)
            self._device_sessions.clear()
            self._generation += 1
            if self.phones:
                self.phones.forget()
            keep = self._tokens.get(mine)
            self._tokens.clear()
            self._token_keys = {k: v for k, v in self._token_keys.items() if k == mine}
            if keep is not None:
                self._tokens[mine] = keep
            return JSONResponse({"ok": True, "revoked": count, "sessions_ended": live})

        @app.post("/api/command")
        async def command(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body  = await req.json()
            token = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            enc   = body.get("enc", "")
            if enc:
                text = self._decrypt(token, enc)
                if text is None:
                    return JSONResponse({"error": "Decryption failed"}, status_code=400)
            else:
                text = (body.get("text") or "").strip()
            if text:
                await self._command_queue.put(text)
                if self._wake_callback:
                    self._wake_callback()
            return JSONResponse({"ok": True})

        @app.post("/api/wake")
        async def wake_ep(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if not self._wake_callback:
                return JSONResponse({"error": "Wake control is unavailable"}, status_code=503)
            self._wake_callback()
            return JSONResponse({"ok": True})

        @app.post("/api/sleep")
        async def sleep_ep(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if not self._sleep_callback:
                return JSONResponse({"error": "Sleep control is unavailable"}, status_code=503)
            if self._sleep_callback() is False:
                return JSONResponse(
                    {"error": "Enable wake word before putting JARVIS to sleep"},
                    status_code=409,
                )
            return JSONResponse({"ok": True})

        # ── Authenticated phone remote controls ────────────────────────────

        @app.get("/api/remote/info")
        async def remote_info(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                bounds = await asyncio.to_thread(_remote_screen_bounds)
                return JSONResponse({
                    "ok": True,
                    "platform": platform.system(),
                    "screen": [bounds["width"], bounds["height"]],
                    "version": 2,
                    "pointer_stream": True,
                    "width": bounds["width"],
                    "height": bounds["height"],
                    "left": bounds["left"],
                    "top": bounds["top"],
                })
            except ModuleNotFoundError as exc:
                return JSONResponse(
                    {"error": f"Remote screen tools are unavailable: {exc.name}"},
                    status_code=503,
                )
            except Exception as exc:
                print(f"[Dashboard] Remote screen info failed: {exc}")
                return JSONResponse({"error": f"Could not read desktop bounds: {exc}"},
                                    status_code=500)

        @app.get("/api/remote/screen")
        async def remote_screen(req: Request):
            from core import inputlock
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if inputlock.held():
                return JSONResponse({"error": "PC bloccato."}, status_code=423)
            try:
                image, bounds = await asyncio.to_thread(_capture_remote_screen)
                return Response(
                    content=image,
                    media_type="image/jpeg",
                    headers={
                        "Cache-Control": "no-store, no-cache, must-revalidate",
                        "X-Screen-Width": str(bounds["width"]),
                        "X-Screen-Height": str(bounds["height"]),
                    },
                )
            except ModuleNotFoundError as exc:
                return JSONResponse(
                    {"error": f"Screen viewing requires the '{exc.name}' package."},
                    status_code=503,
                )
            except Exception as exc:
                print(f"[Dashboard] Remote screen capture failed: {exc}")
                return JSONResponse({"error": f"Screen capture failed: {exc}"},
                                    status_code=500)

        @app.websocket("/ws/remote-screen")
        async def remote_screen_ws(websocket: WebSocket, token: str = ""):
            from core import inputlock
            def allowed():
                return _valid(token.strip()) and not inputlock.held()
            if not allowed():
                await websocket.close(code=4001)
                return
            if self._screen_stream_active:
                await websocket.close(code=1013, reason="Screen stream already active")
                return
            self._screen_stream_active = True
            executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="remote-screen-capture"
            )
            capture = feedback = None
            sent, received = 0, None
            room = asyncio.Event()

            async def acknowledgements():
                nonlocal received
                try:
                    while True:
                        msg = await websocket.receive_json()
                        count = msg.get("received") if isinstance(msg, dict) else None
                        if type(count) is int and (received or 0) <= count <= sent:
                            received = count
                            room.set()
                except (WebSocketDisconnect, ValueError, RuntimeError):
                    pass
                finally:
                    room.set()

            try:
                await websocket.accept()
                self._active_websockets.add(websocket)
                loop = asyncio.get_running_loop()
                feedback = asyncio.create_task(acknowledgements())
                capture = await loop.run_in_executor(
                    executor, _open_remote_screen_capture
                )
                next_frame = loop.time()
                compact_until = 0
                while not feedback.done():
                    await asyncio.sleep(max(0.0, next_frame - loop.time()))
                    # Bound queued JPEGs on slow links. Older clients without
                    # acknowledgements still use the socket's backpressure.
                    if received is not None and sent-received >= 10:
                        room.clear()
                        compact_until = loop.time()+3
                        try:
                            await asyncio.wait_for(room.wait(), 4)
                        except TimeoutError:
                            await websocket.close(code=1011)
                            return
                    if feedback.done():
                        return
                    if not allowed():
                        await websocket.close(code=4001)
                        return
                    now = loop.time()
                    next_frame = max(next_frame+1/60, now)
                    size, quality = ((640, 360), 42) if now<compact_until else ((960, 540), 50)
                    image, bounds = await loop.run_in_executor(
                        executor, _capture_remote_screen, capture, size, quality,
                        False, True
                    )
                    if not allowed() or feedback.done():
                        break
                    if not sent:
                        await websocket.send_json({"type":"info", "width":bounds["width"],
                                                   "height":bounds["height"], "fps":60, "ack":True})
                    sent += 1
                    await websocket.send_bytes(image)
            except WebSocketDisconnect:
                pass
            except Exception as exc:
                print(f"[Dashboard] Remote screen stream failed: {exc}")
                try:
                    await websocket.send_json({"type": "error", "text": str(exc)})
                except Exception:
                    pass
            finally:
                self._active_websockets.discard(websocket)
                self._screen_stream_active = False
                if feedback:
                    feedback.cancel()
                    await asyncio.gather(feedback, return_exceptions=True)
                if capture is not None:
                    try:
                        await asyncio.get_running_loop().run_in_executor(
                            executor, _close_remote_screen_capture, capture
                        )
                    except Exception as exc:
                        print(f"[Dashboard] Could not close screen capture: {exc}")
                await asyncio.to_thread(executor.shutdown, wait=True)

        def perform_pointer_action(token, body):
            from core import inputlock
            key = isinstance(body, dict) and body.get("action")=="key"
            if key:
                if not isinstance(body.get("key"),str) or body["key"] not in _REMOTE_KEYS:
                    raise ValueError("Tasto non disponibile.")
            else:
                action, x, y = _pointer_args(body)
            with self._remote_action_lock:
                if inputlock.held() or not _valid(token):
                    raise PermissionError("Controllo del PC sospeso.")
                if key:
                    _remote_key(body["key"])
                elif action=="tap":
                    _remote_pointer("move", x, y)
                    _remote_pointer("left", None, None)
                else:
                    _remote_pointer(action, x, y)

        @app.post("/api/remote/mouse")
        async def remote_mouse(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"error": "Expected a JSON request body."},
                                    status_code=400)
            token = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            try:
                await asyncio.to_thread(perform_pointer_action, token, body)
                return JSONResponse({"ok": True})
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=423)
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except Exception as exc:
                print(f"[Dashboard] Remote pointer action failed: {exc}")
                return JSONResponse({"error": f"Pointer action failed: {exc}"},
                                    status_code=500)

        @app.get("/api/remote/volume")
        async def remote_volume_get(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                level, muted = await asyncio.to_thread(_remote_volume_get)
                return JSONResponse({"level": level, "muted": muted})
            except Exception as exc:
                return JSONResponse({"error": f"Could not read system volume: {exc}"},
                                    status_code=503)

        @app.post("/api/remote/volume")
        async def remote_volume_set(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"error": "Expected a JSON request body."},
                                    status_code=400)
            if not isinstance(body, dict):
                return JSONResponse({"error": "Request body must be a JSON object."},
                                    status_code=400)
            action = body.get("action")
            if action == "set":
                level = body.get("level")
                if (isinstance(level, bool) or not isinstance(level, int)
                        or not 0 <= level <= 100):
                    return JSONResponse(
                        {"error": "Volume level must be an integer between 0 and 100."},
                        status_code=400,
                    )
                worker = lambda: _remote_volume_set(level)
            elif action in ("mute", "unmute"):
                worker = lambda: _remote_mute_set(action == "mute")
            else:
                return JSONResponse({"error": "Action must be set, mute, or unmute."},
                                    status_code=400)
            try:
                level, muted = await asyncio.to_thread(worker)
                return JSONResponse({"ok": True, "level": level, "muted": muted})
            except Exception as exc:
                print(f"[Dashboard] Remote volume change failed: {exc}")
                return JSONResponse({"error": f"Volume change failed: {exc}"},
                                    status_code=500)

        @app.post("/api/remote/power")
        async def remote_power(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"error": "Expected a JSON request body."},
                                    status_code=400)
            if not isinstance(body, dict):
                return JSONResponse({"error": "Request body must be a JSON object."},
                                    status_code=400)
            action = body.get("action")
            if action not in ("shutdown", "restart"):
                return JSONResponse({"error": "Action must be shutdown or restart."},
                                    status_code=400)
            if body.get("confirmed") is not True:
                return JSONResponse({"error": "Power action requires explicit confirmation."},
                                    status_code=400)
            try:
                message = await asyncio.to_thread(_schedule_remote_power, action)
                return JSONResponse({"ok": True, "message": message})
            except Exception as exc:
                print(f"[Dashboard] Remote power action failed: {exc}")
                return JSONResponse({"error": f"Power action failed: {exc}"},
                                    status_code=500)

        # ── Phone mic real-time audio → Gemini Live ──────────────────────────

        @app.websocket("/ws/phone-audio")
        async def phone_audio_ws(websocket: WebSocket, token: str = ""):
            tok = token.strip()
            if not _valid(tok):
                await websocket.accept()
                await websocket.close(code=4001, reason="Invalid session")
                return
            if self._phone_audio_active:
                await websocket.accept()
                await websocket.close(code=1013, reason="Phone voice already active")
                return
            self._phone_audio_active = True
            receiver = sender = None

            async def receive_phone_audio():
                while True:
                    if not _valid(tok):
                        await websocket.close(code=4001)
                        raise WebSocketDisconnect(code=4001)
                    data = await websocket.receive_bytes()
                    if not data or len(data) % 2 or len(data) > 32000:
                        await websocket.close(code=1009)
                        raise WebSocketDisconnect(code=1009)
                    if self._phone_audio_queue.full():
                        self._phone_audio_queue.get_nowait()
                    try:
                        self._phone_audio_queue.put_nowait(
                            {"data": data, "mime_type": _PHONE_AUDIO_MIME_TYPE}
                        )
                    except asyncio.QueueFull:
                        pass

            async def send_phone_audio():
                while True:
                    data = await self._phone_audio_out_queue.get()
                    if not _valid(tok):
                        await websocket.close(code=4001)
                        raise WebSocketDisconnect(code=4001)
                    if data is _PHONE_AUDIO_FLUSH:
                        await websocket.send_json({"type": "audio_flush"})
                    else:
                        await websocket.send_bytes(data)

            try:
                await websocket.accept()
                self._active_websockets.add(websocket)
                self._phone_audio_websocket = websocket
                while not self._phone_audio_out_queue.empty():
                    try:
                        self._phone_audio_out_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                await websocket.send_json({
                    "type": "audio_config",
                    "output_sample_rate": 24000,
                })
                asyncio.create_task(self.broadcast(
                    {"type": "sys", "text": "Microfono del telefono attivo."}
                ))
                receiver = asyncio.create_task(receive_phone_audio())
                sender = asyncio.create_task(send_phone_audio())
                await asyncio.gather(receiver, sender)
            except WebSocketDisconnect:
                pass
            except Exception as exc:
                print(f"[Dashboard] Phone audio stream failed: {exc}")
            finally:
                tasks = [task for task in (receiver, sender) if task is not None]
                for task in tasks:
                    task.cancel()
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
                if self._phone_audio_websocket is websocket:
                    self._phone_audio_websocket = None
                self._active_websockets.discard(websocket)
                self._phone_audio_active = False
                while not self._phone_audio_queue.empty():
                    try:
                        self._phone_audio_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                while not self._phone_audio_out_queue.empty():
                    try:
                        self._phone_audio_out_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                asyncio.create_task(self.broadcast(
                    {"type": "sys", "text": "Microfono del telefono spento."}
                ))

        @app.post("/api/wake-profile")
        async def wake_profile(req: Request):
            from core import inputlock
            if not _auth(req) or inputlock.held():
                return JSONResponse({},403)
            try:
                info = await asyncio.to_thread(_wake_profile, self._ip)
            except (ValueError, OSError):
                return JSONResponse({},503)
            return JSONResponse(info, headers={"Cache-Control":"no-store"})

        # ── File sharing ──────────────────────────────────────────────────────

        def _safe_filename(raw: str) -> str:
            name = Path(raw).name                          # strip path components
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(". ")
            return name or "upload"

        if _UPLOAD_OK:
            @app.post("/api/upload")
            async def upload_file(req: Request, file: UploadFile = FastAPIFile(...)):
                if not _auth(req):
                    return JSONResponse({"error": "Unauthorized"}, status_code=401)

                from core import inputlock
                if inputlock.held():
                    return JSONResponse({"error":"PC bloccato"},status_code=423)
                safe = _safe_filename(file.filename or "upload")
                dest = self._uploads_dir / safe
                stem, suffix = Path(safe).stem, Path(safe).suffix
                max_bytes = MAX_UPLOAD_MB * 1024 * 1024
                if file.size is not None and file.size > max_bytes:
                    return JSONResponse({"error":"File troppo grande"},status_code=413)
                size = 0
                created = complete = False
                try:
                    counter = 1
                    while True:
                        try:
                            output = dest.open("xb")
                            created = True
                            break
                        except FileExistsError:
                            dest = self._uploads_dir / f"{stem}_{counter}{suffix}"
                            counter += 1
                    with output:
                        while chunk := await file.read(256 * 1024):
                            size += len(chunk)
                            if size > max_bytes:
                                return JSONResponse({"error":"File troppo grande"},status_code=413)
                            await asyncio.to_thread(output.write, chunk)
                    if not _auth(req) or inputlock.held():
                        return JSONResponse({},status_code=423)
                    complete = True
                except OSError:
                    return JSONResponse({"error":"Scrittura non riuscita"},status_code=500)
                finally:
                    if created and not complete:
                        dest.unlink(missing_ok=True)

                self._latest_upload_path = dest
                asyncio.create_task(self.broadcast({
                    "type": "file_received",
                    "name": dest.name,
                    "size": size,
                    "saved_to": str(self._uploads_dir),
                }))
                await self._command_queue.put(
                    f"[FILE_UPLOADED] path={dest} | name={dest.name} | size={size} bytes. "
                    "The user has just uploaded this file from the phone. If they "
                    "asked to inspect or process it, call file_processor with this "
                    "exact path. Otherwise briefly confirm that it is available and "
                    "ask what they would like done with it."
                )
                if self._wake_callback:
                    self._wake_callback()
                return JSONResponse({"ok": True, "name": dest.name, "size": size})
        else:
            @app.post("/api/upload")
            async def upload_unavailable(req: Request):
                return JSONResponse(
                    {"error": "File uploads require: pip install python-multipart"},
                    status_code=503,
                )

        @app.get("/api/files")
        async def list_files(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            files = []
            try:
                for f in sorted(
                    (p for p in self._uploads_dir.iterdir() if p.is_file()),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                ):
                    files.append({"name": f.name, "size": f.stat().st_size})
            except OSError as exc:
                print(f"[Dashboard] Could not list uploaded files: {exc}")
                return JSONResponse(
                    {"error": f"Could not list uploaded files: {exc}"},
                    status_code=500,
                )
            return JSONResponse({"files": files})

        @app.get("/uploads/{filename}")
        async def download_file(filename: str, token: str = "", preview: bool = False):
            # Auth via query param — browser <a download> can't send custom headers
            tok = token.strip()
            if not _valid(tok):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            safe = _safe_filename(filename)
            path = self._uploads_dir / safe
            if not path.exists() or not path.is_file():
                return JSONResponse({"error": "Not found"}, status_code=404)
            if preview:
                media_type = mimetypes.guess_type(safe)[0]
                if media_type not in {
                    "image/jpeg", "image/png", "image/gif", "image/webp",
                    "image/bmp", "image/tiff",
                }:
                    return JSONResponse({"error": "Unsupported preview type"}, status_code=415)
                return FileResponse(
                    str(path),
                    media_type=media_type,
                    headers={
                        "Content-Disposition": "inline",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            return FileResponse(str(path), filename=safe)

        @app.get("/holo", response_class=HTMLResponse)
        async def holo_page():
            return HTMLResponse((Path(__file__).parent.parent / "plugins" / "_holo" / "phone.html").read_text("utf-8"))

        @app.get("/holo/desk", response_class=HTMLResponse)
        async def holo_desk_page():
            path = BASE_DIR / "plugins" / "_holo" / "desk.html"
            return HTMLResponse(path.read_text("utf-8"), headers={"Cache-Control": "no-store"})

        @app.get("/holo/stream")
        async def holo_desk_stream(token: str = ""):
            if not _valid(token.strip()):
                return Response(status_code=401)
            from plugins._holo import server as holo
            def authenticated_events():
                for event in holo.stream_events():
                    if not _valid(token.strip()):
                        return
                    yield event
            return StreamingResponse(
                authenticated_events(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
            )

        @app.post("/holo/state")
        async def holo_desk_state(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                state = await req.json()
            except Exception:
                return JSONResponse({"error": "Invalid state"}, status_code=400)
            from plugins._holo import server as holo
            if not holo.from_desk(state):
                return JSONResponse({"error": "Invalid state"}, status_code=400)
            return Response(status_code=204)

        @app.get("/holo/api/stats")
        async def holo_desk_stats(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from plugins._holo import server as holo
            return JSONResponse(holo.stats())

        @app.get("/holo/api/flights")
        async def holo_desk_flights(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from plugins._holo import server as holo
            return JSONResponse(holo.flights())

        @app.get("/holo/api/body")
        async def holo_desk_body(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from plugins._holo import server as holo
            return JSONResponse(holo.body_snapshot())

        @app.post("/holo/api/run")
        async def holo_body_run(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from plugins._holo import server as holo
            try:
                return JSONResponse({"saved": holo.save_run(await req.json())})
            except ValueError:
                return JSONResponse({"error": "Corsa non valida"}, status_code=400)

        @app.get("/holo/api/log")
        async def holo_desk_log(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from plugins._holo import server as holo
            q = req.query_params
            try:
                holo.save_workout(q["muscle"], q["reps"], q["kg"], q.get("sets", 1), q.get("exercise", ""))
            except (KeyError, ValueError):
                return JSONResponse({"error": "Invalid workout"}, status_code=400)
            return Response(status_code=204)

        @app.get("/holo/api/media/{action}")
        async def holo_desk_media(action: str, req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if action not in {"play", "next", "prev", "up", "down"}:
                return JSONResponse({"error": "Unknown media action"}, status_code=404)
            from plugins._holo import server as holo
            holo.control_media(action)
            return Response(status_code=204)

        @app.get("/holo/{name}")
        async def holo_asset(name: str):
            if name not in {"solar.html", "eye.html", "body.html", "viewer.html", "holo.js", "icons.js",
                            "body.js", "athlete.glb", "body-three.js", "training.js"}:
                return JSONResponse({"error": "Not found"}, status_code=404)
            path = BASE_DIR / "plugins" / "_holo" / name
            if not path.is_file():
                return JSONResponse({"error": "Not found"}, status_code=404)
            media_type = {".js": "text/javascript", ".glb": "model/gltf-binary"}.get(path.suffix, "text/html")
            return Response(path.read_bytes(), media_type=media_type)

        @app.websocket("/ws/holo")
        async def holo_ws(websocket: WebSocket, token: str = ""):
            if not _valid(token.strip()):
                await websocket.close(code=4001)
                return
            await websocket.accept()
            self._active_websockets.add(websocket)
            from plugins._holo import server as holo
            try:
                while True:
                    msg = await websocket.receive_json()
                    if not _valid(token.strip()):
                        await websocket.close(code=4001)
                        return
                    holo.from_phone(msg)
            except WebSocketDisconnect:
                pass
            finally:
                self._active_websockets.discard(websocket)

        # ── JARVIS Ultimate: Smart Home, Plugins, Apps, Security, Diagnostics ──

        @app.get("/api/smarthome/overview")
        async def ha_overview(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            return JSONResponse(self._get_ha().overview())

        @app.post("/api/smarthome/config")
        async def ha_config(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            url = str(body.get("url") or "")
            token = body.get("token")
            verify_ssl = bool(body.get("verify_ssl", True))
            mgr = self._get_ha()
            res = await asyncio.to_thread(mgr.configure, url, token, verify_ssl)
            if res.get("ok"):
                mgr.start_background()
            return JSONResponse(res)

        @app.post("/api/smarthome/refresh")
        async def ha_refresh(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            mgr = self._get_ha()
            ok = await asyncio.to_thread(mgr.refresh_states)
            return JSONResponse({"ok": ok, "overview": mgr.overview()})

        @app.post("/api/smarthome/service")
        async def ha_service(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            domain = str(body.get("domain") or "").strip()
            service = str(body.get("service") or "").strip()
            data = body.get("data") if isinstance(body.get("data"), dict) else {}
            confirmed = bool(body.get("confirmed", False))
            mgr = self._get_ha()
            eid = str(data.get("entity_id") or "")
            if service == "turn_off" and eid and not confirmed:
                ent = mgr.resolve_entity(eid)
                if ent and ent.get("essential"):
                    return JSONResponse({
                        "ok": False,
                        "confirmation_required": True,
                        "error": f"'{ent['name']}' is marked essential. Confirm to turn it off.",
                    }, status_code=409)
            res = await asyncio.to_thread(mgr.call_service, domain, service, data)
            return JSONResponse(res)

        @app.post("/api/smarthome/plug/meta")
        async def ha_plug_meta(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            res = self._get_ha().update_device_meta(
                str(body.get("entity_id") or ""),
                custom_name=body.get("custom_name"),
                room=body.get("room"),
                category=body.get("category"),
                essential=body.get("essential"),
                hidden=body.get("hidden"),
                notes=body.get("notes"),
            )
            return JSONResponse(res, status_code=200 if res.get("ok") else 400)

        @app.post("/api/smarthome/plugs/non-essential-off")
        async def ha_non_essential_off(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = {}
            try:
                body = await req.json()
            except Exception:
                pass
            res = await asyncio.to_thread(self._get_ha().turn_off_non_essential, body.get("room"))
            return JSONResponse(res)

        @app.post("/api/smarthome/group")
        async def ha_save_group(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            res = self._get_ha().save_group(
                str(body.get("group_id") or body.get("name") or ""),
                str(body.get("name") or ""),
                list(body.get("entities") or []),
            )
            return JSONResponse(res, status_code=200 if res.get("ok") else 400)

        @app.delete("/api/smarthome/group/{group_id}")
        async def ha_del_group(group_id: str, req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            return JSONResponse(self._get_ha().delete_group(group_id))

        @app.post("/api/smarthome/timer")
        async def ha_add_timer(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            res = self._get_ha().add_timer(
                str(body.get("entity_id") or ""),
                str(body.get("service") or "turn_off"),
                int(body.get("seconds") or 60),
                str(body.get("label") or ""),
            )
            return JSONResponse(res)

        @app.post("/api/smarthome/schedule")
        async def ha_add_schedule(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            res = self._get_ha().add_schedule(
                str(body.get("entity_id") or ""),
                str(body.get("service") or "turn_off"),
                str(body.get("time") or ""),
                body.get("days"),
                str(body.get("name") or ""),
            )
            return JSONResponse(res, status_code=200 if res.get("ok") else 400)

        @app.delete("/api/smarthome/schedule/{item_id}")
        async def ha_del_schedule(item_id: str, req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            return JSONResponse(self._get_ha().cancel_schedule_or_timer(item_id))

        @app.post("/api/smarthome/automation")
        async def ha_save_automation(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            return JSONResponse(self._get_ha().save_local_automation(body))

        @app.delete("/api/smarthome/automation/{auto_id}")
        async def ha_del_automation(auto_id: str, req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            return JSONResponse(self._get_ha().delete_local_automation(auto_id))

        @app.get("/api/smarthome/history/{entity_id}")
        async def ha_history(entity_id: str, req: Request, hours: int = 24):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            res = await asyncio.to_thread(self._get_ha().get_history, entity_id, hours)
            return JSONResponse(res)

        @app.get("/api/plugins")
        async def list_plugins(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if self._plugin_registry is None:
                return JSONResponse({"plugins": [], "available": False})
            return JSONResponse({"plugins": self._plugin_registry.list_for_ui(), "available": True})

        @app.get("/api/plugins/health")
        async def plugins_health(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if self._plugin_registry is None:
                return JSONResponse({"total": 0, "healthy": 0, "errors": 0, "plugins": []})
            return JSONResponse(self._plugin_registry.health_check())

        @app.post("/api/plugins/{plugin_name}/toggle")
        async def toggle_plugin(plugin_name: str, req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            enabled = bool(body.get("enabled", True))
            if self._plugin_registry is None:
                return JSONResponse({"ok": False, "error": "Plugin registry unavailable"}, status_code=503)
            ok = self._plugin_registry.set_enabled(plugin_name, enabled)
            return JSONResponse({"ok": ok, "name": plugin_name, "enabled": enabled})

        @app.get("/api/apps")
        async def list_universal_apps(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.universal_apps import list_apps
            return JSONResponse({"apps": list_apps(self._plugin_registry)})

        @app.post("/api/apps/{app_id}/launch")
        async def launch_universal_app(app_id: str, req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.universal_apps import launch_app
            return JSONResponse(launch_app(app_id))

        @app.get("/api/security/status")
        async def security_status(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.security_center import security_snapshot
            return JSONResponse(security_snapshot())

        @app.post("/api/security/backup")
        async def security_backup(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.security_center import create_config_backup
            return JSONResponse(create_config_backup("dashboard"))

        @app.post("/api/security/permission")
        async def security_permission(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.security_center import set_plugin_permission
            body = await req.json()
            try:
                perms = set_plugin_permission(
                    str(body.get("plugin") or ""),
                    str(body.get("capability") or "execute"),
                    bool(body.get("allowed", True)),
                    actor="user",
                )
                return JSONResponse({"ok": True, "permissions": perms})
            except PermissionError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=403)

        @app.post("/api/security/screen")
        async def security_screen(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.security_center import screen_untrusted_text
            body = await req.json()
            return JSONResponse(screen_untrusted_text(str(body.get("text") or "")))

        @app.get("/api/integrations/env")
        async def integrations_env_status(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.integrations_env import status_summary
            return JSONResponse(status_summary())

        @app.post("/api/integrations/import-env")
        async def integrations_import_env(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.integrations_env import import_env_to_secretstore
            return JSONResponse(import_env_to_secretstore())

        @app.get("/development.js")
        async def development_script():
            return HTMLResponse(_read("development.js"), media_type="application/javascript",
                                headers={"Cache-Control": "no-store"})

        @app.post("/api/development")
        async def development(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from dashboard.development import dispatch
            try:
                body = await req.json()
                return JSONResponse(await asyncio.to_thread(dispatch, body),
                                    headers={"Cache-Control": "no-store"})
            except (TypeError, ValueError, OSError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)

        @app.get("/api/diagnostics")
        async def diagnostics_report(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            from core.diagnostics import full_diagnostics
            return JSONResponse(full_diagnostics(self._plugin_registry, self._get_ha()))

        @app.websocket("/ws")
        async def ws_ep(websocket: WebSocket, token: str = ""):
            tok = token.strip()
            if not _valid(tok):
                await websocket.accept()
                await websocket.close(code=4001)
                return
            await websocket.accept()
            self._event_loop = asyncio.get_running_loop()
            self._clients.add(websocket)
            self._chat_tokens[websocket] = tok
            self._active_websockets.add(websocket)
            for entry in self._history[-50:]:
                try:
                    await websocket.send_json(entry)
                except Exception:
                    break
            try:
                while True:
                    data = await websocket.receive_json()
                    if not _valid(tok):
                        await websocket.close(code=4001)
                        return
                    if not isinstance(data, dict):
                        continue
                    if data.get("type") == "pointer":
                        # Preserve wire order through the final movement and click.
                        # No per-frame acknowledgement or chat history entries.
                        try:
                            await asyncio.to_thread(perform_pointer_action, tok, data)
                        except (ValueError, PermissionError) as exc:
                            await websocket.send_json({"type": "pointer_error", "error": str(exc)})
                        except Exception as exc:
                            print(f"[Dashboard] Pointer stream: {type(exc).__name__}")
                            await websocket.send_json({"type": "pointer_error", "error": "Mouse non disponibile."})
                        else:
                            if data["action"] in ("left", "right", "tap", "key"):
                                await websocket.send_json({"type": "pointer_click", "action": data["action"]})
                    elif data.get("type") == "command":
                        enc = data.get("enc", "")
                        t   = self._decrypt(tok, enc) if enc else (data.get("text") or "").strip()
                        if t:
                            await self._command_queue.put(t)
                            if self._wake_callback:
                                self._wake_callback()
            except WebSocketDisconnect:
                pass
            finally:
                self._clients.discard(websocket)
                self._chat_tokens.pop(websocket, None)
                self._active_websockets.discard(websocket)

        return app

    # ── serve ─────────────────────────────────────────────────────────────

    async def serve(self) -> None:
        if not _DEPS_OK:
            self._bind_error = (
                "Dashboard dependencies are missing. Install fastapi, "
                "uvicorn[standard], and cryptography, then restart JARVIS."
            )
            print("[Dashboard] fastapi/uvicorn not installed — dashboard disabled.")
            print("[Dashboard] Run:  pip install fastapi 'uvicorn[standard]' cryptography")
            return

        # Startup only CHECKS — see report_network_access for why it never
        # asks for administrator rights here. In a thread: reading the
        # firewall rules takes about a second.
        asyncio.get_running_loop().run_in_executor(
            None, report_network_access, SECURE_PORT)

        if not await asyncio.to_thread(_ensure_certs):
            self._bind_error = "Certificato HTTPS non disponibile. Controlla config/certs."
            raise RuntimeError(self._bind_error)
        ssl_key = BASE_DIR / "config" / "certs" / "jarvis.key"
        ssl_cert = BASE_DIR / "config" / "certs" / "jarvis.crt"

        # Keep the dashboard from reconfiguring process-wide logging.
        cfg = uvicorn.Config(
            self.app, host="0.0.0.0",
            port=SECURE_PORT, log_level="warning",
            log_config=None,
            ssl_keyfile=str(ssl_key), ssl_certfile=str(ssl_cert), access_log=False,
        )

        # CAN THIS PORT ACTUALLY BE TAKEN?
        #
        # uvicorn raises when the port is busy, and under pythonw.exe there is
        # no console for that to be seen in — so a second JARVIS, or anything
        # else already on 8000, produced a dashboard that was silently dead
        # while the HUD went on showing a QR code pointing at it. The phone
        # then reports ERR_CONNECTION_REFUSED, which is true and impossible to
        # act on.
        #
        # Asking first costs a millisecond and turns that into a sentence.
        import socket as _socket
        # No SO_REUSEADDR. On Windows that option lets a second socket bind a
        # port another socket already holds — which is exactly the condition
        # being tested for, so setting it made the probe always succeed.
        _probe = _socket.socket()
        try:
            _probe.bind(("0.0.0.0", SECURE_PORT))
        except OSError as exc:
            _probe.close()
            self._bind_error = (
                f"port {SECURE_PORT} is already in use — "
                f"another copy of JARVIS is probably running. Close it and "
                f"restart, or the phone dashboard will stay unreachable "
                f"({exc.__class__.__name__})")
            print(f"[Dashboard] {self._bind_error}")
            return
        _probe.close()

        print(f"[Dashboard] {self.get_url()}")
        print("[Dashboard] Press 'Remote Control' in JARVIS UI to get the QR code.")
        self._server = uvicorn.Server(cfg)
        await self._server.serve()
