"""Compact pages for Lens. Created only inside the Qt event loop."""
import threading
import time
from PyQt6.QtCore import QSettings, Qt, pyqtSignal
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                             QProgressBar, QSpinBox, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)
from gui.style import px_font
from gui.theme import C


def row(layout, actions):
    buttons = QHBoxLayout()
    buttons.setSpacing(5)
    layout.addLayout(buttons)
    result = []
    for label, fn in actions:
        button = QPushButton(label)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _, callback=fn: callback())
        buttons.addWidget(button)
        result.append(button)
    return result


class Island(QStackedWidget):
    finished = pyqtSignal(str, object)

    def __init__(self, parent_layout, chat):
        super().__init__()
        self.win = None
        self.busy = set()
        self.finished.connect(self.receive)
        self.next_music = 0
        self.prefs = QSettings("Jarvis", "Island")
        from gui.notch import Navigation, Overview
        self.nav=Navigation(("Chat","Avvisi","Note","Timer","Spotify","Chiamate","File","Oggi"),self.select)
        self.tabs=self.nav.tabs
        parent_layout.addWidget(self,1)
        parent_layout.addWidget(self.nav)
        self.addWidget(chat)
        alerts = self.page()
        self.inbox = QTextBrowser()
        self.inbox.setPlaceholderText("Le notifiche di Jarvis appariranno qui.")
        alerts.addWidget(self.inbox)
        row(alerts, [("Notifiche Windows", lambda: self.plugin("notification_reader", "list")),
                     ("Pulisci", self.inbox.clear)])
        notes = self.page()
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Nota rapida · salvataggio automatico su questo PC")
        self.notes.setPlainText(self.prefs.value("note", "", str))
        self.notes.textChanged.connect(lambda: self.prefs.setValue("note", self.notes.toPlainText()))
        notes.addWidget(self.notes)
        timer = self.page()
        self.time_label = QLabel()
        self.time_label.setStyleSheet("font-size:36px;font-weight:600;letter-spacing:1px")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timer.addWidget(self.time_label)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 1440)
        self.minutes.setValue(5)
        self.minutes.setSuffix(" min")
        self.minutes.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timer.addWidget(self.minutes)
        self.timer_buttons = row(timer, [("Avvia", self.start_timer), ("Annulla", self.cancel_timer)])
        self.timer_id = self.deadline = self.next_timer_check = 0
        music = self.page()
        self.track = {}
        meta = QHBoxLayout()
        self.cover = QLabel()
        from PyQt6.QtGui import QPixmap,QPainter
        from gui.notch import icon
        self.placeholder=QPixmap(44,44)
        self.placeholder.fill(Qt.GlobalColor.transparent)
        painter=QPainter(self.placeholder)
        icon(painter,"Spotify",22,22,32,C.WHITE)
        painter.end()
        self.cover.setPixmap(self.placeholder)
        self.cover.setFixedSize(80,80)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.setStyleSheet(f"background:{C.PANEL2};border-radius:11px;font:30px 'Segoe UI Symbol';color:{C.PRI}")
        meta.addWidget(self.cover)
        self.song = QLabel("Spotify")
        self.song.setWordWrap(True)
        self.song.setTextFormat(Qt.TextFormat.PlainText)
        self.song.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.song.setFont(px_font(15))
        meta.setSpacing(18)
        meta.addWidget(self.song,1)
        music.addLayout(meta,1)
        progress = QHBoxLayout()
        self.position,self.duration = QLabel("0:00"),QLabel("–:––")
        self.progress = QProgressBar()
        self.progress.setFixedHeight(5)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet(f"QProgressBar{{background:{C.PANEL2};border:none}}"
                                    f"QProgressBar::chunk{{background:{C.PRI}}}")
        for w in (self.position,self.progress,self.duration):
            progress.addWidget(w)
        music.addLayout(progress)
        from gui.studio import Key
        controls = QHBoxLayout()
        controls.addStretch()
        self.music_buttons=[]
        for symbol,title,action in (("prev","Precedente","previous"),("play","Riprendi","resume"),
                                    ("pause","Pausa","pause"),("stop","Stop","stop"),("next","Avanti","next")):
            button=Key(symbol,title,lambda _,a=action:self.plugin("spotify_control",a))
            controls.addWidget(button)
            self.music_buttons.append(button)
        controls.addStretch()
        music.addLayout(controls)
        from gui.calls import Calls
        self.calls = Calls(self.prefs,row)
        self.addWidget(self.calls)
        from gui.file_shelf import FileShelf
        self.shelf = FileShelf()
        self.addWidget(self.shelf)
        self.addWidget(Overview(self))
        self.select(7)

    def page(self):
        page = QWidget()
        self.addWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        return layout

    def select(self, index):
        from gui.look import LOOK
        from PyQt6.QtCore import QPropertyAnimation, QEasingCurve
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        if not hasattr(self,"fade"):
            self.effect = QGraphicsOpacityEffect(self)
            self.effect.setOpacity(1.)
            self.setGraphicsEffect(self.effect)
            self.fade = QPropertyAnimation(self.effect,b"opacity",self)
            self.fade.setStartValue(.05)
            self.fade.setEndValue(1.)
            self.fade.setDuration(250)
            self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        if self.isVisible() and index!=self.currentIndex() and LOOK.motion:
            self.fade.stop()
            self.fade.start()
        self.setCurrentIndex(index)
        self.nav.select(index)
        if index == 1:
            self.tabs[1].setText("Avvisi")
            self.tabs[1].setAccessibleName("Avvisi")
        if index == 2:
            self.notes.setFocus()
        if index == 4:
            self.next_music = 0
        if index == 6:
            self.shelf.files.setFocus()

    def run(self, key, job):
        if key in self.busy:
            return
        self.busy.add(key)
        def work():
            try:
                result = job()
            except Exception as exc:
                result = f"Non disponibile ({type(exc).__name__})"
            try:
                self.finished.emit(key, result)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def plugin(self, name, action):
        if name in self.busy:
            if name=="spotify_control" and action!="now_playing":
                self.pending_control=action
            return
        known=self.track.get("key")
        def work():
            from core import inputlock
            from memory.config_manager import get_plugin_enabled
            if inputlock.held() or not get_plugin_enabled(name):
                return "Controllo non disponibile. Verifica blocco e plugin."
            if name == "notification_reader":
                from plugins import notification_reader as module
            else:
                from plugins import spotify_control as module
                from core.spotify_session import control
                return control(action,known,module)
            return module.run({"action": action})
        self.run(name, work)
        if name == "spotify_control":
            self.next_music = time.monotonic() + (6 if action == "now_playing" else 1)

    def receive(self, key, result):
        self.busy.discard(key)
        if key == "timer" and isinstance(result, tuple):
            self.timer_id, self.deadline = result
        elif key=="sync_timer":
            if "timer" not in self.busy and isinstance(result,tuple):
                self.timer_id,self.deadline=result
        elif key == "spotify_control":
            from PyQt6.QtGui import QPixmap
            track=result if isinstance(result,dict) else {}
            if track.get("key")!=self.track.get("key"):
                self.cover.setPixmap(self.placeholder)
            if track.get("cover"):
                pix=QPixmap()
                if pix.loadFromData(track["cover"]):
                    self.cover.setPixmap(pix.scaled(80,80,Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation))
            self.track=track
            self.song.setText((track["title"][:60]+"\n"+track["artist"][:50]) if track else str(result)[:120])
            self.update_progress()
            if getattr(self,"pending_control",None):
                action,self.pending_control=self.pending_control,None
                self.plugin(key,action)
        else:
            self.inbox.setPlainText(str(result))
            if key == "timer":
                self.select(1)

    def update_progress(self):
        track=self.track
        duration=max(0,int(track.get("duration",0)))
        position=track.get("position",0)
        if track.get("playing"):
            position+=time.monotonic()-track["stamp"]
        current=max(0,min(int(position),duration))
        self.progress.setRange(0,max(1,duration))
        self.progress.setValue(current)
        self.position.setText(f"{current//60}:{current%60:02}")
        self.duration.setText(f"{duration//60}:{duration%60:02}" if duration else "–:––")

    def start_timer(self):
        from core.alerts import schedule
        due = time.time() + self.minutes.value()*60
        self.run("timer", lambda: (schedule(due, "Il timer è terminato.", "timer"), due))

    def cancel_timer(self):
        from core.alerts import cancel
        key = self.timer_id
        def cancel_current():
            cancel(key)
            return 0, 0.
        self.run("timer", cancel_current)

    def tick(self, win):
        self.win = win
        if time.monotonic()>=self.next_timer_check and "timer" not in self.busy:
            self.next_timer_check=time.monotonic()+2
            def scan():
                from core.alerts import pending
                return next(((key,due) for key,due,_,kind in pending()
                             if kind=="timer" and due>time.time()),(0,0))
            self.run("sync_timer",scan)
        left = max(0, int(self.deadline-time.time()+.99))
        label = f"{left//60:02}:{left%60:02}" if left else "Timer"
        self.time_label.setText(label)
        self.timer_buttons[0].setEnabled(not left and "timer" not in self.busy)
        self.timer_buttons[1].setEnabled(bool(left) and "timer" not in self.busy)
        self.tabs[3].setText(label)
        if self.isVisible() and self.currentIndex() == 4:
            self.update_progress()
            if self.track.get("playing") and self.progress.value()==self.progress.maximum():
                self.next_music=min(self.next_music,self.track["stamp"]+2)
            if time.monotonic() >= self.next_music:
                self.plugin("spotify_control", "now_playing")
        return label if left else ""

    def notify(self, line):
        if line.startswith(("AVVISO:", "ERR:", "NET:")):
            self.inbox.setPlainText((line+"\n"+self.inbox.toPlainText())[:3000])
            self.tabs[1].setText("Avvisi nuovi")
            self.tabs[1].setAccessibleName("Avvisi, nuovi messaggi")
