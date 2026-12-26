import asyncio
import queue
import unittest

from main import _collect_audio_batch, _enqueue_speaker_chunk


class SpeakerQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_short_audio_fragments_are_coalesced(self):
        audio_queue = asyncio.Queue()
        batch = asyncio.create_task(
            _collect_audio_batch(audio_queue, b"a", max_bytes=3, coalesce_seconds=0.05)
        )
        await asyncio.sleep(0.005)
        audio_queue.put_nowait(b"b")
        await asyncio.sleep(0.005)
        audio_queue.put_nowait(b"c")

        self.assertEqual(await asyncio.wait_for(batch, timeout=0.2), b"abc")

    async def test_audio_batch_wait_is_bounded_when_no_more_fragments_arrive(self):
        audio_queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        started = loop.time()

        batch = await _collect_audio_batch(
            audio_queue, b"a", max_bytes=3, coalesce_seconds=0.01
        )

        self.assertEqual(batch, b"a")
        self.assertLess(loop.time() - started, 0.1)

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
