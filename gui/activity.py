"""Live desktop task history and explicit, local review of external actions."""
from __future__ import annotations

import difflib
import keyword
import re
import time
import threading

from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from PyQt6.QtWidgets import (QComboBox, QDialog, QGraphicsOpacityEffect, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QSplitter, QVBoxLayout, QWidget)

from gui.look import LOOK
from gui.style import mono_font, px_font
from gui.theme import C

STATES = dict(queued="In coda", scheduled="Programmata", running="In esecuzione",
              waiting_quota="In pausa", approval="Da autorizzare", review="Da revisionare",
              applying="Applicazione", done="Completata", failed="Errore", cancelled="Annullata")


def reveal(widget):
    if LOOK.motion <= 0:
        return
    if not hasattr(widget, "_fade"):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(240)
        anim.setStartValue(.35)
        anim.setEndValue(1.)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        widget._fade = anim
    widget._fade.stop()
    widget._fade.start()


class PythonDiff(QSyntaxHighlighter):
    tokens = re.compile(r"""#.*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\w+\b""")

    def __init__(self, editor, color):
        super().__init__(editor.document())
        self.changed = set()
        self.color = QColor(color)
        self.color.setAlpha(45)

    def highlightBlock(self, text):
        changed = self.currentBlock().blockNumber() in self.changed
        fmt = QTextCharFormat()
        if changed:
            fmt.setBackground(self.color)
            self.setFormat(0, len(text), fmt)
        for token in self.tokens.finditer(text):
            word = token.group()
            color = (C.PRI if keyword.iskeyword(word) else C.TEXT_MED if word.startswith("#")
                     else C.AMB if word[0] in "\"'" or word.isnumeric() else C.WHITE)
            fmt.setForeground(QColor(color))
            self.setFormat(token.start(), len(word), fmt)


