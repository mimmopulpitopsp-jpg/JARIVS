"""Regression checks for the glass controls and streaming speech profile."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from core.voice_colour import VoiceColour
from memory import config_manager


class VoiceTests(unittest.TestCase):
    def test_fragmented_audio_matches_single_block(self):
        source = np.random.default_rng(42).integers(-32000, 32000, 4800, dtype=np.int16)
        expected = VoiceColour(24000).process(source)
        stream = VoiceColour(24000)
        pieces = np.split(source, [0, 1, 13, 253, 256, 265, 960, 4095])
        actual = np.concatenate([stream.process(part) for part in pieces])
        self.assertEqual(actual.dtype, np.int16)
        np.testing.assert_allclose(actual, expected, atol=1)

    def test_peaks_and_reset_between_utterances(self):
        stream = VoiceColour(24000)
        tone = np.rint(32767 * np.sin(np.arange(2400) * np.pi / 60)).astype(np.int16)
        result = stream.process(tone)
        peak = np.max(np.abs(result.astype(np.int32)))
        self.assertGreater(peak, 30000)
        self.assertLess(peak, 32767)
        stream.reset()
        silence = np.zeros(480, dtype=np.int16)
        np.testing.assert_array_equal(stream.process(silence), silence)

    def test_profile_defaults_to_jarvis_and_honours_opt_out(self):
        with patch.object(config_manager, "load_api_keys", return_value={}) as read:
            self.assertTrue(config_manager.get_voice_profile())
            read.return_value = {"jarvis_voice": False}
            self.assertFalse(config_manager.get_voice_profile())


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_select_scene_and_restore_on_reload(self):
        from gui.glass import Selector
        selector = Selector()
        selector.picked.connect(selector.select)
        with patch.object(config_manager, "load_api_keys") as read:
            for name in ("vortice", "plasma", "brain", "brain"):
                selector.buttons[name].click()
                checked = [k for k, btn in selector.buttons.items() if btn.isChecked()]
                self.assertEqual(checked, [name])
                read.return_value = {"ui_look": {"orb": name}}
                self.assertEqual(config_manager.get_ui_look()["orb"], name)
            read.return_value = {"ui_look": {"orb": "unknown"}}
            self.assertEqual(config_manager.get_ui_look()["orb"], "brain")

    def test_voice_reconnect_only_after_successful_save(self):
        from gui.window import MainWindow
        window = SimpleNamespace(_voice_btn=Mock(), on_voice_change=Mock(), _log=Mock())
        with patch.object(config_manager, "update_config") as save:
            MainWindow._change_voice_profile(window, False)
            save.assert_called_once_with(jarvis_voice=False)
            window._voice_btn.setText.assert_called_once_with("Naturale")
            window.on_voice_change.assert_called_once_with()
            save.side_effect = OSError("read-only")
            MainWindow._change_voice_profile(window, True)
            window._voice_btn.setChecked.assert_called_once_with(False)
            window.on_voice_change.assert_called_once_with()

    def test_accent_is_exact_and_persists_in_glass(self):
        from gui.theme import C, current_palette, apply_ui_accent, DEFAULT_UI_COLOR
        from gui.window import MainWindow
        from gui.look import LOOK
        original = current_palette()
        try:
            window = SimpleNamespace(_preview_ui_color=apply_ui_accent, _on_look_changed=Mock())
            with patch.dict(LOOK, hybrid=True), patch("gui.look.save_ui_look"), patch.object(config_manager, "update_config") as save:
                MainWindow._set_accent(window, "#CE69FF")
                save.assert_called_once_with(ui_color="#ce69ff")
                self.assertEqual(C.PRI, "#ce69ff")
                self.assertTrue(LOOK["hybrid"])
                apply_ui_accent(DEFAULT_UI_COLOR)
                self.assertEqual(C.PRI, DEFAULT_UI_COLOR)
        finally:
            for k, v in original.items():
                setattr(C, k, v)

    def test_vortex_does_not_accumulate_turns_over_time(self):
        from gui.orbit import _spiral
        for t in (0, 900, 3600, 86400):
            phase = _spiral(np.linspace(0, 1, 100), t)
            self.assertLess(np.abs(np.diff(phase)).sum(), 8)

    def test_captions_update_while_speaking(self):
        from gui.transcript import Transcript
        widget = Transcript()
        widget.resize(820, 50)
        widget.stream("Un esempio")
        widget.stream("Un esempio completo")
        self.assertEqual(widget.text(), "Un esempio completo")
        self.assertFalse(widget.grab().isNull())
        widget.clear()
        self.assertFalse(widget.text())

    def test_side_trays_follow_hud_when_results_or_quiz_open(self):
        from PyQt6.QtCore import QPoint, QRect, Qt
        from PyQt6.QtWidgets import QSplitter, QWidget
        from gui.window import _hud_with_trays

        split = QSplitter(Qt.Orientation.Vertical)
        self.addCleanup(split.close)
        canvas, left, right, results, quiz = (QWidget() for _ in range(5))
        left.setFixedWidth(242)
        right.setFixedWidth(300)
        split.addWidget(_hud_with_trays(canvas, left, right))
        for panel in (results, quiz):
            split.addWidget(panel)
            panel.hide()
        split.resize(1280, 620)
        split.show()
        self.app.processEvents()
        initial = left.height()
        for panel in (results, quiz):
            panel.show()
            for height in (390, 230):
                split.setSizes([height, 620 - height, 620 - height])
                self.app.processEvents()
                self.assertGreater(panel.height(), 0)
                for tray in (left, right):
                    area = QRect(tray.mapTo(split, QPoint()), tray.size())
                    self.assertGreater(area.height(), 0)
                    self.assertLess(area.height(), initial)
                    self.assertFalse(area.intersects(panel.geometry()))
                self.assertEqual(canvas.width(), split.width())
            panel.hide()
            self.app.processEvents()
            self.assertEqual(left.height(), initial)
