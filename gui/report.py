"""Interactive, data-driven briefing. No web view or second event loop."""
import time
from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QFont, QPainter, QColor
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QPushButton
from gui.glass import Switch
from gui.look import LOOK
from gui.particles import Sculpture
from gui.style import px_font
from gui.theme import C

CHAPTERS = (("tasks","Attività"), ("mail","Contatti"), ("files","Archivio"), ("system","Sistema"))


def chapters(board, agent):
    states = [t.get("status") for t in board.tasks]
    count = lambda *kinds: sum(s in kinds for s in states)
    rows = [r for r in agent.rows if r["state"]!="done"]
    kinds = lambda name: sum(r["kind"]==name for r in rows)
    metrics = [board.metrics.get(k,-1) for k in ("cpu","mem","gpu")]
    linked = agent.settings.get("gmail") or agent.settings.get("windows")
    return [
        ("Attività", str(len(states)), "attività registrate",
         [("Da rivedere",count("approval","review","failed")), ("In corso",count("queued","running","scheduled")), ("Completate",count("done"))],
         "Controlla le richieste in sospeso." if count("approval","review","failed") else "Nessuna richiesta da rivedere."),
        ("Comunicazioni", str(sum(kinds(k) for k in ("Mail","Messaggi","Avvisi"))) if linked else "—", "elementi aperti",
         [(k,kinds(k)) for k in ("Mail","Messaggi","Avvisi")],
         agent.issues[0] if agent.issues else "Ultima raccolta delle fonti abilitate." if linked else "Attiva le fonti nella vista Agente."),
        ("Archivio",str(kinds("File")+kinds("Idee")), "elementi attivi",
         [("File del notch",kinds("File")), ("Idee",kinds("Idee")), ("In revisione",sum(r["state"]=="review" and r["kind"] in ("File","Idee") for r in rows))],
         "I file sono condivisi con il notch."),
        ("Sistema", f"{metrics[0]:.0f}%" if metrics[0]>=0 else "—", "carico CPU",
         [(k,round(v) if v>=0 else None) for k,v in zip(("CPU","Memoria","GPU"),metrics)],
         "Tempo di attività   " + str(board.metrics.get("uptime","—"))),
    ]


