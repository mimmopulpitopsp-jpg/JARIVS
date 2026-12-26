import asyncio
import queue
import threading
import unittest

from core.stop_listener import _is_stop_phrase
from main import JarvisLive, _is_stop_command


class VoiceBargeInTests(unittest.TestCase):
    def test_stop_word_accepts_only_the_standalone_command(self):
        self.assertTrue(_is_stop_command("Stop"))
        self.assertTrue(_is_stop_command(" stop! "))
        self.assertFalse(_is_stop_command("Please stop"))
        self.assertFalse(_is_stop_command("stopped"))
        self.assertFalse(_is_stop_command("fermo"))

    def test_windows_listener_accepts_only_stop(self):
        self.assertTrue(_is_stop_phrase("Stop"))
        self.assertTrue(_is_stop_phrase(" stop! "))
        self.assertFalse(_is_stop_phrase("please stop"))
        self.assertFalse(_is_stop_phrase("continue"))

    def test_stop_interrupts_only_while_speaking(self):
        live = JarvisLive.__new__(JarvisLive)
        live._speaking_lock = threading.Lock()
        live._is_speaking = True
        live._interrupted = False
        live._speaker_playback_queue = None
        live._speaker_output_until = 0.0
        stopped = []
        live.interrupt = lambda: stopped.append(True)

        self.assertTrue(live._interrupt_if_speaking())
        self.assertFalse(live._interrupt_if_speaking())
        self.assertEqual(stopped, [True])

    def test_queued_speaker_audio_can_be_interrupted(self):
        live = JarvisLive.__new__(JarvisLive)
        live._speaking_lock = threading.Lock()
        live._is_speaking = False
        live._interrupted = False
        live._speaker_playback_queue = queue.Queue()
        live._speaker_playback_queue.put(b"pending audio")
        live._speaker_output_until = 0.0
        stopped = []
        live.interrupt = lambda: stopped.append(True)

        self.assertTrue(live._interrupt_if_speaking())
        self.assertEqual(stopped, [True])

    def test_audio_capture_end_is_sent_to_live_session(self):
        async def exercise():
            class Session:
                def __init__(self):
                    self.sent = []

                async def send_realtime_input(self, **kwargs):
                    self.sent.append(kwargs)

            live = JarvisLive.__new__(JarvisLive)
            live.out_queue = asyncio.Queue()
            live.session = Session()
            live.out_queue.put_nowait({"audio_stream_end": True})
            task = asyncio.create_task(live._send_realtime())
            try:
                for _ in range(10):
                    await asyncio.sleep(0)
                    if live.session.sent:
                        break
            finally:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            self.assertEqual(live.session.sent, [{"audio_stream_end": True}])

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
