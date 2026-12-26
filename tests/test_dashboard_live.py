import asyncio
import time
import unittest
from unittest.mock import patch

import numpy as np

from core import audio_devices, phone_agenda
from core.voice_state import offer_audio
from main import JarvisLive


class AudioTests(unittest.TestCase):
    def test_microphone_handles_reversed_or_missing_channel(self):
        mono = np.array([100, -500, 300, -400], dtype=np.int16)
        for stereo in ((mono, -mono), (mono, mono), (mono*0, mono), (mono, mono*0)):
            np.testing.assert_array_equal(audio_devices.microphone_mono(np.column_stack(stereo)), mono)

    def test_default_wasapi_and_native_rate(self):
        with patch.object(audio_devices, "resolve", return_value=None), \
                patch("sounddevice.query_hostapis", return_value=[{"name":"Windows WASAPI", "default_output_device":7}]), \
                patch.object(audio_devices, "_usable", return_value=True), \
                patch("sounddevice.query_devices", return_value={"default_samplerate":48000}):
            self.assertEqual(audio_devices.live_endpoint("missing", "output"), 7)
            self.assertEqual(list(audio_devices.stream_options(7, "output", 44100)),
                             [(48000,"low"),(48000,"high"),(44100,"low"),(44100,"high")])

    def test_pressure_keeps_latest_audio_and_turn_boundary(self):
        q = asyncio.Queue(maxsize=2)
        offer_audio(q, {"audio_stream_end":True})
        offer_audio(q, {"data":b"old"})
        offer_audio(q, {"data":b"new"})
        self.assertTrue(q.get_nowait()["audio_stream_end"])
        self.assertEqual(q.get_nowait()["data"], b"new")

    def test_remote_opens_only_general_home(self):
        from gui.window import MainWindow
        from types import SimpleNamespace
        from threading import Event
        from unittest.mock import Mock
        ready=Event()
        shell=SimpleNamespace(_open_home_sig=Mock())
        shell._open_home_sig.emit.side_effect=lambda token: ready.set()
        with patch.object(phone_agenda,"SECRET") as secret, \
                patch.object(phone_agenda,"request",return_value={"grant":"once"}) as request, \
                patch("PyQt6.QtGui.QDesktopServices.openUrl",return_value=True) as launch:
            secret.is_file.return_value=True
            MainWindow._open_remote(shell)
            self.assertTrue(ready.wait(2))
            request.assert_called_once_with("launch")
            shell._open_home_sig.emit.assert_called_once_with("once")
            MainWindow._open_home_browser(shell,"once")
            self.assertEqual(launch.call_args.args[0].toString(),phone_agenda.ORIGIN+"/#start=once")


class SendTests(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_live_drops_expired_frames_but_flushes_ptt(self):
        out = asyncio.Queue()
        class Session:
            async def send_realtime_input(self, **kw):
                await out.put(kw)
        live = JarvisLive.__new__(JarvisLive)
        live.out_queue = asyncio.Queue()
        live.session = Session()
        live.out_queue.put_nowait({"data":b"old","captured_at":time.monotonic()-5})
        offer_audio(live.out_queue, {"data":b"new"})
        offer_audio(live.out_queue, {"audio_stream_end":True})
        task = asyncio.create_task(live._send_realtime())
        try:
            self.assertEqual((await asyncio.wait_for(out.get(),1))["audio"].data,b"new")
            self.assertEqual(await asyncio.wait_for(out.get(),1),{"audio_stream_end":True})
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
