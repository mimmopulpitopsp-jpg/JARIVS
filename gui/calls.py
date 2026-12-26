"""Call decisions belong to the desktop user. The model never gets these controls."""
import sys
import threading
import time
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QTextBrowser, QVBoxLayout, QWidget
from core import incoming_calls as calls, inputlock


class Calls(QWidget):
    incoming = pyqtSignal()
    observed = pyqtSignal(object, str)
    result = pyqtSignal(int, str, object)

    def __init__(self, prefs, row):
        super().__init__()
        self.prefs = prefs
        self.call = self.line = None
        self.phase, self.summary, self.last = "idle", "", ""
        self.generation = 0
        self.stop = threading.Event()
        self.watch_stop = None
        self.seen = 0.
        self.observed.connect(self.update_calls)
        self.result.connect(self.receive)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2,7,2,0)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.report = QTextBrowser()
        self.report.setMinimumHeight(30)
        layout.addWidget(self.report,1)
        self.controls = row(layout,[("Rispondi",lambda:self.decide("answer")),
                                    ("Rifiuta",lambda:self.decide("decline")),
                                    ("Delega a Jarvis",lambda:self.decide("delegate")),
                                    ("Ha accettato",self.agree),
                                    ("Ferma Jarvis",self.cancel)])
        for button,kind in zip(self.controls,("answer","decline","delegate","answer","decline")):
            button.setObjectName(kind)
        self.settings = QWidget()
        config = QVBoxLayout(self.settings)
        config.setContentsMargins(0,0,0,0)
        self.enabled = QCheckBox("Rileva chiamate WhatsApp e Discord")
        self.enabled.setChecked(prefs.value("calls",True,bool))
        self.enabled.toggled.connect(self.toggle)
        config.addWidget(self.enabled)
        self.source, self.target = QComboBox(),QComboBox()
        for name,box in [("Dal chiamante",self.source),("Verso il chiamante",self.target)]:
            group = QHBoxLayout()
            group.addWidget(QLabel(name))
            box.setMinimumWidth(140)
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            group.addWidget(box,1)
            config.addLayout(group)
        row(config,[("Cerca linee audio",self.find_devices),("Salva",self.save)])
        layout.addWidget(self.settings)
        self.actions = row(layout,[("Configura",self.configure),("Cancella report",self.clear_report)])
        self.settings.hide()
        self.render()
        self.guard = QTimer(self)
        self.guard.timeout.connect(self.check)
        self.guard.start(500)
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def start(self):
        if self.enabled.isChecked() and sys.platform=="win32" and self.watch_stop is None:
            self.watch_stop = threading.Event()
            threading.Thread(target=calls.watch,args=(self.observed.emit,self.watch_stop),
                             name="CallObserver",daemon=True).start()

    def shutdown(self):
        if self.watch_stop:
            self.watch_stop.set()
            self.watch_stop = None
        self.stop.set()
        if self.call:
            calls.occupied.clear()

    def toggle(self, enabled):
        self.prefs.setValue("calls",enabled)
        if enabled:
            self.start()
        else:
            self.shutdown()
            self.finish()
        self.render()

    def configure(self):
        self.settings.setVisible(self.settings.isHidden())
        if self.settings.isVisible():
            self.find_devices()
        self.render()

    def find_devices(self):
        self.worker("devices",calls.routes)

    def save(self):
        self.prefs.setValue("call_source",self.source.currentData() or "")
        self.prefs.setValue("call_target",self.target.currentData() or "")
        self.settings.hide()
        self.render()

    def clear_report(self):
        self.last = ""
        self.render()

    def worker(self,key,fn):
        generation = self.generation
        def job():
            try:
                value = fn()
            except Exception as exc:
                value = exc
            try:
                self.result.emit(generation,key,value)
            except RuntimeError:
                pass
        threading.Thread(target=job,daemon=True,name="Call-"+key).start()

    def render(self, message=""):
        ring = self.phase=="ring"
        idle = self.phase=="idle"
        setup = idle and not self.settings.isHidden()
        if not idle:
            self.settings.hide()
        self.report.setVisible(not setup)
        for i,b in enumerate(self.controls):
            b.setVisible(ring if i<3 else self.phase=="consent" if i==3 else self.phase in
                         ("accepting","intro","consent","talk"))
        for b in self.actions:
            b.setVisible(idle and not setup)
        self.actions[1].setEnabled(bool(self.last))
        app = self.call.app if self.call else ""
        labels = {"idle":"WhatsApp  /  Discord" if self.enabled.isChecked() else "Rilevamento disattivato",
                  "ring":app+"  ·  Chiamata in arrivo", "answering":"Attendo conferma dall’app",
                  "accepting":"Attendo il collegamento audio", "intro":"Jarvis si presenta",
                  "consent":"Hai sentito il consenso del chiamante?",
                  "talk":"Jarvis è in conversazione", "manual":app+"  ·  Chiamata personale",
                  "declining":"Attendo la chiusura", "stopped":"Jarvis si è fermato"}
        self.status.setText(message or labels[self.phase])
        if ring:
            self.report.setHtml('<div style="font-size:21px;font-weight:600;color:#f1f8ff">Vuoi rispondere?</div>'
                                '<p style="font-size:14px;color:#b1bfce">Se deleghi, Jarvis si presenta e chiede il consenso prima di prendere un messaggio.</p>')
        elif self.phase=="consent":
            self.report.setPlainText("Conferma solo dopo un sì esplicito. Gemini riceverà la voce per rispondere e creare il report.")
        elif idle:
            self.report.setPlainText(self.last or "I riepiloghi delle chiamate delegate compaiono qui. Per la voce servono due linee audio virtuali.")
        elif self.phase=="stopped":
            self.report.setPlainText((self.summary or "Nessuna conversazione elaborata.")+"\nGestisci la chiamata nell’app.")
        else:
            self.report.setPlainText(self.summary or ("Audio privato. Nessun report." if self.phase=="manual" else ""))

    def check(self):
        if not self.call:
            return
        if inputlock.held() or time.monotonic()-self.seen>5:
            self.finish()
        elif self.phase in ("accepting","answering","declining","consent") and time.monotonic()>self.timeout:
            self.cancel()

    def update_calls(self, observed, error):
        if not self.enabled.isChecked() or inputlock.held():
            return
        now = time.monotonic()
        if self.call is None:
            rings = [item for item in observed if item.state=="ring"]
            if len(rings)!=1:
                if error:
                    self.status.setText("Rilevamento non disponibile · "+error)
                return
            self.call, self.seen, self.phase = rings[0],now,"ring"
            self.generation += 1
            self.stop = threading.Event()
            self.summary = ""
            calls.occupied.set()
            self.render()
            self.incoming.emit()
            app, stop = self.call.app,self.stop
            self.worker("prompt",lambda:calls.alert(app,lambda:not stop.is_set() and self.phase=="ring"))
            return
        if self.call.state=="active" and any(
                item.state=="active" and item.pid==self.call.pid and item.hwnd==self.call.hwnd
                for item in observed):
            self.seen=now
            return
        if self.call in observed:
            self.seen = now
            return
        active = [c for c in observed if c.app==self.call.app and c.state=="active"]
        if self.call.state=="ring" and len(active)==1 and active[0].pid==self.call.pid:
            self.call,self.seen = active[0],now
            if self.phase=="accepting" and self.line:
                self.phase = "intro"
                line = self.line
                self.worker("intro",lambda:line.say(calls.INTRO))
            else:
                self.phase = "manual"
            self.render()
        elif self.call.state=="active" or self.phase=="declining" or now-self.seen>3:
            self.finish()

    def decide(self, command):
        if self.phase!="ring" or inputlock.held():
            return
        call,stop = self.call,self.stop
        source = self.prefs.value("call_source","")
        target = self.prefs.value("call_target","")
        self.phase = "declining" if command=="decline" else "answering"
        self.timeout = time.monotonic()+12
        self.render()
        def act():
            line = calls.Line(source,target,stop) if command=="delegate" else None
            if stop.is_set() or inputlock.held():
                return None
            return line
        if command=="delegate":
            self.worker("prepare",act)
        else:
            self.worker("button",lambda: not stop.is_set() and calls.invoke(call,command,stop))

    def receive(self,generation,key,value):
        if generation!=self.generation or inputlock.held():
            return
        if key=="devices" and isinstance(value,dict):
            for box,side,name in ((self.source,"input","call_source"),(self.target,"output","call_target")):
                box.clear()
                box.addItem("Nessuna linea virtuale","")
                for label in value[side]:
                    box.addItem(label,label)
                box.setCurrentIndex(max(0,box.findData(self.prefs.value(name,""))))
            return
        if key=="prompt":
            if isinstance(value,Exception) and self.phase=="ring":
                self.status.setText(self.call.app+"  ·  Chiamata in arrivo · Avviso vocale non disponibile")
            return
        if isinstance(value,Exception) or (key=="button" and not value):
            if self.call and self.call.state=="ring":
                self.phase="ring"
                self.line=None
            elif self.call:
                self.cancel()
            self.render(str(value)[:100] if isinstance(value,ValueError) else "Usa i controlli dell’app. Operazione non confermata.")
            return
        if key=="prepare" and value and self.phase=="answering":
            self.line,self.phase = value,"accepting"
            call, stop = self.call,self.stop
            self.worker("button",lambda: not stop.is_set() and calls.invoke(call,"answer",stop))
        elif key=="intro" and self.phase=="intro":
            self.phase="consent"
            self.timeout=time.monotonic()+40
        elif key=="summary":
            self.summary = value
        elif key=="talk":
            self.cancel()
        self.render()

    def agree(self):
        if self.phase!="consent" or not self.line or inputlock.held():
            return
        self.phase = "talk"
        self.render()
        generation,line = self.generation,self.line
        def speak():
            calls.converse(line,lambda text:self.result.emit(generation,"summary",text))
        self.worker("talk",speak)

    def cancel(self):
        self.stop.set()
        self.generation += 1
        self.phase="stopped"
        self.render()

    def finish(self):
        self.stop.set()
        self.generation += 1
        if self.call and self.summary:
            self.last = self.call.app+"  ·  "+time.strftime("%H:%M")+"\n"+self.summary
        if self.call:
            calls.occupied.clear()
        self.call = self.line = None
        self.summary = ""
        self.phase = "idle"
        self.render()
