import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import numpy as np
from core import alerts
from dashboard.server import DashboardServer
from main import JarvisLive, _live_idle
from plugins import _lens_watch


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def test_idle_heartbeat_is_synthetic_and_cancelled_with_writer(self):
        live = JarvisLive.__new__(JarvisLive)
        live._heartbeat_interval = .02
        live.out_queue = asyncio.Queue()
        sent = asyncio.Queue()
        async def send(**params):
            sent.put_nowait(params)
        live.session = SimpleNamespace(send_realtime_input=send)
        worker = asyncio.create_task(live._send_realtime())
        beat = await asyncio.wait_for(sent.get(), 1)
        self.assertEqual(beat["audio"].data, bytes(1280))
        self.assertEqual(beat["audio"].mime_type, "audio/pcm;rate=16000")
        await live.out_queue.put({"data": b"voice"})
        voice = await asyncio.wait_for(sent.get(), 1)
        self.assertEqual(voice["audio"].data, b"voice")
        worker.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await worker
        await asyncio.sleep(.04)
        self.assertTrue(sent.empty())

    async def test_local_engine_does_not_receive_heartbeat(self):
        live = JarvisLive.__new__(JarvisLive)
        live._heartbeat_interval = .005
        live._engine = object()
        live.out_queue = asyncio.Queue()
        live.session = SimpleNamespace(send_realtime_input=AsyncMock())
        worker = asyncio.create_task(live._send_realtime())
        await asyncio.sleep(.03)
        worker.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await worker
        live.session.send_realtime_input.assert_not_called()

    def test_idle_only_for_explicit_inactivity(self):
        self.assertTrue(_live_idle(ExceptionGroup("reader", [
            RuntimeError("1008 None. Session closed due to client inactivity.")])))
        self.assertFalse(_live_idle(RuntimeError("1008 Invalid authorization")))
        self.assertFalse(_live_idle(RuntimeError("Invalid request")))

    async def test_one_failed_alarm_does_not_block_the_next(self):
        live = SimpleNamespace(_is_speaking=False, ui=Mock())
        retries = {}
        with tempfile.TemporaryDirectory() as root, patch.object(alerts, "DB", Path(root)/"test.db"), \
                patch("core.inputlock.held", return_value=False), \
                patch.object(alerts, "announce", side_effect=[RuntimeError("audio"), True, True]) as say:
            first = alerts.schedule(1, "Uno", "alarm")
            alerts.schedule(2, "Due", "reminder")
            self.assertTrue(await alerts._deliver_next(live, retries))
            self.assertEqual([row[0] for row in alerts.pending()], [first])
            self.assertFalse(await alerts._deliver_next(live, retries))
            retries[first] = (1, 0)
            self.assertTrue(await alerts._deliver_next(live, retries))
            say.assert_awaited_with(live, "Uno", "alarm", first=False)
            self.assertEqual(alerts.pending(), [])

    async def test_spoken_alarm_online(self):
        live = SimpleNamespace(_routine_ready=lambda: True, ui=Mock())
        async def speak(**kwargs):
            live._last_live_audio = time.monotonic()
        live.session = SimpleNamespace(send_client_content=AsyncMock(side_effect=speak))
        with patch.object(alerts, "play_chime") as chime, patch("core.inputlock.held", return_value=False):
            self.assertTrue(await alerts.announce(live, "Prova", "alarm"))
            chime.assert_called_once_with("alarm")
            self.assertFalse(live._alert_active)
            live.session.send_client_content.assert_awaited_once()

    async def test_spoken_alarm_without_session(self):
        live = SimpleNamespace(_routine_ready=lambda: False, ui=Mock())
        async def voice(self, text):
            yield bytes(1200)
        with patch.object(alerts, "_play") as play, patch("core.inputlock.held", return_value=False), \
                patch("providers.tts_system.SystemTTS.speak", voice):
            self.assertTrue(await alerts.announce(live, "Prova", "reminder"))
            self.assertEqual(play.call_count, 2)
            self.assertFalse(live._alert_active)


class TVTests(unittest.TestCase):
    def test_reminders_persist_and_cancel_individually(self):
        from actions.reminder import reminder
        with tempfile.TemporaryDirectory() as root, patch.object(alerts, "DB", Path(root)/"test.db"), \
                patch("actions.reminder._mirror_to_cloud", return_value=""):
            reminder({"date":"2098-04-04","time":"13:05","message":"Avviso","kind":"alarm"})
            reminder({"date":"2098-04-04","time":"13:05","message":"Altro"})
            first, second = alerts.pending()
            self.assertEqual(first[3], "alarm")
            self.assertEqual(second[3], "reminder")
            self.assertTrue(alerts.cancel(first[0]))
            self.assertEqual(alerts.pending(), [second])
            self.assertFalse(alerts.cancel(first[0]))
            self.assertTrue(np.any(alerts.chime("reminder")))
            self.assertGreater(len(alerts.chime("alarm")),len(alerts.chime("reminder")))

    def test_secondary_screen_left_of_primary(self):
        from gui.displays import tv_screen
        primary = Mock()
        tv = Mock()
        tv.geometry.return_value.x.return_value = -1920
        with patch("gui.displays.QGuiApplication") as app:
            app.primaryScreen.return_value = primary
            app.screens.return_value = [tv, primary]
            self.assertIs(tv_screen(), tv)
            app.screens.return_value = [primary]
            self.assertIs(tv_screen(), primary)

    def test_guide_measures_controls_and_excludes_passwords(self):
        from core.screenview import Element, View
        view = View(os_name="windows", source="uia", elements=[
            Element(1, "button", "Salva", "", -1700, 100, 100, 40),
            Element(2, "edit", "Segreto", "secret", -1500, 80, 100, 40, protected=True)])
        with patch("core.screenview.look", return_value=view) as scan, \
                patch("core.screenview._physical_to_logical", return_value=1):
            geo = (-1920,0,1280,720,1.5)
            controls = _lens_watch.controls(geo)
            scan.assert_called_once_with(budget_s=.7, allow_ocr=False)
            self.assertEqual(list(controls), [1])
            self.assertEqual(controls[1][2:4], (180,80))
            step, _ = _lens_watch.anchor({"id":1, "x":999, "y":1}, controls, geo)
            self.assertAlmostEqual(step.x, 180/1280*1000)
            step, _ = _lens_watch.anchor({"id":98,"x":1,"y":1},controls,geo)
            self.assertFalse(step.has_target)

    def test_pairing_key_not_in_url_query(self):
        srv = DashboardServer()
        srv._server = SimpleNamespace(started=True)
        url, key, qr, manual, _, _ = srv.pairing()
        self.assertTrue(url.startswith("https://"))
        self.assertIn(".local:8001", manual)
        self.assertEqual(qr, url+"/#pair="+key)
        srv.pairing()
        self.assertNotIn(key, srv._pending_keys)
