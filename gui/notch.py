"""Notch overview and animated navigation. No background data collection."""
import math
import time
from functools import lru_cache

from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer, QEasingCurve, QVariantAnimation
from PyQt6.QtGui import QPainter, QColor, QPen, QFont
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget, QSizePolicy

from gui.look import LOOK
from gui.style import px_font
from gui.theme import C

INK = "#f6f6f7"
SOFT = "#a3a3ab"
PATHS = {
    "assist":"M3 11V13 M7.5 6V18 M12 2V22 M16.5 7V17 M21 10V14",
    "report":"M4 20V12 M10 20V4 M16 20V9 M22 20V15",
    "agent":"M9 5H5Q3 5 3 7V18Q3 20 5 20H19Q21 20 21 18V7Q21 5 19 5H15 M9 5H15 M12 5V2 M8.5 11V14 M15.5 11V14",
    "history":"M3 6V11H8 M3.3 10A9 9 0 1 1 4 16 M12 7V12L15.5 14",
    "memory":"M12 2 22 7 12 12 2 7Z M2 12 12 17 22 12 M2 17 12 22 22 17",
    "device":"M6 17H4Q2 17 2 15V6Q2 4 4 4H15Q17 4 17 6V8 M8 17H11 M9 17V20 M6 20H12 M15 11H21Q22 11 22 12V20Q22 21 21 21H15Q14 21 14 20V12Q14 11 15 11 M17.5 18.5H18.5",
    "full":"M3 9V4H8 M16 4H21V9 M21 15V20H16 M8 20H3V15",
    "tune":"M3 7H6 M12 7H21 M3 17H12 M18 17H21 M6 7A3 3 0 1 0 12 7A3 3 0 1 0 6 7 M12 17A3 3 0 1 0 18 17A3 3 0 1 0 12 17",
    "settings":"M10 2H14L15 5 17 6 20 5 22 9 20 11V13L22 15 20 19 17 18 15 19 14 22H10L9 19 7 18 4 19 2 15 4 13V11L2 9 4 5 7 6 9 5Z M8.5 12A3.5 3.5 0 1 0 15.5 12A3.5 3.5 0 1 0 8.5 12",
    "collapse":"M4 4H20Q22 4 22 6V18Q22 20 20 20H4Q2 20 2 18V6Q2 4 4 4Z M9 4V20",
    "arrow":"M6 18 18 6 M7 6H18V17",
    "appearance":"M3 12A9 9 0 1 0 21 12A9 9 0 1 0 3 12 M12 3V21 M15 6V18 M18 9V15",
    "calendar":"M4 5H20Q21 5 21 7V19Q21 21 19 21H5Q3 21 3 19V7Q3 5 4 5Z M7 3V7 M17 3V7 M3 10H21 M7 14H9 M12 14H14 M7 17H9",
    "check":"M3 6 5 8 9 3 M12 6H21 M3 16 5 18 9 13 M12 16H21",
    "edit":"M12 4H6Q3 4 3 7V18Q3 21 6 21H17Q20 21 20 18V13 M9 15 10 11 18 3Q19 2 20 3L21 4Q22 5 21 6L13 14Z",
    "close":"M5 5 19 19 M19 5 5 19",
    "network":"M5 20V15 M10 20V11 M15 20V7 M20 20V3",
    "down":"M12 3V21 M5 14 12 21 19 14",
    "upload":"M12 21V3 M5 10 12 3 19 10",
    "plus":"M12 4V20 M4 12H20",
    "plug":"M8 3V8 M16 3V8 M5 8H19V12Q19 17 12 17Q5 17 5 12Z M12 17V21",
    "moon":"M19 16A9 9 0 0 1 9 3A9.2 9.2 0 1 0 21 15Z",
    "image":"M4 3H20Q21 3 21 5V19Q21 21 19 21H5Q3 21 3 19V5Q3 3 4 3Z M3 17 10 10 16 16 19 13 21 15 M14 8A1.5 1.5 0 1 0 17 8A1.5 1.5 0 1 0 14 8",
    "copy":"M9 7H19Q21 7 21 9V19Q21 21 19 21H9Q7 21 7 19V9Q7 7 9 7Z M3 15V5Q3 3 5 3H15",
    "prev":"M5 5V19 M19 5 9 12 19 19Z",
    "next":"M19 5V19 M5 5 15 12 5 19Z",
    "play":"M6 4 20 12 6 20Z",
    "pause":"M8 5V19 M16 5V19",
    "stop":"M5 5H19V19H5Z",
    "mic":"M9 5A3 3 0 0 1 15 5V12A3 3 0 0 1 9 12Z M5 11A7 7 0 0 0 19 11 M12 18V22",
    "mic_off":"M3 3 21 21 M10 4Q15 0 15 6V10 M9 10V12Q9 15 13 15 M5 11Q5 20 16 17 M19 11V14 M12 18V22",
    "speaker":"M3 9H7L12 5V19L7 15H3Z M16 9Q19 12 16 15 M19 6Q25 12 19 18",
    "lock":"M6 10H18Q20 10 20 12V19Q20 21 18 21H6Q4 21 4 19V12Q4 10 6 10 M8 10V7A4 4 0 0 1 16 7V10 M12 14V17",
    "Oggi":"M3 10 12 3 21 10V19Q21 21 19 21H15V14H9V21H5Q3 21 3 19Z",
    "Chat":"M5 4H19Q22 4 22 7V15Q22 18 19 18H10L5 21V18Q2 18 2 15V7Q2 4 5 4Z M7 10H17 M7 14H12",
    "Avvisi":"M4 17H20L18 14V10A6 6 0 0 0 6 10V14Z M10 20Q12 23 14 20 M12 2V4",
    "Note":"M5 3H19Q21 3 21 5V15L15 21H5Q3 21 3 19V5Q3 3 5 3Z M15 21V15H21 M7 8H16 M7 12H12",
    "Timer":"M4 13A8 8 0 1 0 20 13A8 8 0 1 0 4 13Z M10 2H14 M12 5V2 M18 7L20 5 M12 9V14",
    "Spotify":"M9 17V5L20 3V15 M9 9L20 7 M9 17A3.5 3 0 1 1 2 17A3.5 3 0 1 1 9 17 M20 15A3.5 3 0 1 1 13 15A3.5 3 0 1 1 20 15",
    "Chiamate":"M4 3H8L10 8L7.5 10.5Q9 15 14 16.5L16.5 14L21 16V20Q21 22 17 21Q5 18 3 7Q2 3 4 3Z",
    "File":"M3 7Q3 5 5 5H10L12 8H20Q22 8 22 10V18Q22 20 20 20H5Q3 20 3 18Z M3 11H22",
    "Sistema":"M5 5H19V19H5Z M9 9H15V15H9Z M9 2V5 M15 2V5 M9 19V22 M15 19V22 M2 9H5 M2 15H5 M19 9H22 M19 15H22",
    "Ora":"M2 12A10 10 0 1 0 22 12A10 10 0 1 0 2 12 M12 6V12L16 14",
}

