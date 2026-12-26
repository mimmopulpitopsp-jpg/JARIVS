"""Responsive TV side panels. All network and storage reads run off Qt."""
import calendar
import threading
import time
from collections import deque
from datetime import datetime

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from gui.style import px_font, with_alpha
from gui.theme import C

STATUS = {"review":"Da rivedere", "approval":"Da approvare", "running":"In corso",
          "scheduled":"Prevista", "queued":"In coda", "done":"Completata", "failed":"Errore"}
DAYS = ("Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica")
MONTHS = "gen feb mar apr mag giu lug ago set ott nov dic".split()


class Dashboard(QObject):
    loaded = pyqtSignal(dict)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.left = Rail(self, True)
        self.right = Rail(self, False)
        self.history = deque(maxlen=50)
        self.tasks, self.agenda, self.metrics = [], [], {}
        self.forecast, self.city, self.retry = {}, "", 0
        self.busy = False
        self.loaded.connect(self.receive)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2500)
        self.clock=QTimer(self)
        self.clock.timeout.connect(self.left.update)
        self.clock.timeout.connect(self.right.update)
        self.clock.start(500)
        self.timers={}
        QTimer.singleShot(100, self.refresh)

    def install(self, stack):
        self.canvas = stack.widget(0)
        for rail in (self.left, self.right):
            rail.setParent(self.canvas)
            rail.show()
        self.canvas.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            w, h = obj.width(), obj.height()
            width = min(440, max(208, int(w*.238)))
            inset = max(24, int(w*.026))
            for rail, x in ((self.left, inset), (self.right, w-width-inset)):
                rail.setGeometry(x, 54, width, max(0, h-60))
        return False

    def sample(self, snap):
        self.metrics = snap
        self.history.append(snap["cpu"])
        self.left.update()
        self.right.update()

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        old, retry = self.city, self.retry

        def worker():
            result = {}
            try:
                from core import alerts
                from core.routines import desktop
                from actions.weather_report import last_city
                pending=alerts.pending()
                rows = [(due, text) for _, due, text, _ in pending]
                result["timers"]={due:text for _,due,text,kind in pending if kind=="timer"}
                result["agenda"]=rows
                eng = desktop.engine()
                if eng:
                    rows.extend((r["next_ts"], r["name"]) for r in eng.list()
                                if isinstance(r, dict) and r.get("enabled") and r.get("next_ts") and not r.get("system"))
                result["agenda"] = sorted(rows)
                city = last_city()
                if city and (city != old or time.monotonic() > retry):
                    result.update(city=city, retry=time.monotonic()+120, fetch=city)
                    if city!=old:
                        result["forecast"]={}
            except Exception as exc:
                print(f"[Dashboard] {type(exc).__name__}: {exc}")
            finally:
                try:
                    self.loaded.emit(result)
                except RuntimeError:
                    pass
        threading.Thread(target=worker, daemon=True, name="tv-data").start()

    def receive(self, result):
        if "weather_city" in result:
            if result.pop("weather_city")!=self.city and self.city:
                return
        else:
            self.busy=False
        city=result.pop("fetch",None)
        for key, value in result.items():
            setattr(self, key, value)
        if city:
            def weather():
                try:
                    from core.weather_met import forecast_days
                    self.loaded.emit(dict(weather_city=city,forecast=forecast_days(city),retry=time.monotonic()+900))
                except Exception as exc:
                    print(f"[Meteo] {exc}")
            threading.Thread(target=weather,daemon=True,name="forecast").start()
        self.left.update()
        self.right.update()


