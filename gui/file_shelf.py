"""Shared file shelf for the desktop dashboard and the notch."""
import time
import threading
from pathlib import Path
from PyQt6.QtCore import QMimeData, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QFileDialog, QListWidget, QListWidgetItem,
                             QLabel, QVBoxLayout, QWidget, QMessageBox)
from core import inputlock, notch
from gui.theme import C


class FileShelf(QWidget):
    updated = pyqtSignal(object, str)

    def __init__(self):
        from gui.island import row
        super().__init__()
        self.busy = False
        self.setAcceptDrops(True)
        box = QVBoxLayout(self)
        box.setContentsMargins(0,4,0,0)
        self.hint = QLabel()
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.hint)
        self.files = QListWidget()
        self.files.setAcceptDrops(False)
        self.files.setStyleSheet(f"QListWidget{{background:transparent;color:{C.TEXT};border:none}}"
                                "QListWidget::item{padding:5px;border-radius:6px}"
                                "QListWidget::item:selected{background:#234562}")
        box.addWidget(self.files,1)
        row(box,[("Aggiungi",self.choose),("Incolla",self.paste),
                 ("Copia",self.copy),("Rimuovi",self.remove)])
        QShortcut(QKeySequence.StandardKey.Paste,self).activated.connect(self.paste)
        QShortcut(QKeySequence.StandardKey.Copy,self).activated.connect(self.copy)
        self.files.itemDoubleClicked.connect(lambda _:self.copy())
        self.files.currentRowChanged.connect(self.preview)
        self.updated.connect(self.loaded)
        self.poll = QTimer(self,interval=2500)
        self.poll.timeout.connect(self.refresh)
        self.snapshot = None
        self.loaded([], "")

    def showEvent(self,event):
        self.refresh()
        self.poll.start()

    def hideEvent(self,event):
        self.poll.stop()

    def key(self):
        item = self.files.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self,action=None):
        if inputlock.held():
            return
        if self.busy:
            if action:
                QTimer.singleShot(60,lambda:self.refresh(action))
            return
        self.busy=True
        def run():
            message=""
            try:
                if action and not inputlock.held():
                    message=action() or ""
                files=notch.items()
            except Exception as exc:
                message=str(exc) if isinstance(exc, ValueError) else "File non disponibile."
                files=None
            try:
                self.updated.emit(files,message)
            except RuntimeError:
                pass
        threading.Thread(target=run,daemon=True).start()

    def loaded(self,files,message):
        self.busy=False
        if inputlock.held():
            files=[]
        if files is not None and files!=self.snapshot:
            self.snapshot=files
            key=self.key()
            self.files.clear()
            for item in files:
                label=QListWidgetItem(f"{item['name']}   ·   {(item['size']+1023)//1024} KB")
                label.setData(Qt.ItemDataRole.UserRole,item["id"])
                label.setToolTip(item["name"])
                self.files.addItem(label)
                if item["id"]==key:
                    self.files.setCurrentItem(label)
            if self.files.currentRow()<0 and files:
                self.files.setCurrentRow(0)
        if message or not self.hint.text():
            self.hint.setText(message or "Trascina file o incolla testo · max 8 MB per file")

    def preview(self):
        key=self.key()
        if not key or inputlock.held():
            return
        try:
            path=notch.locate(key)
            if path.suffix.casefold()==".txt":
                with path.open("rb") as stream:
                    line=" ".join(stream.read(512).decode("utf8",errors="replace").split())
            else:
                line=path.name
            self.hint.setText(self.hint.fontMetrics().elidedText(
                line,Qt.TextElideMode.ElideRight,max(180,self.width()-10)))
        except OSError:
            self.hint.setText("File non disponibile.")

    def choose(self):
        paths=QFileDialog.getOpenFileNames(self,"Aggiungi al notch")[0]
        if paths:
            self.store(paths,"")

    def store(self,paths,text):
        if inputlock.held():
            return
        def save():
            if paths:
                for source in map(Path,paths):
                    if not source.is_file():
                        raise ValueError("Scegli singoli file.")
                    with source.open("rb") as stream:
                        notch.put(source.name,stream.read(notch.MAX_SIZE+1))
            elif text.strip():
                notch.put(time.strftime("Appunti %d-%m %H-%M-%S.txt"),text.encode("utf8"))
            else:
                return "Copia un file o del testo prima di incollare."
            return "Salvato nel notch · disponibile nella dashboard PC"
        self.refresh(save)

    def paste(self):
        self.accept_mime(QApplication.clipboard().mimeData())

    def accept_mime(self,mime):
        if mime:
            self.store([u.toLocalFile() for u in mime.urls() if u.isLocalFile()],mime.text())

    def dragEnterEvent(self,event):
        if not inputlock.held() and (event.mimeData().hasUrls() or event.mimeData().hasText()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self,event):
        if not inputlock.held():
            self.accept_mime(event.mimeData())
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def copy(self):
        key=self.key()
        if not key or inputlock.held():
            return
        try:
            path=notch.locate(key)
            mime=QMimeData()
            if path.suffix.lower()==".txt":
                mime.setText(notch.read(key).decode("utf8",errors="replace"))
            else:
                mime.setUrls([QUrl.fromLocalFile(str(path))])
            QApplication.clipboard().setMimeData(mime)
            self.hint.setText("Copiato negli appunti")
        except (OSError,ValueError):
            self.hint.setText("Copia non disponibile.")

    def remove(self):
        key=self.key()
        if key and QMessageBox.question(self,"Notch","Rimuovere questa copia dal notch?")==QMessageBox.StandardButton.Yes:
            self.refresh(lambda:notch.delete(key) or "Copia rimossa.")
