"""A single, explicitly chosen Windows client area and its UI Automation controls."""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
import io
import os
import re
import sys
import time

from plugins._screen_agent import is_sensitive


class Unavailable(Exception):
    """Safe message for the HUD. Never include a screen dump or provider response."""


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    title: str
    process: str


def select(hint="", prefer_foreground=False):
    if sys.platform != "win32":
        raise Unavailable("Il controllo integrato richiede Windows.")
    import psutil
    import win32gui as gui
    import win32process
    matches = []

    def consider(hwnd, _, ignore_hint=False):
        if not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd):
            return
        title = gui.GetWindowText(hwnd).strip()
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        if not title or pid == os.getpid():
            return
        try:
            process = psutil.Process(pid).name()
        except psutil.Error:
            return
        if (hint and not ignore_hint and hint.casefold() not in title.casefold()
                and hint.casefold() != process.removesuffix(".exe").casefold()):
            return
        matches.append(Window(hwnd, pid, title, process))

    if hint:
        gui.EnumWindows(consider, None)
        if len(matches) > 1:
            foreground = gui.GetForegroundWindow()
            active_match = next((window for window in matches if window.hwnd == foreground), None)
            if active_match:
                matches = [active_match]
        if not matches and prefer_foreground:
            foreground = gui.GetForegroundWindow()
            if foreground:
                consider(foreground, None, ignore_hint=True)
    else:
        consider(gui.GetForegroundWindow(), None)
    if not matches:
        if hint:
            if prefer_foreground:
                raise Unavailable(
                    f"La finestra «{hint}» non è visibile e non c'è una finestra attiva accessibile."
                )
            raise Unavailable(f"La finestra «{hint}» non è ancora visibile.")
        raise Unavailable("Porta in primo piano la finestra da controllare.")
    if len(matches) > 1:
        raise Unavailable(f"Più finestre corrispondono a «{hint}». Indica un titolo univoco.")
    target = matches[0]
    if (is_sensitive(target.title) or re.search(r"\b(login|sign in|accedi|autenticazione|jarvis home)\b",
                                               target.title, re.I)
            or target.process.lower() in {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe",
                                          "conhost.exe", "consent.exe", "credentialuibroker.exe", "regedit.exe",
                                          "code.exe", "taskmgr.exe", "openskydive.exe"}):
        raise Unavailable("Questa finestra richiede il controllo manuale.")
    if gui.GetForegroundWindow() != target.hwnd:
        from core import appidentity
        if not appidentity.raise_hwnd(target.hwnd):
            raise Unavailable(f"Non riesco a portare «{target.title}» in primo piano.")
        deadline = time.monotonic() + 0.75
        while gui.GetForegroundWindow() != target.hwnd and time.monotonic() < deadline:
            time.sleep(0.05)
        if gui.GetForegroundWindow() != target.hwnd:
            raise Unavailable(f"Windows non ha portato «{target.title}» in primo piano.")
    return target


