"""Local triage workspace. A single worker owns refreshes and persistence."""
import threading
import time
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QPushButton, QStackedWidget, QVBoxLayout, QWidget)
from core import personal, inputlock
from gui.file_shelf import FileShelf
from gui.glass import Switch
from gui.style import px_font, scroll_css
from gui.theme import C


def label(text, size=13):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setFont(px_font(size, QFont.Weight.Medium))
    return item


class Personal(QWidget):
    updated = pyqtSignal(dict)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.rows, self.settings, self.issues = [], {}, []
        self.pending = []
        self.drafts = {}
        self.draft_key = None
        self.busy = False
        self.filter = "Tutto"
        self.last = 0
        self.setFont(px_font(13))
        self.setStyleSheet(f"""
            QFrame#sheet {{background:rgba(160,190,240,9);border:0;border-radius:12px}}
            QLabel,QCheckBox {{color:{C.TEXT}}}
            QCheckBox {{spacing:8px}}
            QCheckBox::indicator {{width:14px;height:14px;border:1px solid {C.BORDER_B};border-radius:5px}}
            QCheckBox::indicator:checked {{background:{C.PRI};border-color:{C.PRI}}}
            QLineEdit,QPlainTextEdit {{color:{C.TEXT};background:rgba(255,255,255,9);
                border:1px solid {C.BORDER_A};border-radius:10px;padding:8px}}
            QPlainTextEdit[readOnly="true"] {{border:0;background:transparent;padding:4px}}
            QListWidget {{background:transparent;color:{C.TEXT}; border:0;outline:0}}
            QListWidget::item {{padding:10px;border-radius:9px}}
            QListWidget::item:selected {{background:{C.PRI_GHO};color:{C.PRI}}}
            QPushButton {{background:transparent;color:{C.TEXT_MED};border:0;padding:8px 7px}}
            QPushButton:hover {{color:{C.PRI};background:{C.PRI_GHO};border-radius:7px}}
            QPushButton:disabled {{color:{C.TEXT_DIM}}}
        """ + scroll_css())
        shell = QVBoxLayout(self)
        shell.setContentsMargins(4,8,4,6)
        shell.setSpacing(10)
        toolbar = QHBoxLayout()
        shell.addLayout(toolbar)
        self.toggles = {}
        for key, name, tip in [
            ("away","In mia assenza","Aggiorna ogni 5 minuti e metti da rivedere le urgenze rilevate."),
            ("gmail","Gmail","Leggi mittente e oggetto delle ultime 15 mail non lette."),
            ("windows","Notifiche e messaggi","Leggi gli avvisi di Windows, inclusi i messaggi mostrati dalle app.")]:
            box = QCheckBox(name)
            box.setToolTip(tip)
            box.clicked.connect(lambda checked, k=key: self.configure(k,checked))
            self.toggles[key] = box
            toolbar.addWidget(box)
        toolbar.addStretch()
        self.refresh = QPushButton("Aggiorna")
        self.refresh.clicked.connect(lambda: self.run(scan=True))
        toolbar.addWidget(self.refresh)
        self.summary = label("Caricamento…",12)
        self.summary.setStyleSheet(f"color:{C.TEXT_MED}")
        self.summary.setWordWrap(True)
        shell.addWidget(self.summary)
        self.tabs = Switch([(k,k) for k in ("Tutto","Da rivedere","Mail","Messaggi","Avvisi","Idee","File","Chiusi")],79,29)
        self.tabs.picked.connect(self.select)
        shell.addWidget(self.tabs)
        self.pages = QStackedWidget()
        shell.addWidget(self.pages,1)
        main = QWidget()
        self.pages.addWidget(main)
        self.shelf = FileShelf()
        self.pages.addWidget(self.shelf)
        self.shelf.updated.connect(self.files_changed)
        row = QHBoxLayout(main)
        row.setContentsMargins(0,0,0,0)
        left = QFrame()
        left.setObjectName("sheet")
        box = QVBoxLayout(left)
        self.listing = QListWidget()
        self.listing.currentRowChanged.connect(self.detail)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.listing)
        row.addWidget(left, 4)
        right = QFrame()
        right.setObjectName("sheet")
        box = QVBoxLayout(right)
        box.setContentsMargins(16,12,16,12)
        self.info = label("",12)
        self.info.setStyleSheet(f"color:{C.PRI}")
        box.addWidget(self.info)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setMinimumHeight(40)
        self.body.setFont(px_font(15))
        self.body.textChanged.connect(self.keep_draft)
        box.addWidget(self.body,1)
        buttons = QHBoxLayout()
        box.addLayout(buttons)
        self.mark = QPushButton("Da rivedere")
        self.done = QPushButton("Chiudi")
        self.draft = QPushButton("Bozza")
        self.remind = QPushButton("Tra 1 ora")
        self.remind.setToolTip("Segna da rivedere e crea un promemoria locale tra un’ora")
        self.remind.clicked.connect(self.later)
        self.copy = QPushButton("Copia")
        self.mark.clicked.connect(lambda: self.change("review"))
        self.done.clicked.connect(lambda: self.change("done"))
        self.draft.clicked.connect(self.compose)
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.body.toPlainText()))
        for btn in (self.mark,self.remind,self.done,self.draft,self.copy):
            buttons.addWidget(btn)
        row.addWidget(right,6)
        add = QHBoxLayout()
        self.idea = QLineEdit()
        self.idea.setMaxLength(4000)
        self.idea.setPlaceholderText("Annota una nuova idea…")
        self.idea.returnPressed.connect(self.save)
        add.addWidget(self.idea)
        create = QPushButton("Salva idea")
        create.clicked.connect(self.save)
        add.addWidget(create)
        shell.addLayout(add)
        self.updated.connect(self.receive)
        self.timer = QTimer(self,interval=300000)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.run()

    def files_changed(self, files, message):
        if files is not None and not self.busy and not inputlock.held():
            saved = sorted(r["title"] for r in self.rows if r["kind"]=="File")
            if sorted(f["name"][:250] for f in files) != saved:
                self.run()

    def later(self):
        item = self.current()
        if not item or inputlock.held():
            return
        def schedule():
            from core import alerts
            personal.decide(item["key"],"review")
            alerts.schedule(time.time()+3600,"Controlla gli elementi da rivedere in Agente.",
                            "reminder",local_only=True)
        self.run(schedule)

    def keep_draft(self):
        if self.draft_key:
            self.drafts[self.draft_key] = self.body.toPlainText()

    def poll(self):
        if self.settings.get("away") and not self.busy:
            self.run(scan=True)

    def showEvent(self, event):
        if not self.busy:
            self.run()

    def configure(self,key,checked):
        self.run(lambda: personal.configure(key,checked), scan=checked)

    def save(self):
        text = self.idea.text().strip()
        if text:
            self.idea.clear()
            self.select("Idee")
            self.run(lambda: personal.add_idea(text))

    def run(self, action=None, scan=False):
        if self.busy:
            self.pending.append((action,scan))
            return
        self.busy = True
        self.refresh.setEnabled(False)
        self.summary.setText("Aggiornamento delle fonti…" if scan else "Aggiornamento…")
        previous = self.rows
        def worker():
            try:
                if action:
                    action()
                result = personal.collect(scan,previous)
                result["scan"] = scan
            except Exception:
                result = {"error":"Aggiornamento non riuscito. Controlla l’archivio locale."}
            try:
                self.updated.emit(result)
            except RuntimeError:
                pass
        threading.Thread(target=worker,daemon=True,name="personal-inbox").start()

    def receive(self,result):
        self.busy = False
        self.refresh.setEnabled(True)
        if "error" in result:
            self.summary.setText(result["error"])
        else:
            first = not self.last
            self.last = time.time()
            self.rows = result["rows"]
            active = {r["key"] for r in self.rows}
            self.drafts = {k:v for k,v in self.drafts.items() if k in active}
            self.settings = result["settings"]
            if result["scan"] or first:
                self.issues = result["issues"]
            for key, box in self.toggles.items():
                box.setChecked(self.settings.get(key,False))
            n = sum(r["state"]=="review" for r in self.rows)
            policy = "Controllo ogni 5 min · le urgenze vanno in revisione" if self.settings.get("away") else "Aggiornamento manuale"
            self.summary.setText("   ·   ".join([policy, f"{n} da rivedere", *self.issues]))
            self.populate()
            if first and any(self.settings.get(s) for s in ("gmail","windows")) and not result["scan"]:
                self.run(scan=True)
            elif first and self.settings.get("away") and not result["scan"]:
                self.poll()
        if self.pending and not self.busy:
            self.run(*self.pending.pop(0))

    def select(self,name):
        self.filter = name
        self.tabs.select(name)
        self.pages.setCurrentIndex(int(name=="File"))
        self.populate()

    def populate(self):
        selected = (self.current() or {}).get("key")
        index = 0
        self.listing.blockSignals(True)
        self.listing.clear()
        for r in self.rows:
            if (r["state"]=="done") != (self.filter=="Chiusi"):
                continue
            if self.filter=="Da rivedere" and r["state"]!="review":
                continue
            if self.filter not in ("Tutto","Da rivedere","Chiusi",r["kind"]):
                continue
            badge = "  /  Da rivedere" if r["state"]=="review" else "  /  Urgente" if r["priority"] else ""
            item = QListWidgetItem(r["kind"] + badge + "\n" + r["title"])
            item.setData(Qt.ItemDataRole.UserRole,r)
            if r["key"]==selected:
                index = self.listing.count()
            self.listing.addItem(item)
        self.listing.setCurrentRow(index)
        self.listing.blockSignals(False)
        if self.draft_key and self.draft_key == (self.current() or {}).get("key"):
            return
        self.detail()

    def current(self):
        item = self.listing.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def detail(self, *_):
        r = self.current()
        self.body.setReadOnly(True)
        self.draft_key = None
        self.draft.setText("Bozza")
        for btn in (self.mark,self.remind,self.done,self.copy):
            btn.setEnabled(bool(r))
        self.draft.setVisible(bool(r and r["kind"] in ("Mail","Messaggi")))
        if not r:
            self.info.setText("Nessun elemento in questa vista")
            self.body.setPlainText("Aggiungi un’idea, importa un file o attiva una fonte. Le decisioni sono locali. Nessun messaggio viene inviato.")
            return
        self.info.setText(r["kind"]+"    /    "+time.strftime("%d.%m    %H:%M",time.localtime(r["stamp"])))
        self.body.setPlainText((r["title"]+"\n\n" if r["kind"]!="Idee" else "")+r["detail"])
        self.done.setText("Riapri" if r["state"]=="done" else "Chiudi")
        self.mark.setText("Togli priorità" if r["state"]=="review" else "Da rivedere")

    def change(self,state):
        r = self.current()
        if r:
            self.run(lambda: personal.decide(r["key"],"open" if r["state"]==state else state))

    def compose(self):
        r = self.current()
        if r:
            if self.draft_key:
                self.detail()
                return
            self.draft_key = r["key"]
            self.draft.setText("Originale")
            self.info.setText("Bozza locale   /   Disponibile in questa sessione")
            self.body.setReadOnly(False)
            self.body.setPlainText(self.drafts.get(self.draft_key,personal.reply(r)))
            self.body.setFocus()
