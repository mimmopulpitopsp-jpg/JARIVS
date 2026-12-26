"""Glass controls for the desktop. Everything is painted on the Qt thread."""
from __future__ import annotations

import math

from PyQt6.QtCore import Qt, QPointF, QRectF, QLineF, pyqtSignal
from PyQt6.QtGui import QBrush, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from gui.style import px_font, with_alpha
from gui.theme import C, qcol
from gui.widgets import FileDropZone, paint_icon


def glass(p, rect, radius, *, hover=False, active=False, dark=False):
    """Translucent charcoal, with a bright upper edge and a dim lower rim."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.save()
    base = QLinearGradient(rect.topLeft(), rect.bottomRight())
    base.setColorAt(0, with_alpha(C.WHITE, .14 if hover else .095))
    base.setColorAt(.42, with_alpha(C.WHITE, .047))
    base.setColorAt(.94, with_alpha(C.PRI if active else C.WHITE, .105 if active else .06))
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    edge.setColorAt(0, with_alpha(C.WHITE, .5 if hover else .32))
    edge.setColorAt(.6, with_alpha(C.WHITE, .13))
    edge.setColorAt(1, with_alpha(C.PRI if active else C.WHITE, .30 if active else .18))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(with_alpha(C.BG, .88 if dark else .44))
    p.drawRoundedRect(rect, radius, radius)
    p.setPen(QPen(QBrush(edge), 1.0))
    p.setBrush(base)
    p.drawRoundedRect(rect, radius, radius)
    p.restore()


class Glass(QWidget):
    def __init__(self, radius=24, parent=None):
        super().__init__(parent)
        self.radius = radius

    def paintEvent(self, event):
        p = QPainter(self)
        glass(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.radius)


class Button(QPushButton):
    def __init__(self, kind, label="", width=40, height=40, *, solid=False, plain=False):
        super().__init__(label)
        self.kind, self.solid, self.plain = kind, solid, plain
        self.setFixedSize(width, height)
        self.setFont(px_font(12, QFont.Weight.Medium))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(label or kind)
        self.setStyleSheet("border: 0; background: transparent")

    def set_look(self, kind, label, colour):
        self.kind = kind
        self.setAccessibleName(label)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.underMouse() or self.hasFocus()
        act = self.isChecked()
        col = qcol(C.WHITE if hover or act else C.TEXT)
        if self.solid:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcol(C.WHITE if hover else C.PRI))
            p.drawEllipse(r)
            col = qcol(C.BG)
        elif not self.plain or act or hover:
            glass(p, r, r.height()/2, hover=hover, active=act)
        if self.kind == "mic_off":
            col = qcol(C.MUTED_C)
        if self.property("waiting"):
            col = qcol(C.AMB)
        x = r.height()/2+1 if self.text() else r.center().x()
        y = r.center().y()
        p.setPen(QPen(col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.kind == "wave":
            for i, size in enumerate((2, 5, 9, 4, 6, 2)):
                p.drawLine(QLineF(x-7.5+i*3, y-size, x-7.5+i*3, y+size))
        elif self.kind == "sleep":
            path = QPainterPath(QPointF(x+7,y+3))
            path.cubicTo(x-3,y+6,x-5,y-3,x-2,y-8)
            path.cubicTo(x-15,y-4,x-5,y+16,x+7,y+3)
            p.drawPath(path)
        elif self.kind == "wake":
            p.drawEllipse(QPointF(x,y),4,4)
            p.save()
            p.translate(x,y)
            for _ in range(8):
                p.drawLine(0,6,0,9)
                p.rotate(45)
            p.restore()
        elif self.kind == "chat":
            p.drawRoundedRect(QRectF(x-8, y-7, 16, 13), 4, 4)
            for i in (-4, 0, 4):
                p.drawPoint(QPointF(x+i, y))
        elif self.kind == "history":
            p.drawEllipse(QPointF(x, y), 8, 8)
            p.drawLine(QLineF(x, y-4, x, y))
            p.drawLine(QLineF(x, y, x+3, y+2))
        elif self.kind == "reset":
            p.drawArc(QRectF(x-7, y-7, 14, 14), 30*16, 278*16)
            p.drawLine(QLineF(x+6, y-3, x+6, y-8))
            p.drawLine(QLineF(x+6, y-3, x+1, y-3))
        elif self.kind == "up":
            p.drawLine(QLineF(x, y-7, x, y+7))
            for d in (-1, 1):
                p.drawLine(QLineF(x, y-7, x+d*6, y-1))
        else:
            paint_icon(p, self.kind, QRectF(x-10, y-10, 20, 20), col)
        if self.text():
            p.setPen(col)
            p.setFont(self.font())
            p.drawText(r.adjusted(x+15, 0, -3, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class Selector(Glass):
    picked = pyqtSignal(str)

    def __init__(self):
        super().__init__(22)
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 5, 5, 5)
        row.setSpacing(2)
        self.buttons = {}
        for key, name in (("brain", "Sfera"), ("vortice", "Vortice"), ("plasma", "Plasma")):
            button = QPushButton(name)
            button.setFixedSize(82, 34)
            button.setFont(px_font(13, QFont.Weight.Medium))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(f"""
                QPushButton {{ color: {C.TEXT_MED}; border: 0; background: transparent; border-radius: 17px }}
                QPushButton:hover {{ background: rgba(255,255,255,16); color: {C.WHITE} }}
                QPushButton:checked {{ background: rgba(255,255,255,32); border: 1px solid rgba(255,255,255,45); color: {C.WHITE} }}
            """)
            button.clicked.connect(lambda _, k=key: self.picked.emit(k))
            row.addWidget(button)
            self.buttons[key] = button

    def select(self, key):
        for name, button in self.buttons.items():
            button.setChecked(name == key)


class Attachment(FileDropZone):
    cleared = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._canvas.hide()
        self.setFixedSize(42, 42)
        self.setToolTip("Allega o trascina un file o una cartella")
        self.setAccessibleName("Allega file")
        self._anim_tmr.stop()
        self.file_selected.connect(lambda _: self.update())

    def mousePressEvent(self, event):
        if self.current_file():
            self.clear_file()
            self.cleared.emit()
            self.update()
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self._drag_over:
            glass(p, QRectF(1, 1, 40, 40), 20, hover=True)
        paint_icon(p, "close" if self.current_file() else "plus", QRectF(10, 10, 22, 22),
                   qcol(C.PRI if self.current_file() else C.TEXT))


class Emblem(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(38, 38)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(19, 19)
        p.setPen(QPen(qcol(C.PRI), 1.6))
        for i in range(3):
            p.drawArc(QRectF(-15, -15, 30, 30), (i*120+15)*16, 93*16)
            a = math.radians(i*120)
            p.drawEllipse(QPointF(math.cos(a)*15, -math.sin(a)*15), 1.1, 1.1)
        p.setPen(QPen(qcol(C.WHITE), 1.1))
        p.drawEllipse(QPointF(), 9.5, 9.5)
        p.setBrush(qcol(C.PRI))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(), 5.2, 5.2)
