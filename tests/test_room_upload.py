import asyncio
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import room


def _wire(name, chunks):
    encoded_name = name.encode("utf-8")
    payload = bytearray(b"\x03" + struct.pack(">I", len(encoded_name)) + encoded_name)
    for chunk in chunks:
        payload.extend(struct.pack(">I", len(chunk)))
        payload.extend(chunk)
    payload.extend(struct.pack(">I", 0))
    return bytes(payload)


def _stream(name, chunks):
    reader = asyncio.StreamReader()
    reader.feed_data(_wire(name, chunks))
    reader.feed_eof()
    return reader


class _Writer:
    def __init__(self):
        self.data = bytearray()
        self.closed = False

    def write(self, value):
        self.data.extend(value)

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    async def wait_closed(self):
        pass


class _Dashboard:
    def __init__(self, directory):
        self._uploads_dir = directory
        self._command_queue = asyncio.Queue()
        self._wake_callback = lambda: None
        self.messages = []

    async def broadcast(self, message):
        self.messages.append(message)


class RoomUploadTests(unittest.IsolatedAsyncioTestCase):
    async def test_receives_chunks_and_sanitizes_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, size = await room.receive_upload(
                _stream("../../photo.jpg", [b"abc", b"def"]), tmp
            )
            second, second_size = await room.receive_upload(
                _stream("../../photo.jpg", [b"x"]), tmp
            )

            self.assertEqual(first.name, "photo.jpg")
            self.assertEqual(first.read_bytes(), b"abcdef")
            self.assertEqual((second.name, second_size), ("photo_1.jpg", 1))
            self.assertEqual(size, 6)

    async def test_rejects_oversized_upload_and_removes_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "upload limit"):
                await room.receive_upload(
                    _stream("large.bin", [b"1234"]), tmp, max_bytes=3
                )

            self.assertEqual(list(Path(tmp).iterdir()), [])

    async def test_revoked_phone_cannot_finish_upload(self):
        with tempfile.TemporaryDirectory() as tmp:
            allowed = iter((True, False)).__next__
            with self.assertRaisesRegex(PermissionError, "authorization revoked"):
                await room.receive_upload(
                    _stream("revoked.bin", [b"secret"]), tmp, is_allowed=allowed
                )

            self.assertEqual(list(Path(tmp).iterdir()), [])

    async def test_rejects_invalid_marker(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b"\x02")
        reader.feed_eof()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "marker"):
                await room.receive_upload(reader, tmp)

            self.assertEqual(list(Path(tmp).iterdir()), [])

    async def test_authenticated_upload_is_announced_to_dashboard(self):
        key = b"k" * 32
        reader = asyncio.StreamReader()
        reader.feed_data(key + b"\x03" + _wire("photo.png", [b"image"]))
        reader.feed_eof()
        writer = _Writer()
        with tempfile.TemporaryDirectory() as tmp:
            dashboard = _Dashboard(tmp)
            with patch.object(room, "_authorized", return_value=True), \
                 patch.object(room.inputlock, "held", return_value=False):
                await room._handle_upload(dashboard, reader, writer)

            uploaded = Path(tmp, "photo.png")
            self.assertEqual(uploaded.read_bytes(), b"image")
            self.assertEqual(bytes(writer.data), b"KK")
            self.assertTrue(writer.closed)
            self.assertEqual(dashboard.messages[0]["type"], "file_received")
            self.assertEqual(dashboard.messages[0]["size"], 5)
            self.assertIn("[FILE_UPLOADED]", dashboard._command_queue.get_nowait())

    async def test_unauthorized_phone_cannot_upload(self):
        key = b"x" * 32
        reader = asyncio.StreamReader()
        reader.feed_data(key + b"\x03" + _wire("blocked.png", [b"image"]))
        reader.feed_eof()
        writer = _Writer()
        with tempfile.TemporaryDirectory() as tmp:
            dashboard = _Dashboard(tmp)
            with patch.object(room, "_authorized", return_value=False):
                await room._handle_upload(dashboard, reader, writer)

            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(bytes(writer.data), b"")
            self.assertFalse(dashboard.messages)


if __name__ == "__main__":
    unittest.main()
