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
    base.setColorAt(0, with_alpha(C.PRI if active else C.WHITE, .16 if active else .075))
    base.setColorAt(1, with_alpha(C.PRI, .11 if active else .025))
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    edge.setColorAt(0, with_alpha(C.PRI if active else C.WHITE, .65 if active else .21))
    edge.setColorAt(1, with_alpha(C.PRI if active else C.WHITE, .23 if active else .085))
    radius = min(radius, rect.height()/2)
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
        from PyQt6.QtCore import QVariantAnimation, QEasingCurve
        self.lift = QVariantAnimation(self)
        self.lift.setDuration(190)
        self.lift.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.lift.valueChanged.connect(lambda _: self.update())
        self.setFixedSize(width, height)
        self.setFont(px_font(12, QFont.Weight.Medium))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(label or kind)
        self.setStyleSheet("border: 0; background: transparent")

    def _hover(self, value):
        from gui.look import LOOK
        self.lift.stop()
        self.lift.setStartValue(float(self.lift.currentValue() or 0))
        self.lift.setEndValue(value)
        self.lift.setDuration(180 if LOOK.motion else 0)
        self.lift.start()

    def enterEvent(self, event):
        self._hover(1.)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover(0.)
        super().leaveEvent(event)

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
        amount = self.lift.currentValue() or 0
        p.translate(0, 1 if self.isDown() else -amount)
        col = qcol(C.PRI if hover or act else C.TEXT_MED)
        if self.solid:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcol(C.WHITE if hover else C.PRI))
            p.drawEllipse(r)
            col = qcol(C.BG)
        elif not self.plain or act or hover:
            glass(p, r, 12, hover=hover, active=act or hover)
        if self.kind == "mic_off":
            col = qcol(C.MUTED_C)
        if self.property("waiting"):
            col = qcol(C.AMB)
        x = r.height()/2+1 if self.text() else r.center().x()
        y = r.center().y()
        p.setPen(QPen(col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.plain and not self.text():
            p.translate(x, y)
            p.scale(1 + .15*amount, 1 + .15*amount)
            p.translate(-x, -y)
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


class Switch(QWidget):
    picked = pyqtSignal(str)

    def __init__(self, items, width=88, height=34):
        super().__init__()
        from PyQt6.QtCore import QVariantAnimation, QEasingCurve
        self.position = 0.
        self.index = 0
        self.cell = width
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self.slide)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(0)
        self.buttons = {}
        for key, name in items:
            button = QPushButton(name)
            button.setFixedSize(width, height)
            button.setFont(px_font(12, QFont.Weight.Medium))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(f"""
                QPushButton {{ color:{C.TEXT_MED}; border:none; background:transparent }}
                QPushButton:hover {{ color:{C.WHITE} }}
                QPushButton:checked {{ color:{C.PRI}; font-weight:600 }}
            """)
            button.clicked.connect(lambda _, k=key: self.picked.emit(k))
            row.addWidget(button)
            self.buttons[key] = button
        self.setFixedSize(width*len(items)+8, height+8)
        self.select(items[0][0])

    def slide(self, x):
        self.position = x
        self.update()

    def select(self, key):
        from gui.look import LOOK
        for i, (name, button) in enumerate(self.buttons.items()):
            button.setChecked(name == key)
            if name == key and self.index != i:
                self.index = i
                self.anim.stop()
                if not LOOK.motion or not self.isVisible():
                    self.slide(float(i))
                else:
                    self.anim.setStartValue(float(self.position))
                    self.anim.setEndValue(float(i))
                    self.anim.setDuration(260)
                    self.anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        x = 4 + self.cell*(self.position+.5)
        p.setPen(QPen(qcol(C.PRI), 1.5))
        p.drawLine(QLineF(x-10,self.height()-3,x+10,self.height()-3))
        p.end()


class Selector(Switch):
    def __init__(self):
        super().__init__([("brain", "Sfera"), ("vortice", "Vortice"), ("plasma", "Flusso")], 70, 29)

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
