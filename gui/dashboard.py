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
        return min(1.65, max(.68, self.width()/302), max(.66, self.height()/385))

    def mousePressEvent(self, e):
        win = self.board.win
        y=e.position().y()/self.content_scale()
        if (self.left and y<getattr(self,"calendar_end",100)) or (not self.left and y>=getattr(self,"weather_end",200)):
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
        if self.height() < 115:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = self.content_scale()
        p.scale(scale, scale)
        w, h = self.width()/scale, self.height()/scale
        data = self.board

        def text(x, y, value, size=13, color=None, right=False, width=None, bold=False,
                 center=False):
            p.setFont(px_font(size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
            p.setPen(QColor(color or C.TEXT))
            width = width or w-x-2
            label = p.fontMetrics().elidedText(str(value), Qt.TextElideMode.ElideRight, int(width))
            align = Qt.AlignmentFlag.AlignCenter if center else (
                Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
            p.drawText(QRectF(x, y, width, size*1.5+4), Qt.AlignmentFlag.AlignVCenter | align, label)

        def section(y, title, detail=""):
            p.fillRect(QRectF(0, y+7, 5, 5), QColor(C.PRI))
            text(14, y, title, 11, C.WHITE, bold=True)
            text(0, y, detail, 10, C.TEXT_DIM, True)
            p.fillRect(QRectF(0, y+25, w, 1), with_alpha(C.PRI, .28))
            p.fillRect(QRectF(0, y+25, 50, 1), QColor(C.PRI))
            return y+34

        def row(y, title, value):
            p.fillRect(QRectF(0, y, w, 28), with_alpha(C.PRI, .065))
            p.fillRect(QRectF(0, y, 2, 28), with_alpha(C.PRI, .55))
            text(11, y+2, title, width=w-99)
            text(0, y+3, value, 11, C.PRI, True, w-9)
            return y+32

        if self.left:
            now = datetime.now()
            month="Gennaio Febbraio Marzo Aprile Maggio Giugno Luglio Agosto Settembre Ottobre Novembre Dicembre".split()[now.month-1]
            text(0,-8,now.strftime("%H:%M"),46,C.WHITE,bold=True)
            text(0,12,now.strftime("%S"),22,C.PRI,True)
            p.fillRect(QRectF(0,65,w,2),with_alpha(C.PRI,.16))
            p.fillRect(QRectF(0,65,w*now.second/60,2),QColor(C.PRI))
            text(0,74,f"{DAYS[now.weekday()]} {now.day} {month.lower()}",14,C.TEXT,bold=True)
            text(0,74,str(now.year),13,C.TEXT_MED,True)
            y=114
            if h>318:
                weeks=calendar.Calendar().monthdayscalendar(now.year,now.month)
                if h<490:
                    weeks=[week for week in weeks if now.day in week]
                dates={datetime.fromtimestamp(due).date() for due,_ in data.agenda}
                cw=w/7
                for i,day in enumerate("L M M G V S D".split()):
                    text(cw*i,y,day,10,C.TEXT_DIM,width=cw,center=True)
                y+=22
                for week in weeks:
                    for i,num in enumerate(week):
                        if not num:
                            continue
                        x=(i+.5)*cw
                        if num==now.day:
                            p.setPen(Qt.PenStyle.NoPen)
                            p.setBrush(QColor(C.PRI))
                            p.drawEllipse(QPointF(x,y+11),12,12)
                        text(cw*i,y,num,12,C.BG if num==now.day else C.TEXT_MED if i>=5 else C.WHITE,width=cw,center=True,bold=num==now.day)
                        if now.replace(day=num).date() in dates:
                            p.fillRect(QRectF(x-2,y+24,4,2),QColor(C.PRI))
                    y+=27
            self.calendar_end=y
            if h < y + 78:
                p.end()
                return
            y=section(y+14,"ATTIVITÀ",str(len(data.tasks)))
            for task in data.tasks[:max(0, min(4, int((h-y)//32)))]:
                y = row(y, task.get("title") or task.get("goal") or task.get("id"), STATUS.get(task.get("status"), task.get("status", "")))
            if not data.tasks:
                text(0, y, "Nessuna attività in corso", 13, C.TEXT_DIM)
                y += 30
            y += 28
            from gui.look import LOOK
            if h > y+95 and data.metrics and LOOK.module_on("systems"):
                y = section(y, "SISTEMA", data.metrics.get("uptime", ""))
                for i, key in enumerate(("cpu", "mem", "gpu")):
                    v = data.metrics.get(key, -1)
                    x = i*w/3
                    text(x, y, ("CPU", "RAM", "GPU")[i], 10, C.TEXT_DIM)
                    text(x, y+18, f"{v:.0f}%" if v >= 0 else "—", 20, C.WHITE)
                    p.fillRect(QRectF(x, y+55, w*.28, 2), QColor(C.BORDER))
                    p.fillRect(QRectF(x, y+55, w*.0028*max(0,v), 2), QColor(C.PRI))
                if h > y+165 and len(data.history) > 1:
                    y += 92
                    for i in range(5):
                        p.fillRect(QRectF(0, y+16*i, w, 1), with_alpha(C.PRI, .14))
                    p.setPen(QPen(QColor(C.PRI), 1.6))
                    values = list(data.history)
                    for i in range(1, len(values)):
                        x = w - (len(values)-i)*w/50
                        p.drawLine(QPointF(x, y+64-.64*values[i-1]),
                                   QPointF(x+w/50, y+64-.64*values[i]))
        else:
            fc = data.forecast or {}
            y = section(0, "METEO", "MET Norway")
            now = fc.get("now") or {}
            if h < 256:
                if now and h >= 151:
                    text(1, y, f"{fc.get('place') or data.city} · {now.get('temp_c','—')}°", 14, C.WHITE)
                    y += 26
            elif now:
                symbol = (now.get("symbol") or "").lower()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(with_alpha(C.PRI,.07))
                p.drawRoundedRect(QRectF(0,y,w,106),16,16)
                text(14,y+5,fc.get("place", data.city),14,C.WHITE,width=w-30,bold=True)
                text(13,y+24,f"{now.get('temp_c','—')}°",32,C.WHITE,width=130,bold=True)
                self.weather_icon(p,symbol,y+23,w-40)
                text(14,y+77,f"Umidità {now.get('humidity','—')}%     Vento {now.get('wind_kmh','—')} km/h",11,C.TEXT_MED)
                y+=119
                for d in (fc.get("daily") or [])[1:4]:
                    reserve = 48 + 32*max(1, min(5, len(data.agenda)))
                    if y + 26 + reserve > h:
                        break
                    dt = str(d.get("date",""))[:10]
                    try:
                        dt = DAYS[datetime.fromisoformat(dt).weekday()]
                    except ValueError:
                        pass
                    text(1,y,dt)
                    lo,hi=d.get("min_c"),d.get("max_c")
                    if isinstance(lo,(float,int)) and isinstance(hi,(float,int)):
                        p.fillRect(QRectF(w*.35,y+10,w*.24,3),with_alpha(C.PRI,.12))
                        p.fillRect(QRectF(w*.35,y+10,w*.24*min(1,max(.08,(hi-lo)/20)),3),with_alpha(C.PRI,.65))
                    text(0, y, f"{d.get('max_c','—')}°    /    {d.get('min_c','—')}°", 12, C.TEXT_MED, True)
                    y += 26
            else:
                text(0, y, "Meteo non disponibile" if data.city else "Scegli una città", 18, C.WHITE)
                text(0, y+32, "Tocca qui o chiedi il meteo a voce", 12, C.TEXT_MED)
                y += 65
            self.weather_end=y
            self.agenda_rows = max(0, min(5, int((h-y-48)//32)))
            if self.agenda_rows:
                hidden = max(0, len(data.agenda)-self.agenda_rows)
                y = section(y+14, "AGENDA", f"+{hidden} altri" if hidden else "+  Nuovo")
                if not data.agenda:
                    text(0, y, "Nessun avviso programmato", 13, C.TEXT_DIM)
                for due, title in data.agenda[:self.agenda_rows]:
                    if y+30 > h:
                        break
                    left=max(0,int(due-time.time()+.99))
                    when=f"{left//60:02}:{left%60:02}" if due in data.timers else time.strftime("%d/%m  %H:%M",time.localtime(due))
                    y = row(y, "Timer" if title=="Il timer è terminato." else title, when)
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