@lru_cache(maxsize=60)
def _svg(name,color):
    return QSvgRenderer(('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.75" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>').encode())

def icon(p,name,x,y,size,color=SOFT):
    _svg(name,color).render(p,QRectF(x-size/2,y-size/2,size,size))

def glyph(name, color=INK):
    from PyQt6.QtGui import QIcon, QPixmap
    pixmap=QPixmap(44,44)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        icon(painter,name,22,22,38,color)
    pixmap.setDevicePixelRatio(2.)
    return QIcon(pixmap)


def tween(parent,callback):
    motion=QVariantAnimation(parent)
    motion.setEasingCurve(QEasingCurve.Type.OutCubic)
    motion.setDuration(240)
    motion.valueChanged.connect(callback)
    return motion

def move(motion,start,end):
    motion.stop()
    motion.setStartValue(start)
    motion.setEndValue(end)
    motion.setDuration(240 if LOOK.motion else 0)
    motion.start()


class Tab(QPushButton):
    def __init__(self,title,parent):
        super().__init__(title,parent)
        self.title=title
        self.setCheckable(True)
        self.setToolTip(title)
        self.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lift=0.
        self.hover=tween(self,self._lift)

    def _lift(self,value):
        self.lift=value
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx=self.width()/2
        y=self.height()/2-self.lift*2
        size=17+4*self.lift-(2 if self.isDown() else 0)
        if self.hasFocus() and not self.isChecked():
            p.setPen(QPen(QColor(SOFT),1))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2,2,-2,-2),10,10)
        white=abs(self.x()+cx-(self.parentWidget().center or 0))<18
        icon(p,self.title,cx,y,size,"#111114" if white else INK if self.lift else SOFT)
        if self.text()!=self.title:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C.AMB))
            p.drawEllipse(QPointF(cx+10,8),3,3)

    def mouseMoveEvent(self,event):
        self.parentWidget().magnify(self.x()+event.position().x())
        super().mouseMoveEvent(event)


