"""Display 1 is the working desktop. Display 2 is the first other output."""
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication


def tv_screen():
    primary = QGuiApplication.primaryScreen()
    others = [s for s in QGuiApplication.screens() if s != primary]
    return min(others, key=lambda s: (s.geometry().x(), s.geometry().y()), default=primary)


def place_dashboard(win):
    resize = QTimer(win)
    resize.setSingleShot(True)
    resize.setInterval(250)

    def watch(screen):
        screen.geometryChanged.connect(lambda *_: resize.start())
        screen.availableGeometryChanged.connect(lambda *_: resize.start())
        screen.logicalDotsPerInchChanged.connect(lambda *_: resize.start())

    def move():
        screen = tv_screen()
        if screen is None:
            return
        if win.screen() != screen or not win.isVisible():
            fullscreen = win.isFullScreen() or not win.isVisible()
            if win.isVisible():
                win.showNormal()
            win.winId()
            win.windowHandle().setScreen(screen)
            win.setGeometry(screen.availableGeometry())
            if fullscreen:
                win.showFullScreen()
            else:
                win.show()
        elif win.isFullScreen() and win.geometry() != screen.geometry():
            win.setGeometry(screen.geometry())
        win._fit_side_columns()
        from gui.agenda import Agenda
        for dialog in win.findChildren(Agenda):
            if dialog.isVisible():
                dialog.fit_screen()
    resize.timeout.connect(move)
    move()
    win.showFullScreen()
    app = QGuiApplication.instance()
    for screen in app.screens():
        watch(screen)
    app.screenAdded.connect(watch)
    for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
        signal.connect(lambda *_: resize.start())