def _capture(hwnd, width, height):
    # PrintWindow avoids copying other windows covering this application.
    import win32gui as gui
    import win32ui
    from PIL import Image
    if not (32 <= width <= 8192 and 32 <= height <= 8192 and width * height <= 16000000):
        raise Unavailable("Ridimensiona la finestra prima di procedere.")
    dc = gui.GetDC(hwnd)
    src = dst = bmp = None
    try:
        src = win32ui.CreateDCFromHandle(dc)
        dst = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(src, width, height)
        dst.SelectObject(bmp)
        if not ctypes.windll.user32.PrintWindow(hwnd, dst.GetSafeHdc(), 3):
            raise Unavailable("L'app impedisce la lettura della finestra.")
        img = Image.frombuffer("RGB", (width, height), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        if all(low == high for low, high in img.getextrema()):
            raise Unavailable("Finestra illeggibile. Nessuna azione eseguita.")
        img.thumbnail((1280, 900))
        with io.BytesIO() as data:
            img.save(data, format="PNG", compress_level=2)
            return data.getvalue(), img.width / width, img.height / height
    finally:
        if dst:
            dst.DeleteDC()
        if bmp:
            gui.DeleteObject(bmp.GetHandle())
        if src:
            src.DeleteDC()
        gui.ReleaseDC(hwnd, dc)


class Driver:
    def __init__(self, target):
        self.target = target

    def check(self):
        import win32gui as gui
        import win32process
        w = self.target
        if (not gui.IsWindow(w.hwnd) or not gui.IsWindowVisible(w.hwnd) or gui.IsIconic(w.hwnd)
                or win32process.GetWindowThreadProcessId(w.hwnd)[1] != w.pid
                or gui.GetWindowText(w.hwnd).strip() != w.title):
            raise Unavailable("La finestra è cambiata. Selezionala di nuovo prima di ripartire.")

    def input_stamp(self):
        import win32api
        return win32api.GetLastInputInfo()

    def _tree(self):
        from pywinauto import Desktop
        import win32gui as gui
        self.check()
        window = Desktop(backend="uia").window(handle=self.target.hwnd).wrapper_object()
        x, y = gui.ClientToScreen(self.target.hwnd, (0, 0))
        _, _, width, height = gui.GetClientRect(self.target.hwnd)
        rows, handles = [], {}
        for element in window.descendants():
            info = element.element_info
            if not info.visible:
                continue
            if info.element.CurrentIsPassword:
                raise Unavailable("Campo protetto visibile. Gestisci personalmente questa schermata.")
            role = info.control_type
            if role not in ("Button", "Edit", "CheckBox", "RadioButton", "ListItem", "TabItem",
                            "Hyperlink", "Text", "MenuItem", "ComboBox"):
                continue
            r = info.rectangle
            if not (r.width() and r.height() and x <= r.mid_point().x < x+width and y <= r.mid_point().y < y+height):
                continue
            label = (info.name or "").strip()[:140]
            if is_sensitive(label):
                raise Unavailable("Contenuto sensibile visibile. Procedi manualmente.")
            if len(rows) >= 160:
                raise Unavailable("Troppi controlli. Riduci la finestra o chiedi una guida a JARVIS.")
            idx = len(rows)+1
            row = dict(id=idx, role=role, name=label, enabled=bool(info.enabled),
                       box=[r.left-x, r.top-y, r.width(), r.height()])
            if role == "Edit":
                try:
                    row["empty"] = not element.iface_value.CurrentValue
                except Exception:
                    row["empty"] = False
            if role == "CheckBox":
                row["checked"] = element.get_toggle_state() == 1
            rows.append(row)
            handles[idx] = element
        if not rows:
            raise Unavailable("Nessun controllo accessibile in questa finestra.")
        return (width, height), rows, handles

    def observe(self):
        size, rows, _ = self._tree()
        png, sx, sy = _capture(self.target.hwnd, *size)
        self.check()
        public = [dict(row, box=[round(v*s) for v,s in zip(row["box"], (sx,sy,sx,sy))]) for row in rows]
        return public, png, (size, rows)

    def perform(self, token, action, idx, value, guard):
        if action == "key":
            keys = {"up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27}
            key = value.casefold()
            if idx != 0 or key not in keys:
                raise Unavailable("Tasto direzionale non consentito.")
            self.check()
            guard()
            import win32api
            import win32con
            import win32gui as gui
            virtual_key = keys[key]
            scan_code = win32api.MapVirtualKey(virtual_key, 0)
            down = 1 | (scan_code << 16)
            up = down | (1 << 30) | (1 << 31)
            # Keep game input scoped to this window instead of injecting globally.
            gui.PostMessage(self.target.hwnd, win32con.WM_KEYDOWN, virtual_key, down)
            gui.PostMessage(self.target.hwnd, win32con.WM_KEYUP, virtual_key, up)
            self.check()
            return

        # Re-read UIA controls before dispatch to avoid stale element references.
        size, rows, elements = self._tree()
        if token != (size, rows):
            raise Unavailable("I controlli sono cambiati dopo l'anteprima. Passaggio annullato.")
        self.check()
        guard()
        element = elements[idx]
        if action == "type":
            field = element.iface_value
            if field.CurrentIsReadOnly or field.CurrentValue:
                raise Unavailable("Il campo non è vuoto o non è modificabile.")
            field.SetValue(value)
            if field.CurrentValue != value:
                raise Unavailable("Scrittura non verificata. Controlla il campo.")
        elif action == "click":
            role = rows[idx-1]["role"]
            if role == "CheckBox":
                element.iface_toggle.Toggle()
            elif role in ("RadioButton", "ListItem", "TabItem"):
                element.iface_selection_item.Select()
            elif role == "ComboBox":
                element.iface_expand_collapse.Expand()
            else:
                element.iface_invoke.Invoke()
        else:
            raise Unavailable("Azione non prevista.")
