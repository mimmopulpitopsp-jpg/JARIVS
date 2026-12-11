import asyncio
import queue
import unittest

from main import _enqueue_speaker_chunk


class SpeakerQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_queue_waits_for_playback_capacity(self):
        playback_queue = queue.Queue(maxsize=1)
        playback_queue.put_nowait("current")

        pending = asyncio.create_task(
            _enqueue_speaker_chunk(playback_queue, "next", lambda: False)
        )
        await asyncio.sleep(0)
        self.assertFalse(pending.done())

        self.assertEqual(playback_queue.get_nowait(), "current")
        self.assertTrue(await asyncio.wait_for(pending, timeout=1))
        self.assertEqual(playback_queue.get_nowait(), "next")

    async def test_interrupted_audio_is_not_added_after_queue_drains(self):
        playback_queue = queue.Queue(maxsize=1)
        playback_queue.put_nowait("current")

        added = await _enqueue_speaker_chunk(
            playback_queue, "stale", lambda: True
        )

        self.assertFalse(added)
        self.assertEqual(playback_queue.get_nowait(), "current")
        self.assertTrue(playback_queue.empty())


if __name__ == "__main__":
    unittest.main()
