"""JARVIS Discord messenger with human destination review and approval."""

# Redesigned from GEMIND's MIT-licensed Discord plugin; see
# _JARVIS_PLUGINS_LICENSE.txt.

import platform
import threading
import time

from core import confirm, gemini

PLUGIN = {
    "name": "discord_messenger",
    "description": (
        "Prepares a one-off plain-text message in the Discord desktop app, "
        "then waits for the user to inspect the visible conversation and "
        "confirm on the JARVIS HUD before sending. Use only when the user "
        "explicitly asks to send a Discord message. Does not send mentions or "
        "run an autonomous takeover; use send_message for other platforms and "
        "chat_takeover for an explicitly requested timed takeover. No screen "
        "image is sent to a model."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "request": {
                "type": "STRING",
                "description": "The user's exact Discord messaging request.",
            },
        },
        "required": ["request"],
    },
}

_busy_lock = threading.Lock()
_busy = False
_MAX_MESSAGE_CHARS = 2000


def _active_discord_window(pygetwindow):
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


def _open_conversation(pyautogui, pyperclip, pygetwindow, destination: str) -> bool:
    """Open a DM/channel with Discord's Quick Switcher and leave the input box."""
    pyautogui.hotkey("ctrl", "k")
    time.sleep(0.6)
    _paste_text(pyautogui, pyperclip, destination)
    time.sleep(1.2)
    pyautogui.press("enter")
    time.sleep(1.0)
    return _active_discord_window(pygetwindow) is not None


def _focus_discord(pygetwindow):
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
        return _active_discord_window(pygetwindow)
    except Exception as exc:
        print(f"[DiscordMessenger] Could not focus Discord: {exc}")
        return None


def _paste_text(pyautogui, pyperclip, text: str) -> None:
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
                print(f"[DiscordMessenger] Could not restore clipboard: {exc}")


def _activate_window(window, pygetwindow) -> bool:
    try:
        if window.isMinimized:
            window.restore()
        window.activate()
        time.sleep(0.3)
    except Exception as exc:
        print(f"[DiscordMessenger] Could not restore Discord: {exc}")
        return False
    return _active_discord_window(pygetwindow) is not None


def _clear_draft_if_active(pygetwindow, pyautogui) -> None:
    try:
        if _active_discord_window(pygetwindow) is None:
            return
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("backspace")
    except Exception as exc:
        print(f"[DiscordMessenger] Could not clear the unsent draft: {exc}")


def _schedule_draft_clear(pygetwindow, pyautogui) -> None:
    threading.Thread(
        target=_clear_draft_if_active,
        args=(pygetwindow, pyautogui),
        daemon=True,
        name="discord-draft-cleanup",
    ).start()


def _parse_request(request: str) -> dict:
    prompt = (
        "Extract a one-off plain-text Discord message from the user's request. "
        "Do not add an @mention or mass ping. If the user asks for an exact "
        "message, preserve its wording. Return only JSON with string keys "
        '"destination" (the intended DM recipient or server/channel) and '
        '"message" (the draft to send).\n'
        f"User request: {request}"
    )
    data = gemini.as_json(prompt, tier=gemini.SMART, timeout_ms=45_000)
    if not isinstance(data, dict):
        raise RuntimeError("The configured model could not parse the Discord request.")
    destination = str(data.get("destination") or "").strip()
    message = str(data.get("message") or "").strip()
    if not destination or len(destination) > 120:
        raise ValueError("I could not identify a valid Discord recipient or channel.")
    if not message or len(message) > _MAX_MESSAGE_CHARS:
        raise ValueError("The message must contain 1 to 2000 characters.")
    if "@" in message:
        raise ValueError("Discord mentions are not supported by this plugin; no message was sent.")
    return {"destination": destination, "message": message}


