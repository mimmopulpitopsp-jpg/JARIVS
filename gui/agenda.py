"""Direct desktop scheduling, independent of Live."""
import math
import threading
import time

from PyQt6.QtCore import QDate, QDateTime, QLocale, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter, QPen, QColor
from PyQt6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCalendarWidget,
                             QDateEdit, QFrame, QHBoxLayout, QLineEdit, QListWidget,
                             QListWidgetItem, QSpinBox, QTimeEdit, QWidget)
from core import alerts
from gui.sheets import Sheet, button, icon, label
from gui.style import px_font, scroll_css
from gui.theme import C
from gui.look import LOOK

KINDS = ("reminder", "alarm", "timer")
NAMES = ("Promemoria", "Sveglia", "Timer")


class TimerDial(QWidget):
    """Sweep once a minute, then count down the final seconds."""
    def __init__(self, due):
        super().__init__()
        self.setFixedSize(34, 34)
        self.due = due
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update)
        self.clock.start(80 if LOOK.motion else 1000)

    def paintEvent(self, event):
        remaining = max(0, self.due-time.time())
        if not LOOK.motion:
            remaining = math.ceil(remaining)
        sweep = (remaining % 60 or (60 if remaining else 0)) * 6
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(C.BORDER), 3))
        painter.drawEllipse(4,4,26,26)
        pen = QPen(QColor(C.ACC2 if remaining <= 10 else C.PRI), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(4,4,26,26,90*16,-round(sweep*16))
        painter.drawPoint(17,17)


class DayPicker(QDateEdit):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon("calendar", C.TEXT_MED).paint(p, self.width()-32, (self.height()-18)//2, 18,18)


class Agenda(Sheet):
    loaded = pyqtSignal(object)

    def __init__(self, board):
        super().__init__(board.win, "Agenda", "calendar")
        self.board = board
        self.setLocale(QLocale("it_IT"))
        self.busy = False
        self.rows = []
        self.tabs = QButtonGroup(self)
        group = QHBoxLayout()
        group.setSpacing(6)
        for i, name in enumerate(NAMES):
            b = button(name, "tab", KINDS[i])
            b.setCheckable(True)
            b.setFixedHeight(37)
            self.tabs.addButton(b, i)
            group.addWidget(b, 5 if i==0 else 4)
        self.tabs.button(0).setChecked(True)
        self.tabs.idClicked.connect(self.mode)
        self.box.addLayout(group)

        self.title = QLineEdit()
        self.title.setFixedHeight(46)
        self.title.setMaxLength(500)
        self.title.returnPressed.connect(self.create)
        self.box.addWidget(self.title)
        later = QDateTime.currentDateTime().addSecs(3600)
        self.day = DayPicker(later.date())
        self.day.setCalendarPopup(True)
        self.day.setMinimumDate(QDate.currentDate())
        self.day.setDisplayFormat("ddd d MMM yyyy")
        self.day.setAccessibleName("Data")
        calendar = self.day.calendarWidget()
        calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        self.clock = QTimeEdit(later.time())
        self.clock.setDisplayFormat("HH:mm")
        self.clock.setAccessibleName("Ora")
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.clock.setFont(px_font(18))
        self.minutes = QSpinBox()
        self.minutes.setRange(1,1440)
        self.minutes.setValue(5)
        self.minutes.setSuffix(" min")
        self.minutes.setAccessibleName("Durata in minuti")
        self.minutes.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.minutes.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fields = QHBoxLayout()
        fields.setSpacing(8)
        for w, stretch in ((self.day, 5), (self.clock, 3), (self.minutes, 3)):
            w.setFixedHeight(42)
            fields.addWidget(w, stretch)
        self.presets = []
        for n in (5, 15, 30, 60):
            b = button(f"{n} min")
            b.setFont(px_font(11))
            b.setAccessibleName(f"{n} minuti")
            b.setCheckable(True)
            b.clicked.connect(lambda _, m=n: self.preset(m))
            self.presets.append((n,b))
            fields.addWidget(b)
        self.minutes.valueChanged.connect(self.highlight)
        self.highlight(self.minutes.value())
        self.box.addLayout(fields)
        self.error = label("", 12, C.RED)
        self.error.setWordWrap(True)
        self.error.hide()
        self.box.addWidget(self.error)
        self.add = button("Aggiungi promemoria", "primary", "plus")
        self.add.setFixedHeight(42)
        self.add.clicked.connect(self.create)
        self.box.addWidget(self.add)
        self.mode(0)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{C.BORDER}")
        self.box.addWidget(line)
        head = QHBoxLayout()
        head.addWidget(label("In programma", 15, C.WHITE, True))
        head.addStretch()
        self.count = label("", 12, C.TEXT_DIM)
        head.addWidget(self.count)
        self.box.addLayout(head)
        self.empty = label("Caricamento…", 13, C.TEXT_DIM)
        self.box.addWidget(self.empty)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget{background:transparent;border:0}"+scroll_css())
        self.list.hide()
        self.box.addWidget(self.list)
        self.loaded.connect(self.receive)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.update_times)
        self.tick.start(1000)
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self.run)
        self.refresh.start(5000)
        self.run()
        self.title.setFocus()

    def mode(self, i):
        self.day.setVisible(i!=2)
        self.clock.setVisible(i!=2)
        self.minutes.setVisible(i==2)
        for _, b in self.presets:
            b.setVisible(i==2)
        self.title.setPlaceholderText(("Cosa vuoi ricordare?", "Nome della sveglia (facoltativo)",
                                       "Nome del timer (facoltativo)")[i])
        self.add.setText(("Aggiungi promemoria", "Imposta sveglia", "Avvia timer")[i])
        self.error.hide()
        if self.isVisible():
            from gui.fx import enter_panel
            enter_panel(self.minutes if i==2 else self.day, "left")
        self.fit_screen()

    def fit_screen(self):
        # Recenter after data arrives: the first layout only contains a loading label.
        win = self.board.win
        area = win.frameGeometry().intersected(win.screen().availableGeometry())
        if area.isEmpty():
            area = win.screen().availableGeometry()
        compact = area.height() < 720
        self.box.setSpacing(8 if compact else 14)
        margins = (20,14,20,14) if compact else (25,21,25,23)
        self.box.setContentsMargins(*margins)
        if hasattr(self, "list") and getattr(self, "events", None):
            budget = int(area.height()*.92)
            self.list.setFixedHeight(49)
            self.layout().activate()
            extra = max(0, (budget-self.sizeHint().height())//49)
            self.list.setFixedHeight(49 * min(3, len(self.events), 1+extra))
        self.adjustSize()
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    def showEvent(self, event):
        super().showEvent(event)
        self.fit_screen()

    def preset(self, value):
        self.minutes.setValue(value)
        self.highlight(value)

    def highlight(self, value):
        for n, b in self.presets:
            b.setChecked(value==n)

    def show_error(self, message):
        self.error.setText(message)
        self.error.show()
        self.fit_screen()

    def create(self):
        if self.busy:
            return
        kind = KINDS[self.tabs.checkedId()]
        text = self.title.text().strip()
        if kind=="reminder" and not text:
            self.title.setFocus()
            self.show_error("Scrivi il testo del promemoria.")
            return
        when = QDateTime(self.day.date(), self.clock.time())
        if kind!="timer" and not when.isValid():
            self.show_error("Scegli una data e un’ora valide.")
            return
        data = dict(kind=kind, text=text, seconds=self.minutes.value()*60,
                    due=when.toSecsSinceEpoch()//60*60)
        self.run(lambda: alerts.create(data), self.title.text())

    def run(self, action=None, submitted=None):
        if self.busy:
            return
        self.busy = bool(action)
        self.refresh.stop()
        self.tick_id = getattr(self, "tick_id", 0) + 1
        request = self.tick_id
        if action:
            self.add.setEnabled(False)
            self.list.setEnabled(False)
            self.error.hide()

        def work():
            try:
                if action:
                    action()
                result = list(alerts.pending())
                from core.routines import desktop
                engine = desktop.engine()
                if engine:
                    result.extend((r["id"], r["next_ts"], r["name"], "routine")
                                  for r in engine.list() if isinstance(r, dict) and r.get("enabled")
                                  and not r.get("system") and r.get("next_ts") and r.get("kind") == "say")
                    result.sort(key=lambda event: event[1])
                status = alerts.phone_status()
            except Exception as exc:
                result = str(exc)
                status = ""
            try:
                self.loaded.emit((result, submitted, bool(action), request, status))
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True, name="agenda").start()

    def receive(self, payload):
        result, submitted, changed, request, status = payload
        if request != self.tick_id:
            return
        self.count.setText("iPhone · " + status if status else "")
        self.refresh.start(1300 if "in corso" in status else 5000)
        self.busy = False
        self.add.setEnabled(True)
        self.list.setEnabled(True)
        if isinstance(result, str):
            self.show_error(result)
            return
        if submitted == self.title.text():
            self.title.clear()
        if changed or result != getattr(self, "events", None):
            self.events = result
            self.render_rows()
            self.board.refresh()
        self.fit_screen()

    def render_rows(self):
        self.list.clear()
        self.rows.clear()
        self.empty.setText("Nessun avviso attivo.")
        self.empty.setVisible(not self.events)
        self.list.setVisible(bool(self.events))

        self.list.setFixedHeight(49*min(len(self.events),3))
        for key, due, text, kind in self.events:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0,0,3,0)
            layout.setSpacing(10)
            if kind=="timer":
                mark = TimerDial(due)
            else:
                mark = label("")
                mark.setPixmap(icon(kind if kind in KINDS else "reminder", C.PRI_DIM).pixmap(18,18))
            layout.addWidget(mark)
            title = label(text, 13, C.WHITE)
            title.setToolTip(text)
            title.setText(title.fontMetrics().elidedText(text,Qt.TextElideMode.ElideRight,195))
            layout.addWidget(title,1)
            stamp = label("",12,C.TEXT_MED)
            layout.addWidget(stamp)
            if kind == "routine":
                repeat = label("↻", 18, C.PRI)
                repeat.setToolTip("Promemoria programmato · Gestisci nelle automazioni")
                layout.addWidget(repeat)
            else:
                remove = button("", "icon", "trash")
                remove.setToolTip("Annulla " + text)
                remove.setAccessibleName(remove.toolTip())
                remove.clicked.connect(lambda _, k=key: self.run(lambda: alerts.cancel(k)))
                layout.addWidget(remove)
            item = QListWidgetItem(self.list)
            item.setSizeHint(QSize(0,49))
            self.list.setItemWidget(item,row)
            self.rows.append((due, kind, stamp))
        self.update_times()

    def update_times(self):
        now = time.time()
        for due, kind, stamp in self.rows:
            when = QDateTime.fromSecsSinceEpoch(int(due))
            if due <= now:
                value = "In scadenza"
            elif kind == "timer":
                minutes, seconds = divmod(math.ceil(due-now),60)
                value = f"{minutes:02d}:{seconds:02d}"
            else:
                value = when.toString("HH:mm" if when.date()==QDate.currentDate() else "dd/MM  HH:mm")
            stamp.setText(value)
