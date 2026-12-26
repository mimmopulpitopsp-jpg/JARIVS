"""Shared desktop transport helpers for Discord plugins."""

import platform
import threading
import time


def active_window(pygetwindow):
    if platform.system() == "Windows":
        try:
            import win32gui
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd) or ""
            if "discord" in title.lower():
                for window in pygetwindow.getAllWindows():
                    if getattr(window, "_hWnd", None) == hwnd:
                        return window
        except Exception:
            pass
    window = pygetwindow.getActiveWindow()
    if window is not None and "discord" in str(window.title or "").lower():
        return window
    return None


def paste_text(pyautogui, pyperclip, text: str) -> None:
    old_clipboard = None
    try:
        old_clipboard = pyperclip.paste()
    except Exception:
        pass
    try:
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.2)
    finally:
        if old_clipboard is not None:
            try:
                pyperclip.copy(old_clipboard)
            except Exception as exc:
                print(f"[DiscordCore] Could not restore clipboard: {exc}")


def open_conversation(pyautogui, pyperclip, pygetwindow, destination: str) -> bool:
    """Open a DM/channel with Discord's Quick Switcher."""
    pyautogui.hotkey("ctrl", "k")
    time.sleep(0.6)
    paste_text(pyautogui, pyperclip, destination)
    time.sleep(1.2)
    pyautogui.press("enter")
    time.sleep(1.0)
    return active_window(pygetwindow) is not None


def focus_discord(pygetwindow):
    import os

    matches = [
        window for window in pygetwindow.getAllWindows()
        if "discord" in str(window.title or "").lower()
    ]
    window = max(matches, key=lambda item: item.width * item.height) if matches else None
    if window is None:
        if platform.system() != "Windows":
            return None
        try:
            os.startfile("discord://")
        except OSError:
            return None
        for _ in range(12):
            time.sleep(1)
            matches = [
                candidate for candidate in pygetwindow.getAllWindows()
                if "discord" in str(candidate.title or "").lower()
            ]
            if matches:
                window = matches[0]
                break
    if window is None:
        return None
    try:
        if window.isMinimized:
            window.restore()
        window.activate()
        time.sleep(0.5)
        return active_window(pygetwindow)
    except Exception as exc:
        print(f"[DiscordCore] Could not focus Discord: {exc}")
        return None


def activate_window(window, pygetwindow) -> bool:
    try:
        if window.isMinimized:
            window.restore()
        window.activate()
        time.sleep(0.3)
    except Exception as exc:
        print(f"[DiscordCore] Could not restore Discord: {exc}")
        return False
    return active_window(pygetwindow) is not None


def clear_draft_if_active(pygetwindow, pyautogui) -> None:
    try:
        if active_window(pygetwindow) is None:
            return
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("backspace")
    except Exception as exc:
        print(f"[DiscordCore] Could not clear the unsent draft: {exc}")


def schedule_draft_clear(pygetwindow, pyautogui) -> None:
    threading.Thread(
        target=clear_draft_if_active,
        args=(pygetwindow, pyautogui),
        daemon=True,
        name="discord-draft-cleanup",
    ).start()
