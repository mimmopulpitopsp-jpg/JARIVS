"""Desktop navigation, live overview and shared vector controls."""
import time

from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QPainterPath, QLinearGradient
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
                             QSizePolicy)
from gui.notch import icon, tween, move
from gui.style import px_font, with_alpha
from gui.theme import C

INK = "#f6f6f7"
SOFT = "#a3a4ab"
FAINT = "#85868f"
DAYS = ("Lunedì","Martedì","Mercoledì","Giovedì","Venerdì","Sabato","Domenica")
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def date_line():
    d = time.localtime()
    return f"{DAYS[d.tm_wday]} {d.tm_mday} {MONTHS[d.tm_mon-1]}"


def ink(p,x,y,w,text,size,color=INK,bold=False,align=Qt.AlignmentFlag.AlignLeft):
    p.setFont(px_font(size,QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    p.setPen(QColor(color))
    label = p.fontMetrics().elidedText(str(text),Qt.TextElideMode.ElideRight,max(1,int(w)))
    p.drawText(QRectF(x,y-20,w,40),align | Qt.AlignmentFlag.AlignVCenter,label)


def logo(p,x,y,size):
    # A folded J cut from a white square, shared by the dock and sidebar.
    p.save()
    p.translate(x-size/2,y-size/2)
    p.scale(size/32,size/32)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(INK))
    p.drawRoundedRect(QRectF(0,0,32,32),10,10)
    path=QPainterPath(QPointF(11,7))
    path.lineTo(25,7)
    path.lineTo(22.5,17)
    path.cubicTo(20,27,6,27.5,6,18)
    path.lineTo(11,18)
    path.cubicTo(11,21.5,16.5,21,17.5,17)
    path.lineTo(19,12)
    path.lineTo(9.8,12)
    path.closeSubpath()
    p.fillPath(path,QColor("#101011"))
    p.restore()


class Mark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(40,40)

    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        logo(p,20,20,32)


class Key(QPushButton):
    def __init__(self,symbol,tip,slot=None,*,label="",check=False,side=False):
        super().__init__(label)
        self.symbol=symbol
        self.side=side
        self.mix=0.
        self.hover=tween(self,self._set)
        self.setCheckable(check)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(42 if side else 36)
        if side:
            self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        else:
            self.setFixedWidth(36)
        if slot:
            self.clicked.connect(slot)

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
        sel=self.isChecked()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255,255,255,31 if sel else 23 if self.isDown() else int(18*self.mix)))
        p.drawRoundedRect(QRectF(self.rect()),11,11)
        color=INK if sel or self.underMouse() or self.hasFocus() else "#b1b2b9"
        full=self.side and w>92
        x=22 if full else w/2
        icon(p,self.symbol,x,h/2,19+self.mix*1.25,color)
        if full:
            ink(p,44,h/2,w-60,self.text(),14,color,sel)
        if self.property("waiting"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C.AMB))
            p.drawEllipse(QPointF(w-15 if full else w-5,h/2 if full else 6),3.,3.)


class Sidebar(QWidget):
    picked=pyqtSignal(str)
    names={"home":"Assistente","day":"Oggi","report":"Report","agent":"Agente"}

    def __init__(self,win):
        super().__init__(win.centralWidget())
        self.win=win
        self.folded=False
        self.buttons={}
        self.labels=[]
        self.entries=[]
        body=QVBoxLayout(self)
        body.setContentsMargins(12,16,12,16)
        body.setSpacing(4)
        head=QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Mark())
        win._title_lbl=QLabel(win._assistant_name if win._assistant_name!="JARVIS" else "Jarvis")
        win._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        win._title_lbl.setFont(px_font(20,QFont.Weight.DemiBold))
        win._title_lbl.setStyleSheet("color:#f9f9fa")
        win._title_lbl.setToolTip(win._subtitle(win._assistant_name))
        head.addWidget(win._title_lbl,1)
        self.labels.append(win._title_lbl)
        body.addLayout(head)
        body.addSpacing(20)
        def entry(name,symbol,slot,check=False):
            b=Key(symbol,name,slot,label=name,side=True,check=check)
            self.entries.append(b)
            body.addWidget(b)
            return b
        for key,symbol in zip(self.names,("assist","Oggi","report","agent")):
            self.buttons[key]=entry(self.names[key],symbol,lambda _,k=key:self.picked.emit(k),True)
        self.select("home")
        self.rule=QWidget()
        self.rule.setFixedHeight(1)
        self.rule.setStyleSheet("background:#252528")
        body.addSpacing(10)
        body.addWidget(self.rule)
        body.addSpacing(10)
        self.activity=entry("Attività","check",lambda:win._open_activity())
        entry("File","File",win._open_shelf)
        entry("Memoria","memory",win._open_memory_panel)
        entry("Registro","history",self.journal)
        body.addStretch()
        win._engine_chip=QLabel()
        win._engine_chip.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        win._engine_chip.setFont(px_font(10,QFont.Weight.Medium))
        win._engine_chip.setStyleSheet("color:#919199;padding:9px 14px")
        body.addWidget(win._engine_chip)
        self.labels.append(win._engine_chip)
        entry("Aspetto","appearance",win._open_appearance)
        win._drawer_btn=entry("Impostazioni","settings",win._toggle_drawer,True)
        self.picked.connect(win._workspace)

    def journal(self):
        opened=self.win._journal_btn.isChecked()
        self.win._workspace("day")
        self.win._journal_btn.setChecked(not opened)

    def select(self,key):
        for name,b in self.buttons.items():
            b.setChecked(key==name)

    def fit(self,w,h,pad,edge):
        small=w<1090 or self.folded
        width=68 if small else min(232,int(w*.166))
        self.setGeometry(pad,edge,width,h-edge*2)
        for label in self.labels:
            label.setVisible(not small)
        for b in self.entries:
            b.setFixedHeight(35 if h<700 else 42)
        self.layout().setSpacing(1 if h<700 else 4)
        return width

    def paintEvent(self,e):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#101012"))
        p.fillRect(self.width()-1,0,1,self.height(),QColor("#222225"))


