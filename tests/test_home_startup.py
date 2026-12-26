import asyncio
import unittest
from unittest.mock import Mock, patch

import numpy as np

from core import phone_agenda
from core.startup_clap import DoubleClap
from main import JarvisLive


class StartupTests(unittest.IsolatedAsyncioTestCase):
    def test_quiet_claps_and_manual_rearm(self):
        from core.startup_clap import IntroGate
        x=np.random.default_rng(42).normal(0,960,450)*np.exp(-np.arange(450)/170)
        pair=np.concatenate([np.zeros(4800),x,np.zeros(5000),x,np.zeros(1000)]).astype(np.int16)
        self.assertFalse(IntroGate().feed(pair,Mock()))
        self.assertTrue(IntroGate("sensitive").feed(pair,Mock()))
        self.assertFalse(IntroGate("off").feed(pair*6,Mock()))
        live=JarvisLive.__new__(JarvisLive)
        live._intro_played=True
        with patch("memory.config_manager.update_config") as save, patch("main.inputlock.held",return_value=False):
            self.assertTrue(live._configure_intro("sensitive"))
            save.assert_called_once_with(intro_clap_mode="sensitive")
            self.assertFalse(live._intro_played)
            self.assertTrue(live._configure_intro("off"))
            live._on_intro_confirmed()
            self.assertFalse(live._intro_played)

    def test_microphone_impulses(self):
        def detect(gap, sound):
            detector = DoubleClap()
            signal = np.concatenate((np.zeros(3200), sound, np.zeros(gap), sound,
                                     np.zeros(12000))).astype(np.int16)
            return any(detector.feed(signal[i:i+317]) for i in range(0, len(signal), 317))

        rng = np.random.default_rng(42)
        clap = rng.normal(0, 8000, 450) * np.exp(-np.arange(450)/170)
        self.assertTrue(detect(5000, clap))
        self.assertTrue(detect(5000, clap*.29))
        self.assertFalse(detect(900, clap))
        self.assertFalse(detect(14500, clap))
        self.assertFalse(detect(5000, np.zeros(450)))
        self.assertFalse(detect(5000, np.sin(np.arange(450)*.12)*9000))
        self.assertFalse(detect(5000, rng.normal(0, 6000, 3500)))

        self.assertFalse(detect(5000, np.sin(np.arange(450)*1.5)*9000))
        self.assertFalse(detect(5000, np.array([30000, -30000])))
        self.assertFalse(detect(5000, rng.normal(0, 6000, 450)))
        self.assertFalse(detect(5000, rng.normal(0, 8000, 450) * .1))

    def test_require_exactly_two_isolated_claps(self):
        rng = np.random.default_rng(7)
        def clap():
            return rng.normal(0, 7500, 450) * np.exp(-np.arange(450)/170)

        def detect(*events):
            data = np.concatenate([np.zeros(4100), *events, np.zeros(11000)])
            data += rng.normal(0, 80, len(data))
            return DoubleClap().feed(data.astype(np.int16))

        gap = np.zeros(4900)
        self.assertTrue(detect(clap(), gap, clap()))
        self.assertFalse(detect(clap()))
        self.assertFalse(detect(clap(), gap, clap(), gap, clap()))
        self.assertFalse(detect(clap(), gap, clap() * .28))
        self.assertFalse(detect(clap(), gap, np.ones(320)*1200, gap, clap()))

    def test_local_intro_is_short_and_fades(self):
        import tempfile
        import soundfile as sf
        from pathlib import Path
        from core.startup_clap import intro_samples
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "music.wav"
            sf.write(path, np.full((8000 * 20, 2), 0.5), 8000)
            audio, rate = intro_samples(path)
            self.assertEqual(len(audio), rate * 15)
            self.assertAlmostEqual(audio[0, 0], .09)
            self.assertLess(audio[-rate, 0], .01)
            self.assertTrue(np.all(audio[-1] == 0))

    async def test_one_song_per_app_lifetime(self):
        live = JarvisLive.__new__(JarvisLive)
        live._phone_active = live._intro_played = live._is_speaking = False
        live.ui = Mock(muted=True)
        live.wake = Mock()
        live._routines = None
        events = []
        with (patch("core.startup_clap.speak_greeting", side_effect=lambda routines: events.append("voice")),
              patch("core.startup_clap._open_browser", side_effect=lambda: events.append("browser")),
              patch("core.startup_clap._open_discord", side_effect=lambda: events.append("discord")),
              patch("core.startup_clap._open_spotify", side_effect=lambda: events.append("spotify")),
              patch("core.startup_clap.play_intro", side_effect=lambda: events.append("music")) as play):
            live._on_intro_confirmed()
            self.assertFalse(live._intro_played)
            live.ui.muted = False
            live._on_intro_confirmed()
            live._on_intro_confirmed()
            await asyncio.gather(*live._bg_tasks)
            live._on_intro_confirmed()
            play.assert_called_once_with()
            live.wake.assert_called_once()
            self.assertCountEqual(events, ["voice", "browser", "discord", "spotify", "music"])
            self.assertFalse(live._intro_speaking)

    async def test_claps_need_a_recognized_phrase(self):
        from core.startup_clap import IntroGate
        live = JarvisLive.__new__(JarvisLive)
        live.ui = Mock()
        live._on_intro_confirmed = Mock()
        gate = IntroGate()
        rng = np.random.default_rng(42)
        clap = rng.normal(0, 8000, 450) * np.exp(-np.arange(450)/170)
        pair = np.concatenate((np.zeros(3200), clap, np.zeros(5000), clap, np.zeros(1000)))
        submit = Mock()
        gate.feed(pair.astype(np.int16), submit)
        gate.feed(np.zeros(81000, np.int16), submit)
        submit.assert_not_called()
        for match in (False, True):
            gate.feed(pair.astype(np.int16), submit)
            gate.feed(np.full(16000, 800, np.int16), submit)
            gate.feed(np.zeros(12000, np.int16), submit)
            with patch("core.startup_clap.matches_phrase", return_value=match):
                live._check_intro_phrase(gate, *submit.call_args.args)
                await asyncio.gather(*live._bg_tasks)
            self.assertEqual(live._on_intro_confirmed.call_count, int(match))

    def test_browser_failure_does_not_skip_discord(self):
        from core.startup_clap import open_essentials
        with (patch("core.startup_clap._open_browser", side_effect=OSError("offline")),
              patch("core.startup_clap._open_discord") as discord,
              patch("core.startup_clap._open_spotify")):
            self.assertEqual(open_essentials(), ["Browser: offline"])
            discord.assert_called_once_with()

    def test_snapshot_name_privacy_and_pause(self):
        facts = [dict(category="identity",key="name",value="Test"),
                 dict(category="notes", key="api_key", value="hidden"),
                 dict(category="notes", key="details", value="password hidden"),
                 dict(category="notes", key="folder", value=r"C:\private"),
                 dict(category="projects", key="color", value="blue")]
        with patch("memory.config_manager.get_user_name", return_value="Demo"), \
                patch("memory.memory_manager.all_entries_for_ui", return_value=facts), \
                patch("memory.config_manager.share_dashboard_memory", return_value=True), \
                patch.object(phone_agenda, "request", return_value={"ok":True}) as request:
            phone_agenda.sync_memory({})
            upload = request.call_args.args[1]
            self.assertEqual(upload["facts"], [["identity","user_name","Demo"],
                ["identity","name","Test"],["projects","color","blue"]])
            phone_agenda.sync_memory({"revision":upload["revision"]})
            phone_agenda.sync_memory({"paused":True})
            self.assertEqual(request.call_count, 1)