class Navigation(QWidget):
    def __init__(self,names,select):
        super().__init__()
        self.setFixedHeight(49)
        self.setMouseTracking(True)
        self.tabs=[]
        self.center=None
        self.slide=tween(self,self._place)
        self.index=7
        for i,name in enumerate(names):
            tab=Tab(name,self)
            tab.setMouseTracking(True)
            tab.clicked.connect(lambda _,k=i:select(k))
            self.tabs.append(tab)

        from gui.studio import Key
        self.extras=[]
        for symbol,title,action in (("Sistema","Sistema","day"),("report","Report 3D","report"),
                                    ("agent","Agente","agent"),("calendar","Agenda","agenda"),
                                    ("device","Collega un dispositivo","remote"),("plus","Nuovo file","new")):
            key=Key(symbol,title,lambda _,k=action:self.window().visit(k))
            key.setParent(self)
            self.extras.append(key)

    def resizeEvent(self,event):
        actions=[self.tabs[7],self.extras[0],*self.tabs[:4],self.tabs[6],self.extras[4],
                 self.extras[3],self.tabs[4],self.tabs[5],self.extras[1],self.extras[2],self.extras[5]]
        step=(self.width()-18)/len(actions)
        for i,key in enumerate(actions):
            key.setGeometry(6+round(i*step)+(6 if key is actions[-1] else 0),5,round(step),39)
            key.setFixedSize(round(step),39)
        self.separator=self.width()-step-9
        self.slide.stop()
        self._place(self.tabs[self.index].geometry().center().x()+.5)

    def select(self,index):
        self.index=index
        for i,tab in enumerate(self.tabs):
            tab.setChecked(i==index)
        if self.isVisible():
            move(self.slide,self.center or 0.,self.tabs[index].geometry().center().x()+.5)
        else:
            self._place(self.tabs[index].geometry().center().x()+.5)

    def _place(self,x):
        self.center=x
        self.update()
        for tab in self.tabs:tab.update()

    def magnify(self,x):
        if not LOOK.motion:return
        for tab in self.tabs:
            distance=abs(x-tab.geometry().center().x())
            v=math.exp(-(distance/49)**2) if x>=0 else 0.
            if abs(tab.lift-v)>.02 or not v:
                move(tab.hover,tab.lift,v)

    def leaveEvent(self,event):
        self.magnify(-1)
        super().leaveEvent(event)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#101011"))
        p.drawRoundedRect(QRectF(self.rect()),18,18)
        p.fillRect(QRectF(getattr(self,"separator",0),13,1,23),QColor("#363638"))
        p.setBrush(QColor(INK))
        p.drawRoundedRect(QRectF((self.center or 0)-19,5.5,38,38),12,12)


