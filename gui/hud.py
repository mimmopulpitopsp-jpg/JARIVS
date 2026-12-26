"""Audio-reactive TV canvas. Layout and peripheral data live in gui.dashboard."""
from __future__ import annotations

import math
import threading
import time

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QSizePolicy, QWidget

from gui.theme import C, qcol


class HudCanvas(QWidget):
    _brain_loaded = pyqtSignal(object)

    def __init__(self, face_path: str, assistant_name: str = "J.A.R.V.I.S", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(255, 195)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.muted    = False
        self.speaking = False
        self.state    = "INITIALISING"
        self._assistant_name = assistant_name

        from gui.particles import Sculpture
        self.sculpture = Sculpture()
        self.studio = False
        self.immersive = False
        self._blend = 0.
        self._blend_at = time.monotonic()
        self.clear_scene()
        self._brain = None
        self._brain_requested = False
        self._brain_loaded.connect(self._receive_brain)
        self._step_t = time.monotonic()
        self._glance = (0., 0., 0.)

        # Live audio reactivity: _live_amp is written from the audio threads
        # (0.0–1.0), _amp_disp is the smoothed value the paint code reads.
        self._live_amp  = 0.0
        self._amp_disp  = 0.0
        # (frames, start_time, hop) posted by the playback thread — see
        # push_visemes(). None means "no schedule; use the plain level".
        self._visemes = None
        self._vis_i = None        # first schedule frame not yet handed to the mouth
        self._mphase = 0.
        self._par = (0., 0.)

        self._tmr = QTimer(self)
        self._tmr.setTimerType(Qt.TimerType.PreciseTimer)
        self._tmr.timeout.connect(self._step)
        # Advance animation at display-friendly 60 Hz; _step() throttles idle
        # repaints and skips all work while the HUD is hidden.
        self._tmr.start(16)

    def clear_scene(self):
        self.scene = {}
        self.until = self.protected = 0.

    def describe(self, text, tool=False):
        from plugins.visual_scene import infer
        now = time.monotonic()
        if now < self.protected:
            return
        kind = infer(text)
        if kind:
            self.present(dict(kind=kind), 10 if tool else 7, 4 if tool else 1.7)

    def present(self, scene, seconds=15, protect=13):
        from core import inputlock
        if inputlock.held():
            return
        self.scene = scene
        now = time.monotonic()
        self.until = now+seconds
        self.protected = now+protect
        self.update()

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        self._glance = (dx, dy, time.monotonic()+hold)

    def push_visemes(self, frames, hop: float, at: float) -> None:
        """Thread-safe: hand over a schedule of (level, openness, width) frames.

        The playback thread writes up to 50 ms of audio in one go, so a single
        averaged level would only move the mouth five times a second — enough to
        flap, nowhere near enough to articulate. It instead posts the whole
        slice's worth of 20 ms frames here and `_step()` plays them out against
        the wall clock, in step with the audio going to the speakers.

        `at` is the wall-clock time this batch will *begin to sound*, derived
        from the output callback's DAC timestamp and its position in that
        callback. It is not the time the batch was queued: the audio queue and
        device buffer can both add delay.

        Successive batches are therefore *appended* into one continuous
        timeline, not swapped in. A paragraph is one schedule; the mouth stops
        falling into a gap at every chunk boundary and having to climb back out.
        """
        try:
            if not frames:
                return
            hop = max(1e-3, float(hop))
            at = float(at)
            new = list(frames)
            cur = self._visemes
            if cur is not None:
                old, t0, ohop = cur
                if abs(ohop - hop) < 1e-6:
                    # Where in the existing timeline does this batch land?
                    i = int(round((at - t0) / hop))
                    if 0 <= i <= len(old) + 1:
                        # Continues (or slightly overlaps) what is already
                        # queued: extend rather than restart. Drop whatever has
                        # already been played so the list cannot grow without
                        # bound over a long reply.
                        merged = old[:i] + new
                        played = int((time.time() - t0) / hop) - 2
                        if played > 60:
                            merged = merged[played:]
                            t0 += played * hop
                            if self._vis_i is not None:
                                self._vis_i = max(0, self._vis_i - played)
                        self._visemes = (merged, t0, hop)
                        return
            self._visemes = (new, at, hop)
            self._vis_i = None
        except Exception:
            pass

    def set_audio_level(self, level: float) -> None:
        """Thread-safe entry point for the audio threads. Stores the louder of
        the incoming level and the current value so brief gaps between chunks
        don't make the waveform stutter; _step() decays it back down."""
        try:
            lv = float(level)
        except (TypeError, ValueError):
            return
        if lv < 0.0:
            lv = 0.0
        elif lv > 1.0:
            lv = 1.0
        if lv > self._live_amp:
            self._live_amp = lv

    def _step(self):
        from gui.look import LOOK
        stamp = time.monotonic()
        dt = min(.1, stamp - self._step_t)
        self._step_t = stamp
        if not self._on_screen():
            return
        now = time.time()
        sched = self._visemes
        if sched is not None:
            frames, t0, hop = sched
            i = int((now - t0) / hop)
            if 0 <= i < len(frames):
                # Hand over *every* frame since the last tick, not just the one
                # under the cursor. A tick can span multiple 20 ms frames when
                # the machine is busy — and a consonant closure is only two
                # frames long. Sampling one and discarding the rest is how the
                # closures between words went missing.
                j = self._vis_i if self._vis_i is not None else i
                v_seq = frames[max(0, j):i + 1]
                self._vis_i = max(j, i + 1)
                if v_seq:
                    peak = max(f[0] for f in v_seq)
                    if peak > self._live_amp:
                        self._live_amp = peak
            elif i >= len(frames):
                self._visemes = None        # schedule spent
                self._vis_i = None

        # Audio threads push peaks into _live_amp; decay it toward silence so
        # gaps between chunks fade out instead of freezing, then smooth it.
        rate = 36 if self._live_amp > self._amp_disp else 13
        self._amp_disp += (self._live_amp - self._amp_disp) * (1-math.exp(-rate*dt))
        self._live_amp *= math.exp(-9*dt)

        state = "MUTED" if self.muted else self.state
        target = {"SLEEPING": .16, "MUTED": .21, "THINKING": 1.85,
                  "PROCESSING": 1.85, "SPEAKING": 1.28}.get(state, .85)
        speed = getattr(self, "_speed", target)
        self._speed = speed + (target-speed)*(1-math.exp(-dt*5))
        self._mphase += dt * LOOK.motion * (self._speed + self._amp_disp*.8)
        try:
            if LOOK.get("parallax", True) and LOOK.motion > 0 and self.isVisible():
                from PyQt6.QtGui import QCursor
                win = self.window()
                c = win.mapFromGlobal(QCursor.pos())
                tx = max(-1.0, min(1.0, (c.x() - win.width() / 2) / max(1, win.width() / 2)))
                ty = max(-1.0, min(1.0, (c.y() - win.height() / 2) / max(1, win.height() / 2)))
            else:
                tx = ty = 0.0
            dx, dy, until = self._glance
            if stamp < until and LOOK.motion:
                tx, ty = dx, -dy
            px, py = self._par
            self._par = (px + (tx - px) * 0.06, py + (ty - py) * 0.06)
        except Exception:
            pass

        # Repaint static scenes only when their state changes or a cue expires.
        if self.scene and stamp >= self.until:
            self.clear_scene()
        signature = (state, self.active_style, self.until)
        if not LOOK.motion and getattr(self,"_still",None)==signature:
            return
        self._still = None if LOOK.motion else signature
        if state in ("SLEEPING","MUTED") and stamp-getattr(self,"_painted",0)<.065:
            return
        self._painted = stamp
        # Repaint the moving centre only. The rails refresh independently.
        if self.studio or self.active_style == "brain" or getattr(self,"_last_scene",None)=="brain":
            self.update()
        else:
            width = max(int(self.width()*.61)+32, min(780,self.width()))
            self.update((self.width()-width)//2, 0, width, self.height())

    def _on_screen(self) -> bool:
        """True only when this canvas can actually be seen by the user."""
        try:
            if not self.isVisible():
                return False
            win = self.window()
            return not (win.isMinimized() or win.isHidden())
        except Exception:
            return True      # never let a visibility check stop the HUD drawing

    # -- cervello 3D: trascina per ruotare, rotella per lo zoom
    @property
    def active_style(self):
        from gui.look import LOOK
        return LOOK.get("orb", "plasma")

    def _brain_visible(self):
        return self.active_style == "brain"

    def load_brain(self, *, refresh=False):
        """A vault scan can take seconds. Never run one inside paintEvent."""
        if self._brain_requested and not refresh:
            return
        self._brain_requested = True

        def scan():
            try:
                from gui.brain_core import Brain3D
                data = Brain3D()
            except Exception as exc:
                print(f"[HUD] Memoria sfera non disponibile: {type(exc).__name__}")
                return
            try:
                self._brain_loaded.emit(data)
            except RuntimeError:
                pass  # The window closed while reading the vault.

        threading.Thread(target=scan, daemon=True, name="sphere-notes").start()

    def _receive_brain(self, brain):
        self._brain = brain
        self.update()

    def mousePressEvent(self, e):
        self._drag = self._press = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        d0 = getattr(self, "_drag", None)
        if self._brain_visible() and self._brain is not None and d0 is not None:
            d = e.position() - d0
            self._drag = e.position()
            self._brain.yaw += d.x() * .008
            self._brain.pitch = max(-1.4, min(1.4, self._brain.pitch - d.y() * .008))
            self.update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        d = e.position() - getattr(self, "_press", e.position())
        if self._brain_visible() and self._brain is not None and abs(d.x()) + abs(d.y()) < 5:
            self._brain.click(e.position().x(), e.position().y())
            self.update()
        self._drag = None
        super().mouseReleaseEvent(e)

    def wheelEvent(self, e):
        if self._brain_visible() and self._brain is not None:
            angle = e.angleDelta().y()
            self._brain.zoom = max(.4, min(7.0, self._brain.zoom * (1.0015 ** angle)))
            self.update()
            return
        super().wheelEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self._brain_visible() and self._brain is not None:
            try:
                from PyQt6.QtWidgets import QFileDialog
                from plugins.obsidian_brain import load_cfg, save_cfg
                folder = QFileDialog.getExistingDirectory(self, "Cartella del vault Obsidian")
                if folder:
                    save_cfg({**load_cfg(), "vault": folder})
                    self.load_brain(refresh=True)
                    self.update()
            except Exception:
                pass
            return
        super().mouseDoubleClickEvent(e)

    def core_geometry(self):
        w, h = self.width(), self.height()
        if self.studio:
            return (w/2,h*.548,min(w*.28,h*.389)) if self.immersive else (w/2,h*.525,min(w*.215,h*.411))
        return w/2, 10 + max(40, h-56)/2, min(w*.164, max(40, h-56)/2.98)

    def _ground(self, p: QPainter, W: int, H: int) -> bool:
        """Copy this widget's piece of the window's ground under it, so the
        centre sits on the same picture as the panels. False if there is no
        such ground (an older window), and the old backdrop is drawn."""
        try:
            from gui.look import HudRoot
            root = self.window().centralWidget()
            if not isinstance(root, HudRoot):
                return False
            pm = root.picture()
            off = self.mapTo(root, QPoint(0, 0))
            d = pm.devicePixelRatio()
            p.drawPixmap(QRectF(0, 0, W, H), pm, QRectF(off.x() * d, off.y() * d, W * d, H * d))
            return True
        except Exception:
            return False

    def paintEvent(self, ev):
        p = QPainter(self)
        if not p.isActive():      # device not ready (e.g. 0-size during layout) — skip cleanly
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        from gui.look import LOOK
        from gui import orbit
        if self.studio and (self.immersive or LOOK.get("backdrop") == "black"):
            p.fillRect(self.rect(), Qt.GlobalColor.black)
        elif not self._ground(p, self.width(), self.height()):
            p.fillRect(self.rect(), qcol(C.BG))
        gx, gy, gr = self.core_geometry()
        gx += self._par[0]*5
        gy += self._par[1]*5
        energy = 0. if self.muted else min(1., self._amp_disp * 1.8)
        hue = qcol(C.TEXT_DIM if self.muted else C.PRI)
        mode = LOOK.get("orb", "brain")
        phase = self._mphase
        if not LOOK.motion:
            energy = 0.
        stamp = time.monotonic()
        if self.studio:
            from gui import voice_stage
            voice_stage.ground(self,p,hue)
            if not self.immersive:
                voice_stage.ribbons(p,self.width(),self.height(),phase,energy,hue)
        if mode != getattr(self, "_last_scene", mode):
            self._transition = stamp
        self._last_scene = mode
        k = min(1., (stamp-getattr(self, "_transition", stamp-1))/.62) if LOOK.motion else 1.
        if k < 1:
            gr *= 1 - math.exp(-6*k)*math.cos(7*k)*.4
            p.setOpacity(1 - (1-k)**4)
        p.save()

        if self.scene or mode == "plasma":
            kind = self.scene.get("kind","sphere")
            values = self.scene.get("values",())
            goal = float(bool(self.scene) or not self.studio)
            self._blend += (goal-self._blend)*(1-math.exp(-7*(stamp-self._blend_at))) if LOOK.motion else goal-self._blend
            self._blend_at = stamp
            if self._blend < .995:
                from gui.pearl import paint
                p.setOpacity((1-self._blend)*p.opacity())
                paint(p,gx,gy,gr*.97,phase,energy,hue)
            if self._blend > .005:
                p.setOpacity(self._blend)
                self.sculpture.draw(p,gx,gy,gr*1.09,phase,energy,hue,kind,values,motion=LOOK.motion)
        elif mode == "brain":
            self.load_brain()
            zoom = self._brain.zoom if self._brain is not None else 1.
            orbit.sphere(p, gx, gy, gr * zoom, phase, energy, hue)
            if self._brain is not None:
                self._brain.paint(p, gx, gy, gr * 1.32, hue, phase, energy, glass=True)
        elif mode == "vortice":
            orbit.vortex(p, gx, gy, gr * 1.18, phase, energy, hue)
        p.restore()
        p.setOpacity(1.)
        title = self.scene.get("title","")
        if self.scene.get("kind")=="chart":
            title = title+"    "+"   ·   ".join(f"{n} {v:g}" for n,v in zip(self.scene["labels"],values))
        if title:
            from gui.style import px_font
            p.setPen(hue)
            p.setFont(px_font(14))
            span = min(self.width()-32,770)
            label = p.fontMetrics().elidedText(title,Qt.TextElideMode.ElideRight,span)
            p.drawText(QRectF(gx-span/2,self.height()-38,span,32),Qt.AlignmentFlag.AlignCenter,label)
        else:
            state = "MUTED" if self.muted else self.state
            if self.studio:
                if not self.immersive:
                    voice_stage.status(self,p,state,phase,energy,hue)
            else:
                orbit.status(p,gx,self.height()-35,state,phase,energy)
        p.end()
