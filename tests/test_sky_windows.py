"""Opt-in Windows integration on a dedicated off-screen, synthetic form."""
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

_FORM = """
import win32api, win32con as c, win32gui as g
def events(hwnd, msg, w, l):
    if msg == c.WM_COMMAND and w == 103:
        if g.GetWindowText(edit) == "LUNA":
            g.SetWindowText(result,"Prova completata 47")
        return 0
    if msg == c.WM_KEYDOWN:
        g.SetWindowText(result,"Tasto " + str(w))
        return 0
    if msg == c.WM_DESTROY:
        g.PostQuitMessage(0)
        return 0
    return g.DefWindowProc(hwnd,msg,w,l)
wc = g.WNDCLASS()
wc.hInstance=win32api.GetModuleHandle(None)
wc.lpszClassName="TestDesktopAutomation"
wc.lpfnWndProc=events
wc.hbrBackground=c.COLOR_WINDOW+1
klass=g.RegisterClass(wc)
root=g.CreateWindowEx(c.WS_EX_TOOLWINDOW|c.WS_EX_NOACTIVATE,klass,"Modulo di prova 47",
                      c.WS_OVERLAPPEDWINDOW,-9000,60,460,310,0,0,wc.hInstance,None)
def add(role, text, y, ident):
    return g.CreateWindowEx(0,role,text,c.WS_CHILD|c.WS_VISIBLE|c.WS_BORDER,30,y,300,32,
                             root,ident,wc.hInstance,None)
add("STATIC","Nome",15,101)
edit=add("EDIT","",55,102)
add("BUTTON","Verifica",100,103)
result=add("STATIC","In attesa",155,104)
g.ShowWindow(root,c.SW_SHOWNOACTIVATE)
g.UpdateWindow(root)
print(root,flush=True)
g.PumpMessages()
"""


class WindowSelectionTests(unittest.TestCase):
    def _modules(self, windows, foreground):
        titles, pids, names = {}, {}, {}
        for hwnd, title, pid, process in windows:
            titles[hwnd] = title
            pids[hwnd] = pid
            names[pid] = process

        def enum_windows(callback, parameter):
            for row in windows:
                callback(row[0], parameter)

        gui = SimpleNamespace(
            IsWindowVisible=lambda hwnd: hwnd in titles,
            IsIconic=lambda hwnd: hwnd not in titles,
            GetWindowText=lambda hwnd: titles[hwnd],
            GetForegroundWindow=lambda: foreground[0],
            EnumWindows=enum_windows,
        )
        win32process = SimpleNamespace(
            GetWindowThreadProcessId=lambda hwnd: (1, pids[hwnd])
        )
        psutil = SimpleNamespace(
            Error=Exception,
            Process=lambda pid: SimpleNamespace(name=lambda: names[pid]),
        )
        return gui, win32process, psutil

    def test_inferred_hint_falls_back_to_accessible_foreground(self):
        from plugins._sky_window import select
        foreground = [22]
        gui, win32process, psutil = self._modules([
            (22, "Play Chess Online - Brave", 123, "brave.exe"),
        ], foreground)
        with patch("plugins._sky_window.sys.platform", "win32"), \
                patch.dict(sys.modules, {
                    "win32gui": gui, "win32process": win32process, "psutil": psutil,
                }), patch("core.appidentity.raise_hwnd") as raise_hwnd:
            selected = select("chess.com", prefer_foreground=True)
        self.assertEqual(selected.hwnd, 22)
        raise_hwnd.assert_not_called()

    def test_named_window_is_brought_to_foreground(self):
        from plugins._sky_window import select
        foreground = [0]
        gui, win32process, psutil = self._modules([
            (22, "Chess", 123, "brave.exe"),
        ], foreground)

        def raise_window(hwnd):
            foreground[0] = hwnd
            return True

        with patch("plugins._sky_window.sys.platform", "win32"), \
                patch.dict(sys.modules, {
                    "win32gui": gui, "win32process": win32process, "psutil": psutil,
                }), patch("core.appidentity.raise_hwnd", side_effect=raise_window) as raise_hwnd:
            selected = select("Chess")
        self.assertEqual(selected.hwnd, 22)
        raise_hwnd.assert_called_once_with(22)


@unittest.skipUnless(sys.platform == "win32" and os.getenv("JARVIS_TEST_WINDOWS") == "1",
                     "opt-in Windows UI Automation")
class WindowsTests(unittest.TestCase):
    def test_isolated_native_form(self):
        import time
        import win32gui
        import win32con
        from plugins._sky_window import Window, Driver, Unavailable
        with subprocess.Popen([sys.executable, "-c", _FORM], stdout=subprocess.PIPE,
                              creationflags=subprocess.CREATE_NO_WINDOW) as test:
            hwnd = int(test.stdout.readline())
            try:
                driver = Driver(Window(hwnd, test.pid, "Modulo di prova 47", "python.exe"))
                rows, png, token = driver.observe()
                self.assertTrue(png.startswith(b"\x89PNG"))
                field = next(r for r in rows if r["role"] == "Edit")
                self.assertEqual(field["name"], "Nome")
                self.assertTrue(field["empty"])
                driver.perform(token, "type", field["id"], "LUNA", lambda: None)
                with self.assertRaises(Unavailable):
                    driver.perform(token, "type", field["id"], "ALTERATO", lambda: None)
                rows, _, token = driver.observe()
                button = next(r for r in rows if r["name"] == "Verifica")
                driver.perform(token, "click", button["id"], "", lambda: None)
                time.sleep(.25)
                rows, _, _ = driver.observe()
                self.assertIn("Prova completata 47", [r["name"] for r in rows])
            finally:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                try:
                    test.wait(3)
                except subprocess.TimeoutExpired:
                    test.terminate()

    def test_arrow_key_is_posted_to_the_selected_window(self):
        import time
        import win32gui
        import win32con
        from plugins._sky_window import Window, Driver
        with subprocess.Popen([sys.executable, "-c", _FORM], stdout=subprocess.PIPE,
                              creationflags=subprocess.CREATE_NO_WINDOW) as test:
            hwnd = int(test.stdout.readline())
            try:
                driver = Driver(Window(hwnd, test.pid, "Modulo di prova 47", "python.exe"))
                _, _, token = driver.observe()
                driver.perform(token, "key", 0, "left", lambda: None)
                time.sleep(.1)
                rows, _, _ = driver.observe()
                self.assertIn("Tasto 37", [row["name"] for row in rows])
            finally:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                try:
                    test.wait(3)
                except subprocess.TimeoutExpired:
                    test.terminate()
