"""
JARVIS Remote Control - backend per la dashboard (Windows first).
Dipendenze:  pip install pyautogui pillow
Uso: importa questo modulo nel server di JARVIS e collega le route (vedi COPILOT_INSTRUCTIONS.md).
"""
import hmac, io, os, platform, secrets, subprocess, webbrowser
from pathlib import Path

WIN = platform.system() == "Windows"
try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0
except Exception:  # pyautogui non installato / nessun display
    pyautogui = None
if WIN:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordinate reali con la scala di Windows
    except Exception:
        pass

# ---------------------------------------------------------------- chiave permanente
_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_KEY_LENGTH = 32

def _key_path(path=None):
    if path is not None:
        return Path(path)
    from core.paths import data
    return data("data", "remote_key")

def _new_key():
    return "".join(secrets.choice(_ALPHA) for _ in range(_KEY_LENGTH))

def get_or_create_key(path=None):
    """Return this installation's strong, persistent remote access code."""
    p = _key_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        key = p.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        key = ""
    if len(key) != _KEY_LENGTH or any(char not in _ALPHA for char in key):
        key = _new_key()
        p.write_text(key, encoding="utf-8")
    try:
        p.chmod(0o600)
    except OSError:
        pass
    return key

def regenerate_key(path=None):
    """Generate a new code, invalidating the previously displayed QR."""
    p = _key_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    key = _new_key()
    p.write_text(key, encoding="utf-8")
    try:
        p.chmod(0o600)
    except OSError:
        pass
    return key

def key_ok(token, key):
    return bool(token) and hmac.compare_digest(str(token).encode(), str(key).encode())

# ---------------------------------------------------------------- tabelle consentite
_MODS = {"ctrl", "alt", "shift", "win"}
_KEYS = (_MODS | {"esc", "tab", "enter", "backspace", "delete", "space", "up", "down", "left", "right",
         "home", "end", "pageup", "pagedown", "insert", "printscreen"}
         | {f"f{i}" for i in range(1, 13)} | set("abcdefghijklmnopqrstuvwxyz0123456789"))
_MEDIA = {"prev": "prevtrack", "playpause": "playpause", "next": "nexttrack",
          "mute": "volumemute", "voldown": "volumedown", "volup": "volumeup"}
_POWER = {
    "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    "hibernate": ["shutdown", "/h"],
    "shutdown": ["shutdown", "/s", "/t", "10", "/c", "JARVIS: spegnimento tra 10 secondi"],
    "restart": ["shutdown", "/r", "/t", "10", "/c", "JARVIS: riavvio tra 10 secondi"],
    "logoff": ["shutdown", "/l"],
    "cancel": ["shutdown", "/a"],
}
_APPS = {"explorer": "explorer.exe", "taskmgr": "taskmgr.exe", "notepad": "notepad.exe",
         "calc": "calc.exe", "settings": "ms-settings:"}

def _clamp(v, lim):
    return max(-lim, min(lim, int(float(v))))

# ---------------------------------------------------------------- testo unicode (SendInput)
if WIN:
    _PUL = ctypes.POINTER(ctypes.c_ulong)
    class _KI(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                    ("time", ctypes.c_ulong), ("dwExtraInfo", _PUL)]
    class _MI(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                    ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", _PUL)]
    class _II(ctypes.Union):
        _fields_ = [("ki", _KI), ("mi", _MI)]
    class _INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("ii", _II)]

def _type_text(text):
    if WIN:
        for line_i, line in enumerate(text.split("\n")):
            if line_i:
                pyautogui.press("enter")
            data = line.encode("utf-16-le")
            units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
            if not units:
                continue
            arr = (_INPUT * (len(units) * 2))()
            for i, u in enumerate(units):
                arr[2 * i] = _INPUT(1, _II(ki=_KI(0, u, 0x0004, 0, None)))          # KEYEVENTF_UNICODE
                arr[2 * i + 1] = _INPUT(1, _II(ki=_KI(0, u, 0x0006, 0, None)))      # UNICODE | KEYUP
            ctypes.windll.user32.SendInput(len(arr), arr, ctypes.sizeof(_INPUT))
    else:
        pyautogui.write(text, interval=0)

# ---------------------------------------------------------------- azioni
def handle(p):
    """Esegue un'azione remote. Solleva ValueError per input non valido, RuntimeError se manca pyautogui."""
    if pyautogui is None:
        raise RuntimeError("pip install pyautogui pillow")
    t = p.get("t")
    if t == "move":
        pyautogui.moveRel(_clamp(p["dx"], 800), _clamp(p["dy"], 800), _pause=False)
    elif t in ("click", "dblclick", "down", "up"):
        b = p.get("b", "left")
        if b not in ("left", "right", "middle"):
            raise ValueError("button")
        if t == "click": pyautogui.click(button=b)
        elif t == "dblclick": pyautogui.doubleClick(button=b)
        elif t == "down": pyautogui.mouseDown(button=b)
        else: pyautogui.mouseUp(button=b)
    elif t == "scroll":
        pyautogui.scroll(-_clamp(p["dy"], 20) * 120)
    elif t == "tap":  # tocco sullo schermo live: x,y in 0..1
        w, h = pyautogui.size()
        pyautogui.click(int(max(0, min(1, float(p["x"]))) * (w - 1)), int(max(0, min(1, float(p["y"]))) * (h - 1)))
    elif t == "text":
        s = str(p.get("s", ""))[:500]
        if s: _type_text(s)
    elif t == "key":
        parts = str(p.get("k", "")).lower().split("+")
        if not parts or any(x not in _KEYS for x in parts):
            raise ValueError("key")
        pyautogui.hotkey(*parts) if len(parts) > 1 else pyautogui.press(parts[0])
    elif t == "media":
        if p.get("k") not in _MEDIA: raise ValueError("media")
        pyautogui.press(_MEDIA[p["k"]])
    elif t == "app":
        if p.get("k") not in _APPS: raise ValueError("app")
        os.startfile(_APPS[p["k"]]) if WIN else subprocess.Popen([_APPS[p["k"]]])
    elif t == "url":
        u = str(p.get("s", "")).strip()
        if not u.lower().startswith(("http://", "https://")): u = "https://" + u
        webbrowser.open(u)
    elif t == "power":
        k = p.get("k")
        if k == "screenoff" and WIN:
            ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
        elif k in _POWER and WIN:
            subprocess.Popen(_POWER[k], creationflags=0x08000000)  # CREATE_NO_WINDOW
        else:
            raise ValueError("power")
    else:
        raise ValueError("t")
    return {"ok": True}

def info():
    if pyautogui is None:
        raise RuntimeError("pip install pyautogui pillow")
    w, h = pyautogui.size()
    return {"ok": True, "platform": platform.system(), "screen": [w, h], "version": 2}

def screenshot_jpeg(width=800, quality=50):
    """Bytes JPEG dello schermo, ridimensionato a `width` px."""
    img = pyautogui.screenshot().convert("RGB")
    width = max(320, min(int(width), 1920))
    img = img.resize((width, int(img.height * width / img.width)))
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=quality); return buf.getvalue()

def list_characters(folder=None, url_prefix="/characters"):
    """Personaggi per la dashboard: immagini png/webp/jpg nella cartella."""
    d = Path(folder) if folder is not None else _key_path().parent / "characters"
    if not d.is_dir(): return []
    return [{"id": f.stem, "name": f.stem.replace("_", " ").replace("-", " ").upper(), "image": f"{url_prefix}/{f.name}"}
            for f in sorted(d.iterdir()) if f.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg")]
