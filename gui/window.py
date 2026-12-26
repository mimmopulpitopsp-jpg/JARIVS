"""gui/window.py — MainWindow — lays the HUD out and owns every signal the rest of the app talks to.

Split out of ui.py in Mark LVII; behaviour unchanged."""
from __future__ import annotations

import json
import math
import os
import platform
import random
import subprocess
import sys
import threading
import time
import datetime
from pathlib import Path

import psutil


ITALIAN_WEEKDAYS = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
ITALIAN_MONTHS = ("gen", "feb", "mar", "apr", "mag", "giu",
                  "lug", "ago", "set", "ott", "nov", "dic")


def _format_clock(now=None) -> tuple[str, str]:
    now = now or datetime.datetime.now()
    clock = f"{now.hour:02d}:{now.minute:02d}:{now.second:02d}"
    date = f"{ITALIAN_WEEKDAYS[now.weekday()]} {now.day:02d} {ITALIAN_MONTHS[now.month - 1]} {now.year}"
    return clock, date


def _format_qt_clock() -> tuple[str, str]:
    now = QDateTime.currentDateTime()
    clock = now.toString("HH:mm:ss")
    date = f"{ITALIAN_WEEKDAYS[now.date().dayOfWeek() - 1]} {now.date().day():02d} {ITALIAN_MONTHS[now.date().month() - 1]} {now.date().year()}"
    return clock, date

from PyQt6.QtCore import (
    QEasingCurve, QLineF, QMimeData, QObject, QParallelAnimationGroup, QPointF,
    QPoint, QPropertyAnimation, QRect, QRectF, QSize, QSizeF, Qt, QTimer,
    QUrl, QDateTime, pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QDragEnterEvent, QDropEvent, QFont,
    QFontDatabase, QKeySequence, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QRadialGradient, QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QGraphicsScene, QGraphicsView, QGraphicsPixmapItem,
    QStackedWidget, QTextEdit, QVBoxLayout, QWidget, QProgressBar, QSlider,
)

from gui.theme import (
    API_FILE,
    APP_PROTOCOL,
    APP_VERSION,
    C,
    CONFIG_DIR,
    DEFAULT_UI_COLOR,
    HAVE_VIDEO,
    QAudioOutput,
    QGraphicsVideoItem,
    QMediaPlayer,
    _DEFAULT_H,
    _DEFAULT_W,
    _LEFT_W,
    _MIN_H,
    _MIN_W,
    _OS,
    _RIGHT_W,
    _read_full_config,
    apply_ui_accent,
    current_palette,
    retheme_all_widgets,
)
from gui.metrics import (
    _metrics,
)
from gui.hud import (
    HudCanvas,
)
from gui.widgets import (
    FileDropZone,
    LogWidget,
    MetricBar,
    _CameraPreview,
    _FILE_ICONS,
    _file_category,
    _fmt_size,
)
from gui.overlays import (
    AudioDeviceOverlay,
    ClipboardPanel,
    ConfirmBanner,
    CustomizeOverlay,
    MemoryOverlay,
    PluginManagerOverlay,
    PluginSettingsOverlay,
    RemoteKeyOverlay,
    SetupOverlay,
)
from gui.providers_panel import (
    ProvidersOverlay,
)

from PyQt6.QtWidgets import QGridLayout

from gui.style import DISPLAY_CSS, btn_css, hud_font, px_font, scroll_css
from gui.look import LOOK, AppearanceOverlay, Dock, DockButton, HudRoot, connector
from gui.widgets import (AppTiles, ArcLogo, CommandFrame, DataRow, HeaderBar,
                         HoloPanel, IconButton, PanelText, RingGauge, RoutineRow, Sparkline,
                         StateChip, StatusStrip, TaskRow)


def _hud_with_trays(canvas, system, journal):
    """Keep both floating trays inside the upper pane of the splitter."""
    pane = QWidget()
    layers = QGridLayout(pane)
    layers.setContentsMargins(0, 0, 0, 0)
    layers.addWidget(canvas, 0, 0)
    # A layout, not a full-size overlay widget, leaves the canvas interactive.
    trays = QHBoxLayout()
    trays.setContentsMargins(24, 60, 24, 12)
    trays.addWidget(system)
    trays.addStretch(1)
    trays.addWidget(journal)
    layers.addLayout(trays, 0, 0)
    return pane