class Report(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.index = 0
        self.yaw = 0.
        self.drag = None
        self.sculpture = Sculpture()
        self.paused = None
        self.playing = False
        self.started = time.monotonic()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26,7,26,10)
        head = QHBoxLayout()
        self.chapter = Switch(CHAPTERS,94,30)
        self.chapter.picked.connect(self.select)
        head.addWidget(self.chapter)
        head.addStretch()
        self.play = QPushButton("Riproduci")
        self.action = QPushButton()
        self.play.clicked.connect(self.toggle)
        self.action.clicked.connect(self.open_section)
        for btn in (self.play,self.action):
            btn.setFont(px_font(13))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(f"QPushButton {{padding:9px 16px; border:none; color:{C.TEXT_MED}; background:transparent}}"
                              f"QPushButton:hover {{color:{C.PRI}}}")
            head.addWidget(btn)
        layout.addLayout(head)
        layout.addStretch()
        self.clock = QTimer(self,interval=32)
        self.clock.timeout.connect(self.tick)
        self.select("tasks")

    def showEvent(self,event):
        self.started = time.monotonic()
        self.clock.start()
        self.update()

    def hideEvent(self,event):
        self.clock.stop()

    def begin(self):
        self.sculpture.last = self.win.hud.sculpture.last
        self.sculpture.target = None
        self.select("tasks")
        self.playing = bool(LOOK.motion)
        self.yaw = 0.
        self.play.setText("Pausa" if self.playing else "Riproduci")
        if not self.win.agent.busy:
            self.win.agent.run(scan=True)

    def toggle(self):
        self.playing = not self.playing
        now = time.monotonic()
        if self.playing:
            if self.paused is not None:
                self.started += now-self.paused
            else:
                self.started = now
            self.paused = None
        else:
            self.paused = now
        self.play.setText("Pausa" if self.playing else "Continua")
        self.update()

    def select(self,key):
        self.index = [name for name,_ in CHAPTERS].index(key)
        if not self.playing:
            self.play.setText("Riproduci")
        self.started = time.monotonic()
        self.paused = None
        self.chapter.select(key)
        self.action.setText(("Apri attività","Apri agente","Apri file","Apri sistema")[self.index])
        self.update()

    def open_section(self):
        if self.index == 0:
            self.win._open_activity()
        elif self.index == 3:
            self.win._workspace("day")
            self.win._system_btn.setChecked(True)
        else:
            self.win._workspace("agent")
            self.win.agent.select("File" if self.index==2 else "Tutto")

    def tick(self):
        if not LOOK.motion and not self.playing:
            self.clock.setInterval(500)
        elif self.clock.interval()!=32:
            self.clock.setInterval(32)
        if self.paused is not None or self.window().isMinimized():
            return
        if self.playing and time.monotonic()-self.started >= 7:
            if self.index == len(CHAPTERS)-1:
                self.playing = False
                self.play.setText("Riproduci")
                self.select("tasks")
            else:
                self.select(CHAPTERS[self.index+1][0])
        self.update()

    def mousePressEvent(self,event):
        self.drag = event.position().x()

    def mouseMoveEvent(self,event):
        if self.drag is not None:
            self.yaw += (event.position().x()-self.drag)*.026
            self.drag = event.position().x()
            self.update()

    def mouseReleaseEvent(self,event):
        self.drag = None

    def paintEvent(self,event):
        w,h = self.width(),self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        chapter, headline, subtitle, stats, note = chapters(self.win.board,self.win.agent)[self.index]
        key = CHAPTERS[self.index][0]
        age = (self.paused or time.monotonic())-self.started
        k = 1-(1-min(age/.82,1))**3 if LOOK.motion else 1
        color = C.AMB if not self.index and stats[0][1] else C.PRI
        t = age*LOOK.motion
        cx,cy,r = w*.5, (h+32)/2, min(w*.165,(h-100)*.36)
        if r < 15:
            p.end()
            return
        values = tuple(v or 0 for _,v in stats)
        shape = "sphere" if not any(values) and key in ("system","tasks") else key
        self.sculpture.draw(p,cx,cy,r,t,0,C.PRI,shape,values,
                            yaw=self.yaw,motion=LOOK.motion)
        def text(x,y,label,size,ink,span,weight=QFont.Weight.Medium):
            p.setFont(px_font(size,weight))
            p.setPen(QColor(ink))
            p.drawText(QRectF(x,y,span,size*1.6+6),Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(label,Qt.TextElideMode.ElideRight,int(span)))
        left = w*.05
        s = min(1.25,max(.74,(h-65)/400))
        text(left,cy-99*s,chapter.upper(),12,color,w*.24)
        text(left,cy-77*s,headline,58*s,C.WHITE,w*.24,QFont.Weight.DemiBold)
        text(left,cy+18*s,subtitle,17*s,C.TEXT,w*.24)
        p.setFont(px_font(13))
        p.setPen(QColor(C.TEXT_MED))
        p.drawText(QRectF(left,cy+58*s,w*.22,65),Qt.TextFlag.TextWordWrap,note)
        peak = 100 if key=="system" else max(1,*[v or 0 for _,v in stats])
        for i,(name,value) in enumerate(stats):
            x,y = w*.735,cy+(i-1)*67*s-18
            span = w*.21
            text(x,y,name,14,C.TEXT,span-57)
            val = "—" if value is None else str(value)+("%" if key=="system" else "")
            text(x+span-49,y,val,15,color,54)
            p.fillRect(QRectF(x,y+31,span,3),QColor(C.BORDER))
            p.fillRect(QRectF(x,y+31,span*(value or 0)*k/peak,3),QColor(color))
        text(left,h-35,f"0{self.index+1}   /   04       Trascina per ruotare",12,C.TEXT_DIM,w*.64)
        if self.playing:
            p.fillRect(QRectF(left,h-4,w*.9*min(1,age/7),2),QColor(color))
        p.end()
