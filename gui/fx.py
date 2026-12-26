"""Qt surface styling and Lens startup."""
from PyQt6.QtCore import (QEvent, QObject, Qt, QPoint, QPointF, QRectF,
                          QPropertyAnimation, QEasingCurve, QVariantAnimation)
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QRegion
from PyQt6.QtWidgets import QApplication, QWidget, QAbstractButton
from gui.style import with_alpha
from gui.theme import C


def motion():
    from gui.look import LOOK
    return LOOK.motion


class _Pulse(QWidget):
    """Transient click feedback. The underlying control keeps all pointer events."""
    def __init__(self, button, point):
        super().__init__(button)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(button.rect())
        self.point = point
        self.progress = 0.
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.)
        self.anim.setEndValue(1.)
        self.anim.setDuration(390)
        self.anim.valueChanged.connect(self.step)
        self.anim.finished.connect(self.deleteLater)
        self.show()
        self.anim.start()

    def step(self, t):
        self.progress = t
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        radius = min(18., self.height()/2)
        clip.addRoundedRect(QRectF(self.rect()),radius,radius)
        p.setClipPath(clip)
        r = (self.width()+self.height())*(1-(1-self.progress)**3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(with_alpha(C.PRI, .32*(1-self.progress)*motion()))
        p.drawEllipse(self.point,r,r)


def enter_panel(widget, side=""):
    """Slide floating panels. Reveal layout-managed trays without resizing the HUD."""
    if not motion():
        return
    previous = getattr(widget,"_entry",None)
    if previous:
        previous.stop()
        previous.deleteLater()
    if side:
        anim = QVariantAnimation(widget)
        anim.setStartValue(0.)
        anim.setEndValue(1.)
        def reveal(t):
            w = max(1, round(t*widget.width()))
            x = 0 if side=="left" else widget.width()-w
            widget.setMask(QRegion(x, 0, w, widget.height()))
        reveal(0)
        anim.valueChanged.connect(reveal)
        anim.finished.connect(widget.clearMask)
    else:
        anim = QPropertyAnimation(widget,b"pos",widget)
        end = widget.pos()
        anim.setStartValue(end+QPoint(0,round(34*motion())))
        anim.setEndValue(end)
    widget._entry = anim
    anim.setDuration(340 if motion()==1 else 430)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start()


class _Glass(QObject):
    """Vetro liquido per tutti i pannelli a comparsa (Memoria, Look, Plugin, Setup...)."""
    def eventFilter(self, w, ev):
        if ev.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress) and isinstance(w,QAbstractButton):
            if w.isEnabled() and motion() and type(w.window()).__module__.startswith("gui."):
                if ev.type()==QEvent.Type.MouseButtonPress and ev.button()==Qt.MouseButton.LeftButton:
                    _Pulse(w, ev.position())
                elif ev.type()==QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Space,Qt.Key.Key_Return):
                    _Pulse(w,QPointF(w.rect().center()))
        if ev.type() == QEvent.Type.Show and isinstance(w, QWidget) and type(w).__module__.startswith("gui."):
            name = type(w).__name__
            if name.endswith(("Overlay", "ClipboardPanel", "ConfirmBanner")) and not w.property("glass"):
                w.setProperty("glass", True)
                if not w.objectName():
                    w.setObjectName(name)
                b = QColor(C.BG)
                w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                w.setStyleSheet(w.styleSheet() + f"""
                  QWidget#{w.objectName()} {{ background: qlineargradient(x1:0,y1:0,x2:0.6,y2:1,
                    stop:0 {C.PANEL2}, stop:0.12 rgba({b.red()},{b.green()},{b.blue()},238),
                    stop:0.8 rgba({b.red()},{b.green()},{b.blue()},242), stop:1 {C.PANEL});
                    border: 1px solid {C.BORDER_A}; border-radius: 22px; }}""")
        return False

_filter = None
def install_glass():
    global _filter
    if _filter is None:
        _filter = _Glass(); QApplication.instance().installEventFilter(_filter)

def start_lens():
    """Accende la lente (e l'icona) usando il modulo già caricato, se c'è."""
    import importlib, sys, threading
    def go():
        try:
            mod = next((m for m in list(sys.modules.values())
                        if str(getattr(m, "__file__", "")).endswith("screen_lens.py")), None)
            mod = mod or importlib.import_module("plugins.screen_lens")
            print(f"[Lente] {mod._start()}")
        except Exception as e:                                    # noqa: BLE001
            print(f"[Lente] non avviata: {e!r}")
    threading.Thread(target=go, daemon=True).start()
