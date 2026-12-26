"""Streaming captions shared by the desktop and Lens."""
import time

from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QFont, QPainter, QLinearGradient, QPen
from PyQt6.QtWidgets import QWidget

from gui.style import px_font, with_alpha
from gui.theme import C


class Transcript(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(50)
        self.setFont(px_font(16, QFont.Weight.Medium))
        self._text = ""
        self._start = 0.
        self._voice = False
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._animate)
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self.clear)

    def stream(self, text):
        self.display(text, True)

    def display(self, text, voice):
        self._text = " ".join(text.split())[-640:]
        self._voice = voice
        self._start = time.monotonic()
        self._timeout.start(10500 if voice else 6000)
        self._clock.start(33)
        self.update()

    def clear(self):
        self._clock.stop()
        self._text = ""
        self.update()

    def text(self):
        return self._text

    def _animate(self):
        if time.monotonic() - self._start > .85:
            self._clock.stop()
        self.update()

    def paintEvent(self, event):
        from gui.look import LOOK
        inset = 0
        if getattr(self,"home",False):
            inset = 14
        if inset and (getattr(self, "immersive", False) or LOOK.get("backdrop") == "black"):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            from PyQt6.QtGui import QColor
            p.setBrush(QColor("#000000"))
            p.drawRoundedRect(QRectF(0,-32,self.width(),self.height()+32-inset),23,23)
            p.end()
        if not self._text and inset and not getattr(self,"immersive",False):
            p = QPainter(self)
            p.setFont(px_font(18,QFont.Weight.Medium))
            p.setPen(with_alpha(C.WHITE,.92))
            p.drawText(self.rect().adjusted(0,0,0,-inset-9),Qt.AlignmentFlag.AlignCenter,"Come posso aiutarti?")
            p.end()
            return
        if not self._text:
            return
        p = QPainter(self)
        fm = self.fontMetrics()
        width = max(60, min(self.width() - 70, 760))
        # Work backwards so the newest word always stays in view.
        lines = [""]
        for word in reversed(self._text.split()):
            trial = (word + " " + lines[0]).strip()
            if fm.horizontalAdvance(trial) <= width:
                lines[0] = trial
            elif not lines[0]:
                lines[0] = fm.elidedText(word, Qt.TextElideMode.ElideLeft, width)
            elif len(lines) == 1:
                lines.insert(0, fm.elidedText(word, Qt.TextElideMode.ElideLeft, width))
            else:
                lines[0] = fm.elidedText("… " + lines[0], Qt.TextElideMode.ElideLeft, width)
                break
        age = min(1., (time.monotonic() - self._start) / .8) if LOOK.motion else 1.
        y = (self.height() - inset - len(lines) * 23) / 2
        for i, line in enumerate(lines):
            x = (self.width() - fm.horizontalAdvance(line)) / 2
            rect = QRectF(x, y, width + 10, 23)
            if self._voice and i == len(lines) - 1:
                last = fm.horizontalAdvance(line.split()[-1])
                end = self.width() - x
                light = QLinearGradient(end - last - 90, 0, end, 0)
                light.setColorAt(0, with_alpha(C.WHITE, .94))
                light.setColorAt(1, with_alpha(C.PRI, 1.))
                p.setPen(with_alpha(C.PRI, .18 * (1 - age)))
                for offset in (-2, 2):
                    p.drawText(rect.translated(0, offset), Qt.AlignmentFlag.AlignVCenter, line)
                p.setPen(QPen(light, 1))
            else:
                p.setPen(with_alpha(C.TEXT, .78))
            p.drawText(rect, Qt.AlignmentFlag.AlignVCenter, line)
            y += 23
        p.end()