class Tile(QPushButton):
    def __init__(self,kind,owner):
        super().__init__()
        self.kind=kind
        self.owner=owner
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setAccessibleName(("Oggi, apri chat","Sistema, apri pannello","Imposta timer")[kind])
        self.setToolTip(self.accessibleName())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mix=0.
        self.hover=tween(self,self._set)
        self.clicked.connect(self.open)

    def open(self):
        if self.kind==1:
            self.window().visit("day")
        else:self.owner.select(3 if self.kind==2 else 0)

    def _set(self,v):
        self.mix=v
        self.update()

    def enterEvent(self,e):
        move(self.hover,self.mix,1.)
        super().enterEvent(e)

    def leaveEvent(self,e):
        move(self.hover,self.mix,0.)
        super().leaveEvent(e)

    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        v=round(15+12*self.mix)
        p.setBrush(QColor(v,v,v+1))
        p.setPen(QPen(QColor("#77777c"),1) if self.hasFocus() else Qt.PenStyle.NoPen)
        r=QRectF(self.rect()).adjusted(1,1,-1,-1)
        if self.isDown():r.adjust(2,2,-2,-2)
        p.drawRoundedRect(r,18,18)
        def label(x,y,s,px,col=INK,width=None,center=False,bold=False):
            p.setFont(px_font(px,QFont.Weight.DemiBold if bold else QFont.Weight.Medium))
            p.setPen(QColor(col))
            box=QRectF(x,y-20,width or w-x-8,40)
            p.drawText(box,Qt.AlignmentFlag.AlignCenter if center else Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,int(box.width())))
        title=("Ora","Sistema","Timer")[self.kind]
        icon(p,title,24,27,17)
        label(40,27,title.upper(),12,SOFT,bold=True)
        mid=h*.53
        if self.kind==1:
            step=(w-20)/3
            rad=min(step*.42,30)
            for i,(name,val) in enumerate(zip(("CPU","RAM","Disco"),self.parentWidget().values)):
                x=10+step*(i+.5)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for color,amount in (("#343438",100),(C.AMB if val>85 else INK,val)):
                    p.setPen(QPen(QColor(color),3.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                    p.drawArc(QRectF(x-rad,mid-rad,rad*2,rad*2),90*16,round(-57.6*max(0,amount)))
                label(x-step/2,mid,f"{val:.0f}%" if val>=0 else "–",10,INK,step,True,True)
                label(x-step/2,mid+rad+21,name,12,SOFT,step,True)
        elif self.kind==0:
            now=time.localtime()
            label(15,mid-6,time.strftime("%H:%M",now),min(40,int(w*.19)),bold=True)
            label(16,h-37,("Lun Mar Mer Gio Ven Sab Dom".split()[now.tm_wday]+
                f" {now.tm_mday} "+"gen feb mar apr mag giu lug ago set ott nov dic".split()[now.tm_mon-1]),12,SOFT)
            p.setPen(Qt.PenStyle.NoPen)
            step=(w-32)/30
            for i in range(30):
                p.setBrush(QColor(C.AMB if i==now.tm_sec//2 else "#77777a" if i<now.tm_sec//2 else "#38383a"))
                p.drawRoundedRect(QRectF(16+step*i,h-20,2,8 if i%5==0 else 5),1,1)
        else:
            left=max(0,math.ceil(self.owner.deadline-time.time()))
            seconds=left or self.owner.minutes.value()*60
            label(15,mid,f"{seconds//60:02}:{seconds%60:02}",min(36,int(w*.158)),C.AMB if left else INK,bold=True)
            label(16,h-27,"In corso" if left else "Imposta",12,SOFT)
            x=w-33
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#323234"))
            p.drawEllipse(QPointF(x,mid),17,17)
            p.setPen(QPen(QColor(INK),1.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            for d in (-1,1):p.drawLine(QPointF(x-2,mid-5*d),QPointF(x+3,mid))


class Overview(QWidget):
    def __init__(self,owner):
        super().__init__()
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(10)
        self.values=[0.,0.,0.]
        self.rings=tween(self,self._rings)
        self.tiles=[Tile(i,owner) for i in range(3)]
        for tile in self.tiles:row.addWidget(tile,1)
        self.clock=QTimer(self)
        self.clock.timeout.connect(self.refresh)

    def showEvent(self,event):
        self.refresh()
        self.clock.start(1000)

    def hideEvent(self,event):
        self.clock.stop()
        self.rings.stop()

    def refresh(self):
        from gui.metrics import _metrics
        snap=_metrics.snapshot()
        self.start=self.values[:]
        self.end=[float(snap[k]) for k in ("cpu","mem","disk")]
        move(self.rings,0.,1.)
        for t in self.tiles:t.update()

    def _rings(self,v):
        self.values=[a+(b-a)*v for a,b in zip(self.start,self.end)]
        self.tiles[1].update()
