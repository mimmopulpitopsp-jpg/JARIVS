"""Selectable resource history for the desktop System tray."""
from collections import deque

from PyQt6.QtCore import Qt, QPointF, QRectF, QVariantAnimation, QEasingCurve
from PyQt6.QtGui import QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget
from gui.look import LOOK
from gui.style import px_font, with_alpha
from gui.theme import C, qcol


class Resources(QWidget):
    rows = (("cpu","Processore","PRI"), ("mem","Memoria","GREEN"),
            ("gpu","Grafica","ACC2"), ("disk","Disco","ACC"))

    def __init__(self):
        super().__init__()
        self.setFixedHeight(287)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Seleziona una risorsa per vedere l’andamento")
        self.selected = 0
        self.history = [deque(maxlen=30) for _ in self.rows]
        self.values = self.start = self.target = [0.]*4
        self.slide = QVariantAnimation(self)
        self.slide.setDuration(540)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.slide.setStartValue(0.)
        self.slide.setEndValue(1.)
        self.slide.valueChanged.connect(self.interpolate)

    def sample(self,snapshot):
        self.slide.stop()
        self.start = self.values
        self.target = []
        for i,(key,_,_) in enumerate(self.rows):
            v = float(snapshot.get(key,-1))
            self.history[i].append(v)
            self.target.append(max(0.,min(v,100.)))
        if self.isVisible() and LOOK.motion:
            self.slide.start()
        else:
            self.interpolate(1.)

    def interpolate(self,t):
        self.values = [a+(b-a)*t for a,b in zip(self.start,self.target)]
        self.update()

    def choose(self,index):
        if 0 <= index < len(self.rows):
            self.selected = index
            self.setAccessibleName(self.rows[index][1])
            self.update()

    def mousePressEvent(self,event):
        self.choose(int((event.position().y()-123)//40))

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.choose((self.selected+(1 if event.key()==Qt.Key.Key_Down else -1))%4)
        else:
            super().keyPressEvent(event)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w=self.width()
        def text(x,y,width,height,s,size,color,right=False):
            p.setFont(px_font(size,QFont.Weight.DemiBold if size>=15 else QFont.Weight.Medium))
            p.setPen(qcol(color))
            align=Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
            p.drawText(QRectF(x,y,width,height),align|Qt.AlignmentFlag.AlignVCenter,s)
        def bar(r,c):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, min(10,r.height()/2), min(10,r.height()/2))

        idx=self.selected
        hist=list(self.history[idx])
        _,title,tint=self.rows[idx]
        accent=getattr(C,tint)
        val=f"{self.values[idx]:.0f}%" if hist and hist[-1]>=0 else "—"
        text(7,0,w-14,38,val,30,accent)
        text(7,5,w-14,24,title,13,C.TEXT,True)
        for y in (46,72,98):
            p.fillRect(QRectF(8,y,w-16,1),with_alpha(C.TEXT,.10))
        if hist and hist[-1]>=0:
            hist[-1]=self.values[idx]
            pts=[QPointF(w-9-(len(hist)-1-i)*(w-18)/29,98-.52*v) for i,v in enumerate(hist) if v>=0]
            path=QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            fill=QPainterPath(path)
            fill.lineTo(pts[-1].x(),99)
            fill.lineTo(pts[0].x(),99)
            gradient=QLinearGradient(0,44,0,100)
            gradient.setColorAt(0,with_alpha(accent,.38))
            gradient.setColorAt(1,with_alpha(accent,.02))
            p.fillPath(fill,gradient)
            p.setPen(QPen(qcol(accent),2))
            p.drawPath(path)
            p.setBrush(qcol(accent))
            p.drawEllipse(pts[-1],2.5,2.5)
        else:
            text(8,53,w-16,30,"Sensore non disponibile",12,C.TEXT_MED)
        text(8,101,w-16,17,"Ultimo minuto",10,C.TEXT_DIM)
        text(8,101,w-16,17,"Ora",10,C.TEXT_DIM,True)
        for i,(_,label,key) in enumerate(self.rows):
            color=getattr(C,key)
            y=123+40*i
            if i==idx:
                bar(QRectF(0,y,w,38),with_alpha(color,.115))
            active=self.history[i] and self.history[i][-1]>=0
            text(9,y+1,w-18,23,label,13,C.WHITE if i==idx else C.TEXT_MED)
            text(9,y+1,w-18,23,f"{self.values[i]:.0f}%" if active else "—",13,color,True)
            bar(QRectF(9,y+27,w-18,4),with_alpha(C.WHITE,.09))
            if self.values[i]>0:
                bar(QRectF(9,y+27,(w-18)*self.values[i]/100,4),qcol(color))
