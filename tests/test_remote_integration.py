import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QWidget

from remote import integration
from remote.integration import _Bus


def test_bus_dispatches_worker_callbacks_on_qt_thread():
    app = QApplication.instance() or QApplication([])
    gui_thread = threading.get_ident()
    callback_threads = []
    bus = _Bus()

    worker = threading.Thread(
        target=lambda: bus.call.emit(
            lambda: callback_threads.append(threading.get_ident())
        )
    )
    worker.start()
    worker.join()

    deadline = time.monotonic() + 1
    while not callback_threads and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)

    assert callback_threads == [gui_thread]


def test_install_preserves_existing_rotating_remote_callbacks():
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    bridge = SimpleNamespace(
        clients=0,
        log=[],
        push=lambda *args, **kwargs: None,
        update=lambda **kwargs: None,
    )
    log = SimpleNamespace(append_log=lambda *args, **kwargs: None)
    window._log = log
    window.hud = SimpleNamespace()
    window.on_text_command = None
    window.on_interrupt = None
    window.on_remote_sleep = None
    window.on_remote_wake = None
    window._set_muted = lambda muted: None
    window.notify_phone_connected = lambda: None
    existing_click = lambda: ("rotating-url", "one-time-code")
    existing_disconnect = lambda: True
    window.on_remote_clicked = existing_click
    window.on_remote_disconnect = existing_disconnect

    with patch.object(integration.S, "BRIDGE", bridge), \
            patch.object(integration.S, "load_cfg", return_value={}), \
            patch.object(integration.S, "start_in_thread", return_value=object()):
        integration.install(window)

    assert window.on_remote_clicked is existing_click
    assert window.on_remote_disconnect is existing_disconnect
    window.close()
