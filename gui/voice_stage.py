"""Procedural lighting and sound ribbons behind the animated desktop sphere."""
import math
import random
from PyQt6.QtCore import QRectF, Qt, QPointF
from PyQt6.QtGui import (QColor, QLinearGradient, QRadialGradient, QPainterPath,
                         QPen, QPainter, QPixmap, QBrush)
from gui.style import with_alpha
from gui.studio import ink
from gui.look import LOOK
from gui.theme import C


def ground(widget,p,hue):
    w,h=widget.width(),widget.height()
    key=(w,h,widget.devicePixelRatioF(),hue.name(),LOOK.glow,widget.immersive)
    if getattr(widget,"_stage_key",None)!=key:
        widget._stage_key=key
        d=widget.devicePixelRatioF()
        widget._stage=QPixmap(round(w*d),round(h*d))
        widget._stage.setDevicePixelRatio(d)
        widget._stage.fill(Qt.GlobalColor.transparent)
        g=QPainter(widget._stage)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        halo=QRadialGradient(w*.5,h*.53,min(w*.43,h*.73))
        halo.setColorAt(0,with_alpha(hue,.085*LOOK.glow))
        halo.setColorAt(1,with_alpha(hue,0))
        g.fillRect(QRectF(0,0,w,h),halo)
        rng=random.Random(381)
        g.setPen(Qt.PenStyle.NoPen)
        for i in range(min(950,w*h//1550)):
            x,y=rng.random()*w,rng.random()*h
            size=.38+rng.random()**3*.76
            g.setBrush(with_alpha(hue if i%3 else C.WHITE,(.12+.40*rng.random())*min(1,y/58,(h-y)/48)))
            g.drawEllipse(QPointF(x,y),size,size)
        g.end()
    p.drawPixmap(0,0,widget._stage)


def ribbons(p,w,h,t,amp,hue):
    p.save()
    p.translate(0,h*.53)
    tint=QLinearGradient(0,0,w,0)
    for x,col,opacity in ((0,hue,0),(.23,hue,.68),(.42,"#e1eaff",1),(.62,hue,1),
                          (.79,"#f5cbba",.69),(1,hue,0)):
        tint.setColorAt(x,with_alpha(col,opacity))
    p.setPen(QPen(QBrush(tint),.82))
    base=h*(.28+amp*.19)
    for i in range(40):
        v=i/39
        f=t*.66+v*3.1
        a=base*math.sin(f)
        b=base*math.sin(f+2.55)
        c=base*math.cos(f+.75)
        offset=base*(v-.5)*.49
        path=QPainterPath(QPointF(0,a*.33))
        path.cubicTo(.17*w,a+offset,.20*w,-a*.7+offset,.33*w,offset)
        path.cubicTo(.46*w,a*.7+offset,.51*w,b+offset,.65*w,c*.32)
        path.cubicTo(.79*w,-b+offset,.79*w,b+offset,w,.22*b)
        p.setOpacity(.052+.10*math.sin(v*math.pi)**4)
        p.drawPath(path)
    p.restore()


def status(widget,p,state,t,energy,hue):
    from gui.orbit import _LABELS
    from gui.notch import icon
    p.save()
    color=C.MUTED_C if state=="MUTED" else hue
    p.setPen(QPen(QColor(color),2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    for j in range(7):
        x=22+3.5*j
        dy=1.3+math.sin(j*math.pi/6)*(5+energy*7)*(.68+.32*math.sin(t*5-j))
        p.drawLine(QPointF(x,29-dy),QPointF(x,29+dy))
    ink(p,56,29,180,_LABELS.get(state,state.title()),13,"#eeeff5")
    p.restore()
