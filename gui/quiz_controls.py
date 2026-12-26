"""Shared controls for the desktop quiz and the floating Lens panel."""
from PyQt6.QtCore import Qt, QSize, QRectF
from PyQt6.QtGui import QFont, QPainter, QPen
from PyQt6.QtWidgets import QPushButton, QSizePolicy, QProgressBar

from gui.style import px_font, with_alpha
from gui.theme import C, qcol


def progress_bar():
    bar = QProgressBar()
    bar.setTextVisible(False)
    bar.setFixedHeight(5)
    bar.setStyleSheet(f"QProgressBar {{border:0; border-radius:2px; background:{C.BORDER}}}"
                      f"QProgressBar::chunk {{border-radius:2px; background:{C.PRI}}}")
    return bar


class Answer(QPushButton):
    flags = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignVCenter)

    def __init__(self, number, text=""):
        super().__init__(text)
        self.number = number
        self.verdict = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(px_font(14, QFont.Weight.Medium))
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setMinimumHeight(46)

    def heightForWidth(self, width):
        bounds = self.fontMetrics().boundingRect(0, 0, max(40, width - 72), 1000, self.flags, self.text())
        return max(46, bounds.height() + 22)

    def sizeHint(self):
        return QSize(240, self.heightForWidth(max(240, self.width())))

    def minimumSizeHint(self):
        return QSize(100, 46)

    def mark(self, verdict):
        self.verdict = verdict
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.isEnabled() and (self.underMouse() or self.hasFocus())
        accent = C.GREEN if self.verdict is True else C.RED if self.verdict is False else C.PRI
        active = hover or self.verdict is not None
        p.setBrush(with_alpha(accent if active else C.WHITE, .16 if active else .05))
        p.setPen(QPen(with_alpha(accent if active else C.WHITE, .86 if active else .14), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        tag = QRectF(12, (self.height() - 26) / 2, 26, 26)
        p.setBrush(with_alpha(accent, .15))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(tag, 9, 9)
        p.setPen(qcol(accent))
        p.setFont(px_font(13, QFont.Weight.DemiBold))
        glyph = chr(65 + self.number) if self.verdict is None else ("✓" if self.verdict else "×")
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, glyph)
        p.setFont(self.font())
        p.setPen(qcol(C.WHITE if self.isEnabled() or active else C.TEXT_MED))
        p.drawText(self.rect().adjusted(51, 0, -16, 0), self.flags, self.text())
        p.end()
