"""Glass centrepiece, procedural and responsive to the audio envelope."""
import math
import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import QFont, QPainter, QPen, QPolygonF, QRadialGradient

from gui.style import px_font, with_alpha
from gui.theme import C, qcol

_LABELS = {"LISTENING": "In ascolto", "SPEAKING": "Sto parlando", "MUTED": "Microfono spento",
           "PROCESSING": "Elaborazione", "THINKING": "Elaborazione", "SLEEPING": "In attesa",
           "RECOVERING": "Ripristino voce", "IDLE": "In attesa", "INITIALISING": "Avvio"}


def _bloom(p, x, y, radius, col, alpha):
    light = QRadialGradient(x, y, radius)
    light.setColorAt(0, with_alpha(col, alpha))
    light.setColorAt(.36, with_alpha(col, alpha * .45))
    light.setColorAt(1, with_alpha(col, 0))
    p.setBrush(light)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(x, y), radius, radius)


def _polygon(xs, ys):
    # QPolygonF stores contiguous QPointF pairs (two doubles in Qt 6).
    path = QPolygonF()
    path.resize(len(xs))
    coords = np.frombuffer(path.data().asarray(16 * len(xs)), dtype=np.float64)
    coords[::2], coords[1::2] = xs, ys
    return path


_ANGLES = np.linspace(0, math.tau, 145)
_COS, _SIN = np.cos(_ANGLES), np.sin(_ANGLES)
_LAT = np.linspace(-1, 1, 52)[:, None]


def sphere(p, x, y, radius, t, energy, col):
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    radius *= 1 + .019*math.sin(1.45*t) + .04*energy
    _bloom(p, x, y, radius*1.56, col, .15 + .08*energy)
    p.setBrush(Qt.BrushStyle.NoBrush)
    lat = _LAT
    twist = .85*np.sin(t*.45 + lat*2.8) + .16*math.sin(.31*t)
    radial = radius * (1 + (.052 + .05*energy)*np.sin(3*_ANGLES + 4*lat + t)
                       + .045*np.cos(5*_ANGLES - t*.6 + lat*3) - .21*lat**2)
    u = radial*_COS
    v = radial*_SIN*np.cos(lat*1.12 + .2*math.sin(t*.57))
    xx = x + u*np.cos(twist) - v*np.sin(twist)
    yy = y + u*np.sin(twist) + v*np.cos(twist)
    for i, (xs, ys) in enumerate(zip(xx, yy)):
        path = _polygon(xs, ys)
        light = .12 + .24*(.5 + .5*math.sin(i*.49 + t))
        p.setPen(QPen(with_alpha(C.WHITE if i%7 == 0 else col, light), .94))
        p.drawPolyline(path)
        if i%5 == 0:
            p.setPen(QPen(with_alpha(col, .034), 5))
            p.drawPolyline(path)
    # Light follows the moving filaments, interpolating between samples.
    for i in range(7):
        row = 4 + 7*i
        k = (i*.38 + t*(.085 if i%2 else -.068)) % 1 * (len(_ANGLES)-1)
        j = int(k)
        a = k-j
        px, py = (arr[row,j]*(1-a) + arr[row,j+1]*a for arr in (xx, yy))
        _bloom(p, px, py, radius*.29, col, .31)
        _bloom(p, px, py, radius*.038, C.WHITE, .64)
    _bloom(p, x, y, radius*.55, col, .18 + .24*energy)
    p.restore()


_D = np.linspace(0,1,145)


def _spiral(d, t):
    return 6.7*d + t*.58 + .45*np.sin(4*d-t*.74)


def vortex(p, x, y, radius, t, energy, col):
    """Tilted accretion disc. Far arcs pass behind the central shadow."""
    p.save()
    p.translate(x, y)
    p.rotate(-21+6*math.sin(t*.43))
    _bloom(p,0,0,radius*1.25,col,.19)
    u = _D*math.pi
    for front in (False,True):
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(54):
            f = i/54
            angle = u if front else u+math.pi
            phase = angle*3+_spiral(f,t)*2
            d = radius*(.23+.82*f+.025*np.sin(phase))
            z = np.sin(angle)
            xx = d*np.cos(angle)
            yy = d*z*.38 + (.025+.08*energy)*np.sin(phase)*radius
            if not front:
                yy -= np.exp(-np.square(xx/(.29*radius)))*radius*.32*(1-f)
            strength = (.19+.57*(1-f))*(.63+.32*math.sin(i*1.7-t*2))
            p.setPen(QPen(with_alpha(C.WHITE if i%7==0 else col, strength),1.4))
            p.drawPolyline(_polygon(xx,yy))
            k = (t*.26+i*.618)%1
            j = int(k*(len(xx)-1))
            p.setPen(QPen(with_alpha(C.WHITE,math.sin(k*math.pi)*.86),2.6))
            p.drawPoint(QPointF(xx[j],yy[j]))
        if not front:
            _bloom(p,0,0,radius*.48,col,.82)
            p.setPen(QPen(with_alpha(C.WHITE,.92),1.7))
            p.setBrush(qcol("#010718"))
            p.drawEllipse(QPointF(),radius*.21,radius*.21)
    p.restore()


def particles(p,x,y,radius,col,t,energy):
    """Compatibility entry point used by the memory visualiser."""
    vortex(p,x,y,radius,t,energy,col)


def status(p, cx, sy, state, t, amp):
    p.save()
    color = C.MUTED_C if state == "MUTED" else C.AMB if state == "RECOVERING" else C.PRI
    p.setFont(px_font(14, QFont.Weight.Medium, spacing=.7))
    text = _LABELS.get(state, state.title())
    width = p.fontMetrics().horizontalAdvance(text)
    y = sy + 16
    p.setPen(qcol(C.WHITE))
    p.drawText(QRectF(cx - width/2 + 19, y - 14, width + 5, 28), Qt.AlignmentFlag.AlignVCenter, text)
    p.setPen(QPen(qcol(color), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for k in range(7):
        x = cx - width/2 - 20 + k * 4
        size = 1.0 if state in ("MUTED", "SLEEPING") else (
            1.4 + math.sin(k * math.pi / 6) * (4 + 9 * amp) * (.6 + .4 * math.cos(t*6-k*.94)**2))
        p.drawLine(QLineF(x, y-size, x, y+size))
    p.restore()