class Composer(QWidget):
    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#19191c"))
        p.setPen(QPen(QColor("#39393d"),1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),20,20)


class Snapshot(QPushButton):
    def __init__(self,win,kind):
        super().__init__()
        self.win,self.kind=win,kind
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(("Apri agenda","Apri sistema","Apri attività")[kind])
        self.setToolTip(self.accessibleName())
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.clicked.connect(self.open)
        self.mix=0.
        self.hover=tween(self,self._set)

    def _set(self,v):
        self.mix=v
        self.update()

    def enterEvent(self,e):
        move(self.hover,self.mix,1.)
        super().enterEvent(e)

    def leaveEvent(self,e):
        move(self.hover,self.mix,0.)
        super().leaveEvent(e)

    def open(self):
        if self.kind==0:
            from gui.agenda import Agenda
            self.editor=Agenda(self.win.board)
            self.editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.editor.open()
        elif self.kind==1:
            self.win._workspace("day")
            self.win._system_btn.setChecked(True)
        else:
            self.win._open_activity()

    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        a=19+int(10*self.mix)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(a,a,a+3))
        p.drawRoundedRect(QRectF(self.rect()),19,19)
        pad=20 if w>255 else 14
        icon(p,("calendar","Sistema","check")[self.kind],pad+9,25,17,SOFT)
        ink(p,pad+26,25,w-88,("Agenda","Sistema","Attività")[self.kind],13,SOFT,True)
        icon(p,"arrow",w-pad-6,25,15,INK if self.underMouse() else FAINT)
        data=self.win.board
        y=h*.53
        if self.kind==0:
            now=time.time()
            event=next(((due,name) for due,name in data.agenda if due>now),None)
            if event:
                due,title=event
                value=time.strftime("%H:%M",time.localtime(due))
                if time.localtime(due)[:3]!=time.localtime(now)[:3]:
                    value+="    "+time.strftime("%d/%m",time.localtime(due))
            else:
                value="Agenda libera"
                title="Aggiungi un promemoria"
            ink(p,pad,y,w-pad*2,value,23 if event else 19,INK,True)
            ink(p,pad,h-23,w-pad*2,title,13,SOFT)
        elif self.kind==1:
            step=(w-pad*2)/3
            rad=min(step*.35,(h-70)*.43,29)
            for i,(name,key) in enumerate(zip(("CPU","RAM","GPU"),("cpu","mem","gpu"))):
                val=data.metrics.get(key,-1)
                x=pad+step*(i+.5)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for col,n in (("#353538",100),(C.AMB if val>85 else INK,val)):
                    p.setPen(QPen(QColor(col),3.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                    p.drawArc(QRectF(x-rad,y-rad,2*rad,2*rad),90*16,round(-57.6*max(0,n)))
                ink(p,x-step/2,y,step,f"{val:.0f}%" if val>=0 else "–",11,INK,True,Qt.AlignmentFlag.AlignCenter)
                ink(p,x-step/2,h-17,step,name,11,SOFT,False,Qt.AlignmentFlag.AlignCenter)
        else:
            tasks=data.tasks
            total=len(tasks)
            done=sum(t.get("status")=="done" for t in tasks)
            pending=sum(t.get("status") in ("review","approval","failed") for t in tasks)
            ink(p,pad,y-3,w-pad*2,f"{done} su {total}" if total else "Nessuna attività",21 if total else 18,INK,True)
            if pending:
                ink(p,w-pad-100,y-1,100,f"{pending} da rivedere",11,C.AMB,False,Qt.AlignmentFlag.AlignRight)
            segments=max(1,min(18,total or 1))
            for i in range(segments):
                left=pad+i*(w-2*pad+4)/segments
                span=(w-2*pad+4)/segments-4
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(INK if i<round(done*segments/max(1,total)) else "#343437"))
                p.drawRoundedRect(QRectF(left,h-28,span,6),3,3)


class Highlights(QWidget):
    def __init__(self,win):
        super().__init__()
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(12)
        for i in range(3):
            row.addWidget(Snapshot(win,i),1)
        self.clock=QTimer(self,interval=1000)
        self.clock.timeout.connect(self.update)

    def showEvent(self,event):
        self.clock.start()

    def hideEvent(self,event):
        self.clock.stop()
