"""Opt-in local voice profile enrollment."""
import threading
import time
from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QLineEdit, QComboBox, QProgressBar, QMessageBox, QHBoxLayout
from core import inputlock, speakers
from gui.sheets import Sheet, button, label
from gui.theme import C

LINES = ("Oggi inizio la giornata con un nuovo progetto.",
         "Jarvis, ricordami la riunione di domani mattina.",
         "Quando torno a casa mi piace leggere un bel libro.")


class Speakers(Sheet):
    ready=pyqtSignal(object)

    def __init__(self, parent):
        super().__init__(parent,"Profili vocali","phone",480)
        self.box.setSpacing(9)
        self.samples=[]
        self.owner=object()
        self.test_mode=None
        self.name=QLineEdit()
        self.name.setPlaceholderText("Nome della persona")
        self.name.setMaxLength(32)
        self.name.setFixedHeight(40)
        self.hint=label("Registra tre frasi col microfono attivo. Salvo solo il profilo protetto su questo PC. "
                        "Il nome è indicativo e non sblocca funzioni.",14,C.TEXT)
        self.hint.setWordWrap(True)
        self.progress=QProgressBar()
        self.progress.setRange(0,100)
        self.progress.setFixedHeight(12)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet(f"QProgressBar{{background:{C.PANEL2}}}QProgressBar::chunk{{background:{C.PRI}}}")
        self.action=button("Inizia riconoscimento vocale","primary")
        self.action.clicked.connect(self.start)
        from core.startup_clap import intro_mode
        self.clap_mode=QComboBox()
        self.clap_mode.addItem("Due battiti · normale","normal")
        self.clap_mode.addItem("Due battiti · sensibilità alta","sensitive")
        self.clap_mode.addItem("Avvio con battiti disattivato","off")
        self.clap_mode.setCurrentIndex(self.clap_mode.findData(intro_mode()))
        self.clap_apply=button("Salva e riarma")
        self.clap_apply.clicked.connect(self.configure_clap)
        self.clap=button("Prova due battiti e “Wake up, Daddy’s home”")
        self.stop=button("Prova “Stop”")
        self.verify=button("Prova il riconoscimento della voce")
        self.verify.clicked.connect(lambda:self.test_command("voice"))
        self.clap.clicked.connect(lambda:self.test_command("clap"))
        self.stop.clicked.connect(lambda:self.test_command("stop"))
        self.saved=QComboBox()
        self.saved.setStyleSheet(f"color:{C.TEXT};background:{C.PANEL2};padding:6px")
        self.clap_mode.setStyleSheet(self.saved.styleSheet())
        self.remove=button("Elimina profilo selezionato")
        self.remove.clicked.connect(self.delete)
        for widget in (self.name,self.hint,self.progress,self.action):
            self.box.addWidget(widget)
        row=QHBoxLayout()
        row.addWidget(self.clap_mode,1)
        row.addWidget(self.clap_apply)
        self.box.addLayout(row)
        for widget in (self.clap,self.stop,self.verify,self.saved,self.remove):
            self.box.addWidget(widget)
        self.clock=QTimer(self,interval=80)
        self.clock.timeout.connect(self.tick)
        self.idle=QTimer(self, singleShot=True, interval=60000)
        self.idle.timeout.connect(self.reject)
        self.ready.connect(self.process)
        self.finished.connect(self.cleanup)
        self.reload()

    def configure_clap(self):
        mode=self.clap_mode.currentData()
        try:
            if not self.parent().on_intro_config(mode):
                self.hint.setText("Sblocca Jarvis e riprova.")
                return
        except Exception:
            self.hint.setText("Configurazione non salvata. Verifica che JARVIS sia avviato.")
            return
        self.hint.setText("Avvio con battiti disattivato." if mode=="off" else
            "Avvio riarmato. Chiudi la finestra, batti due volte le mani e di’ “Wake up, Daddy’s home”. "
            "L’avvio apre browser, Discord e Spotify una volta.")
        self.adjustSize()

    def reload(self):
        self.saved.clear()
        try:
            self.saved.addItems(sorted(speakers.profiles()))
        except Exception:
            self.hint.setText("Profili locali non leggibili. Controlla l’account Windows.")
            self.action.setEnabled(False)
        self.saved.setVisible(bool(self.saved.count()))
        self.verify.setVisible(bool(self.saved.count()))
        self.remove.setVisible(bool(self.saved.count()))

    def cleanup(self,*_):
        self.clock.stop()
        self.idle.stop()
        speakers.capture.end(self.owner)
        self.samples.clear()
        self.test_mode=None

    def delete(self):
        name=self.saved.currentText()
        if name and QMessageBox.question(self,"Profili vocali","Eliminare il profilo di "+name+"?")==QMessageBox.StandardButton.Yes:
            try:
                speakers.save(name)
                self.parent()._speaker_sig.emit("")
                self.reload()
            except Exception as exc:
                self.hint.setText(str(exc))

    def prompt(self,error=""):
        self.progress.setValue(0)
        self.hint.setText(error+"Conversazione in pausa. Premi Registra e leggi la frase. "
                          "Se non inizi entro un minuto, chiudo la procedura e torno in ascolto.\n\n«"
                          +LINES[len(self.samples)]+"»")
        self.idle.start()
        self.action.setText(f"Registra {len(self.samples)+1} di 3 · 4 secondi")
        self.action.setEnabled(True)
        self.adjustSize()

    def test_command(self,mode):
        if mode=="clap" and self.clap_mode.currentData()=="off":
            self.hint.setText("Per la prova scegli sensibilità normale o alta.")
            return
        if inputlock.held() or self.parent()._muted:
            self.hint.setText("Sblocca Jarvis e attiva il microfono del PC.")
            return
        self.test_mode=mode
        speakers.capture.begin(self.owner)
        self.hint.setText({"clap":"Batti due volte le mani a mezzo secondo di distanza, poi di’ “Wake up, Daddy’s home”. Hai 7 secondi.",
                           "stop":"Di’ “Stop” una volta, poi resta in silenzio. Hai 3 secondi.",
                           "voice":"Di’ «Jarvis, riconosci la mia voce?» a volume normale. Hai 4 secondi."}[mode])
        self.record({"clap":7,"stop":3,"voice":4}[mode])

    def start(self):
        if not self.name.text().strip():
            self.name.setFocus()
            return
        if inputlock.held() or self.parent()._muted:
            self.hint.setText("Sblocca Jarvis e attiva il microfono del PC.")
            return
        if speakers.capture.session is not self.owner:
            name=" ".join(self.name.text().split())
            if name in speakers.profiles() and QMessageBox.question(self,"Profili vocali","Aggiornare il profilo esistente?")!=QMessageBox.StandardButton.Yes:
                return
            self.name.setEnabled(False)
            self.remove.setEnabled(False)
            self.clap.setEnabled(False)
            self.clap_mode.setEnabled(False)
            self.clap_apply.setEnabled(False)
            self.stop.setEnabled(False)
            self.verify.setEnabled(False)
            speakers.capture.begin(self.owner)
            self.prompt()
            return
        self.record(4)

    def record(self,seconds):
        self.idle.stop()
        for widget in (self.name,self.action,self.clap,self.clap_mode,self.clap_apply,self.stop,self.verify,self.remove):
            widget.setEnabled(False)
        self.action.setText("In ascolto…")
        self.start_time=time.monotonic()
        self.seconds=seconds
        speakers.capture.limit=seconds*32000
        speakers.capture.recording=bytearray()
        self.clock.start()

    def tick(self):
        buf=speakers.capture.recording
        if buf is None or inputlock.held() or self.parent()._muted:
            self.reject()
            return
        limit=speakers.capture.limit
        self.progress.setValue(min(100,len(buf)*100//limit))
        if len(buf)<limit and time.monotonic()-self.start_time<self.seconds+2:
            return
        self.clock.stop()
        speakers.capture.recording=None
        if len(buf)<limit:
            self.process("Controlla il microfono, la connessione vocale e la modalità premi per parlare.")
            return
        self.action.setText("Analizzo la voce…")
        self.idle.start()
        mode=self.test_mode
        sensitivity=self.clap_mode.currentData()
        def work():
            try:
                if mode=="voice":
                    _,result=speakers.match_voice(bytes(buf))
                elif mode=="clap":
                    import numpy as np
                    from core.startup_clap import check_gesture
                    result=check_gesture(np.frombuffer(buf,np.int16),sensitivity)
                elif mode=="stop":
                    from core.startup_clap import matches_phrase
                    result="Stop riconosciuto." if matches_phrase(bytes(buf),stop=True) else "Stop non riconosciuto. Riprova."
                else:
                    result=speakers.embedding(bytes(buf))
            except ValueError as exc:
                result=str(exc)
            except Exception:
                result=("Controlla il riconoscimento vocale inglese di Windows." if mode in ("clap","stop")
                        else "Controlla il modello vocale e onnxruntime.")
            try:
                self.ready.emit(result)
            except RuntimeError:
                pass
        threading.Thread(target=work,daemon=True).start()

    def process(self,result):
        if speakers.capture.session is not self.owner:
            return
        if self.test_mode:
            self.finish(result)
            return
        if isinstance(result,str):
            self.prompt(result+" ")
            return
        self.samples.append(result)
        if len(self.samples)<3:
            return self.prompt()
        try:
            speakers.save(self.name.text(),self.samples)
        except Exception as exc:
            self.samples.clear()
            self.prompt(str(exc)+" ")
            return
        self.name.clear()
        self.finish("Profilo salvato. Parla per qualche secondo e controlla il nome nella barra in basso.")

    def finish(self,message):
        self.cleanup()
        self.action.setText("Inizia riconoscimento vocale")
        for w in (self.name,self.remove,self.action,self.clap,self.clap_mode,self.clap_apply,self.stop,self.verify):
            w.setEnabled(True)
        self.hint.setText(message)
        self.reload()
        self.adjustSize()
