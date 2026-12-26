import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from dashboard import room, server


class RoomTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(room, "PAIR", Path(tmp.name)/"paired"))
        self.key = b"x"*32
        room.PAIR.write_bytes(hashlib.sha256(self.key).digest())
        self.d = server.DashboardServer()
        self.d.phones = Mock()
        self.reader = asyncio.StreamReader()
        self.writer = Mock()
        self.writer.drain = self.drain

    async def drain(self):
        await asyncio.sleep(0)

    async def send(self, hello):
        self.reader.feed_data(hello)
        await asyncio.wait_for(room.handle(self.d,self.reader,self.writer),1)
        self.writer.close.assert_called_once()

    async def test_unpaired(self):
        await self.send(bytes(32)+b"\x01")
        self.writer.write.assert_not_called()

    async def test_locked(self):
        with patch.object(room.inputlock,"held",return_value=True):
            await self.send(self.key+b"\x01")
        self.writer.write.assert_called_once_with(b"L")

    async def test_busy(self):
        self.d._phone_audio_active = True
        await self.send(self.key+b"\x01")
        self.writer.write.assert_called_once_with(b"B")
        self.assertTrue(self.d._phone_audio_active)

    async def test_probe_does_not_open_microphone(self):
        await self.send(self.key+b"\x00")
        self.writer.write.assert_called_once_with(b"K")
        self.assertFalse(self.d._phone_audio_active)

    async def test_sync_reports_mute_without_starting_phone_audio(self):
        self.d.pc_mic_muted = lambda: True
        self.reader.feed_data(self.key+b"\x02"+(2).to_bytes(4,"big")+b"{}")
        written=asyncio.Queue()
        self.writer.write.side_effect=written.put_nowait
        with patch.object(room,"snapshot",return_value={"alerts":[]}):
            session=asyncio.create_task(room.handle(self.d,self.reader,self.writer))
            try:
                self.assertEqual(await asyncio.wait_for(written.get(),1),b"K")
                frame=await asyncio.wait_for(written.get(),1)
                self.assertTrue(json.loads(frame[4:])["pcMicMuted"])
                self.assertFalse(self.d._phone_audio_active)
            finally:
                session.cancel()
                await asyncio.gather(session,return_exceptions=True)

    async def test_frames_flush_and_end(self):
        self.reader.feed_data(self.key+b"\x01"+bytes(1280))
        writes = asyncio.Queue()
        self.writer.write.side_effect = writes.put_nowait
        async with asyncio.timeout(2):
            session = asyncio.create_task(room.handle(self.d,self.reader,self.writer))
            self.assertEqual(await writes.get(),b"K")
            frame = await self.d._phone_audio_queue.get()
            self.assertEqual(frame["data"],bytes(1280))
            self.assertEqual(frame["mime_type"],"audio/pcm;rate=16000")
            self.d.queue_phone_audio(b"ab")
            self.assertEqual(await writes.get(),b"\x00\x00\x00\x02ab")
            self.d.flush_phone_audio()
            self.assertEqual(await writes.get(),bytes(4))
            self.reader.feed_eof()
            await session
        self.assertIsNone(self.d.room_writer)
        self.assertFalse(self.d._phone_audio_active)
        self.assertTrue(self.d._phone_audio_queue.empty())

    async def test_disconnect_revokes_voice(self):
        self.assertTrue(self.d.has_connected_clients())
        await self.d.disconnect_clients()
        self.assertFalse(self.d.has_connected_clients())
        await self.send(self.key+b"\x01")
        self.writer.write.assert_not_called()
