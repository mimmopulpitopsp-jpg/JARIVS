import unittest

from main import JarvisLive


class _Session:
    def __init__(self):
        self.payload = None

    async def send_client_content(self, **payload):
        self.payload = payload


class VisionPayloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_image_is_sent_as_raw_inline_bytes(self):
        image_bytes = bytes(range(256))
        live = object.__new__(JarvisLive)
        live.session = _Session()
        live._pending_vision = (
            image_bytes,
            "image/jpeg",
            "What is in this picture?",
            "screen",
        )
        live._vision_cam_active = False
        live._vision_busy = True
        live._vision_close_pending = False

        self.assertTrue(await live._flush_pending_vision())

        parts = live.session.payload["turns"]["parts"]
        self.assertEqual(parts[0]["inline_data"]["mime_type"], "image/jpeg")
        self.assertEqual(parts[0]["inline_data"]["data"], image_bytes)
        self.assertEqual(
            parts[1]["text"],
            "[IMAGE SOURCE: SCREEN CAPTURE]\n\nWhat is in this picture?",
        )


if __name__ == "__main__":
    unittest.main()