class Rail(QWidget):
    def __init__(self, board, left):
        super().__init__()
        self.board, self.left = board, left
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Calendario e attività" if left else "Cambia città oppure apri l’agenda")

    def content_scale(self):
        # Constrain both dimensions. The agenda has priority over extra forecast days.
        return min(1.35, max(.84, self.width()/305))
    def mousePressEvent(self, e):
        win = self.board.win
        y=e.position().y()/self.content_scale()
        if not self.left and y>=getattr(self,"personal_start",1e6):
            win._workspace("agent")
        elif (self.left and y<getattr(self,"calendar_end",100)) or (not self.left and y>=getattr(self,"weather_end",200)):
            from gui.agenda import Agenda
            self.editor=Agenda(self.board)
            self.editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.editor.open()
        elif self.left:
            win._open_activity()
        else:
            from gui.sheets import City
            from actions.weather_report import remember_asked
            dialog = City(win, self.board.city or "")
            if dialog.exec() and dialog.city.text().strip():
                remember_asked(dialog.city.text().strip())
                self.board.retry=0
                self.board.refresh()
            dialog.deleteLater()

    def paintEvent(self, _):
        if self.height() < 96:
            return
        from gui.look import LOOK
        from PyQt6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = self.content_scale()
        p.scale(scale,scale)
        w,h = self.width()/scale, self.height()/scale
        data = self.board
        def text(x,y,value,size=12,color=None,width=None,right=False,bold=False,mono=False):
            p.setFont(px_font(size,QFont.Weight.DemiBold if bold else QFont.Weight.Normal,mono=mono))
            p.setPen(QColor(color or C.TEXT))
            width = max(1, width if width is not None else w-x-16)
            value = p.fontMetrics().elidedText(str(value), Qt.TextElideMode.ElideRight,int(width))
            p.drawText(QRectF(x,y,width,size*1.35+5),Qt.AlignmentFlag.AlignVCenter |
                       (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft),value)

        def card(y,height,title,extra=""):
            p.fillRect(QRectF(16,y,w-32,1),with_alpha(C.WHITE,.16))
            text(16,y+11,title,10,C.PRI,bold=True,mono=True)
            text(15,y+11,extra,10,C.TEXT_MED,right=True,mono=True)
            return y+38

        def row(y,name,value,ink=C.PRI):
            p.fillRect(QRectF(16,y-3,w-32,1),with_alpha(C.WHITE,.065))
            text(16,y+1,name,12,width=w-116)
            text(12,y+2,value,10,ink,right=True,mono=True)

        def chart(y,values):
            path = QPainterPath()
            for i,v in enumerate(values):
                x = 16+(w-32)*i/(len(values)-1)
                point = QPointF(x,y+47-.44*v)
                if i: path.lineTo(point)
                else: path.moveTo(point)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(C.PRI),1.45))
            p.drawPath(path)
            path.lineTo(w-16,y+50)
            path.lineTo(16,y+50)
            g = QLinearGradient(0,y,0,y+50)
            g.setColorAt(0,with_alpha(C.PRI,.39))
            g.setColorAt(1,with_alpha(C.PRI,.025))
            p.fillPath(path,g)

        if self.left:
            now = datetime.now()
            weeks = calendar.Calendar().monthdayscalendar(now.year,now.month)
            if h<560:
                weeks=[week for week in weeks if now.day in week]
            full = h>354
            top = 117+25*len(weeks) if full else min(93,h)
            y = card(0,top,"OGGI",str(now.year))
            text(16,y-7,f"{now.day} {MONTHS[now.month-1]}",27,C.WHITE,bold=True)
            text(16,y+5,DAYS[now.weekday()],13,C.TEXT_MED,right=True)
            if full:
                dates = {datetime.fromtimestamp(due).date() for due,_ in data.agenda}
                cw = (w-30)/7
                for i,day in enumerate("LMMGVSD"):
                    text(15+cw*(i+.5)-4,77,day,10,C.TEXT_DIM)
                for j,week in enumerate(weeks):
                    for i,num in enumerate(week):
                        if not num:
                            continue
                        x, yy = 15+cw*(i+.5),107+25*j
                        if num==now.day:
                            p.setPen(Qt.PenStyle.NoPen)
                            p.setBrush(QColor(C.PRI))
                            p.drawEllipse(QPointF(x,yy),11,11)
                        text(x-(7 if num>=10 else 4),yy-10,num,11,C.BG if num==now.day else C.TEXT,mono=True)
                        if now.replace(day=num).date() in dates:
                            p.fillRect(QRectF(x-2,yy+11,4,2),QColor(C.PRI))
            self.calendar_end = top+6
            y = top+12
            system = h-y>=205 and LOOK.module_on("systems")
            space = h-y-(129 if system else 0)
            if space>=76:
                count = min(5,max(1,int((space-47)//29)),max(1,len(data.tasks)))
                height = count*29+47
                yy = card(y,height,"ATTIVITÀ",str(len(data.tasks)))
                for task in data.tasks[:count]:
                    state = task.get("status","")
                    row(yy,task.get("title") or task.get("goal") or task.get("id"),STATUS.get(state,state),
                        C.AMB if state in ("approval","review","failed") else C.PRI)
                    yy += 29
                if not data.tasks:
                    text(16,yy,"Nessuna attività in corso",12,C.TEXT_MED)
                y += height+12
            if system:
                yy = card(y,h-y,"RISORSE",data.metrics.get("uptime",""))
                for i,name in enumerate(("cpu","mem","gpu")):
                    v = data.metrics.get(name,-1)
                    x = 16+i*(w-20)/3
                    text(x,yy,name.upper() if i!=1 else "RAM",10,C.TEXT_DIM,mono=True)
                    text(x,yy+14,f"{v:.0f}%" if v>=0 else "–",18,C.WHITE,bold=True)
                    p.fillRect(QRectF(x,yy+49,w*.239,3),QColor(C.BORDER))
                    p.fillRect(QRectF(x,yy+49,w*.00239*max(0,v),3),QColor(C.PRI))
                if h-yy>=116 and len(data.history)>1:
                    chart(yy+61,list(data.history))
        else:
            fc = data.forecast or {}
            now = fc.get("now") or {}
            daily = (fc.get("daily") or [])[1:max(1,min(4,int((h-270)//29)+1))]
            top = min(h,128+len(daily)*29 if now else 106)
            y = card(0,top,"METEO","MET Norway")
            if now:
                text(16,y-6,f"{now.get('temp_c','—')}°",30,C.WHITE,bold=True)
                text(16,y+40,fc.get("place", data.city),13,C.TEXT,width=w-85)
                self.weather_icon(p,str(now.get("symbol","")).lower(),y,w-41)
                if h>150:
                    for j,d in enumerate(daily):
                        label = str(d.get("date",""))[:10]
                        try: label = DAYS[datetime.fromisoformat(label).weekday()]
                        except ValueError: pass
                        row(114+29*j,label,f"{d.get('min_c','–')}° / {d.get('max_c','–')}°")
            else:
                text(16,y,"Meteo non disponibile" if data.city else "Scegli una città",16,C.WHITE,bold=True)
                text(16,y+28,"Apri per cambiare località",12,C.TEXT_MED)
            self.weather_end = top+6
            y = top+12
            self.agenda_rows = min(6,max(0,int((h-y-48)//30)))
            if self.agenda_rows:
                hidden = max(0,len(data.agenda)-self.agenda_rows)
                height = 48+max(1,min(len(data.agenda),self.agenda_rows))*30
                yy = card(y,height,"AGENDA",f"+{hidden} altri" if hidden else "+ Nuovo")
                if not data.agenda:
                    text(16,yy,"Nessun avviso programmato",12,C.TEXT_MED)
                for due,title in data.agenda[:self.agenda_rows]:
                    remaining = max(0,int(due-time.time()+.99))
                    when = f"{remaining//60:02}:{remaining%60:02}" if due in data.timers else time.strftime("%d/%m %H:%M",time.localtime(due))
                    row(yy,"Timer" if due in data.timers else title,when)
                    yy += 30
                y += height+12
            self.personal_start = y
            agent = getattr(data.win,"agent",None)
            if h-y>=107 and agent:
                yy = card(y,min(h-y,161),"AGENTE","AUTO" if agent.settings.get("away") else "MANUALE")
                rows = [r for r in agent.rows if r["state"]!="done"]
                review = sum(r["state"]=="review" for r in rows)
                text(16,yy-5,str(review),25,C.AMB if review else C.WHITE,bold=True)
                text(16,yy+5,"Da rivedere",13,C.TEXT_MED,right=True)
                if h-y>124:
                    row(yy+42,"File e idee",sum(r["kind"] in ("File","Idee") for r in rows))
                if h-y>150:
                    row(yy+71,"Comunicazioni",sum(r["kind"] not in ("File","Idee") for r in rows))
        p.end()

    @staticmethod
    def weather_icon(p, symbol, y, x=28):
        p.save()
        p.translate(x, y+22)
        p.setPen(QPen(QColor(C.PRI), 2))
        if "clear" in symbol or "fair" in symbol:
            p.drawEllipse(QPointF(), 12, 12)
            for i in range(8):
                p.rotate(45)
                p.drawLine(16, 0, 21, 0)
        else:
            path = QPainterPath(QPointF(-13, 9))
            path.cubicTo(-30, 7, -21, -11, -12, -9)
            path.cubicTo(-7, -25, 12, -21, 13, -7)
            path.cubicTo(27, -7, 25, 9, 14, 9)
            path.closeSubpath()
            p.setBrush(with_alpha(C.PRI, .15))
            p.drawPath(path)
            if "rain" in symbol or "snow" in symbol:
                for x in (-9, 0, 9):
                    p.drawLine(x, 13, x-3, 19)
        p.restore()