class MainWindow(QMainWindow):
    _caption_sig    = pyqtSignal(str)
    _scene_sig      = pyqtSignal(dict)
    _log_sig        = pyqtSignal(str)
    _state_sig      = pyqtSignal(str)
    _content_sig    = pyqtSignal(str, str)   # (title, text) — thread-safe content display
    _codejob_sig    = pyqtSignal(object)     # dev_agent job state — live coding panel
    _reconfig_sig   = pyqtSignal()           # trigger setup overlay from any thread
    _camera_sig     = pyqtSignal(bytes)      # show camera frame preview (small overlay)
    _cam_stream_sig = pyqtSignal(bool)       # True=start live stream, False=stop
    _cam_frame_sig  = pyqtSignal(bytes)      # live camera frame → HUD area
    _apps_sig       = pyqtSignal(list)       # Deck: the open apps, looked up off the UI thread
    _video_open_sig  = pyqtSignal(str, str, bool, str)  # video, title, muted, audio
    _image_open_sig  = pyqtSignal(str, str)   # still picture on the HUD: path, title
    _wake_btns_sig   = pyqtSignal()          # wake state resolved off-thread
    _remote_connected_sig = pyqtSignal()
    _open_home_sig = pyqtSignal(str)
    _pairing_sig = pyqtSignal(object)
    _remote_setup_sig = pyqtSignal()
    _speaker_sig = pyqtSignal(str)
    _speaker_setup_sig = pyqtSignal()
    _cloud_look_sig = pyqtSignal(object)
    _video_close_sig = pyqtSignal()
    _video_mute_sig  = pyqtSignal(bool)
    _video_seek_sig  = pyqtSignal(float, bool)          # seconds, relative
    _video_pause_sig = pyqtSignal(bool)
    _clipboard_sig  = pyqtSignal(str)        # clipboard text changed (thread-safe)
    _confirm_sig    = pyqtSignal(str, str)   # (title, detail) — irreversible-action gate
    _confirm_hide_sig = pyqtSignal()
    _wake_dl_sig    = pyqtSignal(bool, str)  # wake-word install finished (ok, message)
    _quiz_sig       = pyqtSignal(str, object, object)  # (topic, questions, grader)
    _quiz_hide_sig  = pyqtSignal()
    _review_sig     = pyqtSignal(str, str, object, object)  # document review payload

    def __init__(self, face_path: str):
        super().__init__()
        self._face_path = face_path

        # Load customization from config
        _cfg = _read_full_config()
        self._assistant_name: str = (_cfg.get("assistant_name") or "JARVIS").strip()
        _display = self._assistant_name.upper()

        # Apply the saved UI colour BEFORE panels/stylesheets are built
        _ui_color = (_cfg.get("ui_color") or "").strip()
        if _ui_color and LOOK.get("tv_accent"):
            apply_ui_accent(_ui_color)

        self.setWindowTitle(f"{_display} — {APP_VERSION}")
        self.setMinimumSize(_MIN_W, _MIN_H)
        self.resize(_DEFAULT_W, _DEFAULT_H)

        from gui.displays import tv_screen
        screen = tv_screen()
        frame = self.frameGeometry()
        frame.moveCenter(screen.availableGeometry().center())
        self.move(frame.topLeft())

        self.on_text_command   = None
        self.on_remote_clicked = None   # callable: () -> (url, key) | None
        self.on_remote_disconnect = None
        self.on_remote_sleep = None
        self.on_remote_wake = None
        self._remote_server = None
        self.on_file_selected  = None   # callable: (path: str) -> None
        self.on_interrupt      = None   # callable: () -> None — stop JARVIS mid-speech
        self.on_voice_reset = None
        self.on_voice_change   = None   # callable: () -> None — rebuild session with new voice
        self.on_audio_device_change = None  # callable: () -> None — reopen audio streams
        self._confirm_overlay  = None   # live ConfirmBanner, if one is on screen
        self.get_plugins       = None   # callable: () -> list[dict], set by JarvisLive
        self.get_plugin_settings = None # callable: () -> list[dict] settings schemas, set by JarvisLive
        self.run_plugin        = None   # callable: (name, params) -> str
        self.on_wake_toggle    = None   # callable: (enable: bool) -> str, set by JarvisLive
        self.on_wake_manual    = None   # callable: () -> None — manual sleep/wake
        self.on_push_to_talk   = None   # callable: (enable: bool) -> str scope
        self.ptt_hold          = None   # callable: (held: bool) -> None — windowed chord
        self.wake_get_state    = None   # callable: () -> dict {enabled, awake, ready}
        self._muted            = False
        self._current_file: str | None = None
        self._remote_overlay: RemoteKeyOverlay | None = None
        self._customize_overlay: CustomizeOverlay | None = None

        # Mark 58: the window's ground is painted (gui/look.HudRoot) and
        # every panel on it is transparent, so the whole window is one scene.
        central = HudRoot()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        self._left_panel = self._build_left_panel()
        self._system_tray = QScrollArea()
        self._system_tray.setFrameShape(QFrame.Shape.NoFrame)
        self._system_tray.setWidgetResizable(True)
        self._system_tray.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._system_tray.setStyleSheet("QScrollArea { background: transparent }" + scroll_css())
        self._system_tray.viewport().setStyleSheet("background: transparent")
        self._system_tray.setWidget(self._left_panel)
        self._system_tray.hide()

        # Center column: HUD + resizable content panel via QSplitter
        self.hud = HudCanvas(face_path, _display)
        self.hud.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._content_panel = self._build_content_panel()
        self._quiz_panel = self._build_quiz_panel()

        # Live camera container — replaces HUD when camera stream is active
        _cam_cont = QWidget()
        _cam_cont.setStyleSheet("background: #000308;")
        _cam_v = QVBoxLayout(_cam_cont)
        _cam_v.setContentsMargins(0, 0, 0, 0)
        _cam_v.setSpacing(0)
        _cam_hdr = QHBoxLayout()
        _cam_hdr.setContentsMargins(8, 5, 8, 5)
        _cam_title = QLabel("◈  CAMERA FEED")
        _cam_title.setFont(hud_font(8, QFont.Weight.Bold))
        _cam_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _cam_hdr.addWidget(_cam_title)
        _cam_hdr.addStretch()
        _cam_x = QPushButton("✕  CLOSE")
        _cam_x.setFont(hud_font(8, QFont.Weight.Bold))
        _cam_x.setCursor(Qt.CursorShape.PointingHandCursor)
        _cam_x.setStyleSheet(f"""
            QPushButton {{
                color: {C.TEXT_DIM}; background: transparent;
                border: none; padding: 2px 6px;
            }}
            QPushButton:hover {{ color: {C.PRI}; }}
        """)
        _cam_x.clicked.connect(self.stop_camera_stream)
        _cam_hdr.addWidget(_cam_x)
        _cam_v.addLayout(_cam_hdr)
        self._cam_live_lbl = QLabel()
        self._cam_live_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cam_live_lbl.setStyleSheet("background: transparent;")
        self._cam_live_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        _cam_v.addWidget(self._cam_live_lbl, stretch=1)

        # ── Video surface ────────────────────────────────────────────────
        # Built exactly like the camera page above and stacked beside it,
        # because it is the same idea: something takes the centre of the HUD
        # for a while and then gives it back. Sharing the stack rather than
        # inventing a second mechanism means the avatar, the camera and a video
        # can never be on screen at once.
        self._video_split = False        # is the sound a separate stream?
        self._video_auto_muted = False   # did JARVIS close the mic, or the user?
        # A plain flag rather than reading the widget. video_is_playing() is
        # called from plugin threads, and reading a widget's state from one is
        # not something to rely on; an attribute is.
        self._video_on = False
        self._video_cont = QWidget()
        self._video_cont.setStyleSheet(f"background: {C.BG};")
        _vid_v = QVBoxLayout(self._video_cont)
        _vid_v.setContentsMargins(8, 6, 8, 8)
        _vid_v.setSpacing(4)

        _vid_hdr = QHBoxLayout()
        self._video_title = QLabel("▶  VIDEO")
        self._video_title.setFont(hud_font(9, QFont.Weight.Bold))
        self._video_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _vid_hdr.addWidget(self._video_title)
        _vid_hdr.addStretch()

        def _vid_btn(text: str) -> QPushButton:
            b = QPushButton(text)
            b.setFont(hud_font(8, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"""
                QPushButton {{
                    color: {C.TEXT_DIM}; background: transparent;
                    border: none; padding: 2px 6px;
                }}
                QPushButton:hover {{ color: {C.PRI}; }}
            """)
            return b

        # Muted is the default and the button says so, because a soundtrack
        # talking over JARVIS is the one way this feature could make the
        # assistant worse rather than better.
        self._video_mute_btn = _vid_btn("Audio spento")
        self._video_mute_btn.clicked.connect(self._toggle_video_mute)
        _vid_hdr.addWidget(self._video_mute_btn)

        _vid_x = _vid_btn("✕  CLOSE")
        _vid_x.clicked.connect(self.stop_video)
        _vid_hdr.addWidget(_vid_x)
        _vid_v.addLayout(_vid_hdr)

        # A GRAPHICS ITEM, NOT A QVideoWidget.
        #
        # QVideoWidget gets a native window of its own, and a native window
        # is painted by the compositor above every ordinary widget that
        # shares the screen with it — so the settings drawer opened
        # *underneath* the video and raise_() could not help, because the
        # two are not in the same painting order at all. A video item drawn
        # into a QGraphicsView goes through Qt's own painter like any other
        # widget, and anything laid over it stays over it.
        #
        # The surface is built whether or not Qt can play video, because a
        # STILL PICTURE needs a scene and a view and nothing else. A Qt
        # install without the multimedia plugins can still put a photo where
        # the avatar sits, and `generate_image` has been looking for somewhere
        # to show its own output since Mark LV.
        self._video_scene = QGraphicsScene(self)
        self._image_item = QGraphicsPixmapItem()
        self._image_item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation)
        self._image_item.setVisible(False)
        self._video_scene.addItem(self._image_item)
        self._video_widget = QGraphicsView(self._video_scene)
        self._video_widget.setStyleSheet("background: #000; border: none;")
        self._video_widget.setFrameShape(QGraphicsView.Shape.NoFrame)
        self._video_widget.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._video_widget.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._video_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        _vid_v.addWidget(self._video_widget, stretch=1)

        if HAVE_VIDEO:
            self._video_item = QGraphicsVideoItem()
            self._video_scene.addItem(self._video_item)

            self._video_audio = QAudioOutput()
            self._video_audio.setMuted(True)
            self._video_player = QMediaPlayer()
            self._video_player.setVideoOutput(self._video_item)
            # Keep the picture filling the view as the window is resized.
            self._video_item.nativeSizeChanged.connect(self._fit_video)
            self._video_player.setAudioOutput(self._video_audio)
            self._video_player.errorOccurred.connect(self._on_video_error)
            # Where the video is, kept on the Qt thread so video_state() can be
            # read from any thread without touching the player.
            self._video_player.positionChanged.connect(self._on_video_position)
            self._video_player.durationChanged.connect(self._on_video_duration)
            self._video_player.playbackStateChanged.connect(self._on_video_playback)

            # A SECOND player, for sound that arrives separately.
            #
            # YouTube no longer serves a single stream carrying both picture and
            # sound — not for new uploads and not for old ones; checked against
            # three videos including the oldest on the site, and every one of
            # them offered zero combined formats. Picture and sound are two
            # URLs, so they are two players, started together and nudged back
            # into line by the timer below.
            #
            # A local file or a direct video URL still uses the first player
            # alone: one stream, one player, nothing to synchronise.
            self._video_sound = QMediaPlayer()
            self._video_sound_out = QAudioOutput()
            self._video_sound_out.setMuted(True)
            self._video_sound.setAudioOutput(self._video_sound_out)

            self._video_sync = QTimer(self)
            self._video_sync.setInterval(1000)
            self._video_sync.timeout.connect(self._sync_video_sound)
        else:
            # Pictures still work; only the moving ones are missing, and the
            # open path says so when one is actually asked for.
            self._video_item = None
            self._video_player = None
            self._video_audio = None
            self._video_sound = None
            self._video_sound_out = None
            self._video_sync = None

        # Stack: 0 = animated HUD, 1 = live camera, 2 = video
        self._hud_cam_stack = QStackedWidget()
        self._hud_cam_stack.addWidget(self.hud)
        self._hud_cam_stack.addWidget(_cam_cont)
        self._hud_cam_stack.addWidget(self._video_cont)

        self._center_split = QSplitter(Qt.Orientation.Vertical)
        self._center_split.setHandleWidth(10)
        self._center_split.setStyleSheet(f"""
            QSplitter::handle {{ background: transparent; }}
            QSplitter::handle:hover {{ background: {C.PRI_GHO}; }}
        """)
        self._right_panel = self._build_right_panel()
        self._right_panel.hide()
        from gui.dashboard import Dashboard
        self.board = Dashboard(self)
        self.board.install(self._hud_cam_stack)
        self._day = False
        self._immersive = False
        self._reveal_timer = QTimer(self,interval=100)
        self._reveal_timer.timeout.connect(self._poll_pointer)
        self._center_split.addWidget(_hud_with_trays(
            self._hud_cam_stack, self._system_tray, self._right_panel))
        self._center_split.addWidget(self._content_panel)
        self._center_split.addWidget(self._quiz_panel)
        self._center_split.setStretchFactor(0, 3)
        self._center_split.setStretchFactor(1, 1)
        self._center_split.setCollapsible(0, False)
        self._center_split.splitterMoved.connect(lambda *_a: self._update_connectors())
        self._hud_cam_stack.currentChanged.connect(lambda *_a: self._update_connectors())
        from gui.personal import Personal
        from gui.report import Report
        self.workspace = QStackedWidget()
        self.workspace.addWidget(self._center_split)
        self.agent = Personal(self)
        self.report = Report(self)
        self.workspace.addWidget(self.report)
        self.workspace.addWidget(self.agent)
        root.addWidget(self.workspace, 1)
        self.workspace.lower()
        self._hud_cam_stack.currentChanged.connect(lambda _: self._workspace("home"))
        from gui.transcript import Transcript
        self._caption = Transcript()
        self._caption_sig.connect(self._caption.stream)
        self._caption_sig.connect(self.hud.describe)
        self._scene_sig.connect(self._visualize)
        self._log._sig.connect(self._show_caption)
        root.addWidget(self._caption)
        from gui.studio import Highlights
        self.highlights = Highlights(self)
        root.addWidget(self.highlights)
        root.addSpacing(14)
        root.addWidget(self._cmd_panel)
        root.addWidget(self._build_footer())
        self._dock.hide()
        self._tools.toggled.connect(self._toggle_tools)
        self._sync_scene()

        # Quick-access drawer (floating overlay, built after central widget layout is done)
        self._quick_drawer = self._build_quick_drawer()
        self._ctrl_drawer = self._build_controls_drawer()
        self._warm_wake_state()
        self._update_autostart_btn(self._check_autostart())
        from memory.config_manager import get_brief_enabled as _gbe
        self._update_brief_btn(_gbe())

        self._log._ai_name_lc = self._assistant_name.lower()

        self._clock_tmr = QTimer(self)
        self._clock_tmr.timeout.connect(self._tick_clock)
        self._clock_tmr.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock_tmr.start(1000)
        self._tick_clock()

        # Metric update timer
        self._metric_tmr = QTimer(self)
        self._metric_tmr.timeout.connect(self._update_metrics)
        self._metric_tmr.start(2000)
        self._update_metrics()

        # Mark 58: the open apps, every 3 s, looked up on a worker thread and
        # handed back by signal.
        self._apps_sig.connect(self._show_apps)
        self._apps_busy = False
        self._apps_tmr = QTimer(self)
        self._apps_tmr.timeout.connect(self._poll_apps)
        if _OS == "Windows":
            self._apps_tmr.start(3000)
            QTimer.singleShot(1500, self._poll_apps)

        self._log_sig.connect(self._log.append_log)
        self._state_sig.connect(self._apply_state)
        self._content_sig.connect(self._show_content)
        self._codejob_sig.connect(self._show_code_job)
        self._reconfig_sig.connect(self._show_setup)
        self._camera_sig.connect(self._show_camera_frame)
        self._confirm_sig.connect(self._show_confirm_banner)
        self._confirm_hide_sig.connect(self._hide_confirm_banner)
        self._cam_stream_sig.connect(self._on_cam_stream)
        self._cam_frame_sig.connect(self._on_cam_frame)
        self._wake_btns_sig.connect(self._refresh_wake_btns)
        self._remote_connected_sig.connect(self._show_remote_connected)
        self._open_home_sig.connect(self._open_home_browser)
        self._pairing_sig.connect(self._show_pairing)
        self._remote_setup_sig.connect(self._install_remote_control)
        self._speaker_sig.connect(self._show_speaker)
        self._speaker_setup_sig.connect(self._open_speakers)
        self._speaker_timeout = QTimer(self, singleShot=True)
        self._speaker_timeout.timeout.connect(lambda:self._show_speaker(""))
        self._video_open_sig.connect(self._on_video_open)
        self._image_open_sig.connect(self._on_image_open)
        self._video_close_sig.connect(self._on_video_close)
        self._video_mute_sig.connect(self._on_video_mute)
        self._video_seek_sig.connect(self._on_video_seek)
        self._video_pause_sig.connect(self._on_video_pause)
        self._clipboard_sig.connect(self._show_clipboard_panel)
        self._wake_dl_sig.connect(self._on_wake_install_done)
        self._quiz_sig.connect(self._show_quiz)
        self._quiz_hide_sig.connect(self._hide_quiz)
        self._review_sig.connect(self._show_review)
        self._cam_stop = threading.Event()

        # Camera preview overlay (child of central widget, positioned in resizeEvent)
        self._cam_preview = _CameraPreview(self.centralWidget())

        # Clipboard panel (child of central widget, bottom-center)
        self._clipboard_panel = ClipboardPanel(self.centralWidget())
        self._clipboard_panel.action_requested.connect(self._on_clipboard_action)
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        # What covers the window while a plugin holds the input lock
        # (core/inputlock) - Face Lock until it has seen the owner.
        from gui.lock_screen import LockScreen
        self._lock_screen = LockScreen(self.centralWidget())

        self._overlay: SetupOverlay | None = None
        self._ready = self._check_config()
        if not self._ready:
            self._show_setup()

        sc_mute = QShortcut(QKeySequence("F4"), self)
        sc_mute.activated.connect(self._toggle_mute)
        sc_full = QShortcut(QKeySequence("F11"), self)
        sc_full.activated.connect(self._toggle_fullscreen)
        sc_intr = QShortcut(QKeySequence("Escape"), self)
        sc_intr.activated.connect(self._do_interrupt)

        # Mark 58: the start-up build, and the lines from the panels to the core.
        self._appearance_overlay = None
        LOOK.on_change(lambda _k: self._on_look_changed(_k))
        from core import phone_agenda
        self._cloud_look_sig.connect(self._receive_cloud_look)
        phone_agenda.on_appearance=self._cloud_look_sig.emit
        QTimer.singleShot(0, self._update_connectors)
        from gui import boot, fx
        fx.install_glass()
        QTimer.singleShot(3000, fx.start_lens)
        if LOOK.get("boot", True) and LOOK.motion:
            QTimer.singleShot(0, lambda: boot.Splash(self, self._start_boot))
        else:
            QTimer.singleShot(0, self._start_boot)

    def _show_camera_frame(self, img_bytes: bytes):
        """Slot — display camera preview overlay (main thread)."""
        self._cam_preview.show_frame(img_bytes)
        cw = self.centralWidget()
        pw = _CameraPreview._W
        ph = self._cam_preview.height()
        self._cam_preview.setGeometry(
            cw.width() - self._right_panel.width() - pw - 22,
            cw.height() - ph - 28,
            pw, ph,
        )

    # --- Live camera stream in HUD area ------------------------------------
    def _on_cam_stream(self, start: bool) -> None:
        if start:
            self._hud_cam_stack.setCurrentIndex(1)
        else:
            self._hud_cam_stack.setCurrentIndex(0)
            self._cam_live_lbl.clear()

    def _on_cam_frame(self, data: bytes) -> None:
        px = QPixmap()
        px.loadFromData(data)
        if not px.isNull():
            w, h = self._cam_live_lbl.width(), self._cam_live_lbl.height()
            if w > 1 and h > 1:
                self._cam_live_lbl.setPixmap(
                    px.scaled(w, h,
                              Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)
                )

    def start_camera_stream(self) -> None:
        self._cam_stop.clear()
        self._cam_stream_sig.emit(True)
        t = threading.Thread(target=self._cam_loop, daemon=True, name="cam-stream")
        t.start()

    def _cam_loop(self) -> None:
        try:
            import cv2
            # Reuse camera index detected by screen_processor (cached in api_keys.json)
            cam_idx = 0
            try:
                import json as _j
                cfg = _j.loads((CONFIG_DIR / "api_keys.json").read_text())
                cam_idx = int(cfg.get("camera_index", 0))
            except Exception:
                pass
            try:
                backend = cv2.CAP_DSHOW if _OS == "Windows" else cv2.CAP_ANY
            except AttributeError:
                backend = 0
            cap = cv2.VideoCapture(cam_idx, backend)
            if not cap.isOpened():
                cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return
            # warm-up frames
            for _ in range(5):
                cap.read()
            while not self._cam_stop.wait(0.033) and cap.isOpened():
                ret, frame = cap.read()
                if ret and frame is not None:
                    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
                    self._cam_frame_sig.emit(buf.tobytes())
            cap.release()
        except Exception as e:
            print(f"[Camera] Stream error: {e}")
        finally:
            self._cam_stream_sig.emit(False)

    def stop_camera_stream(self) -> None:
        self._cam_stop.set()

    # --- Video in the HUD area ---------------------------------------------
    #
    # Everything below runs on the Qt thread. Plugins and the assistant reach it
    # through the signals above, the same way every other panel is driven, so a
    # background thread never touches a widget.
    def _on_video_open(self, source: str, title: str, muted: bool,
                       audio_source: str = "") -> None:
        if not HAVE_VIDEO or not self._video_player:
            self._log.append_log("SYS: Video playback is not available in this Qt "
                           "install.")
            return
        # A video and the live camera cannot share the centre of the HUD.
        self._cam_stop.set()

        # A video's title is in its own language; left as written (see _show_content).
        self._video_title.setText(f"▶  {(title[:44] if title else 'VIDEO')}")
        self._video_split = bool(audio_source)
        self._video_kind = "video"
        self._video_pos_ms = self._video_dur_ms = 0
        self._video_paused = False
        # A picture may be on the surface; the two share it and only one can
        # be visible.
        self._image_item.setVisible(False)
        self._image_item.setPixmap(QPixmap())
        if self._video_item is not None:
            self._video_item.setVisible(True)
        self._video_mute_btn.setVisible(True)
        self._set_video_muted(bool(muted))

        url = (QUrl.fromLocalFile(source) if Path(source).exists()
               else QUrl(source))
        self._video_player.setSource(url)
        if self._video_split:
            self._video_sound.setSource(QUrl(audio_source))
        self._hud_cam_stack.setCurrentIndex(2)
        self._video_on = True
        # Re-run now that the video counts as playing: _set_video_muted ran
        # before this line and saw no video, so its mic check was a no-op.
        self._sync_mic_for_video()
        self._video_player.play()
        if self._video_split:
            self._video_sound.play()
            self._video_sync.start()

    def _on_image_open(self, path: str, title: str) -> None:
        """Put a still picture where the avatar sits.

        It shares the video's surface rather than adding a fourth page to the
        stack, for the reason the video shared the camera's: something takes
        the centre of the HUD for a while and then gives it back, and one
        mechanism for that cannot contradict itself. The close button, the
        stop command and the camera interlock all work on a picture already,
        because they were never about video.
        """
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self._log.append_log(
                f"SYS: '{Path(path).name}' could not be shown — this Qt build "
                f"does not read that image format."
            )
            return

        self._cam_stop.set()            # the camera cannot share the centre
        if self._video_sync:
            self._video_sync.stop()
        for p in (self._video_player, self._video_sound):
            if p:
                p.stop()
                p.setSource(QUrl())
        self._video_split = False
        self._video_kind = "image"
        # Silence first: a video whose sound was on has the microphone closed,
        # and the picture replacing it must hand the microphone back.
        self._set_video_muted(True)
        self._video_mute_btn.setVisible(False)

        if self._video_item is not None:
            self._video_item.setVisible(False)
        self._image_item.setPixmap(pixmap)
        self._image_item.setVisible(True)
        self._video_title.setText(f"◧  {(title[:44] if title else 'PICTURE')}")
        self._hud_cam_stack.setCurrentIndex(2)
        self._video_on = True
        self._sync_mic_for_video()
        self._fit_video()

    def _fit_video(self, *_a) -> None:
        """Size whatever is on the surface to the panel, keeping its shape."""
        if not self._video_widget:
            return
        try:
            showing_image = self._image_item.isVisible()
            item = self._image_item if showing_image else self._video_item
            if item is None:
                return
            native = (QSizeF(self._image_item.pixmap().size()) if showing_image
                      else self._video_item.nativeSize())
            if native.isEmpty():
                return
            view = self._video_widget.viewport().size()
            scale = min(view.width() / native.width(),
                        view.height() / native.height())
            if showing_image:
                # A pixmap item has no setSize, so it is scaled instead — and
                # capped, because a thumbnail blown up to fill the panel looks
                # broken rather than large.
                item.setScale(min(scale, 2.0))
            else:
                item.setSize(QSizeF(native.width() * scale,
                                    native.height() * scale))
            self._video_scene.setSceneRect(item.sceneBoundingRect())
            self._video_widget.centerOn(item)
        except Exception:
            pass

    def _on_video_close(self) -> None:
        if self._video_sync:
            self._video_sync.stop()
        for p in (self._video_player, self._video_sound):
            if p:
                p.stop()
                p.setSource(QUrl())
        self._video_split = False
        self._video_on = False
        self._video_kind = ""
        self._image_item.setVisible(False)
        self._image_item.setPixmap(QPixmap())   # a full-resolution photo is MB
        if self._video_item is not None:
            self._video_item.setVisible(True)
        self._video_mute_btn.setVisible(True)
        self._hud_cam_stack.setCurrentIndex(0)
        self._sync_mic_for_video()      # gives the microphone back

    def _set_video_muted(self, muted: bool) -> None:
        """Silence whichever output is carrying the sound for this video."""
        muted = bool(muted)
        if self._video_audio:
            # When the sound is a separate stream this player has none, but
            # muting it too costs nothing and keeps the two paths identical.
            self._video_audio.setMuted(muted)
        if self._video_sound_out:
            self._video_sound_out.setMuted(muted)
        self._sync_video_mute_btn()
        self._sync_mic_for_video()

    def _on_video_mute(self, muted: bool) -> None:
        self._set_video_muted(muted)

    def _sync_mic_for_video(self) -> None:
        """Close the microphone while the video is making sound.

        JARVIS subtracts its OWN output from the microphone — that is what
        core/echo.py does — but a video plays through a different output
        entirely, so the guard has never heard of it and the assistant answers
        the film. There is no arrangement in which an open microphone and a
        loudspeaker in the same room do not do that.

        So the microphone closes for exactly as long as the sound is on, and
        opens again by itself the moment it goes off or the video is closed.
        Only if JARVIS closed it: a microphone the user muted themselves stays
        muted, and pressing the mute key during a video hands the decision back
        to them for good.
        """
        sound_on = bool(self._video_on and self._video_sound_out
                        and not self._video_sound_out.isMuted())
        if sound_on and not self._muted:
            self._video_auto_muted = True
            self._set_muted(True, "The video's sound is on — silence it, close "
                                  "it, or press F4 to talk. Typing still works.")
        elif not sound_on and self._video_auto_muted:
            self._video_auto_muted = False
            self._set_muted(False, "The video is quiet again.")

    def _sync_video_sound(self) -> None:
        """Keep the separate soundtrack in step with the picture.

        Two players started at the same moment do not stay together: they buffer
        independently, and measured on a real stream they were about half a
        second apart after nine seconds. So the sound is nudged back to the
        picture whenever it drifts far enough to hear — and only then, because
        correcting a smaller gap is itself audible.
        """
        if not (self._video_split and self._video_sound and self._video_player):
            return
        try:
            if self._video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                return
            drift = self._video_sound.position() - self._video_player.position()
            if abs(drift) > 300:
                self._video_sound.setPosition(self._video_player.position())
        except Exception:
            pass

    def _sync_video_mute_btn(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        muted = bool(out and out.isMuted())
        self._video_mute_btn.setText("Audio spento" if muted else "Audio attivo")

    def _toggle_video_mute(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        if out:
            self._set_video_muted(not out.isMuted())

    def _on_video_error(self, *_a) -> None:
        err = ""
        try:
            err = self._video_player.errorString()
        except Exception:
            pass
        self._log.append_log(f"SYS: The video could not be played{(' — ' + err) if err else ''}.")
        self._on_video_close()

    def stop_video(self) -> None:
        self._video_close_sig.emit()

    def video_is_playing(self) -> bool:
        return bool(self._video_on)

    # ── position and pause, asked for by voice ───────────────────────────────
    # "Skip ahead 30 seconds", "go to 1:20", "pause it": the player knows exactly
    # where it is, so these are exact — unlike a seek sent as arrow keys to some
    # other application.

    def _on_video_position(self, ms: int) -> None:
        self._video_pos_ms = int(ms)

    def _on_video_duration(self, ms: int) -> None:
        self._video_dur_ms = int(ms)

    def _on_video_playback(self, state) -> None:
        self._video_paused = state == QMediaPlayer.PlaybackState.PausedState

    def _on_video_seek(self, seconds: float, relative: bool) -> None:
        p = self._video_player
        if not (HAVE_VIDEO and p and self._video_on and getattr(self, "_video_kind", "") == "video"):
            return
        target = p.position() + seconds * 1000 if relative else seconds * 1000
        duration = p.duration()
        if duration > 0:
            target = min(target, max(0, duration - 500))
        target = int(max(0, target))
        p.setPosition(target)
        if self._video_split and self._video_sound:
            self._video_sound.setPosition(target)
        self._video_pos_ms = target

    def _on_video_pause(self, paused: bool) -> None:
        if not (HAVE_VIDEO and self._video_player and self._video_on
                and getattr(self, "_video_kind", "") == "video"):
            return
        players = [self._video_player] + ([self._video_sound] if self._video_split and self._video_sound else [])
        for player in players:
            player.pause() if paused else player.play()
        if self._video_split and self._video_sync:
            if paused:
                self._video_sync.stop()
            else:
                self._video_sync.start()

    def video_state(self) -> dict:
        """What is on the display: kind ('video' | 'image' | ''), position and
        duration in seconds, paused. Safe to read from any thread."""
        kind = getattr(self, "_video_kind", "") if self._video_on else ""
        return {"kind": kind,
                "position": getattr(self, "_video_pos_ms", 0) / 1000.0,
                "duration": getattr(self, "_video_dur_ms", 0) / 1000.0,
                "paused": bool(getattr(self, "_video_paused", False))}

    # ------------------------------------------------------------------
    # Icon generation — arc-reactor style, rendered with Pillow
    # ------------------------------------------------------------------
    @staticmethod
    def _build_jarvis_icon(out_path: Path) -> bool:
        """
        Render a JARVIS arc-reactor icon at 4× resolution and downsample
        for crisp results at all sizes. Saves a multi-res .ico to out_path.
        Returns True on success.
        """
        try:
            import math
            import PIL.Image
            import PIL.ImageDraw
            import PIL.ImageFilter
        except ImportError:
            return False

        CYAN   = (0, 212, 255)
        DIM    = (0, 100, 140)
        DARK   = (0, 6, 10)
        GLOW   = (0, 160, 200)
        WHITE  = (220, 240, 255)

        def _render(sz: int) -> PIL.Image.Image:
            S  = sz * 4                     # draw at 4× then downscale
            img = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d   = PIL.ImageDraw.Draw(img)
            cx = cy = S // 2

            # ── filled background circle ──────────────────────────────────
            R = S // 2 - 2
            d.ellipse([cx-R, cy-R, cx+R, cy+R], fill=(*DARK, 255))

            # ── outer border ring ─────────────────────────────────────────
            lw = max(2, S // 40)
            d.ellipse([cx-R, cy-R, cx+R, cy+R],
                      outline=(*CYAN, 220), width=lw)

            # ── mid decorative ring ───────────────────────────────────────
            R2 = int(R * 0.72)
            d.ellipse([cx-R2, cy-R2, cx+R2, cy+R2],
                      outline=(*DIM, 180), width=max(1, lw // 2))

            # ── 6 radial spokes (hex bolt) ────────────────────────────────
            R_inner = int(R * 0.30)
            R_outer = int(R * 0.62)
            spoke_w = max(1, S // 80)
            for i in range(6):
                angle = math.radians(i * 60 - 30)
                x1 = cx + int(R_inner * math.cos(angle))
                y1 = cy + int(R_inner * math.sin(angle))
                x2 = cx + int(R_outer * math.cos(angle))
                y2 = cy + int(R_outer * math.sin(angle))
                d.line([x1, y1, x2, y2], fill=(*GLOW, 200), width=spoke_w)

            # ── 6 tick marks on outer ring ────────────────────────────────
            for i in range(6):
                angle = math.radians(i * 60)
                for dr in range(lw * 2):
                    rx = (R - lw - dr)
                    d.point(
                        [cx + int(rx * math.cos(angle)),
                         cy + int(rx * math.sin(angle))],
                        fill=(*WHITE, 220),
                    )

            # ── inner glowing ring ────────────────────────────────────────
            Ri = int(R * 0.26)
            d.ellipse([cx-Ri, cy-Ri, cx+Ri, cy+Ri],
                      outline=(*CYAN, 255), width=max(2, lw))

            # ── bright glow soft blur applied before core ─────────────────
            # (draw a slightly larger cyan circle on a separate layer)
            glow_layer = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            gd = PIL.ImageDraw.Draw(glow_layer)
            Rc = int(R * 0.13)
            gd.ellipse([cx-Rc*2, cy-Rc*2, cx+Rc*2, cy+Rc*2],
                       fill=(*CYAN, 110))
            glow_layer = glow_layer.filter(PIL.ImageFilter.GaussianBlur(S // 14))
            img = PIL.Image.alpha_composite(img, glow_layer)
            d   = PIL.ImageDraw.Draw(img)

            # ── core dot ──────────────────────────────────────────────────
            d.ellipse([cx-Rc, cy-Rc, cx+Rc, cy+Rc], fill=(*WHITE, 255))

            # ── downscale to target size ──────────────────────────────────
            return img.resize((sz, sz), PIL.Image.LANCZOS)

        try:
            sizes  = [256, 128, 64, 48, 32, 16]
            frames = [_render(s) for s in sizes]
            frames[0].save(
                out_path,
                format="ICO",
                append_images=frames[1:],
                sizes=[(s, s) for s in sizes],
            )
            return True
        except Exception as e:
            print(f"[Shortcut] ⚠️  Icon generation failed: {e}")
            return False

    @staticmethod
    def _create_lnk_windows(lnk: str, target: str, args: str,
                             work_dir: str, icon_loc: str) -> None:
        """
        Create a Windows .lnk shortcut WITHOUT launching PowerShell or cmd.
        Tries win32com (pywin32) first; falls back to wscript.exe + VBScript.
        wscript.exe is a GUI-mode host — it never opens a console window.
        """
        # ── Option 1: pywin32 (pure Python COM, zero subprocess) ──────────
        try:
            from win32com.client import Dispatch   # type: ignore
            sh = Dispatch("WScript.Shell")
            sc = sh.CreateShortCut(lnk)
            sc.TargetPath       = target
            sc.Arguments        = f'"{args}"'
            sc.WorkingDirectory = work_dir
            sc.Description      = "J.A.R.V.I.S AI Assistant"
            sc.IconLocation     = icon_loc
            sc.save()
            return
        except ImportError:
            pass

        # ── Option 2: wscript.exe + VBScript (always available on Windows,
        #    GUI-mode executable — never opens a console window) ────────────
        vbs = "\n".join([
            'Set ws = CreateObject("WScript.Shell")',
            f'Set sc = ws.CreateShortcut("{lnk}")',
            f'sc.TargetPath = "{target}"',
            f'sc.Arguments = Chr(34) & "{args}" & Chr(34)',
            f'sc.WorkingDirectory = "{work_dir}"',
            'sc.Description = "J.A.R.V.I.S AI Assistant"',
            f'sc.IconLocation = "{icon_loc}"',
            'sc.Save',
        ])
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".vbs")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(vbs)
            proc = subprocess.Popen(
                ["wscript.exe", "/nologo", tmp],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
            )
            proc.wait(timeout=10)
        finally:
            try:
                os.unlink(tmp)
            except Exception:
                pass

    @staticmethod
    def _get_desktop_dir() -> Path:
        """
        Resolve the user's REAL desktop directory instead of assuming
        ~/Desktop, which breaks when:
          • OneDrive "Known Folder Move" relocates the desktop
            (C:/Users/x/OneDrive/Desktop) — very common on Win 10/11;
          • the XDG desktop is localized on Linux (~/Masaüstü,
            ~/Schreibtisch, ~/Bureau, …).
        Falls back to ~/Desktop only as a last resort.
        """
        home = Path.home()
        _os = platform.system()

        if _os == "Windows":
            # ── 1) SHGetKnownFolderPath(FOLDERID_Desktop) — the canonical
            #       answer; follows OneDrive redirection. No dependencies. ──
            try:
                import ctypes
                from ctypes import wintypes

                class _GUID(ctypes.Structure):
                    _fields_ = [("Data1", wintypes.DWORD),
                                ("Data2", wintypes.WORD),
                                ("Data3", wintypes.WORD),
                                ("Data4", ctypes.c_ubyte * 8)]

                # FOLDERID_Desktop {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
                fid = _GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                            (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9,
                                                 0x9A, 0x87, 0xC6, 0x41))
                buf = ctypes.c_wchar_p()
                if ctypes.windll.shell32.SHGetKnownFolderPath(
                        ctypes.byref(fid), 0, None, ctypes.byref(buf)) == 0:
                    p = Path(buf.value)
                    ctypes.windll.ole32.CoTaskMemFree(buf)
                    if p.is_dir():
                        return p
            except Exception:
                pass

            # ── 2) Registry: User Shell Folders (may contain %VARS%) ──────
            try:
                import winreg
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion"
                        r"\Explorer\User Shell Folders") as key:
                    val, _t = winreg.QueryValueEx(key, "Desktop")
                p = Path(os.path.expandvars(val))
                if p.is_dir():
                    return p
            except Exception:
                pass

        elif _os == "Linux":
            # ── xdg-user-dir honours localized names (~/Masaüstü, …) ──────
            try:
                out = subprocess.run(["xdg-user-dir", "DESKTOP"],
                                     capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
                p = Path(out.stdout.strip())
                if out.stdout.strip() and p != home and p.is_dir():
                    return p
            except Exception:
                pass
            try:
                cfg = home / ".config" / "user-dirs.dirs"
                for line in cfg.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line.startswith("XDG_DESKTOP_DIR"):
                        val = line.split("=", 1)[1].strip().strip('"')
                        p = Path(val.replace("$HOME", str(home)))
                        if p != home and p.is_dir():
                            return p
            except Exception:
                pass

        # macOS: ~/Desktop is always the real path (localization is
        # display-only). Everything else lands here as a last resort.
        return home / "Desktop"

    def _create_desktop_shortcut(self):
        """
        Create a desktop shortcut on Windows / macOS / Linux.
        Never opens a terminal, console, or PowerShell window on any platform.
        """
        import stat as _stat
        script  = Path(__file__).resolve().parent.parent / "main.py"
        python  = Path(sys.executable)
        desktop = self._get_desktop_dir()

        # Arc-reactor icon (.ico — also exported as .png for Linux/macOS)
        ico_path = Path(__file__).resolve().parent.parent / "config" / "jarvis.ico"
        if not ico_path.exists():
            self._build_jarvis_icon(ico_path)

        try:
            _os = platform.system()

            # ── Windows ───────────────────────────────────────────────────────
            if _os == "Windows":
                pythonw  = python.parent / "pythonw.exe"
                target   = str(pythonw if pythonw.exists() else python)
                lnk      = str(desktop / "J.A.R.V.I.S.lnk")
                icon_loc = str(ico_path) if ico_path.exists() else f"{target},0"
                self._create_lnk_windows(lnk, target, str(script),
                                         str(script.parent), icon_loc)

            # ── macOS — proper .app bundle (no Terminal window) ───────────────
            elif _os == "Darwin":
                app     = desktop / "J.A.R.V.I.S.app"
                mac_dir = app / "Contents" / "MacOS"
                res_dir = app / "Contents" / "Resources"
                mac_dir.mkdir(parents=True, exist_ok=True)
                res_dir.mkdir(exist_ok=True)

                # Launcher executable (bash — runs as background process,
                # macOS does NOT open Terminal for executables inside .app bundles)
                launcher = mac_dir / "JARVIS"
                launcher.write_text(
                    "#!/usr/bin/env bash\n"
                    f'cd "{script.parent}"\n'
                    f'exec "{python}" "{script}"\n'
                )
                launcher.chmod(launcher.stat().st_mode
                               | _stat.S_IEXEC | _stat.S_IXGRP | _stat.S_IXOTH)

                # Minimal Info.plist (required for .app recognition)
                (app / "Contents" / "Info.plist").write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0"><dict>\n'
                    '  <key>CFBundleExecutable</key><string>JARVIS</string>\n'
                    '  <key>CFBundleIdentifier</key>'
                    '<string>com.jarvis.assistant</string>\n'
                    '  <key>CFBundleName</key><string>J.A.R.V.I.S</string>\n'
                    '  <key>CFBundlePackageType</key><string>APPL</string>\n'
                    '  <key>CFBundleVersion</key><string>1.0</string>\n'
                    '</dict></plist>\n'
                )

                # Optional: copy icon as .icns (skip silently if Pillow is missing)
                try:
                    import PIL.Image
                    icns = res_dir / "AppIcon.icns"
                    PIL.Image.open(ico_path).save(icns, format="ICNS")
                    # Inject icon reference into plist
                    plist = app / "Contents" / "Info.plist"
                    txt = plist.read_text()
                    plist.write_text(
                        txt.replace(
                            '</dict></plist>',
                            '  <key>CFBundleIconFile</key>'
                            '<string>AppIcon</string>\n</dict></plist>\n',
                        )
                    )
                except Exception:
                    pass  # icon is optional

            # ── Linux — .desktop file (Terminal=false, no console) ────────────
            else:
                # Export .ico → .png for better desktop integration
                png_path = ico_path.with_suffix(".png")
                if not png_path.exists() and ico_path.exists():
                    try:
                        import PIL.Image
                        PIL.Image.open(ico_path).resize(
                            (256, 256), PIL.Image.LANCZOS
                        ).save(png_path, format="PNG")
                    except Exception:
                        png_path = ico_path  # fallback to .ico

                icon_line = f"Icon={png_path}\n" if png_path.exists() else ""
                desk = desktop / "J.A.R.V.I.S.desktop"
                desk.write_text(
                    "[Desktop Entry]\n"
                    "Name=J.A.R.V.I.S\n"
                    f"Exec={python} {script}\n"
                    f"Path={script.parent}\n"
                    "Type=Application\n"
                    "Terminal=false\n"
                    "Categories=Utility;\n"
                    + icon_line
                )
                desk.chmod(desk.stat().st_mode | 0o755)

            self._log.append_log("SYS: Desktop shortcut created.")
        except Exception as e:
            self._log.append_log(f"ERR: Shortcut failed — {e}")

    def _toggle_fullscreen(self):
        if self._immersive:
            self._set_immersive(False)
            if getattr(self,"_previous_max",False):
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._previous_max = self.isMaximized()
            self._workspace("home")
            self._tools.setChecked(False)
            self._close_controls()
            self._close_setup()
            self.showFullScreen()
            self._set_immersive(True)

    def _set_immersive(self, on):
        if self._immersive == on:
            return
        from PyQt6.QtGui import QCursor
        self._immersive = self.hud.immersive = on
        root=self.centralWidget().layout()
        self.navigation.setVisible(not on)
        self._fs_btn.setToolTip("Esci dalla modalità immersiva  [F11]" if on else "Modalità immersiva  [F11]")
        if on:
            for widget in (self._header,self._cmd_panel):
                root.removeWidget(widget)
                widget.raise_()
            self._pointer=QCursor.pos()
            self._show_until=time.monotonic()+2.3
            self._reveal_timer.start()
        else:
            self._reveal_timer.stop()
            root.insertWidget(0,self._header)
            root.insertWidget(root.indexOf(self._dock),self._cmd_panel)
            self._header.show()
            self._cmd_panel.show()
        self._fit_side_columns()

    def _poll_pointer(self):
        from PyQt6.QtGui import QCursor
        pos=QCursor.pos()
        if pos!=self._pointer:
            self._show_until=time.monotonic()+2.3
            self._pointer=pos
        show=(time.monotonic()<self._show_until or self._tools.isChecked() or
              bool(self._input.text()) or self._header.underMouse() or self._cmd_panel.underMouse())
        self._header.setVisible(show)
        self._cmd_panel.setVisible(show)


    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "board"):
            self._tick_clock()

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "board"):
            self._tick_clock()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_side_columns()
        cw = self.centralWidget()
        for ov in self._popups():
            if ov.isVisible():
                self._fit_popup(ov)
        # Camera preview — bottom-right corner of the center/HUD area
        pw = _CameraPreview._W
        ph = self._cam_preview.height() or _CameraPreview._H
        self._cam_preview.setGeometry(
            cw.width() - self._right_panel.width() - pw - 22,
            cw.height() - ph - 28,
            pw, ph,
        )
        # Clipboard panel — bottom-center
        if hasattr(self, '_clipboard_panel') and self._clipboard_panel.isVisible():
            self._position_clipboard_panel()
        # Quick drawer — reposition if open
        if hasattr(self, '_quick_drawer') and self._quick_drawer.isVisible():
            self._position_quick_drawer()
        if hasattr(self, '_ctrl_drawer') and self._ctrl_drawer.isVisible():
            self._position_ctrl_drawer()
        self._fit_video()
        QTimer.singleShot(0, self._update_connectors)

    def _update_metrics(self):
        snap = _metrics.snapshot()

        self.board.sample(snap)
        self._resources.sample(snap)
        tmp = snap["tmp"]
        self._row_temp.set_value(f"{tmp:.0f} °C" if tmp >= 0 else "—")

        # NET in MB/s: the graph scales itself, the panel header carries the figure
        net = snap["net"]
        self._net_spark.push(net)
        rate = f"{net * 1024:.0f} KB/s" if net < 1.0 else f"{net:.1f} MB/s"
        self._net_panel.set_code(rate)
        self._row_net.set_value(rate)
        self._row_uptime.set_value(snap["uptime"], "GREEN")
        self._row_proc.set_value(str(snap["pids"]) if snap["pids"] > 0 else "--")
        self._update_connectors()

    def _build_header(self) -> QWidget:
        from gui.glass import Button, Selector
        from gui.studio import Sidebar, Key, date_line
        self.navigation = Sidebar(self)
        self._header = QWidget()
        row = QHBoxLayout(self._header)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(6)
        self._collapse = Key("collapse","Riduci o espandi la barra laterale",self._fold)
        row.addWidget(self._collapse)
        self.heading = QLabel("Assistente")
        self.heading.setFont(px_font(19,QFont.Weight.DemiBold))
        self.heading.setStyleSheet("color:#f8f8fa")
        row.addWidget(self.heading)
        row.addStretch()
        self._top_clock = QLabel(date_line())
        self._top_clock.setFont(px_font(13))
        self._top_clock.setStyleSheet("color:#a7a7ac")
        row.addWidget(self._top_clock)
        row.addSpacing(10)
        self._selector = Selector()
        self._selector.picked.connect(self._choose_scene)
        self._tools = Key("tune","Strumenti e voce  [Ctrl+,]",check=True)
        self._fs_btn = Key("full","Modalità immersiva  [F11]",self._toggle_fullscreen)
        row.addWidget(Key("device","Collega un dispositivo",self._open_remote))
        row.addWidget(self._tools)
        row.addWidget(self._fs_btn)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._tools.click)
        # These controls float over the canvas; opening a tray never moves the orb.
        host = self.centralWidget()
        self._system_btn = Button("chip", "Sistema", 108, plain=True)
        self._home_sleep = Button("sleep", "Riposo", 100, plain=True)
        self._home_sleep.clicked.connect(self._tap_wake_manual)
        self._home_sleep.setToolTip("Metti Jarvis a riposo")
        self._journal_btn = Button("chat", "Registro", 108, plain=True)
        self._activity_btn = Button("history", "Attività", 114, plain=True)
        for button in (self._system_btn, self._home_sleep, self._journal_btn, self._activity_btn):
            button.setParent(host)
        for button in (self._system_btn, self._journal_btn):
            button.setCheckable(True)
            button.toggled.connect(self._fit_side_columns)
        self._activity_btn.clicked.connect(lambda: self._open_activity())
        QShortcut(QKeySequence("Ctrl+Shift+A"), self).activated.connect(self._open_activity)
        return self._header

    def _fold(self):
        self.navigation.folded = not self.navigation.folded
        self._fit_side_columns()

    def _workspace(self, key):
        from core import inputlock
        if inputlock.held():
            key = "home"
        if self._immersive and key!="home":
            self._set_immersive(False)
        self._day = key == "day"
        index = ("home","report","agent").index("home" if self._day else key)
        if not self._day:
            self._system_btn.setChecked(False)
            self._journal_btn.setChecked(False)
        if self.workspace.currentIndex()==1 and index==0:
            self.hud.clear_scene()
            self.hud.sculpture.last = self.report.sculpture.last
            self.hud.sculpture.target = None
        self.navigation.select(key)
        self.heading.setText(self.navigation.names[key])
        self.workspace.setCurrentIndex(index)
        for button in (self._system_btn,self._journal_btn,self._activity_btn,self._home_sleep):
            button.setVisible(self._day)
        if index:
            self._close_setup()
            self._close_controls()
        self._selector.setVisible(index == 0)
        if key == "report":
            self.report.begin()
        self._fit_side_columns()

    def _toggle_tools(self, visible):
        if not visible:
            self._close_setup()
            self._close_controls()
        self._dock.setVisible(visible)
        self._fit_side_columns()

    def _visualize(self, scene):
        from core import inputlock
        if inputlock.held():
            return
        if scene["kind"] == "report":
            if self.report.isVisible():
                return
            self._workspace("report")
            return
        if self.workspace.currentIndex()==0 and self._hud_cam_stack.currentWidget() is self.hud:
            self.hud.present(scene)

    def _sync_scene(self):
        self._selector.select(self.hud.active_style)
        self.hud.update()

    def _choose_scene(self, name):
        self.hud.clear_scene()
        self._workspace("home")
        if LOOK.get("orb") == name:
            self._sync_scene()
        else:
            LOOK.set("orb", name)

    def _show_caption(self, text):
        speaker, _, content = text.partition(":")
        if speaker.strip().lower() not in ("you", "jarvis", self._assistant_name.lower(), "err"):
            return
        reply = speaker.strip().lower() not in ("you", "err")
        self._caption.display(content,reply)
        if reply:
            self.hud.describe(content)
        elif speaker.strip().lower() == "you":
            from plugins.visual_scene import requests_report
            if requests_report(content) and not self._current_file:
                self._visualize({"kind":"report"})

    def _tick_clock(self):
        from core import inputlock
        from gui.studio import date_line
        self._top_clock.setText(date_line()+"     "+time.strftime("%H:%M"))
        if inputlock.held() and self.hud.scene:
            self.hud.clear_scene()
        if (self.workspace.currentIndex() or self._day) and inputlock.held():
            self._workspace("home")
        if getattr(self,"_speaker_name",""):
            from core import inputlock
            if self._muted or inputlock.held():
                self._show_speaker("")
        self.board.left.update()
        self._sync_highlights()
        if self.wake_get_state:
            self._sync_home_sleep(self._wake_state()["awake"])

    def _sync_home_sleep(self, awake):
        label = "Riposo" if awake else "Sveglia"
        if self._home_sleep.text() != label:
            self._home_sleep.setText(label)
            self._home_sleep.set_look("sleep" if awake else "wake", label, None)
            self._home_sleep.setToolTip("Metti Jarvis a riposo" if awake else "Risveglia Jarvis")

    @staticmethod
    def _subtitle(display: str) -> str:
        return ("Just A Rather Very Intelligent System"
                if display.replace(".", "") == "JARVIS" else "Personal AI Assistant")

    def _fit_side_columns(self) -> None:
        """Side columns grow with the window, within limits, so the centre keeps
        the space a larger window was opened for."""
        W = self.width()
        if hasattr(self, "_left_panel"):
            self._left_panel.setFixedWidth(max(265, min(330, int(W * 0.22))))
        if hasattr(self, "_right_panel"):
            self._right_panel.setFixedWidth(max(300, min(420, int(W * 0.23))))
        if hasattr(self, "_net_panel"):
            self._net_panel.setVisible(LOOK.module_on("network"))
        if hasattr(self, "_status_panel"):
            self._status_panel.setVisible(LOOK.module_on("status"))
        if hasattr(self, "_sys_panel"):
            self._sys_panel.setVisible(LOOK.module_on("systems"))
        if hasattr(self, "_apps_panel"):
            self._apps_panel.setVisible(_OS == "Windows" and LOOK.module_on("windows"))
        if hasattr(self, "_tasks_panel"):
            self._tasks_panel.setVisible(LOOK.module_on("tasks"))
        if hasattr(self, "_cmd_panel"):
            from gui.fx import enter_panel
            opening = self._system_tray.isHidden() and self._system_btn.isChecked()
            journal = self._right_panel.isHidden() and self._journal_btn.isChecked()
            self._system_tray.setVisible(self._system_btn.isChecked())
            self._system_tray.setFixedWidth(self._left_panel.width()+12)

            for control in (self._system_btn,self._journal_btn,self._activity_btn,self._home_sleep):
                control.setVisible(self._day)

            self._top_clock.setVisible(W >= 900)
            self._right_panel.setVisible(self._journal_btn.isChecked())
            if opening:
                enter_panel(self._system_tray,"left")
            if journal:
                enter_panel(self._right_panel,"right")
            if hasattr(self, "board"):
                self.board.left.setVisible(self._day and not self._system_btn.isChecked())
                self.board.right.setVisible(self._day and not self._journal_btn.isChecked())
            # Keep controls inside the visible TV area, even with overscan.
            inset = max(0, round(W*.035)-24) if self.isFullScreen() else 0
            edge = max(0, round(self.height()*.035)-10) if self.isFullScreen() else 0
            compact = self.height() < 760
            gap = 14 if W<1090 else 26
            left = inset + self.navigation.fit(W,self.height(),inset,edge) + gap
            self.centralWidget().layout().setContentsMargins(left,edge,inset+gap,edge+gap)
            self._collapse.setVisible(W>=1090 and not self._immersive)
            self._header.setFixedHeight((58 if compact else 74) + (26 if self.isFullScreen() else 0))
            self._header.layout().setContentsMargins(0,26 if self.isFullScreen() else 0,0,0)
            self._dock.setFixedHeight(58 if compact else 68)
            self.hud.overview = self._day
            self.hud.update()
            self._sync_highlights()
            if self._immersive:
                self.centralWidget().layout().setContentsMargins(0,0,0,70)
                self._header.setGeometry(24,0,W-48,self._header.height())
                width=min(W-56,780)
                height=self._cmd_panel.sizeHint().height()
                self._cmd_panel.setGeometry((W-width)//2,self.height()-height-18,width,height)
            y = edge + self._header.height() + 6
            self._system_btn.move(left+4, y)
            self._home_sleep.move(left+116, y)
            self._journal_btn.move(W-inset-gap-112, y)
            self._activity_btn.move(W-inset-gap-232, y)
        QTimer.singleShot(0, self._update_connectors)

    def _sync_highlights(self):
        if not hasattr(self, "highlights"):
            return
        home = self.workspace.currentIndex()==0 and not self._day and self._hud_cam_stack.currentIndex()==0
        clear = self._content_panel.isHidden() and self._quiz_panel.isHidden()
        free = self.height() - (0 if self._dock.isHidden() else 68) - (72 if self.isFullScreen() else 0)
        self.highlights.setFixedHeight(max(126,min(168,int(free*.18))))
        self.highlights.setVisible(home and clear and free>=662 and not self._immersive)
        self.hud.studio = self._caption.home = home and clear
        self._caption.immersive=self._immersive
        self._caption.setFixedHeight(72 if self.hud.studio else 50)
        self._caption.update()

    def _refresh_identity_rows(self) -> None:
        """Engine and voice, read from config — on start and whenever they change."""
        try:
            from memory.config_manager import get_provider_mode, get_voice
            mode = str(get_provider_mode() or "gemini")
            engine = "GEMINI LIVE" if mode == "gemini" else f"LOCAL {mode.upper()}"
            voice = str(get_voice() or "--").upper()
        except Exception:
            engine, voice = "GEMINI LIVE", "--"
        self._engine_label = engine
        if hasattr(self, "_row_engine"):
            self._row_engine.set_value(engine, "PRI")
            self._row_voice.set_value(voice)
        self._refresh_status_strip()

    def _show_speaker(self,name):
        from core import inputlock
        self._speaker_name = "" if inputlock.held() or self._muted else name
        self._speaker_timeout.stop()
        if self._speaker_name:
            self._speaker_timeout.start(12000)
        self._refresh_status_strip()

    def _refresh_status_strip(self) -> None:
        if hasattr(self, "_engine_chip"):
            engine = getattr(self, "_engine_label", "GEMINI LIVE")
            name=getattr(self,"_speaker_name","")
            self._engine_chip.setText(engine + ("  ·  MIC PC SPENTO" if self._muted else
                                                 "  ·  Voce · "+name[:18] if name else ""))

    def _build_left_panel(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        w.setFixedWidth(200)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        from gui.system_panel import Resources
        self._sys_panel = HoloPanel("Prestazioni", "LIVE")
        self._sys_panel.set_side("left", 1)
        self._resources = Resources()
        self._sys_panel.body.addWidget(self._resources)
        lay.addWidget(self._sys_panel)

        # The open apps, as tiles: a click brings that app to the front
        # (actions/window_control - never the assistant's own windows).
        self._apps_panel = HoloPanel("App aperte", "")
        self._apps_panel.set_side("left", 2)
        self._app_tiles = AppTiles()
        self._app_tiles.picked.connect(self._focus_app)
        self._apps_panel.body.addWidget(self._app_tiles)
        self._apps_panel.setVisible(_OS == "Windows")
        lay.addWidget(self._apps_panel)

        self._net_panel = HoloPanel("Rete", "--")
        self._net_panel.set_side("left", 3)
        self._net_spark = Sparkline(samples=60, floor=0.25)
        self._net_panel.body.addWidget(self._net_spark)
        lay.addWidget(self._net_panel)

        stp = HoloPanel("Dettagli", "")
        self._status_panel = stp
        stp.set_side("left", 4)
        os_name = {"Windows": "WINDOWS", "Darwin": "MACOS", "Linux": "LINUX"}.get(_OS, _OS.upper())
        self._row_uptime = DataRow("Acceso da", "--:--", "GREEN")
        self._row_temp = DataRow("Temperatura CPU", "--")
        self._row_proc = DataRow("Processi", "--")
        self._row_net = DataRow("Rete", "--")
        self._row_os = DataRow("Sistema", os_name)
        self._row_engine = DataRow("Motore", "--", "PRI")
        self._row_voice = DataRow("Voce", "--")
        for row in (self._row_uptime, self._row_temp, self._row_proc, self._row_net, self._row_os,
                    self._row_engine, self._row_voice):
            stp.body.addWidget(row)
        lay.addWidget(stp)

        # Background tasks (core/tasks). Read from the engine every two seconds —
        # an in-memory list, no disk — and hidden rows cost nothing to paint.
        self._tasks_panel = HoloPanel("Attività", "")
        self._tasks_panel.set_side("left", 5)
        rows_box = QWidget()
        rows_box.setStyleSheet("background: transparent;")
        rows_lay = QVBoxLayout(rows_box)
        rows_lay.setContentsMargins(0, 0, 4, 0)
        rows_lay.setSpacing(6)
        self._task_rows = []
        for _ in range(6):
            row = TaskRow()
            row.clicked.connect(self._open_task)
            row.hide()
            rows_lay.addWidget(row)
            self._task_rows.append(row)
        self._tasks_empty = QLabel("Nessuna attività in corso.")
        self._tasks_empty.setFont(px_font(10))
        self._tasks_empty.setWordWrap(True)
        self._tasks_empty.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        rows_lay.addWidget(self._tasks_empty)
        rows_lay.addStretch()
        # Scrolls rather than grows: the column must fit an 580-pixel-high
        # window, and a task list that pushes the gauges into each other is
        # worse than one that scrolls.
        scroll = QScrollArea()
        scroll.setWidget(rows_box)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_css())
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setMinimumHeight(24)

        # Routines (core/routines) share the panel, switched from its header: the
        # column has no room for another panel, and both lists answer the same
        # question — what is the assistant doing without being asked.
        from PyQt6.QtWidgets import QStackedWidget
        r_box = QWidget()
        r_box.setStyleSheet("background: transparent;")
        r_lay = QVBoxLayout(r_box)
        r_lay.setContentsMargins(0, 0, 4, 0)
        r_lay.setSpacing(6)
        self._routine_rows = []
        for _ in range(12):
            row = RoutineRow()
            row.clicked.connect(self._open_routine)
            row.toggled.connect(self._toggle_routine)
            row.hide()
            r_lay.addWidget(row)
            self._routine_rows.append(row)
        self._routines_empty = QLabel("No routines yet. Ask for one by voice — "
                                      "\"every weekday at 08:30, tell me the weather\".")
        self._routines_empty.setFont(px_font(10))
        self._routines_empty.setWordWrap(True)
        self._routines_empty.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        r_lay.addWidget(self._routines_empty)
        r_lay.addStretch()
        r_scroll = QScrollArea()
        r_scroll.setWidget(r_box)
        r_scroll.setWidgetResizable(True)
        r_scroll.setFrameShape(QFrame.Shape.NoFrame)
        r_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        r_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_css())
        r_scroll.viewport().setStyleSheet("background: transparent;")
        r_scroll.setMinimumHeight(24)

        self._tasks_stack = QStackedWidget()
        self._tasks_stack.setStyleSheet("background: transparent;")
        self._tasks_stack.addWidget(scroll)
        self._tasks_stack.addWidget(r_scroll)
        self._tasks_panel.body.addWidget(self._tasks_stack)

        self._panel_switch = QPushButton("ROUTINES")
        self._panel_switch.setFixedSize(76, 20)
        self._panel_switch.setFont(px_font(9, QFont.Weight.DemiBold))
        self._panel_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._panel_switch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._panel_switch.setStyleSheet(btn_css("dim", align="center"))
        self._panel_switch.clicked.connect(self._flip_tasks_panel)
        self._tasks_panel.add_header_widget(self._panel_switch)
        lay.addWidget(self._tasks_panel, stretch=1)
        self._tasks_tmr = QTimer(self)
        self._tasks_tmr.timeout.connect(self._refresh_tasks)
        self._tasks_tmr.start(2000)
        self._refresh_identity_rows()
        return w

    def _flip_tasks_panel(self) -> None:
        to_routines = self._tasks_stack.currentIndex() == 0
        self._tasks_stack.setCurrentIndex(1 if to_routines else 0)
        self._tasks_panel.set_title("Routine" if to_routines else "Attività")
        self._panel_switch.setText("TASKS" if to_routines else "ROUTINES")
        self._refresh_tasks()

    def _refresh_routines(self) -> None:
        import time as _time
        try:
            from core.routines import desktop
            eng = desktop.engine()
            items = eng.list() if eng else []
        except Exception:
            eng, items = None, []

        def when(r: dict) -> str:
            try:
                text = eng.describe(r)
            except Exception:
                text = ""
            if r["trigger"]["type"] == "time" and r.get("next_ts") and r.get("enabled"):
                text = f"next {_time.strftime('%a %H:%M', _time.localtime(r['next_ts']))} · {text}"
            return text

        def order(r: dict):
            timed = r["trigger"]["type"] == "time"
            return (not r.get("enabled"), timed, float(r.get("next_ts") or 0) if timed else 0.0)

        items.sort(key=order)
        for i, row in enumerate(self._routine_rows):
            r = dict(items[i], _when=when(items[i])) if i < len(items) else None
            row.set_routine(r)
            row.setVisible(r is not None)
        self._routines_empty.setVisible(not items)
        on = sum(1 for r in items if r.get("enabled"))
        self._tasks_panel.set_code(f"{on} ON" if items else "")

    def _toggle_routine(self, rid: str, enabled: bool) -> None:
        try:
            from core.routines import desktop
            eng = desktop.engine()
            if eng is None:
                return
            r = eng.update(rid, enabled=bool(enabled))
            if r.get("builtin") == "briefing":
                # The MORNING BRIEF switch in the drawer tells the same story.
                desktop.mirror_brief_switch(r["enabled"])
                self._update_brief_btn(r["enabled"])
        except Exception as e:
            self._log.append_log(f"SYS: Routine not changed — {e}")
        self._refresh_routines()

    def _open_routine(self, rid: str) -> None:
        import time as _time
        try:
            from core.routines import desktop
            eng = desktop.engine()
            r = eng.get(rid) if eng else None
        except Exception:
            eng, r = None, None
        if not r:
            return
        stamp = lambda ts: _time.strftime("%Y-%m-%d %H:%M", _time.localtime(ts))  # noqa: E731
        lines = [r["name"], "", f"When: {eng.describe(r)}"]
        if r["trigger"]["type"] == "time" and r.get("next_ts") and r.get("enabled"):
            lines.append(f"Next: {stamp(r['next_ts'])}")
        what = {"say": "Says", "prompt": "Carries out", "task": "Background task"}.get(r["kind"])
        if what and r.get("text"):
            lines.append(f"{what}: {r['text']}")
        for key, value in (r.get("options") or {}).items():
            if isinstance(value, list):
                lines.append(f"{key}:")
                lines += [f"  · {v}" for v in value]
            elif value not in ("", None):
                lines.append(f"{key}: {value}")
        state = "on" if r.get("enabled") else "off"
        lines.append(f"State: {state}{' · held back in quiet hours' if r.get('quiet') else ''}"
                     f" · ran {int(r.get('runs') or 0)} times")
        if r.get("last_run"):
            lines.append(f"Last: {stamp(r['last_run'])} — {r.get('last_result') or ''}")
        lines += ["", "Change it by voice — \"move the briefing to 08:30\", "
                      "\"turn the check-in off\", \"remind me every Friday at 17:00\"."]
        self._show_content("ROUTINE", "\n".join(lines)[:4000])

    def _refresh_tasks(self) -> None:
        from core.tasks import desktop
        eng = desktop.engine()
        tasks = eng.activity() if eng else []
        if hasattr(self, "board"):
            self.board.tasks = tasks
        pending = [t for t in tasks if t["status"] in ("review", "approval")]
        self._activity_btn.setText(f"Attività · {len(pending)}" if pending else "Attività")
        if bool(pending) != getattr(self, "_pending_approval", False):
            self._pending_approval = bool(pending)
            self._activity_btn.setProperty("waiting", bool(pending))
            self.navigation.activity.setProperty("waiting",bool(pending))
            self.navigation.activity.update()
            from gui.activity import reveal
            reveal(self._activity_btn)
        if getattr(self, "_tasks_stack", None) is not None and self._tasks_stack.currentIndex() == 1:
            self._refresh_routines()
            return
        active = pending + [t for t in tasks if t["status"] in ("running", "waiting_quota", "queued", "scheduled")]
        shown = (active + [t for t in tasks if t not in active])[:len(self._task_rows)]
        for i, row in enumerate(self._task_rows):
            task = shown[i] if i < len(shown) else None
            row.set_task(task)
            row.setVisible(task is not None)
        self._tasks_empty.setVisible(not shown)
        self._tasks_panel.set_code(str(len(active)) if active else "")

    def _open_activity(self, tid=None):
        from core import inputlock
        if inputlock.held():
            return
        from gui.activity import Activity
        from core.tasks import desktop
        panel = Activity(desktop.ensure(), self, tid)
        panel.setWindowModality(Qt.WindowModality.WindowModal)
        panel.show()

    def _open_task(self, tid: str) -> None:
        try:
            from core.tasks import desktop
            eng = desktop.engine()
            t = eng.get(tid) if eng else None
        except Exception:
            t = None
        if not t:
            return
        if t.get("connector"):
            self._open_activity(tid)
            return
        if t["status"] == "done":
            body = f"{t['title']}\n\n{(t.get('result') or '').strip()}"
            if t.get("report"):
                body += f"\n\n— Full report: {t['report']}"
        else:
            head = (f"{t['title']}\n\n{t['status']} · {t['used']['seconds'] / 60:.1f}/"
                    f"{t['budget']['minutes']} min · {t['used']['rounds']} rounds")
            if t.get("error"):
                head += f"\n{t['error']}"
            lines = [f"· {e['text']}" for e in (t.get("events") or [])[-14:]
                     if e.get("kind") in ("progress", "tool", "note", "state", "finding")]
            body = head + "\n\n" + "\n".join(lines)
        self._show_content("BACKGROUND TASK", body[:4000])

    def _build_right_panel(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        w.setFixedWidth(300)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        from gui.glass import Attachment, Button, Glass
        comm = HoloPanel("Registro", "")
        comm.set_side("right", 6)
        self._comm_panel = comm
        self._log = LogWidget()
        comm.body.addWidget(self._log)
        lay.addWidget(comm, stretch=1)

        from gui.studio import Composer
        self._cmd_panel = Composer()
        command = QVBoxLayout(self._cmd_panel)
        command.setContentsMargins(9, 9, 10, 9)
        self._file_hint = QLabel()
        self._file_hint.setTextFormat(Qt.TextFormat.PlainText)
        self._file_hint.setFont(px_font(11))
        self._file_hint.setStyleSheet(f"padding-left: 14px; color: {C.TEXT_MED}")
        self._file_hint.setWordWrap(True)
        self._file_hint.hide()
        command.addWidget(self._file_hint)
        row = QHBoxLayout()
        row.setSpacing(6)
        command.addLayout(row)
        self._drop_zone = Attachment()
        self._drop_zone.file_selected.connect(self._on_file_selected)
        self._drop_zone.cleared.connect(self._clear_attachment)
        row.addWidget(self._drop_zone)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Scrivi a Jarvis…")
        self._input.setFont(px_font(15))
        self._input.setStyleSheet(f"background: transparent; color: {C.WHITE}; border: 0; selection-background-color: {C.BORDER_A}")
        self._input.returnPressed.connect(self._send)
        row.addWidget(self._input, 1)
        self._mute_btn = Button("mic", plain=True)
        self._style_mute_btn()
        self._mute_btn.clicked.connect(self._toggle_mute)
        self._interrupt_btn = Button("stop", plain=True)
        self._interrupt_btn.setToolTip("Interrompi  [Esc]")
        self._interrupt_btn.clicked.connect(self._do_interrupt)
        send = Button("up", solid=True)
        send.setToolTip("Invia  [Invio]")
        send.clicked.connect(self._send)
        for b in (self._mute_btn, self._interrupt_btn, send):
            row.addWidget(b)
        return w

    def _clear_attachment(self):
        self._current_file = None
        self._file_hint.hide()
        self._drop_zone.setToolTip("Allega o trascina un file o una cartella")
        self._fit_side_columns()
        if self.on_file_selected:
            self.on_file_selected("")

    def _build_quick_drawer(self) -> QWidget:
        """Floating panel under the gear: the things you set once."""
        w = QWidget(self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        w.setStyleSheet(f"""
            #QuickDrawer {{ background:{C.PANEL}; border:1px solid {C.BORDER_A}; border-radius:21px }}
            #QuickDrawer QPushButton {{ text-align:left; padding-left:13px; color:{C.TEXT};
                background:transparent; border:none; border-radius:10px }}
            #QuickDrawer QPushButton:hover {{ background:{C.PRI_GHO}; color:{C.PRI} }}
        """)
        w.hide()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 12, 10, 10)
        lay.setSpacing(2)
        title = QLabel("   Impostazioni")
        title.setFont(px_font(15, QFont.Weight.DemiBold))
        title.setStyleSheet(f"color:{C.WHITE}; background:transparent")
        title.setFixedHeight(29)
        lay.addWidget(title)

        from gui.notch import glyph
        def _btn(text, symbol, slot):
            b = QPushButton(text)
            b.setIcon(glyph(symbol))
            b.setFixedHeight(32)
            b.setFont(px_font(13, QFont.Weight.Medium))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            lay.addWidget(b)
            return b

        def divider():
            line = QWidget()
            line.setFixedHeight(1)
            line.setStyleSheet(f"background:{C.BORDER}")
            lay.addWidget(line)

        _btn("Personalizza assistente", "agent", self._open_customize)
        _btn("Dispositivi audio", "speaker", self._open_audio_devices)
        _btn("Profili vocali", "mic", self._open_speakers)
        _btn("File del notch", "File", self._open_shelf)
        _btn("Memoria", "memory", self._open_memory_panel)
        _btn("Motori e provider", "Sistema", self._open_providers)
        divider()
        _btn("Plugin", "plug", self._open_plugin_manager)
        _btn("Impostazioni plugin", "tune", self._open_plugin_settings)
        _btn("Controllo remoto", "device", self._open_remote)
        _btn("Disconnetti remoto", "close", self._disconnect_remote)
        divider()
        self._autostart_btn = _btn("", "play", self._toggle_autostart)
        _btn("Crea collegamento sul desktop", "arrow", self._create_desktop_shortcut)
        _btn("PIN di sblocco", "lock", self._set_unlock_pin)

        w.adjustSize()
        return w

    def _build_controls_drawer(self) -> QWidget:
        self._BTN_DIM = btn_css("dim")
        """The switches that get flicked every day, in their own panel."""
        w = HoloPanel("Controlli", "", parent=self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.hide()
        lay = w.body
        lay.setSpacing(5)

        def _row(button, style=None):
            button.setFixedHeight(30)
            button.setFont(px_font(11, QFont.Weight.DemiBold, spacing=1.2))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if style:
                button.setStyleSheet(style)
            lay.addWidget(button)
            return button

        fs_btn = _row(QPushButton("Schermo intero   [F11]"), self._BTN_DIM)
        fs_btn.clicked.connect(self._toggle_fullscreen)

        self._brief_btn = _row(QPushButton())
        self._brief_btn.clicked.connect(self._toggle_brief)

        self._wake_btn = _row(QPushButton())
        self._wake_btn.clicked.connect(self._toggle_wake_word)
        self._wake_sleep_btn = _row(QPushButton())
        self._wake_sleep_btn.clicked.connect(self._tap_wake_manual)
        # Neutral until the real state lands from the background warm-up.
        self._wake_btn.setText("Parola di attivazione")
        self._wake_btn.setStyleSheet(self._BTN_DIM)
        self._wake_sleep_btn.hide()

        self._ptt_btn = _row(QPushButton())
        self._ptt_btn.clicked.connect(self._toggle_ptt)
        self._refresh_talk_btns()

        self._hud_btn = _row(QPushButton())
        self._hud_btn.clicked.connect(self._toggle_hud_style)
        self._refresh_hud_btn()

        w.adjustSize()
        return w

    def _warm_wake_state(self) -> None:
        """Work out the wake-word state off the UI thread, once.

        It used to be resolved when the drawer opened, and that made opening the
        drawer take two seconds the first time — measured at 2.10s, all of it
        `import openwakeword` dragging in onnxruntime behind it. The button
        count had nothing to do with it; the Qt thread was simply waiting on an
        import. Afterwards the same check costs about a millisecond, so it only
        ever needed to happen somewhere other than in front of the user.
        """
        def work():
            try:
                self._wake_state()
            except Exception:
                pass
            self._wake_btns_sig.emit()
        threading.Thread(target=work, daemon=True, name="wake-state-warm").start()

    # ── Mark 58 Deck: open apps and weather, looked up off the UI thread ──────
    def _poll_apps(self) -> None:
        if self._apps_busy or not self.isVisible():
            return
        self._apps_busy = True

        def work():
            apps = []
            try:
                from core import appidentity, screenview
                from actions.window_control import _label
                own = appidentity.own_pids()
                seen = set()
                for row in screenview.taskbar_windows():
                    if row.get("pid") in own:
                        continue
                    name = _label(row)
                    if name.lower() in seen:
                        continue
                    seen.add(name.lower())
                    apps.append((name, bool(row.get("minimized"))))
            except Exception as e:
                print(f"[Deck] open apps not read: {type(e).__name__}: {e}")
            finally:
                self._apps_busy = False
            try:
                self._apps_sig.emit(apps)
            except RuntimeError:
                pass                       # the window was closed meanwhile
        threading.Thread(target=work, name="deck-apps", daemon=True).start()

    def _show_apps(self, apps: list) -> None:
        self._app_tiles.set_apps(apps)
        self._apps_panel.set_code(f"{len(apps)}" if apps else "")

    def _focus_app(self, name: str) -> None:
        def work():
            try:
                from actions.window_control import window_control
                print(f"[Deck] {window_control({'action': 'focus', 'app': name})[:120]}")
            except Exception as e:
                print(f"[Deck] could not bring {name} forward: {e}")
        threading.Thread(target=work, name="deck-focus", daemon=True).start()

    def _toggle_drawer(self, checked: bool):
        if checked:
            self._close_popups()
            self._close_controls()
            self._position_quick_drawer()
            self._quick_drawer.show()
            self._quick_drawer.raise_()
            from gui.fx import enter_panel
            enter_panel(self._quick_drawer)
        else:
            self._quick_drawer.hide()

    def _toggle_controls(self, checked: bool):
        if checked:
            self._close_popups()
            self._close_setup()
            self._refresh_wake_btns()   # cheap now: the state was warmed at boot
            self._position_ctrl_drawer()
            self._ctrl_drawer.show()
            self._ctrl_drawer.raise_()
            from gui.fx import enter_panel
            enter_panel(self._ctrl_drawer)
        else:
            self._ctrl_drawer.hide()

    def _close_setup(self):
        if hasattr(self, "_quick_drawer"):
            self._quick_drawer.hide()
        if hasattr(self, "_drawer_btn"):
            self._drawer_btn.setChecked(False)

    def _close_controls(self):
        if hasattr(self, "_ctrl_drawer"):
            self._ctrl_drawer.hide()
        if hasattr(self, "_ctrl_btn"):
            self._ctrl_btn.setChecked(False)

    def _place_drawer(self, drawer, left: int):
        _W = 282 if drawer is self._quick_drawer else 250
        drawer.setFixedWidth(_W)
        drawer.adjustSize()
        cw = self.centralWidget()
        h = drawer.sizeHint().height()
        top_min = self._header.height() + 2 if hasattr(self, "_header") else 60
        if hasattr(self, "_dock"):
            bottom = cw.height()-12 if self._dock.isHidden() else self._dock.mapTo(cw, QPoint(0, 0)).y() + 6
            top = max(top_min, bottom - h)
        else:
            top = top_min
        left = max(12, min(left, cw.width() - _W - 12))
        drawer.setGeometry(left,max(4,min(top,cw.height()-h-6)),_W,min(cw.height()-8,h))

    def _position_quick_drawer(self):
        if hasattr(self, "_quick_drawer"):
            left = 12
            try:
                left = self.navigation.geometry().right()+8
            except Exception:
                pass
            self._place_drawer(self._quick_drawer, left)

    def _position_ctrl_drawer(self):
        # Under its own header button rather than under the other one's.
        if hasattr(self, "_ctrl_drawer"):
            left = 12
            try:
                left = max(12, self._ctrl_btn.mapTo(self.centralWidget(),
                                                    QPoint(0, 0)).x() - 8)
            except Exception:
                pass
            self._place_drawer(self._ctrl_drawer, left)



    def _build_content_panel(self) -> QWidget:
        """
        Panel below the HUD — shows search results, news, briefings, reviews.
        Hidden by default; appears when show_content() is called.
        """
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        self._result_card = w = HoloPanel("BRIEFING", "")
        layout.addStretch()
        layout.addWidget(w, 1000)
        layout.addStretch()
        holder.hide()
        w.setObjectName("ContentPanel")
        # The panel paints its own title and time; these stand in for the
        # labels that used to hold them, so everything that sets them still does.
        self._content_title_lbl = PanelText(w, "title")
        self._content_ts_lbl = PanelText(w, "code")

        dismiss = IconButton("close", 22)
        self._search_expand = IconButton("expand", 22)
        self._search_expand.setToolTip("Espandi o riduci i risultati")
        self._search_expand.clicked.connect(self._toggle_results)
        w.add_header_widget(self._search_expand)
        dismiss.setToolTip("Chiudi")
        dismiss.clicked.connect(holder.hide)
        dismiss.clicked.connect(self._sync_highlights)
        w.add_header_widget(dismiss)

        self._content_display = QTextEdit()
        self._content_display.setReadOnly(True)
        self._content_display.setFont(px_font(13))
        self._content_display.setMinimumHeight(60)
        self._content_display.setFrameShape(QFrame.Shape.NoFrame)
        self._content_display.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._content_display.setStyleSheet(f"""
            QTextEdit {{
                background: transparent;
                color: {C.TEXT};
                border: none;
                selection-background-color: {C.PRI_GHO};
            }}
        """ + scroll_css())
        w.body.addWidget(self._content_display)
        return holder

    def _toggle_results(self):
        self._compact_results = not self._compact_results
        self._content_display.setPlainText((self._short_results or self._full_results)
                                           if self._compact_results else self._full_results)
        self._reveal_below_hud(self._content_panel, 118 if self._compact_results else 260)

    def _reveal_below_hud(self, panel: QWidget, want: int) -> None:
        """Show a panel under the HUD at a usable height.

        Checked every time, not only the first: showing the quiz gives the
        content panel a height of 0 while leaving it "visible", so the next
        search result, review or finished task landed in a panel nobody could
        see."""
        self._workspace("home")
        resize_content = panel is self._content_panel
        if resize_content:
            compact = want == 118
            self._result_card.setMaximumWidth(554 if compact else 880 if self._search_active else 1070)
            self._search_expand.setVisible(getattr(self, "_search_active", False))
            self._result_card._place_header()
            self._content_display.setFont(px_font(12 if compact else 13))
            panel.setMaximumHeight(112 if compact else 275 if self._search_active else 16777215)
        panel.show()
        self._sync_highlights()
        split = self._center_split
        idx = split.indexOf(panel)
        sizes = split.sizes()
        if idx < 0 or (sizes[idx] >= 60 and not resize_content):
            return
        total = sum(sizes) or split.height()
        new = [0] * len(sizes)
        new[0] = max(total - want, 120)
        new[idx] = want
        split.setSizes(new)

    def _show_content(self, title: str, text: str):
        """Slot — runs on Qt main thread. Updates and shows the content panel."""
        import time as _time
        # The panel opens below the head, so the head looks down at it. It is a
        # tiny thing that answers "did that land?" before you read a word.
        self.hud.describe(str(title or ""), tool=True)
        self.hud.glance(0.0, -0.85, hold=1.3)
        # Only the app's own label is upper-cased ("NEWS — …"); what follows the
        # dash is a search or a name in the user's language, and str.upper()
        # applies English rules to it (Turkish "istanbul" -> "ISTANBUL").
        label, dash, rest = str(title or "").partition(" — ")
        self._content_title_lbl.setText((label.upper() + dash + rest)[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        import re
        title = str(title or "")
        self._search_active = bool(re.match(r"^(?:(?:web )?search|ricerca|risultati)(?:\s|:|$)", title.strip(), re.I)
                                   or text.startswith("Search results for:"))
        self._compact_results = self._search_active
        self._full_results = text
        if self._search_active:
            lines = [line.strip() for line in text.splitlines()
                     if line.strip() and not re.match(r"\s*(?:Source|Fonte|Search results for)\s*:",line,re.I)]
            self._short_results = "\n".join(lines) or "Espandi i risultati per consultare le fonti."
            text = self._short_results or text
        self._content_display.setPlainText(text)
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start
        )
        self._reveal_below_hud(self._content_panel, 118 if self._compact_results else 154)
        if not self._search_active:
            from gui.activity import reveal
            reveal(self._content_display)

    # ── the coding agent, live ───────────────────────────────────────────────
    # The panel under the head shows a coding job while it runs: what was asked,
    # the plan, every file with its state, and the steps as they happen. Drawn
    # from a snapshot the job publishes on every step, so this slot never reads
    # anything a worker thread is still changing.
    _JOB_STATES = {
        "waiting": ("TEXT_DIM", "○"), "writing": ("PRI", "✎"),
        "done": ("GREEN", "✓"), "fixing": ("ACC2", "↻"),
        "skipped": ("TEXT_DIM", "–"), "failed": ("RED", "✕"),
        "broken": ("RED", "!"),
    }
    _JOB_PHASES = ("reading", "planning", "writing", "checking", "testing")

    def _show_code_job(self, job: dict):
        """Slot — Qt main thread. Draws the coding agent's progress."""
        import time as _time
        if not job:
            return
        e = self._esc
        col = lambda name: getattr(C, name, C.TEXT)
        status = job.get("status", "")
        finished = job.get("finished")
        took = (finished or _time.time()) - job.get("started", _time.time())

        # Phase strip: where in the job it is, readable at a glance.
        strip = []
        phases = list(job.get("phases") or self._JOB_PHASES)
        here = phases.index(status) if status in phases else (
            len(phases) if finished else -1)
        for i, ph in enumerate(phases):
            c = C.GREEN if i < here else (C.PRI if i == here else C.TEXT_DIM)
            mark = "●" if i <= here else "○"
            strip.append(f'<span style="color:{c};">{mark} {ph.upper()}</span>')
        if finished:
            fin = C.GREEN if status == "done" else (C.RED if status == "failed" else C.ACC2)
            strip.append(f'<span style="color:{fin};"><b>● {e(status.upper())}</b></span>')

        parts = [f'<div style="color:{C.TEXT}; font-family:Outfit, Segoe UI;">',
                 f'<div style="color:{C.TEXT_DIM};">{"  ".join(strip)}'
                 f'&nbsp;&nbsp;·&nbsp;&nbsp;{took:.0f}s</div>',
                 f'<div style="margin-top:6px;"><span style="color:{C.TEXT_DIM};">'
                 f'REQUEST&nbsp;</span>{e(job.get("request", ""))}</div>']
        if job.get("summary"):
            parts.append(
                f'<div style="color:{C.WHITE}; border-left:2px solid {C.PRI};'
                f' padding-left:8px; margin:8px 0;">{e(job["summary"])}</div>')
        files = job.get("files") or {}
        if files:
            parts.append(f'<div style="color:{C.TEXT_DIM}; margin-top:4px;">FILES</div>')
            for path, f in files.items():
                cname, mark = self._JOB_STATES.get(f.get("state", ""), ("TEXT_DIM", "·"))
                verb = "new " if f.get("action") == "create" else ""
                parts.append(
                    f'<div><span style="color:{col(cname)};">{mark}</span>&nbsp;'
                    f'<span style="color:{C.WHITE};">{e(path)}</span>&nbsp;'
                    f'<span style="color:{C.TEXT_DIM};">{verb}{e(f.get("what", ""))[:110]}'
                    f'</span></div>')
        # Newest first, so the latest step sits under the plan and the whole
        # state of the job is visible without scrolling in a 220-pixel panel.
        steps = job.get("steps") or []
        if steps:
            parts.append(f'<div style="color:{C.TEXT_DIM}; margin-top:8px;">'
                         f'STEPS — newest first</div>')
            for t, msg in reversed(steps[-14:]):
                parts.append(f'<div><span style="color:{C.TEXT_DIM};">{float(t):6.1f}s'
                             f'</span>&nbsp;{e(msg)}</div>')
        parts.append("</div>")

        # Only the app's own label is upper-cased — the folder name after the
        # dash is the user's, in their language (see _show_content).
        title = (f"CODE AGENT — {job.get('folder', '')} · {job.get('model', '')}")[:48]
        first = self._content_title_lbl.text() != title
        self._content_title_lbl.setText(title)
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        bar = self._content_display.verticalScrollBar()
        keep = 0 if first else bar.value()
        self._content_display.setHtml("".join(parts))
        # setHtml jumps to the top; put the reader back where they were.
        bar.setValue(keep)
        if first:
            self.hud.glance(0.0, -0.85, hold=1.3)
        self._search_active = False
        self._reveal_below_hud(self._content_panel, 260)

    # ── document review ──────────────────────────────────────────────────────
    # Rendered as rich text into the content panel that already exists, rather
    # than into a panel of its own. A review is read, not clicked, so QTextEdit
    # gives scrolling, selection and copy for nothing, and the HUD gains no
    # widget it has to lay out. Severity decides colour and order here because
    # that is presentation; the plugin supplies no styling and knows no palette,
    # which is also what lets a re-theme repaint a review correctly.

    # Severity is marked by a symbol and a colour, not by a word. The findings
    # themselves are in the user's language, and "[SERIOUS]" sitting inside a
    # Turkish sentence is the kind of seam this project tries not to have —
    # while translating the tag would mean a table per language, which is worse.
    # A shape carries it in every language, and shape plus colour still reads
    # for someone who cannot separate red from amber. What the marks mean
    # arrives the way everything else does: JARVIS says it out loud.
    _REVIEW_MARKS = {"serious": ("RED", "▲"), "caution": ("ACC2", "●"), "note": ("PRI_DIM", "·")}

    @staticmethod
    def _esc(s) -> str:
        return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("\n", "<br>"))

    def _show_review(self, title: str, summary: str, findings, unclear):
        """Slot — Qt main thread. Lays a document review into the content panel."""
        e = self._esc
        parts = [f'<div style="color:{C.TEXT}; font-family:{DISPLAY_CSS}; font-size:13px;">']

        if summary:
            parts.append(
                f'<div style="color:{C.WHITE}; border-left:2px solid {C.PRI};'
                f' padding-left:8px; margin-bottom:10px;">{e(summary)}</div>')

        for f in (findings or []):
            key, mark = self._REVIEW_MARKS.get(f.get("severity"), ("PRI_DIM", "·"))
            colour = getattr(C, key)
            parts.append(f'<div style="margin-bottom:11px;">')
            parts.append(
                f'<span style="color:{colour}; font-weight:bold;">{mark}</span> '
                f'<span style="color:{C.WHITE}; font-weight:bold;">'
                f'{e(f.get("heading"))}</span>')
            if f.get("detail"):
                parts.append(f'<div style="margin-left:12px;">{e(f["detail"])}</div>')
            if f.get("quote"):
                # The document's own wording, visually separated from the
                # explanation so the two are never mistaken for each other.
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_DIM};'
                    f' border-left:1px solid {C.BORDER}; padding-left:7px;">'
                    f'&ldquo;{e(f["quote"])}&rdquo;</div>')
            if f.get("suggestion"):
                parts.append(
                    f'<div style="margin-left:12px; color:{C.PRI};">'
                    f'&rarr; {e(f["suggestion"])}</div>')
            parts.append('</div>')

        if unclear:
            parts.append(
                f'<div style="margin-top:6px; border-top:1px solid {C.BORDER};'
                f' padding-top:7px; color:{C.TEXT_MED};">'
                'The document does not settle:</div>')
            for u in unclear:
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_MED};">'
                    f'&middot; {e(u)}</div>')
        parts.append('</div>')

        import time as _time
        self.hud.glance(0.0, -0.85, hold=1.3)
        # Left as written, not upper-cased. The other content-panel titles are
        # the app's own English labels, but this one is the document's name in
        # the user's language, and str.upper() applies English casing rules to
        # it: Turkish "Sözleşmesi" comes back "SÖZLEŞMESI", having lost the
        # dotted capital İ. Python has no locale-aware upper to reach for, and
        # imposing one language's rules on all of them is the bug, not the fix.
        self._content_title_lbl.setText((title or "Document")[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        self._content_display.setHtml("".join(parts))
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start)
        self._search_active = False
        self._reveal_below_hud(self._content_panel, 260)

    # ── quiz panel ───────────────────────────────────────────────────────────
    # An interactive twin of the content panel. The plugin only ever hands over
    # questions; everything about asking, marking and reporting happens here,
    # and the finished result is pushed back into the conversation the same way
    # a dropped file is — as a message JARVIS reads and responds to. That keeps
    # the tool call short (it returns the moment the board is up) and leaves the
    # talking to the assistant, in the user's own language.

    def _quiz_btn(self, text: str, primary: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFont(px_font(12, QFont.Weight.DemiBold if primary else QFont.Weight.Normal,
                          spacing=1.0 if primary else 0.0))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(30)
        b.setStyleSheet(btn_css("primary" if primary else "dim"))
        return b

    def _build_quiz_panel(self) -> QWidget:
        w = HoloPanel("QUIZ", "")
        w.setObjectName("QuizPanel")
        w.hide()
        self._quiz_title_lbl = PanelText(w, "title")
        self._quiz_count_lbl = PanelText(w, "code")

        quit_btn = IconButton("close", 22)
        quit_btn.setToolTip("Dismiss")
        quit_btn.clicked.connect(self._hide_quiz)
        w.add_header_widget(quit_btn)

        lay = w.body
        lay.setSpacing(8)

        from gui.quiz_controls import progress_bar
        self._quiz_progress = progress_bar()
        lay.addWidget(self._quiz_progress)
        self._quiz_q_lbl = QLabel("")
        self._quiz_q_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self._quiz_q_lbl.setWordWrap(True)
        self._quiz_q_lbl.setFont(px_font(15))
        self._quiz_q_lbl.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        lay.addWidget(self._quiz_q_lbl)

        self._quiz_answers = QWidget()
        self._quiz_answers.setStyleSheet("background: transparent;")
        self._quiz_answers_lay = QGridLayout(self._quiz_answers)
        self._quiz_answers_lay.setContentsMargins(0, 2, 0, 0)
        self._quiz_answers_lay.setSpacing(5)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea {border:0; background:transparent}" + scroll_css())
        scroll.setWidget(self._quiz_answers)
        scroll.setMinimumHeight(78)
        self._quiz_scroll = scroll
        lay.addWidget(scroll, 1)

        self._quiz_note_lbl = QLabel("")
        self._quiz_note_lbl.setWordWrap(True)
        self._quiz_note_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self._quiz_note_lbl.setFont(px_font(12))
        self._quiz_note_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        self._quiz_note_lbl.hide()
        lay.addWidget(self._quiz_note_lbl)

        foot = QHBoxLayout()
        foot.addStretch()
        self._quiz_next_btn = self._quiz_btn("NEXT  →", primary=True)
        self._quiz_next_btn.setFixedWidth(120)
        self._quiz_next_btn.clicked.connect(self._quiz_next)
        self._quiz_next_btn.hide()
        foot.addWidget(self._quiz_next_btn)
        lay.addLayout(foot)

        self._quiz = None
        return w

    def _show_quiz(self, topic: str, questions, grader=None):
        """Slot — Qt main thread. Puts a fresh quiz on the board."""
        if not questions:
            return
        self._quiz = {
            "topic": topic or "",
            "questions": list(questions),
            "grader": grader,
            "i": 0,
            "results": [],
            "answered": False,
        }
        self._quiz_title_lbl.setText((topic or "quiz").upper()[:48])
        self.hud.glance(0.0, -0.85, hold=1.3)
        self._reveal_below_hud(self._quiz_panel, 360)
        self._quiz_render()

    def _hide_quiz(self):
        self._quiz = None
        self._quiz_panel.hide()

    def _quiz_clear_answers(self):
        while self._quiz_answers_lay.count():
            item = self._quiz_answers_lay.takeAt(0)
            child = item.widget()
            if child is not None:
                child.setParent(None)
                child.deleteLater()

    def _quiz_render(self):
        q = self._quiz["questions"][self._quiz["i"]]
        n, total = self._quiz["i"] + 1, len(self._quiz["questions"])
        self._quiz_count_lbl.setText(f"{n} / {total}")
        self._quiz_progress.setRange(0, total)
        self._quiz_progress.setValue(n)
        self._quiz_scroll.verticalScrollBar().setValue(0)
        self._quiz_q_lbl.setText(q.get("question", ""))
        self._quiz_note_lbl.hide()
        self._quiz_next_btn.hide()
        self._quiz["answered"] = False
        self._quiz_clear_answers()

        opts = q.get("options") or []
        if opts:
            from gui.quiz_controls import Answer
            for index, text in enumerate(opts):
                b = Answer(index, text)
                b.clicked.connect(lambda _=False, t=text: self._quiz_submit(t))
                self._quiz_answers_lay.addWidget(b, index // 2, index % 2)
        else:
            row = QWidget(); row.setStyleSheet("background: transparent;")
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            field = QLineEdit()
            field.setFont(hud_font(9))
            field.setPlaceholderText("La tua risposta")
            field.setStyleSheet(f"""
                QLineEdit {{
                    background: {C.PANEL2}; color: {C.WHITE};
                    border: 1px solid {C.BORDER}; border-radius: 2px; padding: 4px 7px;
                }}
                QLineEdit:focus {{ border-color: {C.PRI_DIM}; }}
            """)
            send = self._quiz_btn("Rispondi", primary=True)
            send.setFixedWidth(90)
            field.returnPressed.connect(lambda: self._quiz_submit(field.text()))
            send.clicked.connect(lambda: self._quiz_submit(field.text()))
            h.addWidget(field, stretch=1)
            h.addWidget(send)
            self._quiz_answers_lay.addWidget(row, 0, 0, 1, 2)
            field.setFocus()

    def _quiz_submit(self, given: str):
        if self._quiz is None or self._quiz["answered"]:
            return
        self._quiz["answered"] = True
        q = self._quiz["questions"][self._quiz["i"]]
        grader = self._quiz.get("grader")
        verdict = None
        if callable(grader):
            try:
                verdict = grader(q, given)
            except Exception:
                verdict = None
        self._quiz["results"].append({
            "question": q.get("question", ""),
            "type": q.get("type", ""),
            "given": str(given or "").strip(),
            "answer": q.get("answer", ""),
            "correct": verdict,
        })

        for i in range(self._quiz_answers_lay.count()):
            wdg = self._quiz_answers_lay.itemAt(i).widget()
            if wdg is not None:
                wdg.setEnabled(False)
                if hasattr(wdg, "mark"):
                    selected = wdg.text() == given
                    wdg.mark(verdict if selected else True if wdg.text() == q.get("answer") else None)

        if verdict is True:
            mark, colour = "✓  Risposta corretta", C.GREEN
        elif verdict is False:
            mark, colour = "✕  " + str(q.get("answer", "")), C.RED
        else:
            # Open answers and near-miss gap-fills are JARVIS's to judge. Saying
            # so is honest; marking it wrong here would be a guess.
            mark, colour = "Rivediamo insieme la risposta", C.ACC2
        note = q.get("note") or ""
        self._quiz_note_lbl.setText(mark + (("\n" + note) if note else ""))
        self._quiz_note_lbl.setStyleSheet(f"color: {colour}; background: transparent;")
        self._quiz_note_lbl.show()

        last = self._quiz["i"] >= len(self._quiz["questions"]) - 1
        self._quiz_next_btn.setText("Risultato" if last else "Avanti")
        self._quiz_next_btn.show()
        self._quiz_next_btn.setFocus()

    def _quiz_next(self):
        if self._quiz is None:
            return
        if self._quiz["i"] >= len(self._quiz["questions"]) - 1:
            self._quiz_finish()
        else:
            self._quiz["i"] += 1
            self._quiz_render()

    def _quiz_finish(self):
        if self._quiz is None:
            return
        topic = self._quiz["topic"]
        results = self._quiz["results"]
        right = sum(1 for r in results if r["correct"] is True)
        unsure = sum(1 for r in results if r["correct"] is None)
        total = len(results)
        self._quiz_panel.hide()
        self._quiz = None

        self._log.append_log(f"QUIZ: {topic or 'quiz'} — {right}/{total} correct")

        # Hand it back to JARVIS as a message, not as a tool return: the tool
        # call ended minutes ago. This is the same channel a dropped file uses.
        lines = [f"[QUIZ_DONE] topic={topic or 'general'} | "
                 f"auto-marked {right}/{total} correct"
                 + (f", {unsure} still need your marking" if unsure else "")]
        for i, r in enumerate(results, 1):
            state = ("correct" if r["correct"] is True
                     else "wrong" if r["correct"] is False else "NEEDS MARKING")
            lines.append(
                f"{i}. [{r['type']}] {r['question']} | they answered: "
                f"{r['given'] or '(blank)'} | expected: {r['answer']} | {state}")
        lines.append(
            "Mark every question flagged NEEDS MARKING yourself — accept an answer "
            "that means the same thing. Then tell them how they did in their own "
            "language: the score, what they got wrong and why, in a couple of "
            "sentences. Offer another round only if it fits. "
            "Remember something only if it would still matter next week — that they "
            "are working through a subject, or keep missing the same thing. A score "
            "from one session is not worth a memory, and a memory per quiz would "
            "bury the things that are.")
        msg = "\n".join(lines)
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def _build_footer(self) -> QWidget:
        from gui.glass import Button
        from memory.config_manager import get_voice_profile
        self._dock = QWidget()
        self._dock.setFixedHeight(74)
        row = QGridLayout(self._dock)
        row.setContentsMargins(18, 7, 18, 9)
        row.setColumnStretch(0, 1)
        row.setColumnStretch(2, 1)
        row.addWidget(self._selector,0,0,Qt.AlignmentFlag.AlignLeft)
        self._refresh_status_strip()
        nav = QWidget()
        bar = QHBoxLayout(nav)
        bar.setContentsMargins(7, 5, 7, 5)
        bar.setSpacing(4)
        for name, icon, tip, slot in (

            ("_ctrl_btn", "sliders", "Controlli", self._toggle_controls),
            ("_look_btn", "look", "Aspetto", self._open_appearance),
            ("_plugins_btn", "plug", "Plugin", self._open_plugin_manager),
            ("_memory_btn", "brain", "Memoria", self._open_memory_panel),
        ):
            button = Button(icon, width=46, plain=True)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setCheckable(name in ("_drawer_btn", "_ctrl_btn"))
            button.clicked.connect(slot)
            bar.addWidget(button)
            setattr(self, name, button)
        row.addWidget(nav, 0, 1, Qt.AlignmentFlag.AlignCenter)
        sound = QHBoxLayout()
        sound.addStretch()
        self._voice_btn = Button("wave", "JARVIS", width=108, plain=True)
        self._voice_btn.setCheckable(True)
        self._voice_btn.setChecked(get_voice_profile())
        self._voice_btn.setText("JARVIS" if self._voice_btn.isChecked() else "Naturale")
        self._voice_btn.setToolTip("Alterna JARVIS e Naturale. Il cambio avvia una nuova conversazione Live.")
        self._voice_btn.clicked.connect(self._change_voice_profile)
        sound.addWidget(self._voice_btn)
        reset = Button("reset", plain=True)
        reset.setToolTip("Ripristina voce")
        reset.clicked.connect(lambda: self.on_voice_reset and self.on_voice_reset())
        sound.addWidget(reset)
        row.addLayout(sound, 0, 2)
        return self._dock

    def _change_voice_profile(self, enabled):
        from memory.config_manager import update_config
        try:
            update_config(jarvis_voice=enabled)
        except Exception as exc:
            self._voice_btn.setChecked(not enabled)
            self._log.append_log(f"ERR: Salvataggio voce non riuscito · {exc}")
            return
        self._voice_btn.setText("JARVIS" if enabled else "Naturale")
        if self.on_voice_change:
            self.on_voice_change()

    # ── Mark 58: modules, lines to the core, start-up, appearance ────────────
    def _modules(self):
        """(look key, panel, side) for every panel that stands round the core."""
        out = []
        for key, name in (("systems", "_sys_panel"), ("windows", "_apps_panel"),
                          ("network", "_net_panel"), ("status", "_status_panel"),
                          ("tasks", "_tasks_panel")):
            if hasattr(self, name):
                out.append((key, getattr(self, name), "left"))
        for name in ("_comm_panel",):
            if hasattr(self, name):
                out.append(("", getattr(self, name), "right"))
        return out

    def _update_connectors(self) -> None:
        root = self.centralWidget()
        if not isinstance(root, HudRoot):
            return
        if not self.hud.isVisible() or self._hud_cam_stack.currentWidget() is not self.hud:
            root.set_geometry_hints([], None)
            return
        gx, gy, r = self.hud.core_geometry()
        off = self.hud.mapTo(root, QPoint(0, 0))
        root.set_geometry_hints([], (gx + off.x(), gy + off.y(), r))

    def _start_boot(self) -> None:
        try:
            i = 0
            for _key, panel, _side in self._modules():
                if panel.isVisible():
                    panel.start_reveal(180 + i * 120)
                    i += 1
        except Exception as e:
            print(f"[HUD] start-up build skipped: {e}")

    def _receive_cloud_look(self, value):
        scene={"plasma":"plasma","sfera":"brain","vortice":"vortice"}.get(value.get("scene"))
        if scene and value.get("motion") in ("full","calm","off"):
            self._applying_look=True
            try:
                for key,item in (("orb",scene),("motion",value["motion"]),("glow",value.get("glow",LOOK.get("glow",70)))):
                    if LOOK.get(key)!=item:
                        LOOK.set(key,item)
            finally:
                self._applying_look=False

    def _on_look_changed(self, key: str) -> None:
        if key in ("orb","motion","glow") and not getattr(self,"_applying_look",False):
            from core import phone_agenda
            phone_agenda.appearance_changed(LOOK)
        self._sync_scene()
        # The saved accent applies to both presentation modes.
        if key in ("hybrid", "orb"):
            self._refresh_hud_btn()
        self._fit_side_columns()
        root = self.centralWidget()
        root.update()
        for w in root.findChildren(QWidget):
            w.update()
        QTimer.singleShot(0, self._update_connectors)

    def _open_appearance(self) -> None:
        if self._appearance_overlay is not None:
            try:
                self._appearance_overlay.hide()
                self._appearance_overlay.deleteLater()
            except RuntimeError:
                pass
        self._close_setup()
        self._close_controls()
        ov = AppearanceOverlay(self.hud.active_style, C.PRI,
                               parent=self.centralWidget())
        ov.centre_picked.connect(self._set_hud_style)
        ov.accent_picked.connect(self._set_accent)
        ov.custom_colour.connect(self._open_customize)
        ov.closed.connect(lambda o=ov: self._appearance_closed(o))
        self._appearance_overlay = ov
        self._centre_overlay(ov)

    def _appearance_closed(self, ov) -> None:
        self._appearance_overlay = None
        try:
            again = bool(ov.property("reopen"))
        except RuntimeError:
            again = False
        if again:
            QTimer.singleShot(0, self._open_appearance)

    def _set_hud_style(self, style: str) -> None:
        self._choose_scene(style if style in ("brain", "plasma", "vortice") else "plasma")

    def _set_accent(self, hx: str) -> None:
        self._preview_ui_color(hx)
        try:
            from memory.config_manager import update_config
            update_config(ui_color=hx.strip().lower())
            LOOK.set("tv_accent", True)
        except Exception as e:
            self._log.append_log(f"ERR: Colour not saved — {e}")
        self._on_look_changed("accent")

    def _on_file_selected(self, path: str):
        self._file_hint.show()
        QTimer.singleShot(0, self._fit_side_columns)
        self._drop_zone.setToolTip("Rimuovi allegato")
        self._current_file = path
        if self.on_file_selected:
            self.on_file_selected(path)
        p    = Path(path)
        cat  = _file_category(p)
        icon, _ = _FILE_ICONS.get(cat, _FILE_ICONS["unknown"])
        if cat == "folder":
            n = self._drop_zone._folder_files
            self._file_hint.setText(
                f"{icon}  {p.name}  ·  {n} files  ·  Tell {self._assistant_name} "
                f"what to change in it")
            self._log.append_log(f"FOLDER: {p.name} ({n} files) loaded")
            if self.on_text_command:
                msg = (
                    f"[FOLDER_UPLOADED] path={path} | name={p.name} | files={n} | "
                    f"Briefly tell the user the project folder '{p.name}' is loaded "
                    f"and that you can improve, fix or extend it with the coding "
                    f"model — ask what they want changed. When they say, call "
                    f"dev_agent with mode='improve' and their request as the "
                    f"description."
                )
                threading.Thread(target=self.on_text_command, args=(msg,),
                                 daemon=True).start()
            return
        size = _fmt_size(p.stat().st_size)
        self._file_hint.setText(f"{icon}  {p.name}  ·  {size}  ·  Tell {self._assistant_name} what to do with it")
        self._log.append_log(f"FILE: {p.name} ({size}) loaded")
        if self.on_text_command:
            msg = (
                f"[FILE_UPLOADED] path={path} | name={p.name} | "
                f"type={p.suffix.lstrip('.')} | size={size} | "
                f"Briefly tell the user you can see the file '{p.name}' "
                f"({size}) has been uploaded and ask what they'd like to do with it."
            )
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def notify_phone_connected(self) -> None:
        self._remote_connected_sig.emit()

    def _install_remote_control(self) -> None:
        try:
            from remote.integration import install
            self._remote_server = install(self)
        except Exception as exc:
            self._log.append_log(f"ERR: Remote control could not start: {exc}")

    def _show_remote_connected(self) -> None:
        if self._remote_overlay and self._remote_overlay.isVisible():
            self._remote_overlay.mark_connected()

    def _disconnect_remote(self) -> None:
        if self.on_remote_disconnect:
            self.on_remote_disconnect()
        else:
            self._log.append_log("SYS: Remote dashboard not available.")

    def _open_home_browser(self, grant):
        from core import inputlock, phone_agenda
        from PyQt6.QtGui import QDesktopServices
        self._opening_home = False
        if inputlock.held():
            return
        if not grant:
            self._log.append_log("ERR: Jarvis Home non raggiungibile. Riprova.")
            return
        # The browser consumes this one-use launch grant before loading data.
        address = QUrl(phone_agenda.ORIGIN + "/")
        address.setFragment("start=" + grant)
        if not QDesktopServices.openUrl(address):
            self._log.append_log("ERR: Impossibile aprire Jarvis Home.")

    def _open_remote(self):
        from core import inputlock, phone_agenda
        if inputlock.held():
            return
        if phone_agenda.SECRET.is_file():
            if getattr(self, "_opening_home", False):
                return
            self._opening_home = True
            def prepare():
                try:
                    grant = phone_agenda.request("launch")["grant"]
                except Exception:
                    grant = ""
                self._open_home_sig.emit(grant)
            threading.Thread(target=prepare, daemon=True, name="home-browser").start()
            return
        if not self.on_remote_clicked:
            self._log.append_log("SYS: Dashboard not running — remote unavailable.")
            return
        if getattr(self, "_pairing_busy", False):
            return
        self._pairing_busy = True
        issue = self.on_remote_clicked
        def worker():
            try:
                result = issue()
            except Exception as exc:
                result = str(exc)
            self._pairing_sig.emit(result)
        threading.Thread(target=worker, daemon=True, name="phone-pair").start()

    def _show_pairing(self, result):
        self._pairing_busy = False
        from core import inputlock
        if inputlock.held():
            return
        if not result or isinstance(result, str):
            reason = result or "Il server locale non è disponibile."
            self._log.append_log("ERR: " + reason)
            result = ("", "", "", "", reason, False)
        url    = result[0]
        key    = result[1]
        auto   = result[2] if len(result) >= 3 else ""
        manual = result[3] if len(result) >= 4 else url
        berr   = result[4] if len(result) >= 5 else ""
        connected = bool(result[5]) if len(result) >= 6 else False
        if self._remote_overlay:
            try:
                self._remote_overlay._do_close()
            except RuntimeError:
                pass
        cw  = self.centralWidget()
        ow, oh = RemoteKeyOverlay._OW, RemoteKeyOverlay._OH
        ov  = RemoteKeyOverlay(url, key, auto_login_url=auto, manual_url=manual,
                               parent=cw,
                               bind_error=berr,
                               disconnect_callback=self.on_remote_disconnect, retry_callback=self._open_remote,
                               issue_code=self.on_remote_clicked if not key else None)
        if connected:
            ov._disconnect_btn.show()
        ov.closed.connect(lambda: setattr(self, '_remote_overlay', None))
        self._show_popup(ov, ow, oh)
        self._remote_overlay = ov
        if url:
            self._log.append_log(f"SYS: Jarvis Remote · {manual or url}")

    # ── Auto-start ──────────────────────────────────────────────────────────────

    def _check_autostart(self) -> bool:
        """Returns True if auto-start is currently registered on this OS."""
        try:
            if _OS == "Windows":
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
                try:
                    winreg.QueryValueEx(key, "JARVIS_AI")
                    return True
                except FileNotFoundError:
                    return False
                finally:
                    winreg.CloseKey(key)
            elif _OS == "Darwin":
                return (Path.home() / "Library" / "LaunchAgents"
                        / "com.jarvis.assistant.plist").exists()
            else:
                return (Path.home() / ".config" / "autostart" / "jarvis.desktop").exists()
        except Exception:
            return False

    def _toggle_autostart(self):
        currently_on = self._check_autostart()
        try:
            script = str(Path(__file__).resolve().parent.parent / "main.py")
            if _OS == "Windows":
                import winreg
                reg = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_ALL_ACCESS)
                if currently_on:
                    winreg.DeleteValue(reg, "JARVIS_AI")
                else:
                    pythonw = Path(sys.executable).parent / "pythonw.exe"
                    exe = str(pythonw if pythonw.exists() else sys.executable)
                    winreg.SetValueEx(reg, "JARVIS_AI", 0, winreg.REG_SZ,
                                      f'"{exe}" "{script}"')
                winreg.CloseKey(reg)
            elif _OS == "Darwin":
                plist_dir = Path.home() / "Library" / "LaunchAgents"
                plist_dir.mkdir(parents=True, exist_ok=True)
                plist = plist_dir / "com.jarvis.assistant.plist"
                if currently_on:
                    plist.unlink(missing_ok=True)
                else:
                    plist.write_text(
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                        '<plist version="1.0"><dict>\n'
                        '  <key>Label</key><string>com.jarvis.assistant</string>\n'
                        '  <key>ProgramArguments</key><array>\n'
                        f'    <string>{sys.executable}</string>\n'
                        f'    <string>{script}</string>\n'
                        '  </array>\n'
                        '  <key>RunAtLoad</key><true/>\n'
                        '</dict></plist>\n'
                    )
            else:
                desk_dir = Path.home() / ".config" / "autostart"
                desk_dir.mkdir(parents=True, exist_ok=True)
                desk = desk_dir / "jarvis.desktop"
                if currently_on:
                    desk.unlink(missing_ok=True)
                else:
                    desk.write_text(
                        "[Desktop Entry]\n"
                        f"Name={self._assistant_name}\n"
                        f"Exec={sys.executable} {script}\n"
                        "Type=Application\nTerminal=false\n"
                        "X-GNOME-Autostart-enabled=true\n"
                    )
            enabled = not currently_on
            self._update_autostart_btn(enabled)
            self._log.append_log(
                f"SYS: Auto-start {'enabled' if enabled else 'disabled'}.")
        except Exception as e:
            self._log.append_log(f"ERR: Auto-start failed — {e}")

    def _update_autostart_btn(self, enabled: bool):
        if not hasattr(self, '_autostart_btn'):
            return
        self._autostart_btn.setText("Avvio automatico     " + ("Attivo" if enabled else "Disattivato"))
        self._autostart_btn.setStyleSheet(f"color:{C.PRI if enabled else C.TEXT_MED}")

    def _set_unlock_pin(self):
        """The PIN that opens the lock screen another way (core/inputlock) -
        when Face Lock does not recognise the owner. Only its hash is kept."""
        from PyQt6.QtWidgets import QInputDialog, QLineEdit, QMessageBox
        from core import inputlock
        pw = QLineEdit.EchoMode.Password
        current = ""
        if inputlock.has_pin():
            current, ok = QInputDialog.getText(self, "Unlock PIN", "Your current PIN:", pw)
            if not ok:
                return
        pin, ok = QInputDialog.getText(
            self, "Unlock PIN",
            "A new PIN (at least 4 characters). It opens the lock screen when Face Lock "
            "does not recognise you:", pw)
        if not ok:
            return
        problem = inputlock.pin_problem(pin)
        if problem:
            QMessageBox.warning(self, "Unlock PIN", f"That PIN cannot be used: {problem}.")
            return
        again, ok = QInputDialog.getText(self, "Unlock PIN", "The same PIN again:", pw)
        if not ok:
            return
        if again.strip() != pin.strip():
            QMessageBox.warning(self, "Unlock PIN", "The two PINs are not the same. Nothing was changed.")
            return
        if inputlock.set_pin(pin, current):
            QMessageBox.information(self, "Unlock PIN", "Saved.")
        else:
            QMessageBox.warning(self, "Unlock PIN", "That is not your current PIN. Nothing was changed.")

    def _toggle_brief(self):
        from memory.config_manager import get_brief_enabled, save_brief_enabled
        new_val = not get_brief_enabled()
        save_brief_enabled(new_val)
        self._update_brief_btn(new_val)
        # The briefing is a routine now (core/routines); the switch drives it.
        try:
            from core.routines import desktop as _routines
            _routines.set_builtin_enabled("briefing", new_val)
        except Exception as e:
            print(f"[Routines] briefing switch not mirrored: {e}")

    # ── Wake word settings ───────────────────────────────────────────────────

    def _wake_state(self) -> dict:
        """Combined state for the two wake-word buttons. Readiness is a cheap,
        deterministic on-disk check now (see core.wake_word.is_ready), so there
        is nothing to cache — the button never flickers to a stale value."""
        if self.wake_get_state:
            try:
                s = self.wake_get_state()
                return {"ready": bool(s.get("ready")),
                        "enabled": bool(s.get("enabled")),
                        "awake": bool(s.get("awake"))}
            except Exception:
                pass
        # Before JarvisLive has wired its callback (drawer built at startup).
        ready, enabled = False, False
        try:
            from core.wake_word import is_ready
            from memory.config_manager import get_wake_word_enabled
            ready, enabled = is_ready(), get_wake_word_enabled()
        except Exception:
            pass
        return {"ready": ready, "enabled": enabled, "awake": True}

    def _refresh_wake_btns(self):
        if not hasattr(self, '_wake_btn'):
            return
        st = self._wake_state()
        self._sync_home_sleep(st["awake"])
        _on, _off = btn_css("on"), btn_css("off")
        self._wake_btn.setEnabled(True)
        if not st["ready"]:
            self._wake_btn.setText("Scarica parola di attivazione")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()
        elif st["enabled"]:
            self._wake_btn.setText("Parola di attivazione attiva")
            self._wake_btn.setStyleSheet(_on)
            self._wake_sleep_btn.show()
            self._wake_sleep_btn.setText("Vai a riposo" if st["awake"] else "Risveglia Jarvis")
            self._wake_sleep_btn.setStyleSheet(_off)
        else:
            self._wake_btn.setText("Parola di attivazione spenta")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()

    def _refresh_talk_btns(self):
        """Repaint the push-to-talk row from the saved setting."""
        if not hasattr(self, "_ptt_btn"):
            return
        from core.hotkey import chord_label
        from memory.config_manager import get_push_to_talk_enabled

        ptt = get_push_to_talk_enabled()
        self._ptt_btn.setText(f"Premi per parlare   {chord_label()}" if ptt
                              else "Premi per parlare disattivato")
        self._ptt_btn.setStyleSheet(btn_css("on" if ptt else "off"))
        self._ptt_btn.setToolTip(
            "Microphone stays closed until you hold the key — nothing is sent "
            "while you are not holding it." if ptt
            else "Hold a key to talk instead of streaming the mic continuously.")

    def _refresh_hud_btn(self):
        names = {"brain": "Sfera", "plasma": "Flusso", "vortice": "Vortice"}
        self._hud_btn.setText("Scena   ·   " + names.get(LOOK.get("orb"), "Plasma"))
        self._hud_btn.setStyleSheet(btn_css("choice"))
        self._hud_btn.setToolTip("Cambia scena")

    def _toggle_hud_style(self):
        modes = ("plasma", "brain", "vortice")
        self._choose_scene(modes[(modes.index(self.hud.active_style) + 1) % len(modes)])

    def _toggle_ptt(self):
        from memory.config_manager import (get_push_to_talk_enabled,
                                           save_push_to_talk_enabled)
        want = not get_push_to_talk_enabled()
        save_push_to_talk_enabled(want)
        scope = None
        if self.on_push_to_talk:
            try:
                scope = self.on_push_to_talk(want)
            except Exception as e:
                self._log.append_log(f"ERR: Push-to-talk failed — {e}")
                save_push_to_talk_enabled(False)
                want = False
        self._apply_ptt_shortcut(want and scope != "global")
        self._refresh_talk_btns()

    def _apply_ptt_shortcut(self, needed: bool):
        """Bind the chord inside the window when no global hook is available.

        On macOS and Linux there is no dependency-free way to read global key
        state, so the chord is at least live whenever this window has focus.
        Qt gives no key-release for a QShortcut, so a press latches the mic open
        and a short timer closes it; held down, auto-repeat keeps pushing that
        timer out, which behaves like holding a key.
        """
        from PyQt6.QtGui import QKeySequence, QShortcut
        from core.hotkey import qt_sequence

        if not needed:
            sc = getattr(self, "_ptt_sc", None)
            if sc is not None:
                sc.setEnabled(False)
                self._ptt_sc = None
            self._ptt_hold(False)
            return
        if getattr(self, "_ptt_sc", None) is not None:
            return

        self._ptt_release = QTimer(self)
        self._ptt_release.setSingleShot(True)
        self._ptt_release.setInterval(420)
        self._ptt_release.timeout.connect(lambda: self._ptt_hold(False))

        def _press():
            self._ptt_hold(True)
            self._ptt_release.start()

        self._ptt_sc = QShortcut(QKeySequence(qt_sequence()), self)
        self._ptt_sc.setAutoRepeat(True)
        self._ptt_sc.activated.connect(_press)

    def _ptt_hold(self, held: bool):
        """Report a windowed press/release to whoever owns the microphone."""
        cb = getattr(self, "ptt_hold", None)
        if cb:
            try:
                cb(bool(held))
            except Exception:
                pass

    def _toggle_wake_word(self):
        st = self._wake_state()
        if not st["ready"]:
            # First time: download openwakeword + model in a worker thread.
            self._wake_btn.setText("Scaricamento in corso…")
            self._wake_btn.setEnabled(False)
            def _work():
                try:
                    from core.wake_word import install_and_download
                    ok, msg = install_and_download(
                        logger=lambda m: self._log_sig.emit(f"SYS: {m}"))
                except Exception as e:
                    ok, msg = False, str(e)
                if ok and self.on_wake_toggle:
                    try:
                        self.on_wake_toggle(True)   # auto-enable after a successful download
                    except Exception:
                        pass
                self._wake_dl_sig.emit(ok, msg)
            threading.Thread(target=_work, daemon=True).start()
            return
        # Already downloaded → just flip enabled/disabled through JarvisLive.
        if self.on_wake_toggle:
            try:
                self.on_wake_toggle(not st["enabled"])
            except Exception:
                pass
        self._refresh_wake_btns()

    def _on_wake_install_done(self, ok: bool, msg: str):
        self._log_sig.emit(f"SYS: {'Wake word ready.' if ok else 'Wake word setup failed: ' + msg}")
        self._refresh_wake_btns()

    def _tap_wake_manual(self):
        if self.on_wake_manual:
            try:
                self.on_wake_manual()
            except Exception:
                pass
        self._refresh_wake_btns()

    def _update_brief_btn(self, enabled: bool):
        if not hasattr(self, '_brief_btn'):
            return
        self._brief_btn.setText("Riepilogo mattutino attivo" if enabled else "Riepilogo mattutino spento")
        self._brief_btn.setStyleSheet(btn_css("on" if enabled else "off"))

    def _open_customize(self):
        cfg = _read_full_config()
        if self._customize_overlay:
            try:
                self._customize_overlay.hide()
            except RuntimeError:
                pass
        cw = self.centralWidget()
        ov = CustomizeOverlay(
            cfg.get("assistant_name", "JARVIS") or "JARVIS",
            cfg.get("user_name", ""),
            C.PRI,
            cfg.get("voice_name", ""),
            parent=cw,
        )
        ov.on_preview = self._preview_ui_color
        ov.saved.connect(self._apply_name_update)
        self._show_popup(ov, CustomizeOverlay._OW, CustomizeOverlay._OH)
        self._customize_overlay = ov

    def _preview_ui_color(self, hex_color: str):
        """Live preview — paints the whole interface the new colour (does NOT write to config)."""
        old = current_palette()
        if apply_ui_accent(hex_color):
            retheme_all_widgets(old, current_palette())

    def _apply_name_update(self, name: str, user_name: str, ui_color: str = "",
                           voice: str = ""):
        """Update all name/theme-dependent UI elements and persist to config."""
        self._assistant_name = name.strip() or "JARVIS"
        display = self._assistant_name.upper()
        self.setWindowTitle(f"{display} — {APP_VERSION}")
        self._title_lbl.setText(display)
        self._title_lbl.setToolTip(self._subtitle(display))
        self._log._ai_name_lc = self._assistant_name.lower()
        self.hud._assistant_name = display

        color_changed = False
        if ui_color:
            LOOK.set("tv_accent", True)
            old = current_palette()
            if apply_ui_accent(ui_color):
                # Live-paint the whole interface (panels, buttons, borders, HUD)
                retheme_all_widgets(old, current_palette())
                color_changed = old["PRI"] != C.PRI

        # Voice change → persist and, if it actually changed, rebuild the Live
        # session so the new voice takes effect (it's fixed at connect time).
        voice_changed = False
        if voice:
            from memory.config_manager import get_voice, save_voice
            if voice != get_voice():
                save_voice(voice)
                voice_changed = True

        try:
            from memory.config_manager import update_config
            fields = {"assistant_name": self._assistant_name, "user_name": user_name.strip()}
            if ui_color:
                fields["ui_color"] = ui_color.strip().lower()
            update_config(**fields)
            self._log.append_log(f"SYS: Identity updated — {display}")
            if color_changed:
                self._log.append_log(f"SYS: UI colour applied — {ui_color}")
            if voice_changed:
                self._log.append_log(f"SYS: Voice set — {voice}")
        except Exception as e:
            self._log.append_log(f"ERR: Config save failed — {e}")

        self._refresh_identity_rows()

        if voice_changed and self.on_voice_change:
            self.on_voice_change()

    def _centre_overlay(self, ov) -> None:
        """Place a floating overlay in the middle of the HUD and show it."""
        self._show_popup(ov)

    # ── Pop-ups: one at a time, always inside the window ─────────────────────
    _POPUP_TYPES = ("SetupOverlay", "CustomizeOverlay", "PluginManagerOverlay",
                    "AudioDeviceOverlay", "MemoryOverlay", "PluginSettingsOverlay",
                    "RemoteKeyOverlay", "ProvidersOverlay", "AppearanceOverlay")

    def _popups(self) -> list:
        cw = self.centralWidget()
        if cw is None:
            return []
        return [w for w in cw.children()
                if isinstance(w, QWidget) and type(w).__name__ in self._POPUP_TYPES]

    def _close_popups(self, keep=None) -> None:
        """Close every open pop-up except `keep` (and first-run setup, which
        stays until it is done)."""
        for w in self._popups():
            if w is keep or not w.isVisible() or type(w).__name__ == "SetupOverlay":
                continue
            try:
                if hasattr(w, "_do_close"):
                    w._do_close()
                else:
                    w.hide()
            except RuntimeError:
                pass

    def _show_popup(self, ov, w: int | None = None, h: int | None = None) -> None:
        """Show a pop-up: the others close, the drawers close, and it is
        fitted between the header and the dock - now and on every resize."""
        self._close_popups(keep=ov)
        self._close_setup()
        self._close_controls()
        if w is None or h is None:
            ov.adjustSize()
            hint = ov.sizeHint()
            w = w or max(ov.width(), hint.width())
            h = h or max(ov.height(), hint.height())
        ov._want = (int(w), int(h))
        self._fit_popup(ov)
        ov.show()
        ov.raise_()
        from gui.fx import enter_panel
        enter_panel(ov)

    def _fit_popup(self, ov) -> None:
        cw = self.centralWidget()
        want_w, want_h = getattr(ov, "_want", (ov.width(), ov.height()))
        top = (self._header.height() + 6) if hasattr(self, "_header") else 8
        bottom = cw.height() - ((self._dock.height() + 4) if hasattr(self, "_dock") else 8)
        if bottom - top < 320:                       # tiny window: use all of it
            top, bottom = 6, cw.height() - 6
        avail_w = max(200, cw.width() - 24)
        if ov.minimumWidth() == ov.maximumWidth() and ov.minimumWidth() > avail_w:
            ov.setFixedWidth(avail_w)
        w = min(want_w, avail_w)
        if ov.minimumWidth() == ov.maximumWidth():
            w = ov.minimumWidth()
        h = max(120, min(want_h, bottom - top))
        ov.setGeometry((cw.width() - w) // 2, top + max(0, (bottom - top - h) // 2), w, h)

    # ── Audio devices ────────────────────────────────────────────────────────

    def _open_shelf(self):
        from gui.file_shelf import FileShelf
        from gui.sheets import Sheet
        self._close_setup()
        panel = Sheet(self,"File del notch","plus",530)
        shelf=FileShelf()
        shelf.setMinimumHeight(260)
        panel.box.addWidget(shelf)
        panel.exec()
        panel.deleteLater()

    def _open_speakers(self):
        from gui.speakers import Speakers
        from core import inputlock
        if inputlock.held() or getattr(self,"_speaker_panel_open",False):
            return
        self._close_setup()
        panel=Speakers(self)
        self._speaker_panel_open=True
        try:
            panel.exec()
        finally:
            self._speaker_panel_open=False
            panel.cleanup()
            panel.deleteLater()

    def _open_audio_devices(self):
        ov = AudioDeviceOverlay(parent=self.centralWidget())
        ov.picked.connect(self._on_audio_devices_applied)
        self._centre_overlay(ov)
        self._audio_overlay = ov            # keep a reference so it isn't GC'd

    def _on_audio_devices_applied(self):
        self._log.append_log("SYS: Audio devices updated.")
        if self.on_audio_device_change:
            self.on_audio_device_change()

    # ── Engine & providers ───────────────────────────────────────────────────

    def _open_providers(self):
        """Open the engine panel. Everything it needs is imported on this call.

        A failure here must not take the drawer with it — the folder can be
        deleted, which is the point of it being a folder, and the honest answer
        to that is a line in the log rather than a traceback.
        """
        try:
            ov = ProvidersOverlay(parent=self.centralWidget())
        except ImportError:
            self._log.append_log(
                "SYS: The providers folder is not installed — "
                "the assistant runs on Gemini Live.")
            return
        except Exception as e:
            self._log.append_log(f"SYS: Provider settings unavailable: {e}")
            return
        ov.changed.connect(self._on_providers_applied)
        self._centre_overlay(ov)
        self._providers_overlay = ov        # keep a reference so it isn't GC'd

    def _on_providers_applied(self):
        """Rebuild the session so the new engine takes over.

        Reuses the audio-device callback rather than adding a second one: both
        mean 'the conversation has to be rebuilt', main.py already keeps the
        transcript across such a rebuild through session resumption, and one
        path that is known to work is better than two that look alike."""
        self._refresh_identity_rows()
        self._log.append_log("SYS: Engine settings saved — reconnecting.")
        if self.on_audio_device_change:
            self.on_audio_device_change()

    # ── Memory panel ─────────────────────────────────────────────────────────

    def _open_memory_panel(self):
        ov = MemoryOverlay(parent=self.centralWidget())
        self._centre_overlay(ov)
        self._memory_overlay = ov

    # ── Irreversible-action confirmation ─────────────────────────────────────

    def _show_confirm_banner(self, title: str, detail: str):
        self._hide_confirm_banner()
        ov = ConfirmBanner(title, detail, parent=self.centralWidget())
        ov.answered.connect(self._on_confirm_answered)
        self._centre_overlay(ov)
        self._confirm_overlay = ov
        self._request_text = title + "\n" + detail

    def _hide_confirm_banner(self):
        ov = getattr(self, "_confirm_overlay", None)
        if ov is not None:
            ov.hide()
            ov.deleteLater()
            self._confirm_overlay = None
            self._request_text = ""

    def _on_confirm_answered(self, accepted: bool):
        # Tear the banner down first: core.confirm.resolve() may be about to
        # shut the machine down, and a live widget mid-callback is not where you
        # want to be when that happens.
        self._hide_confirm_banner()
        try:
            from core.confirm import resolve
            resolve(bool(accepted))
        except Exception as e:
            self._log.append_log(f"ERR: Confirmation failed — {e}")

    def _open_plugin_manager(self):
        plugins = self.get_plugins() if self.get_plugins else []
        cw = self.centralWidget()
        ov = PluginManagerOverlay(plugins, parent=cw)
        self._show_popup(ov, ov.sizeHint().width(), ov.sizeHint().height())
        self._plugin_manager_overlay = ov   # keep a reference so it isn't GC'd

    def _open_plugin_settings(self):
        sections = self.get_plugin_settings() if self.get_plugin_settings else []
        cw = self.centralWidget()
        ov = PluginSettingsOverlay(sections, parent=cw)
        self._show_popup(ov, PluginSettingsOverlay._OW, 560)
        self._plugin_settings_overlay = ov   # keep a reference so it isn't GC'd

    # ── Clipboard intelligence ───────────────────────────────────────────────────

    def _on_clipboard_changed(self):
        try:
            text = QApplication.clipboard().text().strip()
            if len(text) >= 10:
                self._clipboard_sig.emit(text)
        except Exception:
            pass

    def _show_clipboard_panel(self, text: str):
        self._clipboard_panel.show_clipboard(text)
        self._position_clipboard_panel()

    def _position_clipboard_panel(self):
        cw = self.centralWidget()
        pw = ClipboardPanel._W
        ph = self._clipboard_panel.sizeHint().height() or ClipboardPanel._H
        x = (cw.width() - pw) // 2
        y = cw.height() - ph - 6
        self._clipboard_panel.setGeometry(x, y, pw, ph)
        self._clipboard_panel.raise_()

    def _on_clipboard_action(self, cmd: str):
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(cmd,), daemon=True).start()

    # ────────────────────────────────────────────────────────────────────────────

    def _do_interrupt(self):
        self.hud.clear_scene()
        if self.on_interrupt:
            self.on_interrupt()

    def _toggle_mute(self):
        # A deliberate press settles the question: whatever the video did, or is
        # about to do, the user has now said what they want.
        self._video_auto_muted = False
        self._set_muted(not self._muted)

    def _set_muted(self, muted: bool, note: str = ""):
        muted = bool(muted)
        if muted == self._muted:
            return
        self._muted = muted
        self.hud.muted = muted
        self._style_mute_btn()
        if muted:
            self._apply_state("MUTED")
            self._log.append_log("SYS: Microfono PC spento. Stanza resta indipendente." + (f" {note}" if note else ""))
        else:
            self._apply_state("LISTENING")
            self._log.append_log("SYS: Microfono PC attivo." + (f" {note}" if note else ""))

    def _style_mute_btn(self):
        state = "spento" if self._muted else "attivo"
        action = "Attiva" if self._muted else "Disattiva"
        self._mute_btn.setText("")
        self._mute_btn.set_look("mic_off" if self._muted else "mic",
                                f"Microfono PC {state}", "MUTED_C" if self._muted else "GREEN")
        self._mute_btn.setToolTip(f"{action} il microfono del PC [F4]. Stanza resta indipendente.")
        self._refresh_status_strip()

    def _send(self):
        txt = self._input.text().strip()
        from core import inputlock
        if not txt or inputlock.held(): return
        self._input.clear()
        from plugins.visual_scene import requests_report
        if not self._current_file and (requests_report(txt) or txt.casefold() in ("agente", "oggi")):
            self._workspace({"agente":"agent", "oggi":"day"}.get(txt.casefold(),"report"))
            return
        if not self._current_file and txt.casefold().startswith("idea ") and len(txt)>5:
            self._workspace("agent")
            self.agent.idea.setText(txt[5:])
            self.agent.save()
            return
        self._log.append_log(f"You: {txt}")
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(txt,), daemon=True).start()

    def _apply_state(self, state: str):
        self.hud.state    = state
        if state == "SLEEPING":
            self.hud.clear_scene()
        self.hud.speaking = (state == "SPEAKING")
        if hasattr(self, "_state_chip"):
            self._state_chip.set_state(state)

    def _check_config(self) -> bool:
        d = _read_full_config()
        if not d.get("os_system"):
            return False
        providers = d.get("providers") if isinstance(d.get("providers"), dict) else {}
        # A Gemini key, or a choice to run without one: a local engine needs no key.
        return bool(d.get("gemini_api_key") or d.get("local_only")
                    or str(providers.get("mode") or "").lower() == "pipeline")

    def _show_setup(self):
        ov = SetupOverlay(self.centralWidget())
        ov.done.connect(self._on_setup_done)
        self._show_popup(ov, 460, 440)
        self._overlay = ov

    def _on_setup_done(self, key: str, os_name: str):
        # Merged into the settings, never written over them. This used to replace
        # the whole file with these two keys, so re-entering a key after an
        # "API key invalid" error erased every other setting — the wake word, the
        # local engine, plugin credentials, the assistant's name.
        from memory.config_manager import update_config
        fields = {"os_system": os_name, "local_only": not key}
        if key:
            fields["gemini_api_key"] = key
        update_config(**fields)
        try:
            from core import gemini as _gemini
            _gemini.api_key(refresh=True)
        except Exception:
            pass
        if not key:
            QTimer.singleShot(400, self._open_providers)
        self._ready = True
        if self._overlay:
            self._overlay.hide()
            self._overlay = None
        self._apply_state("LISTENING")
        self._assistant_name = _read_full_config().get("assistant_name", "JARVIS") or "JARVIS"
        self._log.append_log(f"SYS: Initialised. OS={os_name.upper()}. {self._assistant_name} online.")


