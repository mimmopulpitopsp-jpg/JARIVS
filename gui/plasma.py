"""Advected plasma textures, light trails and a projected voice spectrum."""
from functools import lru_cache
import math

import numpy as np
from gui.style import with_alpha
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient

from gui.theme import C


@lru_cache(maxsize=4)
def _cloud(seed, color):
    # Generate the texture once. Animation only transforms two cached images.
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[-1:1:512j, -1:1:512j].astype(np.float32)
    r = np.hypot(x, y)
    angle = np.arctan2(y, x) + .68 * (1 - r)
    u = np.clip(r * np.cos(angle) + 1, 0, 2)
    v = np.clip(r * np.sin(angle) + 1, 0, 2)
    field = np.zeros_like(x)
    for n in (3, 6, 12, 24, 48, 96):
        lattice = rng.normal(size=(n + 2, n + 2)).astype(np.float32)
        a, b = u * n / 2, v * n / 2
        i, j = np.floor(a).astype(int), np.floor(b).astype(int)
        a, b = a - i, b - j
        a, b = a*a*(3-2*a), b*b*(3-2*b)
        field += ((1-b) * ((1-a)*lattice[i, j] + a*lattice[i+1, j])
                  + b * ((1-a)*lattice[i, j+1] + a*lattice[i+1, j+1])) * (3/n)**.7
    rgba = np.empty((512, 512, 4), dtype=np.uint8)
    light = np.clip(.45 + field*.41, 0, 1)
    tint = np.array(QColor(color).getRgb()[:3])
    rgba[:, :, :3] = np.clip(tint * (.25 + light[..., None]) + 160 * light[..., None]**5, 0, 255)
    rgba[:, :, 3] = 245 * light * np.clip((1-r)*9, 0, 1)
    return QImage(rgba.data, 512, 512, QImage.Format.Format_RGBA8888).copy()


def paint(p, cx, cy, r, phase, energy, *, compact=False):
    if r < 2:
        return
    p.save()
    p.translate(cx, cy)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setPen(Qt.PenStyle.NoPen)
    energy = min(1., max(0., energy))
    p.setBrush(Qt.BrushStyle.NoBrush)
    halo = QRadialGradient(0, 0, r*1.65)
    for stop, a in ((0, .6), (.5, .28), (.76, .07), (1, 0)):
        halo.setColorAt(stop, with_alpha(C.PRI, a))
    p.setBrush(halo)
    p.drawEllipse(QPointF(), r*1.65, r*1.65)
    r *= 1 + .014*math.sin(phase*1.6) + energy*.035
    glow = QRadialGradient(0, 0, r, -.18*r, -.21*r)
    for stop, color in ((0, C.PRI), (.32, C.BORDER_B), (.78, C.PANEL),
                        (.93, C.BORDER_A), (.985, C.BORDER_B), (1, C.PRI)):
        glow.setColorAt(stop, QColor(color))
    p.setBrush(glow)
    p.drawEllipse(QPointF(), r, r)
    opacity = p.opacity()
    p.save()
    edge = QPainterPath()
    edge.addEllipse(QPointF(),r,r)
    p.setClipPath(edge, Qt.ClipOperation.IntersectClip)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for seed, speed, color, alpha in ((58, 8, C.BORDER_B, .94), (32, -6, C.PRI, .64),
                                      (17, 12, C.BORDER_B, .61)):
        p.save()
        flow = phase*.66 + seed
        p.translate(r*.17*math.sin(flow), r*.12*math.cos(flow*.7))
        p.rotate(phase*speed+15*math.sin(flow))
        p.scale(1+.12*math.cos(flow), 1+.08*math.sin(flow))
        radius = r * (1.14 + .09 * math.sin(phase * .9 + seed))
        p.setOpacity(opacity*min(1., alpha*.88 + .15 * energy))
        p.drawImage(QRectF(-radius, -radius, 2 * radius, 2 * radius), _cloud(seed, color))
        p.restore()
    p.restore()
    shell = QRadialGradient(0,0,r,-.12*r,-.28*r)
    shell.setColorAt(.31,with_alpha(C.WHITE,0))
    shell.setColorAt(.85,with_alpha("#020b21",.38))
    shell.setColorAt(.96,with_alpha(C.PRI,.24))
    shell.setColorAt(1.,with_alpha(C.WHITE,.72))
    p.setBrush(shell)
    p.drawEllipse(QPointF(),r,r)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if not compact:
        from gui.orbit import _polygon
        a = np.linspace(0,math.tau,181)
        for i in range(10):
            wave = np.sin(5*a+phase*1.9+i*.24)+.58*np.cos(8*a-phase*2.7+i*.43)
            d = r*(1.07+i*.006+(.018+.044*energy)*wave)
            p.setPen(QPen(with_alpha(C.WHITE if i==4 else C.PRI,.28 if i==4 else .18),1))
            p.drawPolyline(_polygon(np.cos(a)*d,np.sin(a)*d))
        for i in range(120):
            a = i*math.tau/120 + phase*.045
            v = QPointF(math.cos(a),math.sin(a))
            beat = math.sin(6*a+phase*2)**4
            major = i%10==0
            p.setPen(QPen(with_alpha(C.PRI,.86 if major else .25+.25*beat),1.6 if major else 1))
            p.drawLine(v*(1.23*r),v*((1.28 if major else 1.246+.052*energy*beat)*r))
    for f,start,speed,sweep in ((1.18,0,18,85),(1.18,180,18,36),(1.21,86,-12,112)):
        d = r*f
        angle = (start+phase*speed)%360
        p.setPen(QPen(with_alpha(C.PRI,.68),1.15))
        p.drawArc(QRectF(-d,-d,2*d,2*d),round(angle*16),sweep*16)
        p.setPen(QPen(QColor(C.WHITE),2.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawPoint(QPointF(d*math.cos(math.radians(angle)),-d*math.sin(math.radians(angle))))
    p.restore()
