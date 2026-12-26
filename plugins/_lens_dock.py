"""Icona fluttuante cliccabile, chat in stile JARVIS e icona nell'area di notifica."""
import math, threading, time
from PyQt6.QtCore import Qt, QTimer, QPointF, QRect
from gui.style import px_font
from gui.theme import C
from PyQt6.QtGui import QFont, QPen, QColor, QAction, QCursor, QIcon, QPainter, QPixmap, QGuiApplication
from PyQt6.QtWidgets import QTextBrowser, QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget
from plugins import _lens_holo as holo

FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
         Qt.WindowType.NoDropShadowWindowHint)

def theme():
    """Colori e font dell'interfaccia di JARVIS, con ripiego se non ci sono."""
    try:
        from gui.style import load_fonts
        load_fonts()
    except Exception:
        pass
    try:
        from gui.theme import C
        return C.PRI, C.BG
    except Exception:
        return "#5ee7ff", "#060b18"

def jarvis():
    for w in QApplication.topLevelWidgets():
        if getattr(w, "on_text_command", None):
            return w
    return None


class IslandSurface(QFrame):
    def paintEvent(self, _):
        from PyQt6.QtGui import QPainterPath
        from gui.style import with_alpha
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(),self.height()
        s = min(16., h*.32)
        r = min(32.,h*.46)
        path = QPainterPath(QPointF(0,0))
        path.lineTo(w,0)
        path.quadTo(w-s,0,w-s,s)
        path.lineTo(w-s,h-r-1)
        path.quadTo(w-s,h-1,w-s-r,h-1)
        path.lineTo(s+r,h-1)
        path.quadTo(s,h-1,s,h-1-r)
        path.lineTo(s,s)
        path.quadTo(s,0,0,0)
        p.fillPath(path,QColor("#030304"))
        p.setPen(QPen(QColor(255,255,255,26),1))
        p.drawPath(path)
        p.end()


