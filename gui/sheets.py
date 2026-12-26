"""Shared desktop dialogs and controls for the dashboard."""
from PyQt6.QtCore import QByteArray, QRectF, Qt, QSize
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QVBoxLayout)
from gui.style import px_font, with_alpha
from gui.theme import C

_PATHS = {
    "calendar": "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4M17 3v4M3 10h18M8 14h2M14 14h2M8 17h2",
    "reminder": "M5 11a7 7 0 0 1 14 0q0 4 2 6H3q2-2 2-6M10 20q2 2 4 0M12 2v2",
    "timer": "M12 6a8 8 0 1 0 .01 0M10 2h4M12 2v4M18 8l2-2M12 10v4l2 1",
    "alarm": "M12 5a8 8 0 1 0 .01 0M3 6l4-4M17 2l4 4M7 20l-1 2M17 20l1 2M12 9v4l3 2",
    "weather": "M6 19a4 4 0 0 1 0-8 6 6 0 0 1 12 1 3.5 3.5 0 0 1 0 7Z",
    "phone": "M8 2h8q3 0 3 3v14q0 3-3 3H8q-3 0-3-3V5q0-3 3-3M10 18h4",
    "close": "M6 6l12 12M6 18L18 6",
    "plus": "M5 12h14M12 5v14",
    "trash": "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7",
}


def icon(name, color=None, size=18):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{_PATHS[name]}" fill="none" stroke="{color or C.TEXT_MED}" '
           'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    px = QPixmap(size*2, size*2)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    px.setDevicePixelRatio(2)
    return QIcon(px)


def label(text, size=13, color=None, bold=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setFont(px_font(size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    w.setStyleSheet(f"background:transparent;color:{color or C.TEXT};border:none")
    return w


def button(text, role="", glyph=None):
    b = QPushButton(text)
    b.setObjectName(role)
    b.setAutoDefault(False)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFont(px_font(13, QFont.Weight.DemiBold))
    b.setFixedHeight(40 if role=="primary" else 34)
    if glyph:
        b.setIcon(icon(glyph, C.DARK if role=="primary" else C.TEXT_MED))
        b.setIconSize(QSize(18,18))
    if not text:
        b.setFixedSize(30,30)
    return b


def controls():
    return f"""
    QLabel {{background:transparent}}
    QLineEdit,QDateEdit,QTimeEdit,QSpinBox {{
        color:{C.WHITE}; background:{C.PANEL2}; border:1px solid {C.BORDER};
        selection-background-color:{C.BORDER_B}; border-radius:11px; padding:0 12px; }}
    QLineEdit:focus,QDateEdit:focus,QTimeEdit:focus,QSpinBox:focus {{border-color:{C.PRI_DIM}}}
    QAbstractSpinBox QLineEdit {{background:transparent;border:none;padding:0}}
    QDateEdit::drop-down {{width:40px;border:0}}
    QDateEdit::down-arrow {{image:none;width:0;height:0}}
    QCalendarWidget QWidget, QCalendarWidget QToolButton, QCalendarWidget QMenu {{
        background:{C.PANEL};color:{C.TEXT};selection-background-color:{C.BORDER_B}}}
    QCalendarWidget QToolButton:hover {{background:{C.PANEL2}}}
    QPushButton {{background:{C.PANEL2};color:{C.TEXT_MED};border:none;border-radius:10px;padding:0 9px}}
    QPushButton:hover,QPushButton:focus {{background:{C.BORDER_A};color:{C.WHITE}}}
    QPushButton:checked {{background:{C.PRI_GHO};color:{C.WHITE};border:1px solid {C.PRI_DIM}}}
    QPushButton#primary {{background:{C.PRI_DIM};color:{C.DARK}}}
    QPushButton#primary:hover,QPushButton#primary:focus {{background:{C.WHITE}}}
    QPushButton#primary:disabled {{background:{C.BORDER_A};color:{C.TEXT_DIM}}}
    QPushButton#icon {{background:transparent;padding:0;border-radius:15px}}
    QPushButton#icon:hover,QPushButton#icon:focus {{background:{C.BORDER_A}}}
    QPushButton#danger {{background:transparent;color:{C.RED}}}
    QPushButton#danger:hover {{background:{C.BORDER}}}
    """


def heading(title, glyph, close):
    row = QHBoxLayout()
    row.setSpacing(11)
    mark = label("")
    mark.setPixmap(icon(glyph, C.PRI_DIM, 24).pixmap(24,24))
    row.addWidget(mark)
    row.addWidget(label(title, 23, C.WHITE, True))
    row.addStretch()
    x = button("", "icon", "close")
    x.setAccessibleName("Chiudi")
    x.clicked.connect(close)
    row.addWidget(x)
    return row


class Sheet(QDialog):
    def __init__(self, parent, title, glyph, width=450):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Jarvis · "+title)
        self.setFixedWidth(width)
        self.setFont(px_font(14))
        self.setStyleSheet(controls())
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(25,21,25,23)
        self.box.setSpacing(14)
        self.box.addLayout(heading(title, glyph, self.reject))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.7,.7,-.7,-.7)
        p.setPen(QPen(QColor(C.BORDER_B),1))
        p.setBrush(QColor(C.PANEL))
        p.drawRoundedRect(r,23,23)
        glow = QRadialGradient(35,0,245)
        glow.setColorAt(0,with_alpha(C.PRI,.095))
        glow.setColorAt(1,with_alpha(C.PRI,0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawRoundedRect(r,23,23)

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton and event.position().y()<60:
            self.windowHandle().startSystemMove()
        else:
            super().mousePressEvent(event)


class City(Sheet):
    def __init__(self, parent, city):
        super().__init__(parent,"Meteo","weather",390)
        self.box.addWidget(label("Città delle previsioni",13,C.TEXT_MED))
        self.city = QLineEdit(city)
        self.city.setFixedHeight(43)
        self.city.setPlaceholderText("Es. Torino")
        self.city.selectAll()
        self.box.addWidget(self.city)
        save = button("Aggiorna meteo","primary")
        save.setEnabled(bool(city.strip()))
        self.city.textChanged.connect(lambda text: save.setEnabled(bool(text.strip())))
        save.setDefault(True)
        save.clicked.connect(self.accept)
        self.box.addWidget(save)
        self.city.setFocus()
