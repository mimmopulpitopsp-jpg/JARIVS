"""Assemble the core from a pulse, then reveal the desktop."""
import math
import time

import numpy as np
from PyQt6.QtCore import QLineF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget
from gui.orbit import _polygon, _bloom
from gui.style import px_font, with_alpha
from gui.theme import C


def ease(value):
    k = min(1., max(0., value))
    return k*k*(3-2*k)


class Splash(QWidget):
    SECONDS = 2.95
    angles = np.linspace(-math.pi, math.pi, 160)

    def __init__(self, parent, reveal=None):
        super().__init__(parent)
        self.reveal = reveal
        self.t0 = time.monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.tick()
        self.show()
        self.raise_()

    def tick(self):
        elapsed = time.monotonic()-self.t0
        if self.reveal and elapsed >= self.SECONDS-.62:
            reveal, self.reveal = self.reveal, None
            reveal()
        if elapsed >= self.SECONDS:
            self.timer.stop()
            self.hide()
            self.deleteLater()
        else:
            self.setGeometry(self.parentWidget().rect())
            self.update()

    def mousePressEvent(self, _):
        self.t0 -= self.SECONDS
        self.tick()

    def paintEvent(self, _):
        t = time.monotonic()-self.t0
        cx, cy = self.width()/2, self.height()*.43
        size = min(self.width(), self.height())*.225
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        release = ease((t-2.28)/.66)
        p.setOpacity(1-release)
        p.fillRect(self.rect(), QColor(C.BG))
        twist = ease((t-.18)/1.18)
        lock = ease((t-1.18)/.68)
        pulse = math.exp(-((t-1.72)/.21)**2)
        size *= 1 + .055*pulse + .18*release
        _bloom(p, cx, cy, size*2.15, C.PRI, (.18+.16*pulse)*ease(t*2))
        u = self.angles
        for i in range(24):
            f = i/24
            a = u + t*.45 + f*.66
            d = size*(.66+(.15-.1*lock)*np.sin(3*a+t*3+f*4))
            x = (1-twist)*u*cx/math.pi + twist*np.cos(a)*d
            depth = 1-lock*.73*math.sin(math.pi*f)**2
            y = (1-twist)*np.exp(-u*u)*size*.36*np.sin(5*u+f*5+t*4) + twist*np.sin(a)*d*depth
            angle = lock*(math.pi*f+t*.42)
            x, y = x*math.cos(angle)-y*math.sin(angle), x*math.sin(angle)+y*math.cos(angle)
            p.setPen(QPen(with_alpha(C.WHITE if i%7==0 else C.PRI, .35*ease(t*3-f)), 1.15))
            p.drawPolyline(_polygon(cx+x,cy+y))
        _bloom(p, cx, cy, size*(.36+.45*pulse), C.PRI, .65*twist)
        _bloom(p, cx, cy, size*(.09+.13*pulse), C.WHITE, twist)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.save()
        p.translate(cx, cy)
        p.rotate(50*(1-lock)+t*5)
        for i in range(96):
            major = i%8 == 0
            strength = ease((t-.62-i/110)/.28)
            p.setPen(QPen(with_alpha(C.WHITE if major else C.PRI,
                                     strength*(.85 if major else .4)), 1.5 if major else 1))
            p.drawLine(QLineF(0, -size*.89, 0, -size*(.96 if major else .915)))
            p.rotate(360/96)
        for i in range(3):
            r = size*(.81+.22*(1-lock))
            p.setPen(QPen(with_alpha(C.PRI, twist*.8), 1.6))
            p.drawArc(QRectF(-r,-r,2*r,2*r), int((120*i+130*lock+t*16)*16), int(16*94*lock))
        p.restore()
        p.setFont(px_font(max(14,min(30,int(size*.15))), spacing=6+8*twist))
        p.setPen(with_alpha(C.WHITE,ease((t-.52)*1.8)))
        p.drawText(QRectF(0,cy+size*1.09,self.width(),44),Qt.AlignmentFlag.AlignCenter,"JARVIS")
        p.setPen(QPen(with_alpha(C.PRI, .85*twist), 1.5))
        half = size*.65*ease(t/2.2)
        y = cy+size*1.09+52
        p.drawLine(QLineF(cx-half,y,cx+half,y))
        p.end()