class NotchTab(QPushButton):
    status = ""
    talking = False
    expanded = False
    phase = 0.
    energy = 0.

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.setDown(False)
            self.window().minimize_notch()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self,event):
        self.window().contextMenuEvent(event)

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF
        from gui.style import with_alpha
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        if w<110:
            p.setPen(QPen(QColor(C.PRI),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(w/2-13,8),QPointF(w/2+13,8))
            p.end()
            return
        from gui.studio import ink, logo, date_line
        from gui.metrics import _metrics
        from gui.notch import icon
        win=self.window()
        large=w>530 and self.expanded
        snap=_metrics.snapshot()
        if large:
            logo(p,44,26,26)
            title=win.pages.tabs[win.pages.currentIndex()].title
            ink(p,65,26,96,title,16,bold=True)
            line=75+p.fontMetrics().horizontalAdvance(title)
            p.fillRect(line,15,1,22,QColor("#424244"))
            ink(p,line+15,26,w*.5-line-60,date_line(),14,"#aaaab0")
            battery=snap.get("battery")
            if battery is not None:
                ink(p,w-258,26,56,f"{battery.percent:.0f}%",12,align=Qt.AlignmentFlag.AlignRight)
                p.setPen(QPen(QColor("#85858a"),1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(w-195,20,22,12),3,3)
                p.fillRect(QRectF(w-193,22,18*battery.percent/100,8),QColor("#51cc7d" if battery.power_plugged else "#efefef"))
                p.fillRect(w-171,24,2,4,QColor("#85858a"))
            else:
                ink(p,w-246,26,76,time.strftime("%H:%M"),13,align=Qt.AlignmentFlag.AlignRight)
            p.fillRect(w-157,15,1,22,QColor("#424244"))
        elif not self.expanded and win.telemetry and w>420 and not self.status and not self.talking and not win.notice:
            for i,(name,key) in enumerate((("CPU","cpu"),("GPU","gpu"),("RAM","mem"))):
                x=26+i*74
                ink(p,x,20,32,name,10,"#a4a4a9")
                val=snap.get(key,-1)
                ink(p,x+29,20,41,f"{val:.0f}%" if val>=0 else "–",11,bold=True)
            for i,(key,symbol) in enumerate((("download","down"),("upload","upload"))):
                x=248+i*92
                icon(p,symbol,x,20,13)
                ink(p,x+10,20,79,f'{snap.get(key,0):.1f} MB/s',10)
            ink(p,430,20,52,time.strftime("%H:%M"),11,bold=True)
            p.end()
            return
        elif w>=142:
            if win.notice and not self.status and not self.talking:
                icon(p,"copy",34,20,17,"#f7f7fa")
                ink(p,50,20,w-68,win.notice,12)
                p.end()
                return
            p.save()
            p.translate(34,20)
            p.scale(.31,.31)
            holo.orb(p,0,0,self.phase,self.energy,QColor(C.PRI))
            p.restore()
            ink(p,51,20,w-105,self.status or ("In voce" if self.talking else "Jarvis"),12,bold=True)
        if large and self.status:
            ink(p,w/2-50,26,100,self.status,13,C.AMB,True,Qt.AlignmentFlag.AlignCenter)
            p.end()
            return
        y=26 if large else 20
        count=21 if large else 7
        for i in range(count):
            frac=i/(count-1)
            x=(w/2 if large else w-38)+(i-(count-1)/2)*4
            height=1.1+(3+6*self.energy)*(.5+.5*math.sin(self.phase*4-i*.93))*math.sin(math.pi*frac)
            p.setPen(QPen(with_alpha(C.AMB if self.status else C.WHITE,.48+.5*math.sin(math.pi*frac)),2.2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x,y-height),QPointF(x,y+height))
        p.end()


class Chat(QWidget):
    def __init__(self, ask, draw, guide):
        super().__init__(None, FLAGS)
        self.ask, self.draw = ask, draw
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.card = IslandSurface(self)
        self.card.setObjectName("island")
        self.tab = NotchTab(self.card)
        self.tab.setAccessibleName("Apri o chiudi JARVIS")
        self.tab.setObjectName("tab")
        self.tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab.clicked.connect(self.toggle_notch)
        self.tab.setToolTip("Clic per aprire · doppio clic o tasto destro per nascondere")
        self.minimized=False
        self.telemetry=False
        self.notice=""
        self.copy_timer=QTimer(self,interval=1800,singleShot=True)
        self.copy_timer.timeout.connect(self.clear_notice)
        QApplication.clipboard().dataChanged.connect(self.clip_notice)
        self.setAcceptDrops(True)
        self.body = QWidget(self.card)
        self.body.hide()
        self.expanded = False
        v = QVBoxLayout(self.body)
        v.setContentsMargins(27, 1, 27, 11)
        v.setSpacing(9)
        from gui.island import Island, row as actions
        chat = QWidget()
        self.pages = Island(v, chat)
        self.connected = None
        v = QVBoxLayout(chat)
        v.setContentsMargins(0, 2, 0, 0)
        self.request = QLabel()
        self.request.setTextFormat(Qt.TextFormat.PlainText)
        self.request.setWordWrap(True)
        self.request.setMaximumHeight(58)
        self.request.hide()
        v.addWidget(self.request)
        self.confirm_btns = actions(v, [("Rivedi richiesta", lambda: self.quick("_show_request")),
                                        ("Rifiuta", lambda: self.quick("_reject_request"))])
        for btn in self.confirm_btns:
            btn.hide()
        self.answer = QTextBrowser()
        self.answer.setOpenLinks(False)
        self.answer.setFont(px_font(15))
        self.answer.setFrameShape(QFrame.Shape.NoFrame)
        self.previous_text = ""
        self.question = ""
        self.showing_lens = False
        self.conversation("Come posso aiutarti?", "Scrivi qui o scegli una funzione della lente.")
        v.addWidget(self.answer, 1)
        composer = QHBoxLayout()
        composer.setSpacing(7)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Chiedi a Jarvis…")
        self.edit.returnPressed.connect(self.send)
        composer.addWidget(self.edit,1)
        from gui.glass import Button
        self.footer = []
        for kind,name,handler in (("mic","Microfono",lambda:self.quick("_toggle_mute")),
                                  ("stop","Interrompi",lambda:self.quick("_do_interrupt")),
                                  ("up","Invia",self.send)):
            b = Button(kind,solid=kind=="up")
            b.setAccessibleName(name)
            b.setToolTip(name)
            b.clicked.connect(handler)
            composer.addWidget(b)
            self.footer.append(b)
        v.addLayout(composer)
        shortcuts = actions(v,[("Guarda",lambda:self.use(self.ask)),("Disegna",lambda:self.use(self.draw)),
                               ("Guidami",lambda:self.use(guide)),("Attività",lambda:self.quick("_open_activity")),
                               ("Report 3D",lambda:self.visit("report")),("Agente",lambda:self.visit("agent")),
                               ("Remote",lambda:self.quick("_open_remote"))])
        for b in shortcuts:
            b.setProperty("secondary",True)
        from gui.studio import Key
        self.telemetry=self.pages.prefs.value("metrics",False,bool)
        self.tools=[
            Key("edit","Nota rapida",lambda:self.pages.select(2)),
            Key("network","Mostra metriche a notch chiuso",self.set_telemetry,check=True),
            Key("settings","Impostazioni di Jarvis",lambda:self.visit("settings")),
            Key("close","Chiudi notch",lambda:self.expand(False))]
        self.tools[1].setChecked(self.telemetry)
        for key in self.tools:
            key.setParent(self.tab)
            key.hide()
        self.pages.currentChanged.connect(self.focus_chat)
        self.pages.calls.incoming.connect(self.open_call)
        self.setFont(px_font(14))
        self.setStyleSheet(f"""
            QLabel,QCheckBox {{color:{C.TEXT}; font-size:14px}}
            QPlainTextEdit, QTextBrowser, QSpinBox {{color:{C.TEXT}; background:transparent; border:none; padding:4px}}
            QComboBox {{background:{C.PANEL2}; color:{C.WHITE}; border:0; border-radius:8px; padding:4px}}
            QLineEdit {{color:{C.WHITE};background:rgba(255,255,255,13);border:1px solid rgba(255,255,255,24);
                border-radius:20px; padding:10px 15px; font-size:15px; min-height:18px}}
            QLineEdit:focus {{border-color:{C.BORDER_B}}}
            QPushButton {{color:{C.TEXT};background:#19191b;border:1px solid #252528;
                border-radius:10px; padding:7px; font-size:13px}}
            QPushButton#answer {{color:#8ef7c3;background:rgba(38,194,115,40);border:1px solid rgba(38,194,115,62)}}
            QPushButton#decline {{color:#ffa0a7;background:rgba(221,47,82,40);border:1px solid rgba(221,47,82,64)}}
            QPushButton#delegate {{color:#031829;background:#98e6ff;border:0}}
            QPushButton[section="true"], QPushButton[secondary="true"] {{
                font-size:13px; padding:6px 2px; background:transparent; color:#a0a9ba; border:none }}
            QPushButton[section="true"] {{border-radius:13px; background:rgba(255,255,255,4)}}
            QPushButton[section="true"]:checked {{background:rgba(208,234,255,29);color:{C.WHITE}}}
            QPushButton[secondary="true"] {{font-size:12px; color:#ceced2}}
            QPushButton:hover {{color:{C.WHITE}; background:#2b2b30}}
            QPushButton:disabled {{color:{C.TEXT_DIM}}}
            QPushButton:pressed {{background:#39393c}}
            #tab {{background:transparent;border:0;padding:0}}
        """)
        self.slide = QTimer(self)
        self.slide.setInterval(15)
        self.slide.timeout.connect(self.animate)
        self.setGeometry(self.bounds(False))

    def clip_notice(self):
        from core import inputlock
        if inputlock.held() or self.expanded or self.minimized or not self.isVisible():
            return
        mime=QApplication.clipboard().mimeData()
        if mime and (mime.hasImage() or mime.hasText() or mime.hasUrls()):
            self.notice="Immagine" if mime.hasImage() else "File copiato" if mime.hasUrls() else "Copiato"
            self.copy_timer.start()
            self.tab.update()

    def clear_notice(self):
        self.notice=""
        self.tab.update()

    def set_telemetry(self,enabled):
        self.telemetry=enabled
        self.tools[1].setChecked(enabled)
        self.pages.prefs.setValue("metrics",enabled)
        if not self.expanded:
            self.expand(False)

    def focus_chat(self,index):
        self.tab.update()
        if index==0 and self.expanded and self.isActiveWindow():
            self.edit.setFocus()

    def bounds(self, expanded):
        g = QGuiApplication.primaryScreen().availableGeometry()
        if self.minimized:
            return QRect(g.center().x()-34,g.top(),68,17)
        compact=502 if self.telemetry and g.width()>=520 else 156
        width = min(g.width() - 12, 714 if expanded else compact)
        return QRect(g.center().x() - width // 2, g.top(), width, min(349, g.height()) if expanded else 40)

    def resizeEvent(self, event):
        self.card.setGeometry(self.rect())
        self.tab.setGeometry(0,0,self.width(),52 if self.expanded else 40)
        for i,key in enumerate(self.tools):
            key.move(self.width()-154+i*33,8)
            key.setVisible(self.expanded and self.width()>530)
        bounds=self.bounds(True)
        self.body.setGeometry((self.width()-bounds.width())//2,52,bounds.width(),bounds.height()-52)

    def animate(self):
        from gui.look import LOOK
        fraction = min(1., (time.monotonic() - self.started) / (.42 if self.expanded else .24)) if LOOK.motion else 1.
        k = (1-math.exp(-7*fraction)*(math.cos(5*fraction)+1.4*math.sin(5*fraction))) if self.expanded and fraction < 1 and LOOK.motion==1 else 1-(1-fraction)**4*(1+4*fraction)
        if self.expanded and fraction>=.52:
            if self.body.isHidden():
                self.body.show()
                if LOOK.motion:
                    self.pages.fade.stop()
                    self.pages.fade.start()
        self.setGeometry(QRect(*(round(a + k*(b-a)) for a, b in zip(self.origin, self.target))))
        if fraction >= 1:
            self.slide.stop()
            if self.expanded and self.pages.currentIndex()==0 and self.isActiveWindow():
                self.edit.setFocus()

    def contextMenuEvent(self,event):
        menu=QMenu(self)
        menu.setStyleSheet("QMenu{background:#0b1524;color:white;padding:7px} QMenu::item:selected{background:#234562}")
        if self.minimized:
            menu.addAction("Riapri",lambda:self.expand(True))
        else:
            menu.addAction("Nascondi",self.minimize_notch)
            toggle=menu.addAction("Metriche compatte")
            toggle.setCheckable(True)
            toggle.setChecked(self.telemetry)
            toggle.toggled.connect(self.set_telemetry)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def toggle_notch(self):
        if not self.expanded and self.tab.status=="Avviso":
            self.pages.select(1)
        self.expand(not self.expanded)

    def minimize_notch(self):
        self.minimized=True
        self.tab.setToolTip("Clic per riaprire il notch")
        self.expand(False)

    def dragEnterEvent(self,event):
        self.pages.shelf.dragEnterEvent(event)
        if event.isAccepted():
            self.pages.select(6)
            self.expand(True,focus=False)

    def dropEvent(self,event):
        self.pages.shelf.dropEvent(event)

    def expand(self, expanded, *, focus=True):
        from core import inputlock
        if expanded and inputlock.held():
            return
        if expanded:
            self.minimized=False
            self.tab.setToolTip("Doppio clic o tasto destro per nascondere")
        self.tab.expanded = self.expanded = expanded
        if not expanded:
            self.body.hide()
        self.started = time.monotonic()
        self.origin = self.geometry().getRect()
        self.target = self.bounds(expanded).getRect()
        self.slide.start()
        self.tab.update()
        from gui.look import LOOK
        if not LOOK.motion:
            self.animate()
        if expanded and focus:
            self.raise_()
            self.activateWindow()
            if self.pages.currentIndex() == 0:
                self.edit.setFocus()

    def open_call(self):
        if getattr(self,"restore_allowed",lambda:True)():
            self.show()
            self.pages.select(5)
            self.expand(True,focus=False)

    def conversation(self, title, body):
        import html
        title = html.escape(title).replace("\n","<br>")
        body = html.escape(body).replace("\n","<br>")
        self.answer.setHtml(
            f'<div style="font-size:17px;font-weight:600;color:#f4f8ff">{title}</div>'
            f'<p style="font-size:15px;line-height:125%;color:#b7b7bb">{body}</p>')

    def visit(self, key):
        from core import inputlock
        win = self.pages.win or jarvis()
        if inputlock.held():
            return
        if key=="new":
            self.pages.select(6)
            self.pages.shelf.choose()
            return
        if not hasattr(win, "_workspace"):
            return
        self.expand(False)
        if win.isMinimized():
            win.showNormal()
        win.show()
        if key=="settings":
            win._drawer_btn.setChecked(True)
        elif key=="remote":
            win._open_remote()
        elif key=="agenda":
            win.highlights.layout().itemAt(0).widget().open()
        else:
            win._workspace(key)
            if key == "day":
                win._system_btn.setChecked(True)
        win.raise_()
        win.activateWindow()

    def quick(self, action):
        win = jarvis()
        if win:
            if action == "_show_request":
                win.showFullScreen()
                win.raise_()
                win.activateWindow()
                self.expand(False)
            elif action == "_reject_request":
                if win._confirm_overlay:
                    win._on_confirm_answered(False)
            else:
                getattr(win, action)()

    def refresh(self, win, talking):
        from core import inputlock
        if inputlock.held():
            if self.expanded:
                self.expand(False)
            self.setEnabled(False)
            return
        self.setEnabled(True)
        if win and self.connected is not win:
            self.connected = win
            win._log._sig.connect(self.pages.notify)
            self.pages.calls.start()
        request = getattr(win, "_request_text", "")
        countdown = self.pages.tick(win)
        self.tab.status = ("Chiamata" if self.expanded else "Chiam.") if self.pages.calls.call else ("Richiesta" if self.expanded else "Verifica") if request else countdown or ("Avviso" if self.pages.tabs[1].text()!="Avvisi" else "")
        self.tab.update()
        if request != self.request.text():
            self.request.setText(request)
            self.request.setToolTip(request)
            self.request.setVisible(bool(request))
            for btn in self.confirm_btns:
                btn.setVisible(bool(request))
            self.answer.setVisible(not request)
            if request and not self.pages.calls.call:
                self.pages.select(0)
        muted = getattr(win,"_muted",False)
        self.footer[0].setToolTip("Riattiva microfono" if muted else "Silenzia microfono")
        self.footer[0].set_look("mic_off" if muted else "mic",self.footer[0].toolTip(),"")
        if not self.previous_text and not self.showing_lens:
            status = getattr(getattr(win, "hud", None), "state", "Avvio")
            from gui.orbit import _LABELS
            if getattr(self,"prompt_status",None)!=status:
                self.prompt_status=status
                self.conversation(self.question or "Come posso aiutarti?", _LABELS.get(status,status))
        if self.tab.talking != talking or talking:
            self.tab.talking = talking
            self.tab.update()
        if self.expanded and not self.showing_lens:
            caption = getattr(win, "_caption", None)
            text = caption.text() if caption else ""
            if text and text != self.previous_text:
                self.previous_text = text
                self.conversation(self.question or "Jarvis",text)
                bar = self.answer.verticalScrollBar()
                bar.setValue(bar.maximum())

    def show_lens(self, question, answer):
        self.pages.select(0)
        self.showing_lens = True
        self.conversation(question,answer)
        self.answer.verticalScrollBar().setValue(0)

    def use(self, fn):
        from core import inputlock
        if inputlock.held():
            return
        t = self.edit.text().strip()
        if t:
            self.edit.clear()
            self.showing_lens = fn is self.ask
            if self.showing_lens:
                self.show_lens(t, "Analizzo lo schermo…")
            elif fn == getattr(jarvis(), "on_text_command", None):
                self.question = t
                self.previous_text = " "
                self.conversation(t,"Sto pensando…")
            else:
                self.expand(False)
                # The foreground accessibility tree must belong to the target
                # application. Hiding this tool window releases keyboard focus.
                self.hide()
                QTimer.singleShot(280, self.restore_tab)
            threading.Thread(target=fn, args=(t,), daemon=True).start()

    def restore_tab(self):
        if getattr(self, "restore_allowed", lambda: True)():
            self.show()

    def send(self):
        win, t = jarvis(), self.edit.text().strip()
        if not win:
            return self.use(self.ask)
        if t:
            log = getattr(win, "_log", None)
            if log:
                log.append_log(f"You: {t}")
            self.use(win.on_text_command)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.expand(False)

class Orb(QWidget):
    SIZE = 80

    def __init__(self, ask, draw, quit_lens, guide=None):
        super().__init__(None, FLAGS | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        from PyQt6.QtGui import QColor
        holo.CYAN = QColor(theme()[0])
        self.resize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.level, self.voice, self.speak_until = 0.0, False, 0.0
        self._phase = self._hover = 0.
        self._last_frame = time.monotonic()
        try:
            from memory.config_manager import get_plugin_setting
            value = get_plugin_setting("screen_lens", "follow_cursor", False)
            follow = value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "on", "yes")
        except Exception:
            follow = False
        self.follow, self.press, self.dragged = follow, None, False
        self.destination = self.home = None
        self.chat = Chat(ask, draw, guide or ask)
        self.notch = True
        self.chat.restore_allowed = lambda: self.isVisible() and self.notch
        self._refresh_at = 0.
        self._window = None
        self.setToolTip("Clic per il notch · Tasto destro per i comandi · Trascina per spostare")
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - self.SIZE - 20, g.bottom() - self.SIZE - 20)
        pm = QPixmap(96, 96); pm.fill(Qt.GlobalColor.transparent)
        q = QPainter(pm); q.setRenderHint(QPainter.RenderHint.Antialiasing)
        holo.orb(q, 48, 48, 0, 0, holo.CYAN); q.end()
        self.tray = QSystemTrayIcon(QIcon(pm), self)
        self.tray.setToolTip("JARVIS: clic per mostrare o nascondere")
        menu = QMenu()
        fol = QAction("Segui il mouse", menu, checkable=True); fol.setChecked(follow)
        def set_follow(value):
            self.follow = value
            try:
                from memory.config_manager import save_plugin_config
                save_plugin_config("screen_lens", {"follow_cursor": bool(value)})
            except Exception:
                pass
        fol.toggled.connect(set_follow)
        island = QAction("Mostra notch", menu, checkable=True)
        island.setChecked(self.notch)
        def set_notch(value):
            self.notch = value
            self.chat.setVisible(value and self.isVisible())
        island.toggled.connect(set_notch)
        from PyQt6.QtWidgets import QGridLayout, QWidgetAction
        from gui.glass import Button
        self.island = island
        menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setFont(px_font(13))
        menu.setStyleSheet("""
            QMenu { background:#080d15; color:#d5dfef; border:1px solid #293446;
                    border-radius:20px; padding:10px }
            QMenu::item { padding:8px 26px; border-radius:11px }
            QMenu::item:selected { background:#182536; color:#f6fbff }
            QMenu::separator { background:#263142; height:1px; margin:6px 10px }
        """)
        card = QWidget()
        grid = QGridLayout(card)
        grid.setContentsMargins(4,4,4,8)
        grid.setSpacing(6)
        for i,(icon,name) in enumerate((("chat","Chat"),("sound","Avvisi"),("plus","Note"),
                                       ("history","Timer"),("wave","Spotify"),("mic","Chiamate"),
                                       ("plus","File"),("chip","Oggi"))):
            key = Button(icon,name,width=115,height=36)
            def select(_,page=i):
                menu.close()
                self.open_page(page)
            key.clicked.connect(select)
            grid.addWidget(key,i//2,i%2)
        shortcut = QWidgetAction(menu)
        shortcut.setDefaultWidget(card)
        menu.addAction(shortcut)
        menu.addSeparator()
        menu.addAction(island)
        menu.addAction(fol)
        menu.addAction("Mostra o nascondi sfera", self.toggle)
        menu.addAction("Spegni la lente", quit_lens)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: r == QSystemTrayIcon.ActivationReason.Trigger and self.toggle())
        self.tray.show()
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(16)

    def toggle(self):
        self.set_visible(not self.isVisible())

    def set_visible(self, on):
        self.setVisible(on)
        self.chat.setVisible(on and self.notch)
        if not on:
            self.chat.expand(False)

    def center(self):
        return QPointF(self.x() + self.SIZE / 2, self.y() + self.SIZE / 2)

    def talking(self):
        hud = getattr(self._window, "hud", None)         # voce reale di JARVIS
        return self.voice or bool(getattr(hud, "speaking", False)) or time.monotonic() < self.speak_until

    def aim(self, bounds, x=0, y=0, radius=0):
        if bounds is None:
            if self.home is not None:
                self.destination, self.home = self.home, None
            return
        if self.home is None:
            self.home = self.pos()
        from PyQt6.QtCore import QPoint
        dx = max(115, radius+76) * (1 if x < bounds.width()/2 else -1)
        dy = 62 if y < bounds.height()/2 else -62
        self.destination = QPoint(
            round(bounds.left()+max(2, min(bounds.width()-self.SIZE-2, x+dx-self.SIZE/2))),
            round(bounds.top()+max(2, min(bounds.height()-self.SIZE-2, y+dy-self.SIZE/2))))

    def tick(self):
        if not self.isVisible():
            return
        now = time.monotonic()
        if now >= self._refresh_at:
            self._window = jarvis()
            self._refresh_at = now + .18
            self.chat.refresh(self._window, self.talking())
        from gui.look import LOOK
        dt = min(.08,now-self._last_frame)
        self._last_frame = now
        level = getattr(getattr(self._window,"hud",None),"_amp_disp",0.)
        intensity = min(1.,max(.32 if self.talking() else 0.,level*2))
        self.level += (intensity-self.level)*(1-math.exp(-dt*12))
        self._hover += (float(self.underMouse())-self._hover)*(1-math.exp(-dt*13))
        self._phase += dt*LOOK.motion*(1+self.level*1.1)
        self.chat.tab.phase = self._phase
        self.chat.tab.energy = self.level
        if self.chat.isVisible() and LOOK.motion:
            self.chat.tab.update()
        if self.destination is not None and self.press is None:
            delta = self.destination - self.pos()
            if delta.manhattanLength() < 12:
                self.move(self.destination)
                if self.home is None:
                    self.destination = None
            else:
                self.move(self.pos() + delta * .105)
        elif self.follow and self.isVisible() and self.press is None and not self.chat.expanded:
            m, c = QCursor.pos(), self.center()
            if math.hypot(m.x() - c.x(), m.y() - c.y()) > 260:          # vicino al mouse resta ferma, così la clicchi
                g = (QGuiApplication.screenAt(m) or QGuiApplication.primaryScreen()).availableGeometry()
                tx = max(g.left(), min(g.right() - self.SIZE, m.x() + 90))
                ty = max(g.top(), min(g.bottom() - self.SIZE, m.y() + 60))
                self.move(int(self.x() + (tx - self.x()) * .045), int(self.y() + (ty - self.y()) * .045))
        self.update()

    def paintEvent(self, _):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.translate(self.SIZE/2, self.SIZE/2+1.4*math.sin(self._phase*1.8))
        scale = .745+.096*self._hover
        q.scale(scale,scale)
        holo.orb(q,0,0,self._phase,self.level,holo.mix(holo.CYAN,QColor("white"),self.level*.45))
        q.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            return self.menu.popup(e.globalPosition().toPoint())
        self.press, self.dragged = e.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, e):
        if self.press is not None:
            new = e.globalPosition().toPoint() - self.press
            if self.dragged or (new - self.pos()).manhattanLength() > 6:
                self.home = self.destination = None
                self.dragged = True; self.move(new)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if not self.dragged:
                if self.chat.isVisible() and self.chat.expanded:
                    self.chat.expand(False)
                else:
                    self.open_chat()
            self.press = None

    def open_page(self,index):
        self.open_chat(index)

    def open_chat(self,index=0):
        self.chat.pages.select(index)
        self.island.setChecked(True)
        self.set_visible(True)
        self.chat.expand(True)

    def close_all(self):
        self.timer.stop()
        self.menu.close()
        self.tray.hide()
        self.chat.pages.calls.shutdown()
        self.chat.slide.stop()
        self.chat.close()
        self.chat.deleteLater()
        self.close()