class Activity(QDialog):
    def __init__(self, engine, parent=None, selected=None):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("JARVIS  /  Attività in background")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(960, 620)
        self.setFont(px_font(13))
        self.setStyleSheet(f"""
            QDialog {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                      stop:0 {C.PANEL}, stop:.6 {C.BG}, stop:1 {C.PANEL}); }}
            QLabel {{ color: {C.WHITE}; }}
            QPlainTextEdit, QListWidget, QLineEdit, QComboBox, QComboBox QAbstractItemView {{
                color: {C.WHITE}; background: rgba(235,245,255,12); border: 1px solid rgba(240,250,255,44);
                selection-background-color: {C.BORDER_A}; border-radius: 14px; padding: 10px; }}
            QComboBox QAbstractItemView {{ background: {C.PANEL}; }}
            QListWidget::item {{ padding: 10px 5px; border-bottom: 1px solid {C.BORDER}; }}
            QListWidget::item:selected {{ background: {C.PRI_GHO}; color: {C.PRI}; }}
            QPushButton {{ color: {C.TEXT}; background: rgba(240,250,255,18); border: 1px solid rgba(240,250,255,48);
                border-radius: 15px; padding: 9px 14px; }}
            QPushButton#primary {{ background: {C.PRI_DIM}; color: {C.BG}; font-weight: bold; }}
            QPushButton:hover, QPushButton#primary:hover {{ background: {C.WHITE}; color: {C.BG}; }}
            QPushButton:disabled {{ color: {C.TEXT_DIM}; }}
            QProgressBar {{ border: 0; background: {C.BORDER}; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {C.PRI}; border-radius: 2px; }}
            QSplitter::handle {{ background: transparent; }}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(14)
        head = QHBoxLayout()
        title = QLabel("Attività in background")
        title.setFont(px_font(23, QFont.Weight.DemiBold))
        head.addWidget(title)
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {C.TEXT_MED}")
        head.addStretch()
        head.addWidget(self.count)
        root.addLayout(head)

        split = QSplitter()
        split.setHandleWidth(14)
        root.addWidget(split, 1)
        self.rows = QListWidget()
        self.rows.setMinimumWidth(210)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        split.addWidget(self.rows)
        body = QWidget()
        split.addWidget(body)
        split.setSizes([265, 640])
        detail = QVBoxLayout(body)
        detail.setContentsMargins(0, 0, 0, 0)
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setFont(px_font(14, QFont.Weight.DemiBold))
        detail.addWidget(self.state)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        detail.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Scrivi un obiettivo qui sotto. Qui vedrai i passaggi e il risultato.")
        detail.addWidget(self.log, 1)
        self.compare = QSplitter()
        detail.addWidget(self.compare, 2)
        self.panes = []
        for label, color in (("PRIMA", C.RED), ("DOPO", C.GREEN)):
            pane = QWidget()
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 0, 0, 0)
            caption = QLabel(label)
            caption.setStyleSheet(f"color: {color}")
            layout.addWidget(caption)
            editor = QPlainTextEdit()
            editor.setFont(mono_font(10))
            editor.setReadOnly(True)
            editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            editor.syntax = PythonDiff(editor, color)
            layout.addWidget(editor)
            self.compare.addWidget(pane)
            self.panes.append(editor)
        self.compare.hide()
        controls = QHBoxLayout()
        detail.addLayout(controls)
        self.reject_btn = QPushButton("Rifiuta")
        self.revise = QPushButton("Modifica richiesta")
        self.accept = QPushButton("Autorizza")
        self.accept.setObjectName("primary")
        self.reject_btn.clicked.connect(lambda: self.decide(False))
        self.accept.clicked.connect(lambda: self.decide(True))
        self.revise.clicked.connect(self.edit)
        for b in (self.reject_btn, self.revise, self.accept):
            controls.addWidget(b)
        controls.addStretch()
        compose = QHBoxLayout()
        root.addLayout(compose)
        self.agent = QComboBox()
        self.agent.addItems(["Auto", "Development", "Audit", "Hermes", "Codex", "General", "Researcher"])
        self.agent.setItemText(1, "Sviluppo")
        self.agent.setItemText(2, "Diagnosi")
        compose.addWidget(self.agent)
        self.goal = QLineEdit()
        self.goal.setPlaceholderText("Obiettivo, URL o miglioramento di JARVIS")
        self.goal.returnPressed.connect(self.submit)
        compose.addWidget(self.goal, 1)
        self.when = QLineEdit()
        self.when.setPlaceholderText("Ora · HH:MM")
        self.when.setToolTip("Lascia vuoto per iniziare subito o indica un orario locale (HH:MM).")
        self.when.setFixedWidth(116)
        self.when.returnPressed.connect(self.submit)
        compose.addWidget(self.when)
        self.start = QPushButton("Aggiungi")
        self.start.setObjectName("primary")
        self.start.clicked.connect(self.submit)
        compose.addWidget(self.start)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.ids, self.labels = [], []
        self.current = self.patch = None
        self.rows.currentRowChanged.connect(self.render)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(600)
        self.refresh(selected)
        reveal(self.rows)

    def refresh(self, selected=None):
        rev = self.engine.store.revision
        if not selected and rev == getattr(self, "_revision", None):
            return
        self._revision = rev
        tasks = self.engine.activity()
        pending = ("approval", "review")
        tasks.sort(key=lambda t: t["status"] not in pending)
        waiting = sum(t["status"] in pending for t in tasks)
        self.count.setText(f"{len(tasks)} attività     /     {waiting} da verificare")
        labels = [f"{STATES.get(t['status'], t['status'])}  ·  {t['agent'].title()}\n{t['title']}" for t in tasks]
        if labels != self.labels or self.ids != [t["id"] for t in tasks]:
            selected = selected or (self.current or {}).get("id")
            self.ids = [t["id"] for t in tasks]
            self.labels = labels
            self.rows.blockSignals(True)
            self.rows.clear()
            self.rows.addItems(labels)
            self.rows.setCurrentRow(self.ids.index(selected) if selected in self.ids else 0)
            self.rows.blockSignals(False)
        self.render(self.rows.currentRow())

    def render(self, row):
        t = (self.engine.get(self.ids[row]) or {}) if 0 <= row < len(self.ids) else {}
        if t == self.current:
            return
        prev = self.current or {}
        self.current = t
        status = t.get("status", "")
        waiting = status in ("approval", "review")
        self.reject_btn.setVisible(waiting or status in ("running", "queued", "scheduled", "waiting_quota"))
        self.reject_btn.setText("Rifiuta" if waiting else "Annulla")
        rollback = bool(status == "done" and t.get("version") and not t.get("restored"))
        self.accept.setVisible(waiting or rollback)
        if rollback:
            self.accept.setEnabled(True)
            self.accept.setText("Ripristina")
        self.revise.setVisible(waiting)
        self.compare.hide()
        self.patch = None
        self.progress.setVisible(bool(t))
        if not t:
            self.state.setText("Nessuna attività")
            return
        demo = t.get("connector") not in (None, "audit") and not t["endpoint"]
        name = ("DEMO  /  " if demo else "") + t["agent"].upper()
        used, budget = t["used"]["rounds"], t["budget"]["rounds"]
        self.state.setText(f"{name}    ·    {STATES.get(status, status)}    ·    {used}/{budget} passaggi")
        self.state.setStyleSheet(f"color: {C.AMB if waiting else C.PRI}")
        self.progress.setRange(0, budget)
        end = budget if status == "done" else min(used, budget)
        if LOOK.motion:
            if not hasattr(self, "_progress_anim"):
                self._progress_anim = QPropertyAnimation(self.progress, b"value", self)
                self._progress_anim.setDuration(330)
                self._progress_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._progress_anim.stop()
            self._progress_anim.setStartValue(max(0, self.progress.value()) if prev.get("id") == t["id"] else 0)
            self._progress_anim.setEndValue(end)
            self._progress_anim.start()
        else:
            self.progress.setValue(end)
        lines = [t["task"], ""]
        for key, label in (("model", "Modello"), ("plan", "Piano"), ("changed", "File"),
                           ("tests", "Test"), ("version", "Versione"), ("test_error", "Tentativo precedente")):
            if t.get(key):
                lines.append(label + " · " + (", ".join(t[key]) if isinstance(t[key], list) else t[key]))
        if status == "scheduled":
            lines.append(time.strftime("Avvio previsto · %d/%m/%Y %H:%M", time.localtime(t["not_before"])))
        if status == "review":
            self.patch = self.engine.preview(t["id"])
            self.accept.setEnabled(bool(self.patch))
            self.accept.setText("Prova su copia" if demo else "Approva e applica")
            if self.patch:
                p = self.patch
                lines.extend([p["name"], p["reason"], "Impatto · " + p["impact"]])
                if "diff" in p:
                    lines.append("Verifica che le interfacce siano preservate. Ogni redesign richiede richiesta e approvazione esplicite.")
                if "diff" in p:
                    rows = p["diff"].splitlines()
                    self.show_diff("\n".join(x for x in rows if not x.startswith("+")),
                                   "\n".join(x for x in rows if not x.startswith("-")))
                else:
                    self.show_diff(p["before"], p["after"])
            else:
                lines.append("Proposta non disponibile.")
        elif status == "approval":
            lines.append(f"Destinazione · {t['endpoint']}")
            lines.append("Il provider riceverà la richiesta, l'indice e parti di codice e documentazione. Possibili costi. Applicazione separata."
                         if t.get("coding") else
                         "Codex riceverà il sorgente di " + t["target"] + ". La scrittura richiede un secondo consenso."
                         if t["target"] else "Autorizzi l'invio della richiesta e le azioni dell'agente, inclusi eventuali costi.")
            self.accept.setText("Autorizza esecuzione")
            self.accept.setEnabled(True)
        else:
            if t["result"] or t["error"]:
                lines.extend([t["result"] or t["error"], ""])
            lines.extend(time.strftime("%H:%M:%S", time.localtime(e["t"])) + "   " + e["text"]
                         for e in reversed(t["events"]))
        self.log.setPlainText("\n".join(lines))
        if prev.get("status") != status or prev.get("id") != t["id"]:
            reveal(self.log)

    def show_diff(self, before, after):
        self.compare.show()
        changes = [set(), set()]
        for op, i, j, k, l in difflib.SequenceMatcher(None, before.splitlines(), after.splitlines()).get_opcodes():
            if op != "equal":
                changes[0].update(range(i, j))
                changes[1].update(range(k, l))
        for editor, text, rows in zip(self.panes, (before, after), changes):
            editor.syntax.changed = rows
            editor.setPlainText(text)
            cursor = editor.textCursor()
            cursor.setPosition(editor.document().findBlockByNumber(min(rows, default=0)).position())
            editor.setTextCursor(cursor)
            editor.centerCursor()

    def submit(self):
        from actions.background_tasks import _when
        try:
            when = self.when.text().strip()
            agent = self.agent.currentText().lower()
            t = self.engine.start(self.goal.text(), agent={"sviluppo":"development", "diagnosi":"audit"}.get(agent, agent),
                                  not_before=_when(when) if when else 0, deliver="panel")
        except Exception as exc:
            QMessageBox.warning(self, "Richiesta non valida", str(exc))
            return
        self.goal.clear()
        self.when.clear()
        self.refresh(t["id"])

    def edit(self):
        self.agent.setCurrentText({"development":"Sviluppo", "audit":"Diagnosi"}.get(
            self.current["agent"], self.current["agent"].title()))
        self.goal.setText(self.current["task"])
        self.goal.setFocus()
        self.decide(False)

    def decide(self, accept):
        try:
            tid = self.current["id"]
            if accept and self.current.get("version") and self.current["status"] in ("review", "done"):
                rollback = self.current["status"] == "done"
                if rollback and QMessageBox.question(self, "Ripristino", "Ripristinare la versione precedente?") != QMessageBox.StandardButton.Yes:
                    return
                if not rollback and QMessageBox.question(
                    self, "Conferma versione",
                    "Hai verificato il confronto e i vincoli sulle interfacce? Applicare la versione "
                    + self.current["version"][:12] + " e conservarne il backup?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No
                ) != QMessageBox.StandardButton.Yes:
                    return
                self.accept.setEnabled(False)
                engine, patch, version = self.engine, self.patch, self.current["version"]
                def work():
                    try:
                        if rollback:
                            engine.rollback(tid, version)
                        else:
                            engine.decide(tid, True, patch)
                    except Exception as exc:
                        engine._event(tid, "error", str(exc))
                threading.Thread(target=work, name="jarvis-install", daemon=True).start()
                return
            if self.current["status"] in ("review", "approval"):
                self.engine.decide(tid, accept, self.patch)
            else:
                self.engine.cancel(tid)
        except Exception as exc:
            QMessageBox.warning(self, "Attività", str(exc))
        self.refresh()
