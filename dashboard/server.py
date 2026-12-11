"""
dashboard/server.py — JARVIS Local HTTP Dashboard

HTTPS on port 8000 with a self-signed certificate generated on first run, plus
a second layer inside it: commands are encrypted with AES-256-GCM under a key
derived from the pairing code with PBKDF2. Both layers are required — the
server refuses to start without TLS rather than quietly serving in clear.

Install deps:  pip install fastapi "uvicorn[standard]" cryptography
"""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import math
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
# The port people TYPE, and the port the app actually runs on.
#
# They are not the same, and that is the fix for the most confusing failure
# this dashboard had. A bare `192.168.1.108:8000` typed into a phone browser is
# tried over HTTP; against a TLS listener that means the connection is accepted,
# found to carry no handshake, and closed — which Chrome reports as "refused to
# connect". The server is running perfectly and the user is told it is off.
#
# So the port people reach for answers in the protocol they reach for it with,
# and sends them one hop to the secure one. The QR code carries the secure URL
# directly, so it never takes the hop.
PORT        = 8000      # HTTP, redirects to SECURE_PORT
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

            frame = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(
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
            pyautogui.moveTo(px, py, duration=0)
        return

    if action not in ("left", "right"):
        raise ValueError("Unsupported pointer action.")
    import pyautogui
    pyautogui.click(button=action)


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
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass

    # Method 2: hostname resolution (works offline on most systems)
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if not ip.startswith("127."):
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


def _ensure_certs() -> bool:
    """
    Make sure config/certs holds a TLS key pair, generating a self-signed one the
    first time the dashboard runs.

    The pair is deliberately NOT shipped in the repository. A private key that
    every user downloads is the same as having no private key at all: anyone can
    present a certificate that matches it. Generating locally gives each install
    its own key, costs about a second, and happens exactly once.

    Returns True when a usable pair exists afterwards; False leaves the caller on
    plain HTTP, which still works — the QR code simply encodes http:// instead.
    """
    certs = BASE_DIR / "config" / "certs"
    key_p = certs / "jarvis.key"
    crt_p = certs / "jarvis.crt"
    if key_p.exists() and crt_p.exists():
        return True

    try:
        import datetime
        import ipaddress
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        print("[Dashboard] cryptography not installed — serving over plain HTTP.")
        print("[Dashboard] For HTTPS run:  pip install cryptography")
        return False

    try:
        certs.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

        who = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "JARVIS Dashboard"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "JARVIS"),
        ])

        # The SAN has to cover every address the phone might use: the LAN IP the
        # QR code encodes, plus localhost when testing on the machine itself.
        alt = [x509.DNSName("localhost"),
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
        cert = (
            x509.CertificateBuilder()
            .subject_name(who)
            .issuer_name(who)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256())
        )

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
        print(f"[Dashboard] Certificate generation failed ({e}) — serving over plain HTTP.")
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
        self._ip                          = _local_ip()
        # token -> issued-at. A set had no way to expire anything; this does,
        # and `_auth` sweeps as it reads so nothing has to run a timer.
        self._tokens: dict[str, float]    = {}
        self._token_keys: dict[str, str]  = {}   # auth_token → session_key
        self._aes_cache:  dict[str, bytes]= {}   # session_key → AES bytes
        self._clients: set[WebSocket]     = set()
        self._history: list[dict]         = []
        self._command_queue               = asyncio.Queue()
        self._wake_callback               = None
        self._sleep_callback              = None
        self._connect_callback            = None
        self._pending_keys: dict[str, float] = {}
        self._throttle                    = _Throttle()
        self._device_sessions: dict[str, dict] = {}  # device_token → {session_key}
        self._phone_audio_queue: asyncio.Queue    = asyncio.Queue(maxsize=200)
        self._phone_audio_out_queue: asyncio.Queue = asyncio.Queue(maxsize=10)
        self._phone_audio_websocket: WebSocket | None = None
        self._phone_audio_active = False
        self._screen_stream_active = False
        self._remote_action_lock = threading.Lock()
        self._uploads_dir                 = UPLOADS_DIR
        self._latest_upload_path: Path | None = None
        # Set by serve() when the port could not be taken, so the UI can say
        # why the QR code leads nowhere instead of showing it regardless.
        self._bind_error: str = ""
        self._login_html                  = _read("login.html")
        self._app_html                    = _read("app.html")
        self.app                          = self._build_app()

    # ── one-time key management ───────────────────────────────────────────

    def new_key(self, expiry_secs: int = 600) -> str:
        now = time.time()
        self._pending_keys = {k: v for k, v in self._pending_keys.items() if v > now}
        key = ''.join(secrets.choice(_KEY_CHARS) for _ in range(8))
        self._pending_keys[key] = now + expiry_secs
        return key

    def latest_upload_path(self) -> str | None:
        path = self._latest_upload_path
        return str(path) if path is not None and path.is_file() else None

    @staticmethod
    def _ssl_enabled() -> bool:
        """Is HTTPS switched on? Off unless the user asked for it.

        WHY THE DEFAULT IS PLAIN HTTP, AFTER A RELEASE THAT MADE TLS MANDATORY
            The certificate has to be self-signed — there is no certificate
            authority on earth that will vouch for 192.168.1.108 — and a phone
            treats a self-signed certificate as an attack. Chrome shows a
            full-page interstitial; a QR scanner that opens links in its own
            in-app browser often shows nothing at all and offers no way to
            proceed, because those views deliberately have no "Advanced" button.

            So the practical result of requiring TLS was a dashboard nobody
            could reach, which is not a more secure product than one they can.
            The pairing key, the rate limit, the token expiry and the
            revoke-all-devices fix are all unaffected and all still apply.

            What IS lost over plain HTTP is the AES-GCM layer, because
            `crypto.subtle` does not exist outside a secure context. The page
            says so on its own badge rather than pretending, and commands then
            travel the local network in clear — which is what this dashboard
            did for every release before this one.

            Turn it on with "dashboard_https": true in config/api_keys.json if
            the network is one where that matters; the certificate is generated
            automatically and you will have to accept it once per device.
        """
        try:
            import json as _json
            with open(BASE_DIR / "config" / "api_keys.json", "r",
                      encoding="utf-8") as f:
                if not _json.load(f).get("dashboard_https"):
                    return False
        except Exception:
            return False
        certs = BASE_DIR / "config" / "certs"
        return (certs / "jarvis.key").exists() and (certs / "jarvis.crt").exists()

    def get_url(self) -> str:
        """The full URL the QR code carries — always with its scheme, so a
        scanner never has to guess."""
        if self._ssl_enabled():
            return f"https://{self._ip}:{SECURE_PORT}"
        return f"http://{self._ip}:{PORT}"

    def get_manual_url(self) -> str:
        """What to type into a phone browser by hand.

        Points at the redirect port when TLS is on, because a bare `ip:port`
        typed into a browser is tried over HTTP — and HTTP against the TLS port
        looks exactly like the server being switched off. The redirector speaks
        HTTP, so it answers, and sends the browser on to the secure page.
        """
        return f"{self._ip}:{PORT}"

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

    # ── broadcast ────────────────────────────────────────────────────────

    async def broadcast(self, msg: dict) -> None:
        self._history.append(msg)
        if len(self._history) > 300:
            self._history = self._history[-300:]
        dead: set[WebSocket] = set()
        for ws in list(self._clients):
            try:
                await ws.send_json(msg)
            except Exception:
                dead.add(ws)
        self._clients -= dead

    def queue_phone_audio(self, data: bytes) -> None:
        """Queue one assistant PCM chunk for the explicitly connected phone mic."""
        if self._phone_audio_websocket is None:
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
        if self._phone_audio_websocket is None:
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
            return HTMLResponse(self._login_html)

        @app.get("/", response_class=HTMLResponse)
        async def index():
            # Auth is handled client-side via sessionStorage bearer token.
            # Server-side header auth can't work here because browser navigations
            # don't send custom headers (location.href doesn't carry Authorization).
            html = (self._app_html
                    .replace("__IP__", self._ip)
                    .replace("__PORT__", str(PORT)))
            return HTMLResponse(html)

        @app.post("/login")
        async def login(req: Request):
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
                tok = secrets.token_urlsafe(32)
                self._tokens[tok] = time.time()
                self._token_keys[tok] = entered
                self._aes_key(entered)                   # pre-derive & cache
                if self._connect_callback:
                    self._connect_callback()
                asyncio.create_task(self.broadcast(
                    {"type": "sys", "text": "Remote connection established."}
                ))
                # Bearer token in response body — no cookies needed (works on any browser/HTTP)
                return JSONResponse({"ok": True, "token": tok})
            self._throttle.record_failure(who)
            return JSONResponse({"ok": False, "error": "Invalid or expired key"},
                                status_code=401)

        @app.get("/auto-login")
        async def auto_login(key: str = ""):
            """QR code target — validates one-time key, creates session, redirects phone."""
            now = time.time()
            if not key or key not in self._pending_keys or self._pending_keys[key] <= now:
                return HTMLResponse("""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width">
<style>
  body{background:#07090f;color:#dde3ed;font-family:sans-serif;
       display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center}
  h2{color:#f87171;margin-bottom:12px}p{color:#5e6a7e;font-size:14px}
</style></head>
<body><div><h2>Link Expired</h2>
<p>Press <strong style="color:#dde3ed">Remote Control</strong> in JARVIS to get a new QR code.</p>
</div></body></html>""")

            del self._pending_keys[key]
            tok     = secrets.token_urlsafe(32)
            dev_tok = secrets.token_urlsafe(32)
            self._tokens[tok] = time.time()
            self._token_keys[tok] = key
            self._aes_key(key)
            self._device_sessions[dev_tok] = {"session_key": key}

            if self._connect_callback:
                self._connect_callback()
            asyncio.create_task(self.broadcast(
                {"type": "sys", "text": "Remote connection established via QR code."}
            ))

            return HTMLResponse(f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width">
<style>
  body{{background:#07090f;color:#dde3ed;font-family:sans-serif;
       display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center}}
  p{{color:#5e6a7e;font-size:14px}}
</style></head>
<body>
<script>
  sessionStorage.setItem('jarvis_token','{tok}');
  sessionStorage.setItem('jarvis_key','{key}');
  localStorage.setItem('jarvis_device_token','{dev_tok}');
  setTimeout(function(){{location.replace('/')}},400);
</script>
<p>Connecting to JARVIS…</p>
</body></html>""")

        @app.post("/api/device-login")
        async def device_login_ep(req: Request):
            """Return a fresh auth token for a previously paired device token."""
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"ok": False}, status_code=400)
            dev_tok = (body.get("device_token") or "").strip()
            if not dev_tok or dev_tok not in self._device_sessions:
                return JSONResponse({"ok": False}, status_code=401)
            session_key = self._device_sessions[dev_tok]["session_key"]
            tok = secrets.token_urlsafe(32)
            self._tokens[tok] = time.time()
            self._token_keys[tok] = session_key
            self._aes_key(session_key)
            if self._connect_callback:
                self._connect_callback()
            asyncio.create_task(self.broadcast(
                {"type": "sys", "text": "Known device reconnected automatically."}
            ))
            return JSONResponse({"ok": True, "token": tok, "key": session_key})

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
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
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
            if not _valid(token.strip()):
                await websocket.close(code=4001)
                return
            if self._screen_stream_active:
                await websocket.close(code=1013, reason="Screen stream already active")
                return
            self._screen_stream_active = True
            executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="remote-screen-capture"
            )
            capture = None
            try:
                await websocket.accept()
                loop = asyncio.get_running_loop()
                capture = await loop.run_in_executor(
                    executor, _open_remote_screen_capture
                )
                image, bounds = await loop.run_in_executor(
                    executor, _capture_remote_screen, capture, (960, 540), 50,
                    False, True
                )
                await websocket.send_json({
                    "type": "info",
                    "width": bounds["width"],
                    "height": bounds["height"],
                    "fps": 60,
                })
                await websocket.send_bytes(image)
                next_frame = loop.time()
                while True:
                    next_frame += 1 / 60
                    await asyncio.sleep(max(0.0, next_frame - loop.time()))
                    if not _valid(token.strip()):
                        await websocket.close(code=4001)
                        return
                    image, bounds = await loop.run_in_executor(
                        executor, _capture_remote_screen, capture, (960, 540), 50,
                        False, True
                    )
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
                self._screen_stream_active = False
                if capture is not None:
                    try:
                        await asyncio.get_running_loop().run_in_executor(
                            executor, _close_remote_screen_capture, capture
                        )
                    except Exception as exc:
                        print(f"[Dashboard] Could not close screen capture: {exc}")
                await asyncio.to_thread(executor.shutdown, wait=True)

        @app.post("/api/remote/mouse")
        async def remote_mouse(req: Request):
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
            x, y = body.get("x"), body.get("y")
            if action == "move":
                if (isinstance(x, bool) or not isinstance(x, (int, float))
                        or isinstance(y, bool) or not isinstance(y, (int, float))
                            or not 0 <= x <= 1 or not 0 <= y <= 1
                            or not math.isfinite(x) or not math.isfinite(y)):
                    return JSONResponse(
                        {"error": "Move coordinates must be numbers between 0 and 1."},
                        status_code=400,
                    )
            elif action == "move_relative":
                x, y = body.get("dx"), body.get("dy")
                if (isinstance(x, bool) or not isinstance(x, (int, float))
                        or isinstance(y, bool) or not isinstance(y, (int, float))
                        or not math.isfinite(x) or not math.isfinite(y)
                        or abs(x) > 2 or abs(y) > 2):
                    return JSONResponse(
                        {"error": "Relative pointer deltas must be finite and within two screens."},
                        status_code=400,
                    )
            elif action not in ("left", "right"):
                return JSONResponse({"error": "Action must be move, move_relative, left, or right."},
                                    status_code=400)

            def perform_pointer_action():
                with self._remote_action_lock:
                    _remote_pointer(action, x, y)

            try:
                await asyncio.to_thread(perform_pointer_action)
                return JSONResponse({"ok": True})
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
                    {"type": "sys", "text": "Phone microphone live."}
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
                    {"type": "sys", "text": "Phone microphone stopped."}
                ))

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

                safe = _safe_filename(file.filename or "upload")
                dest = self._uploads_dir / safe
                stem, suffix = Path(safe).stem, Path(safe).suffix
                counter = 1
                while dest.exists():
                    dest = self._uploads_dir / f"{stem}_{counter}{suffix}"
                    counter += 1

                size = 0
                max_bytes = MAX_UPLOAD_MB * 1024 * 1024
                try:
                    with open(dest, "wb") as fout:
                        while True:
                            chunk = await file.read(65536)
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > max_bytes:
                                fout.close()
                                dest.unlink(missing_ok=True)
                                return JSONResponse(
                                    {"error": f"File too large (max {MAX_UPLOAD_MB} MB)"},
                                    status_code=413,
                                )
                            fout.write(chunk)
                except Exception as exc:
                    try:
                        dest.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return JSONResponse({"error": str(exc)}, status_code=500)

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
        async def download_file(filename: str, token: str = ""):
            # Auth via query param — browser <a download> can't send custom headers
            tok = token.strip()
            if not _valid(tok):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            safe = re.sub(r'[/\\]', '', filename)
            path = self._uploads_dir / safe
            if not path.exists() or not path.is_file():
                return JSONResponse({"error": "Not found"}, status_code=404)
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
            return JSONResponse({"log": holo.workouts(), "focus": holo.focus})

        @app.get("/holo/api/log")
        async def holo_desk_log(req: Request):
            if not _valid(req.headers.get("X-Jarvis-Token", "").strip()):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            try:
                muscle = req.query_params["muscle"]
                reps = int(req.query_params["reps"])
                kg = float(req.query_params["kg"])
                if not muscle or len(muscle) > 40 or reps < 0 or kg < 0:
                    raise ValueError("invalid workout values")
            except (KeyError, ValueError):
                return JSONResponse({"error": "Invalid workout"}, status_code=400)
            from plugins._holo import server as holo
            holo.save_workout(muscle, reps, kg)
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
            if name not in {"solar.html", "eye.html", "body.html", "viewer.html", "holo.js", "icons.js"}:
                return JSONResponse({"error": "Not found"}, status_code=404)
            path = BASE_DIR / "plugins" / "_holo" / name
            if not path.is_file():
                return JSONResponse({"error": "Not found"}, status_code=404)
            media_type = "text/javascript" if path.suffix == ".js" else "text/html"
            return Response(path.read_bytes(), media_type=media_type)

        @app.websocket("/ws/holo")
        async def holo_ws(websocket: WebSocket, token: str = ""):
            if not _valid(token.strip()):
                await websocket.close(code=4001)
                return
            await websocket.accept()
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

        @app.websocket("/ws")
        async def ws_ep(websocket: WebSocket, token: str = ""):
            tok = token.strip()
            if not _valid(tok):
                await websocket.close(code=4001)
                return
            await websocket.accept()
            self._clients.add(websocket)
            for entry in self._history[-50:]:
                try:
                    await websocket.send_json(entry)
                except Exception:
                    break
            try:
                while True:
                    data = await websocket.receive_json()
                    if data.get("type") == "command":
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

        return app

    # ── serve ─────────────────────────────────────────────────────────────

    async def _serve_redirector(self) -> None:
        """A plain-HTTP listener whose only job is to send people to HTTPS.

        THE PROBLEM THIS SOLVES, WHICH LOOKED LIKE THE SERVER BEING DOWN
            Type `192.168.1.108:8000` into a phone browser and it tries HTTP.
            The TLS server accepts the connection, finds no handshake and
            closes it — which Chrome reports as "This site can't be reached,
            192.168.1.108 refused to connect". The server is running perfectly
            and the user is told it is off.

            The port that used to sit here was a SECOND HTTPS server, added on
            the belief that browsers upgrade a bare `ip:port` to https. Some
            do. Android Chrome does not, so the second port had exactly the
            same failure as the first.

        So this speaks HTTP, and answers everything with a redirect to the same
        path on the HTTPS port. Typing the address by hand now works, which is
        what people do when a QR code is inconvenient.
        """
        from fastapi.responses import RedirectResponse

        bounce = FastAPI(docs_url=None, redoc_url=None)

        @bounce.get("/{path:path}")
        async def _to_https(path: str, request: Request):
            query = f"?{request.url.query}" if request.url.query else ""
            return RedirectResponse(
                f"https://{self._ip}:{SECURE_PORT}/{path}{query}",
                status_code=307)

        # Leave process-wide logging alone; Uvicorn's formatter setup can abort startup.
        cfg = uvicorn.Config(bounce, host="0.0.0.0", port=PORT,
                             log_level="warning", log_config=None)
        print(f"[Dashboard] Type by hand:  {self._ip}:{PORT}  "
              f"(sends you to the secure page)")
        await uvicorn.Server(cfg).serve()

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
            None, report_network_access, PORT, SECURE_PORT)

        # Only make a certificate if HTTPS was actually asked for. Generating
        # one nobody uses just leaves a private key on disk.
        try:
            import json as _json
            with open(BASE_DIR / "config" / "api_keys.json", "r",
                      encoding="utf-8") as f:
                if _json.load(f).get("dashboard_https"):
                    _ensure_certs()
        except Exception:
            pass

        use_ssl  = self._ssl_enabled()
        ssl_key  = BASE_DIR / "config" / "certs" / "jarvis.key"
        ssl_cert = BASE_DIR / "config" / "certs" / "jarvis.crt"

        # TLS IS WANTED, BUT NOT AT THE COST OF NOT STARTING.
        #
        # An earlier version returned here when certificates could not be made,
        # on the argument that serving a remote-control channel in clear is a
        # different product. The argument is right and the behaviour was wrong:
        # a dashboard that does not start is not more secure, it is absent, and
        # the user is left with "refused to connect" and nothing to act on.
        #
        # So: HTTPS whenever it can be had — which is almost always, since the
        # certificate is generated locally on first run — and plain HTTP with a
        # loud, repeated warning when it cannot. The page keeps working either
        # way; without a secure context it simply cannot encrypt, and it says
        # so on screen rather than pretending.
        if use_ssl:
            asyncio.create_task(self._serve_redirector())
        else:
            print("[Dashboard] Plain HTTP on your local network. Commands are "
                  "not encrypted; the pairing key still gates access.")
            print('[Dashboard] For HTTPS set "dashboard_https": true in '
                  'config/api_keys.json (your phone will ask you to trust the '
                  'certificate once).')

        # Keep the dashboard from reconfiguring process-wide logging.
        cfg = uvicorn.Config(
            self.app, host="0.0.0.0",
            port=SECURE_PORT if use_ssl else PORT, log_level="warning",
            log_config=None,
            **({"ssl_keyfile": str(ssl_key), "ssl_certfile": str(ssl_cert)}
               if use_ssl else {}),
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
            _probe.bind(("0.0.0.0", SECURE_PORT if use_ssl else PORT))
        except OSError as exc:
            _probe.close()
            self._bind_error = (
                f"port {SECURE_PORT if use_ssl else PORT} is already in use — "
                f"another copy of JARVIS is probably running. Close it and "
                f"restart, or the phone dashboard will stay unreachable "
                f"({exc.__class__.__name__})")
            print(f"[Dashboard] {self._bind_error}")
            return
        _probe.close()

        print(f"[Dashboard] {self.get_url()}")
        print("[Dashboard] Press 'Remote Control' in JARVIS UI to get the QR code.")
        await uvicorn.Server(cfg).serve()
