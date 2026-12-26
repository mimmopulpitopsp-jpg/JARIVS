"""Desktop microphone regression tests. No real device, network or user voice."""
import asyncio
import os
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch
import wave

import numpy as np

from core import audio_devices, live_output, speakers
from core.speakers import Recognizer
from core.voice_state import Voice, VoiceState
from main import JarvisLive


class MicrophoneSignal(unittest.TestCase):
    def test_device_panel_reports_bad_levels_instead_of_accepting_one_peak(self):
        def measure(frames):
            def open_stream(**options):
                for block in frames:
                    options["callback"](block.tobytes(), len(block), None, False)
                return Mock(__enter__=Mock(), __exit__=Mock(return_value=False))
            with patch.object(audio_devices, "live_endpoint", return_value=1), \
                    patch.object(audio_devices, "input_channels", return_value=1), \
                    patch.object(audio_devices, "stream_options", return_value=iter([(16000,"low")])), \
                    patch("sounddevice.RawInputStream", side_effect=open_stream), \
                    patch("core.audio_devices.time.sleep"):
                return audio_devices.measure_input("")
        empty = np.zeros(800, np.int16)
        normal = np.full(800, 2300, np.int16)
        clipped = np.full(800, -32768, np.int16)
        self.assertIn("Nessun segnale", measure([empty]*10)["verdict"])
        self.assertIn("distorto", measure([clipped]*10)["verdict"])
        self.assertIn("breve", measure([empty]*9+[normal])["verdict"])
        self.assertIn("Rumore", measure([normal]*10)["verdict"])
        self.assertTrue(measure([normal, empty]*5)["ok"])

    def test_pause_choice_is_applied_and_device_selection_is_preserved(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.overlays import AudioDeviceOverlay
        from memory import config_manager
        app = QApplication.instance() or QApplication([])
        with ExitStack() as stack:
            for name in ("input", "output"):
                stack.enter_context(patch.object(config_manager, f"get_{name}_device", return_value="Demo"))
                stack.enter_context(patch.object(config_manager, f"save_{name}_device"))
            stack.enter_context(patch.object(audio_devices, "list_devices", return_value=["Demo"]))
            stack.enter_context(patch.object(audio_devices, "get_output_volume", return_value=50))
            stack.enter_context(patch.object(config_manager, "get_turn_tuning",
                                             return_value={"enabled": True,"silence_ms": 760}))
            save = stack.enter_context(patch.object(config_manager, "save_turn_tuning"))
            panel = AudioDeviceOverlay()
            panel._out_box.addItem("Speakers (Echo Dot-123)", "Echo Dot-123")
            panel._select_echo()
            self.assertEqual(panel._out_box.currentData(), "Echo Dot-123")
            panel._out_box.setCurrentIndex(panel._out_box.findData("Demo"))
            self.assertEqual(panel._pause.currentData(), 760)
            panel._pause.setCurrentIndex(panel._pause.findData(1100))
            self.assertEqual(panel._in_box.currentData(), "Demo")
            panel._apply()
            save.assert_called_once_with({"enabled": True, "silence_ms": 1100})
            panel.close()
            app.processEvents()

    def test_downsampling_filters_aliases_and_preserves_chunk_boundaries(self):
        for rate in (44100, 48000):
            # Numeric test vectors only, never sent to any audio device.
            positions = np.arange(rate) / rate
            x = np.rint(5000 * (np.sin(2*np.pi*1000*positions)
                               + np.sin(2*np.pi*13000*positions))).astype(np.int16)
            whole = audio_devices.MicrophoneInput(rate).process(x)
            mic = audio_devices.MicrophoneInput(rate)
            actual = np.concatenate([mic.process(x[i:i+173]) for i in range(0, rate, 173)])
            self.assertEqual(len(actual), 16000)
            np.testing.assert_allclose(actual, whole, atol=1)
            magnitude = np.abs(np.fft.rfft(actual))
            self.assertGreater(magnitude[1000], 30000000)
            self.assertLess(magnitude[3000], magnitude[1000] / 100)

    def test_loud_onset_after_quiet_speech_does_not_clip(self):
        gain = audio_devices.SpeechGain()
        for _ in range(20):
            gain.apply(np.full(320, 400, np.int16))
        loud = np.array([27000, -28000] * 160, np.int16)
        self.assertLessEqual(np.abs(gain.apply(loud)).max(), 30901)


def make_live():
    j = JarvisLive.__new__(JarvisLive)
    j.ui = Mock(muted=False)
    j._speaking_lock = threading.Lock()
    j._voice = VoiceState(j.ui.set_state)
    j._awake = True
    j._wake_enabled = False
    j._engine = j._windows_stop_listener = j._dashboard = None
    j._is_speaking = j._phone_active = j._ptt_enabled = j._ptt_held = False
    j._interrupted = j._vision_close_pending = False
    j._tail_until = 0
    j._echo = Mock(_hist=[])
    j._visemes = Mock()
    j._hosted_reply_event = j._rx_deadline = None
    j._turn_done_event = asyncio.Event()
    j._session_log = []
    j._asst_name = "JARVIS"
    j.audio_in_queue = asyncio.Queue()
    j.out_queue = asyncio.Queue(maxsize=64)
    j._play_epoch = 0
    j._speaker_playback_queue = None
    j._speaker_output_until = 0.
    j._out_latency = .01
    return j


def event(text=None, *, audio=None, answer=None, done=False, interrupted=False, tool=None):
    sc = SimpleNamespace(input_transcription=SimpleNamespace(text=text) if text else None,
                         output_transcription=SimpleNamespace(text=answer) if answer else None,
                         turn_complete=done, interrupted=interrupted)
    return SimpleNamespace(server_content=sc, tool_call=tool, data=audio)


class DesktopAudio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.live = make_live()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("main.inputlock.held", return_value=False))
        stack.enter_context(patch("core.incoming_calls.occupied", threading.Event()))
        stack.enter_context(patch("main.get_input_device", return_value=""))
        stack.enter_context(patch("core.audio_devices.live_endpoint", return_value=None))
        stack.enter_context(patch("core.audio_devices.input_channels", return_value=2))
        stack.enter_context(patch("core.audio_devices.stream_options", return_value=[(48000,"low")]))
        stack.enter_context(patch("core.speakers.capture", speakers.Capture()))
        self.profile = stack.enter_context(patch("core.speakers.Recognizer")).return_value
        self.open = asyncio.Event()
        self.closed = asyncio.Event()
        def fake_stream(**options):
            self.callback = options["callback"]
            self.open.set()
            stream = Mock(active=True, samplerate=48000, latency=.01)
            stream.__enter__ = Mock(return_value=stream)
            stream.__exit__ = Mock(side_effect=lambda *_: self.closed.set())
            return stream
        stack.enter_context(patch("main.sd.InputStream", side_effect=fake_stream))

    async def start(self):
        task = asyncio.create_task(self.live._listen_audio())
        async def shutdown():
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.addAsyncCleanup(shutdown)
        await asyncio.wait_for(self.open.wait(), 2)

    async def feed(self, signal):
        stereo = np.column_stack((signal, signal))
        for i in range(0, len(signal), 240):
            chunk = stereo[i:i+240]
            self.callback(chunk, len(chunk), None, False)
        await asyncio.sleep(0)
        data = bytearray()
        while not self.live.out_queue.empty():
            packet = self.live.out_queue.get_nowait()["data"]
            self.assertEqual(len(packet), 640)
            data.extend(packet)
        return data

    async def test_microphone_does_not_leak_private_buffers(self):
        await self.start()
        x = np.full(1200, 900, np.int16)
        self.assertTrue(any(await self.feed(x)))
        self.live.ui.muted = True
        self.assertFalse(await self.feed(x))
        self.live.ui.muted = False
        owner = object()
        speakers.capture.begin(owner)
        speakers.capture.recording = bytearray()
        self.assertFalse(await self.feed(x))
        self.assertTrue(any(speakers.capture.recording))
        speakers.capture.end(owner)
        self.assertEqual(await self.feed(np.zeros(960, np.int16)), bytes(640))
        for attr, value in (("_awake", False), ("_phone_active", True), ("_ptt_enabled", True)):
            setattr(self.live, attr, value)
            self.assertFalse(await self.feed(x))
            setattr(self.live, attr, not value)
        self.profile.feed.side_effect = RuntimeError("local model failed")
        self.assertTrue(any(await self.feed(x)))
        self.assertTrue(any(await self.feed(x)))

    async def test_room_audio_reaches_live_with_pc_muted_and_returns_to_selected_mic(self):
        j = self.live
        await self.start()
        self.assertTrue(any(await self.feed(np.full(960, 1200, np.int16))))
        j._loop = None
        j._dashboard = SimpleNamespace(_phone_audio_queue=asyncio.Queue(), room_writer=object())
        j._ensure_wake_detector = Mock()
        j._awake = False
        j._wake_enabled = True
        j._wake_detector = Mock()
        # A local frame awaiting transmission must not slip through after F4.
        j.ui.muted = True
        self.assertFalse(await self.feed(np.full(960, 2000, np.int16)))
        j._wake_detector.feed.assert_not_called()
        j.out_queue.put_nowait({"source":"pc", "data":b"private"})
        sent = asyncio.Queue()
        async def send(audio):
            sent.put_nowait(audio.data)
        j.session = SimpleNamespace(send_realtime_input=send)
        relay = asyncio.create_task(j._relay_phone_audio())
        sender = asyncio.create_task(j._send_realtime())
        try:
            for muted in (True, False, True):
                j.ui.muted = muted
                frame = bytes([int(muted)+1])*1280
                j._dashboard._phone_audio_queue.put_nowait({"data":frame})
                self.assertEqual(await asyncio.wait_for(sent.get(), 1), frame)
                self.assertTrue(j._phone_active)
                self.assertEqual(j.ui.muted, muted)
                self.assertFalse(await self.feed(np.full(960, 2000, np.int16)))
            j._ensure_wake_detector.assert_not_called()
            self.assertTrue(j._awake)
            async with asyncio.timeout(2):
                while j._phone_active:
                    await asyncio.sleep(.05)
            self.assertTrue(j.ui.muted)
            self.assertTrue(sent.empty())
            self.assertTrue(self.closed.is_set())
            self.open.clear()
            j.ui.muted = False
            await asyncio.wait_for(self.open.wait(),1)
            self.callback(np.full((960, 2), 1200, np.int16),960,None,False)
            self.assertTrue(any(await asyncio.wait_for(sent.get(), 1)))
        finally:
            relay.cancel()
            sender.cancel()
            await asyncio.gather(relay,sender,return_exceptions=True)

    async def test_real_speech_fixtures_reach_sender_without_missing_frames(self):
        await self.start()
        files = list((Path(__file__).resolve().parents[1]/"docs").glob("jarvis-*.wav"))
        if not files:
            self.skipTest("Local demonstration clips unavailable")
        for path in files:
            with wave.open(str(path)) as clip:
                self.assertEqual(clip.getframerate(), 24000)
                signal = np.frombuffer(clip.readframes(clip.getnframes()), np.int16).repeat(2)
            signal = np.pad(signal, (0, -len(signal) % 960))
            data = bytearray()
            for i in range(0, len(signal), 4800):
                data.extend(await self.feed(signal[i:i+4800]))
            self.assertEqual(len(data), len(signal)*2//3)
            self.assertTrue(any(data))

    async def test_server_progress_and_interruption(self):
        j = self.live
        async def receive():
            yield event("Cia")
            yield SimpleNamespace(server_content=None, data=None, tool_call=None)
            self.assertIsNotNone(j._rx_deadline)
            yield event("o Jar")
            yield event("vis", done=True)
            self.assertIsNone(j._rx_deadline)
            self.assertEqual(j._voice.state, Voice.LISTENING)
            yield event(audio=b"discard")
            yield event(interrupted=True)
            yield event("Ora", audio=b"answer", done=True)
            raise asyncio.CancelledError()
        j.session = SimpleNamespace(receive=receive)
        with patch("main.confirm_gate.voice_answer", return_value=None):
            with self.assertRaises(asyncio.CancelledError):
                await j._receive_audio()
        self.assertEqual(j._session_log, ["User: Ciao Jarvis","User: Ora"])
        self.assertEqual(j.audio_in_queue.get_nowait(), b"answer")
        self.assertTrue(j.audio_in_queue.empty())
        self.assertIsNone(j._rx_deadline)

    async def drive(self, receive):
        j = self.live
        j.session = SimpleNamespace(receive=receive, send_tool_response=AsyncMock())
        j._execute_tool = AsyncMock(return_value=Mock())
        j._flush_pending_vision = AsyncMock()
        with patch("main.confirm_gate.voice_answer", return_value=None):
            with self.assertRaises(asyncio.CancelledError):
                await j._receive_audio()

    def drain(self):
        q = self.live.audio_in_queue
        return b"".join(q.get_nowait() for _ in range(q.qsize()))

    async def test_first_audio_precedes_end_and_is_not_replayed(self):
        j = self.live
        half = b"a" * (live_output.START_BYTES // 2)
        async def receive():
            j._turn_done_event.set()
            yield event("Come stai?", audio=half, answer="Molto")
            self.assertTrue(j.audio_in_queue.empty())
            yield event(audio=half)
            self.assertFalse(j._turn_done_event.is_set())
            self.assertEqual(self.drain(), half * 2)
            yield event(audio=b"bb", answer="bene.")
            self.assertEqual(self.drain(), b"bb")
            yield event(audio=b"cc", done=True)
            self.assertEqual(self.drain(), b"cc")
            self.assertTrue(j._turn_done_event.is_set())
            raise asyncio.CancelledError()
        await self.drive(receive)
        self.assertEqual(j._visemes.feed_text.call_count, 2)
        self.assertEqual(j._session_log[-1], "JARVIS: Molto bene.")

    async def test_local_identity_replaces_personal_memory_guess(self):
        j=self.live
        j._profile_recognizer=Mock(answer=AsyncMock(return_value=("Demo","Voce di Demo.")))
        async def speak(_,text):
            self.assertEqual(text,"Voce di Demo.")
            yield b"local"
        async def receive():
            yield event("Jarvis, chi")
            yield event(" sono io?",audio=b"x"*live_output.START_BYTES,answer="Other")
            self.assertEqual(self.drain(),b"")
            yield event(done=True)
            self.assertEqual(self.drain(),b"local")
            raise asyncio.CancelledError()
        with patch("providers.tts_system.SystemTTS.speak",speak):
            await self.drive(receive)
        j.ui._win._speaker_sig.emit.assert_called_once_with("Demo")
        self.assertEqual(j._session_log,["User: Jarvis, chi sono io?"])

    async def test_follow_two_speakers_and_forget_after_mute(self):
        labels=[]
        with patch.object(speakers,"_profiles",{"a":1,"b":2}), \
                patch.object(speakers,"match_voice",side_effect=[("a","A"),("b","B")]):
            recognizer=Recognizer(labels.append)
            for name in ("a","b"):
                recognizer.feed(np.full(9500,600,np.int16))
                self.assertEqual(labels[-1],"")
                if name=="a":
                    recognizer.feed(np.zeros(5400,np.int16))
                else:
                    recognizer.finish()
                self.assertEqual((await recognizer.answer())[0],name)
            with patch.object(speakers,"_revision",speakers._revision+1):
                self.assertEqual((await recognizer.answer())[0],"")
            self.assertEqual(labels,["","a","","b"])
            recognizer.reset()
            self.assertEqual((await recognizer.answer())[0],"")

    async def test_action_waits_for_tool_and_streams_result(self):
        j = self.live
        block = bytes(live_output.START_BYTES)
        async def receive():
            yield event("Imposta un timer", audio=block, answer="Annuncio")
            self.assertTrue(j.audio_in_queue.empty())
            yield event(tool=SimpleNamespace(function_calls=[SimpleNamespace(name="timer")]))
            self.assertTrue(j.audio_in_queue.empty())
            j._visemes.feed_text.assert_not_called()
            yield event(audio=block, answer="Risultato")
            self.assertEqual(self.drain(), block)
            yield event(done=True)
            self.assertEqual(self.drain(), b"")
            raise asyncio.CancelledError()
        await self.drive(receive)
        j._visemes.feed_text.assert_called_once_with("Risultato")

    async def test_room_can_request_pc_tools_with_local_input_off(self):
        j = self.live
        j.ui.muted = j._phone_active = True
        call = SimpleNamespace(name="open_app")
        async def receive():
            yield event("Apri il blocco note sul PC")
            yield event(tool=SimpleNamespace(function_calls=[call]))
            yield event(audio=b"response", answer="Aperto.", done=True)
            raise asyncio.CancelledError()
        await self.drive(receive)
        j._execute_tool.assert_awaited_once_with(call)
        self.assertEqual(self.drain(), b"response")
        self.assertTrue(j.ui.muted)

    async def test_phone_conversation_does_not_wait_for_turn_end(self):
        j = self.live
        j._phone_active = True
        block = bytes(live_output.START_BYTES)
        async def receive():
            yield event("Come stai?", audio=block)
            self.assertEqual(self.drain(), block)
            yield event(audio=b"ok", done=True)
            self.assertEqual(self.drain(), b"ok")
            raise asyncio.CancelledError()
        await self.drive(receive)

    async def test_cancel_or_stop_mid_stream_drops_tail_and_keeps_next_answer(self):
        j = self.live
        j.set_speaking = Mock()
        block = bytes(live_output.START_BYTES)
        async def receive():
            yield event("Ciao", audio=block)
            self.assertFalse(j.audio_in_queue.empty())
            yield event(interrupted=True)
            self.assertTrue(j.audio_in_queue.empty())
            yield event("Come va?", audio=block)
            j.interrupt()
            yield event(audio=block, done=True)
            self.assertTrue(j.audio_in_queue.empty())
            yield event("Ci sei?", audio=b"ok", done=True)
            self.assertEqual(self.drain(), b"ok")
            raise asyncio.CancelledError()
        await self.drive(receive)
        self.assertEqual(j._play_epoch, 2)

    async def test_empty_receive_returns_control_to_connection_manager(self):
        async def receive():
            if False:
                yield None
        self.live.session = SimpleNamespace(receive=receive)
        with self.assertRaises(ConnectionError):
            await self.live._receive_audio()
