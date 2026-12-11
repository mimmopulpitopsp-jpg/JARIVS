import asyncio
import threading
import time
import unittest
from unittest.mock import patch

from main import JarvisLive


class _StopWatch(Exception):
    pass


class _ReadyDetector:
    ready = True


class WakeSleepTests(unittest.IsolatedAsyncioTestCase):
    async def _run_one_check(self, app):
        sleeps = 0

        async def tick(_):
            nonlocal sleeps
            sleeps += 1
            if sleeps > 1:
                raise _StopWatch

        with patch("main.asyncio.sleep", new=tick):
            with self.assertRaises(_StopWatch):
                await JarvisLive._run_sleep_watch(app)

    def _app(self, idle_since):
        app = object.__new__(JarvisLive)
        app._wake_enabled = True
        app._awake = True
        app._wake_busy = False
        app._wake_detector = _ReadyDetector()
        app._speaking_lock = threading.Lock()
        app._is_speaking = False
        app._phone_active = False
        app._wake_sleep_timeout = 120
        app._wake_idle_since = idle_since
        app.slept = []
        app.sleep = lambda reason: app.slept.append(reason)
        return app

    async def test_reply_wait_starts_after_assistant_finishes(self):
        now = time.monotonic()
        app = self._app(now)
        app._last_user_speech = now - 300

        await self._run_one_check(app)

        self.assertEqual(app.slept, [])

    async def test_assistant_sleeps_after_full_idle_timeout(self):
        app = self._app(time.monotonic() - 121)

        await self._run_one_check(app)

        self.assertEqual(app.slept, ["no speech for 2 minutes"])

    async def test_wake_timeout_pauses_while_a_tool_is_running(self):
        app = self._app(time.monotonic() - 121)
        app._wake_busy = True

        await self._run_one_check(app)

        self.assertEqual(app.slept, [])


if __name__ == "__main__":
    unittest.main()
