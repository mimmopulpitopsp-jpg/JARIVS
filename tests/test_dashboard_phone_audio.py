import time
import unittest

from dashboard.server import DashboardServer, _PHONE_AUDIO_FLUSH


class _FakeWebSocket:
    def __init__(self):
        self.accepted = False
        self.close_code = None
        self.close_reason = None

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=None):
        self.close_code = code
        self.close_reason = reason


class DashboardPhoneAudioHandshakeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dashboard = DashboardServer()
        self.endpoint = next(
            route.endpoint
            for route in self.dashboard.app.routes
            if getattr(route, "path", None) == "/ws/phone-audio"
        )

    async def test_invalid_token_gets_a_deliverable_refresh_code(self):
        websocket = _FakeWebSocket()

        await self.endpoint(websocket, token="expired-token")

        self.assertTrue(websocket.accepted)
        self.assertEqual(websocket.close_code, 4001)

    async def test_busy_microphone_gets_a_deliverable_conflict_code(self):
        self.dashboard._tokens["valid-token"] = time.time()
        self.dashboard._phone_audio_active = True
        websocket = _FakeWebSocket()

        await self.endpoint(websocket, token="valid-token")

        self.assertTrue(websocket.accepted)
        self.assertEqual(websocket.close_code, 1013)
        self.assertEqual(websocket.close_reason, "Phone voice already active")

    async def test_flush_discards_queued_audio_and_adds_playback_reset(self):
        self.dashboard._phone_audio_websocket = object()
        self.dashboard.queue_phone_audio(b"old response")

        self.dashboard.flush_phone_audio()

        self.assertIs(
            self.dashboard._phone_audio_out_queue.get_nowait(),
            _PHONE_AUDIO_FLUSH,
        )
        self.assertTrue(self.dashboard._phone_audio_out_queue.empty())