def _report_result(player, result: str) -> None:
    if player is None:
        return
    try:
        player.show_content("DISCORD MESSAGE RESULT", result)
    except Exception as exc:
        print(f"[DiscordMessenger] Could not update content panel: {exc}")
    request_say = getattr(player, "request_say", None)
    if callable(request_say):
        try:
            request_say(
                "[DISCORD MESSAGE RESULT] Tell the user, in their language, "
                "that the message was attempted only if the result says so. "
                "Be explicit that delivery is unverified. Result: " + result
            )
        except Exception as exc:
            print(f"[DiscordMessenger] Could not announce result: {exc}")


def _prepare_and_confirm(request: str, player) -> None:
    global _busy
    try:
        if platform.system() != "Windows":
            raise RuntimeError("Discord desktop automation is supported only on Windows.")
        if confirm.pending_title():
            raise RuntimeError("Another confirmation is already waiting on the HUD.")

        spec = _parse_request(request)
        if confirm.pending_title():
            raise RuntimeError("Another confirmation is already waiting on the HUD.")
        try:
            import pyautogui
            import pygetwindow
            import pyperclip
        except ImportError as exc:
            raise RuntimeError(
                f"A required desktop library is missing: {exc}. "
                "Install pyautogui, pygetwindow, and pyperclip."
            ) from exc

        window = _focus_discord(pygetwindow)
        if window is None:
            raise RuntimeError("I could not focus the Discord desktop app.")

        if not _open_conversation(
            pyautogui, pyperclip, pygetwindow, spec["destination"]
        ):
            raise RuntimeError(
                "Discord lost focus or the quick switcher could not open "
                f"the destination '{spec['destination']}'."
            )

        _paste_text(pyautogui, pyperclip, spec["message"])
        time.sleep(0.3)

        def send_after_confirmation() -> str:
            if not _activate_window(window, pygetwindow):
                return "Discord is no longer active, so nothing was sent."
            pyautogui.press("enter")
            return (
                f"Pressed send for the message to {spec['destination']}. "
                "Discord delivery could not be independently confirmed."
            )

        if confirm.pending_title():
            _schedule_draft_clear(pygetwindow, pyautogui)
            raise RuntimeError("Another confirmation is already waiting on the HUD.")
        confirmation = confirm.request(
            key="discord_messenger",
            title=f"Send Discord message to {spec['destination']}",
            detail=(
                "Inspect the visible Discord conversation and draft. Confirm "
                "only if both are correct; otherwise cancel.\n\n"
                f"To: {spec['destination']}\n\n{spec['message']}"
            ),
            run=send_after_confirmation,
            report=lambda result: _report_result(player, result),
            on_cancel=lambda: _schedule_draft_clear(pygetwindow, pyautogui),
        )
        if not confirmation.startswith("[CONFIRMATION_PENDING]"):
            _report_result(player, confirmation)
            return
        request_say = getattr(player, "request_say", None) if player else None
        if callable(request_say):
            request_say(
                "[DISCORD CONFIRMATION] Tell the user, in their language, to "
                "inspect the Discord conversation and draft, then confirm or "
                "cancel on the JARVIS HUD. Do not say it was sent."
            )
    except Exception as exc:
        message = f"Discord message was not sent: {exc}"
        print(f"[DiscordMessenger] {message}")
        _report_result(player, message)
    finally:
        with _busy_lock:
            _busy = False


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _busy
    request = str((parameters or {}).get("request") or "").strip()
    if not request:
        return "Tell me who to message on Discord and what to say."
    if len(request) > 2000:
        return "Please shorten the Discord request to 2000 characters or fewer."
    if confirm.pending_title():
        return "Another confirmation is already waiting on the JARVIS HUD."

    with _busy_lock:
        if _busy:
            return "A Discord message is already being prepared."
        _busy = True
    try:
        threading.Thread(
            target=_prepare_and_confirm,
            args=(request, player),
            daemon=True,
            name="discord-message-prepare",
        ).start()
    except RuntimeError as exc:
        with _busy_lock:
            _busy = False
        return f"Discord message preparation could not start: {exc}"
    return "Preparing the Discord message. I will ask for confirmation before sending."
