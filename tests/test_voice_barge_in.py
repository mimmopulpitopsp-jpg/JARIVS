import unittest

from main import JarvisLive


class _EchoGuard:
    required_blocks = 3

    def __init__(self, results):
        self.results = iter(results)

    def is_user_speech(self, pcm, sample_rate, level):
        return next(self.results)


class VoiceBargeInTests(unittest.TestCase):
    def _app(self, results):
        app = object.__new__(JarvisLive)
        app._echo = _EchoGuard(results)
        app._barge_run = 0
        return app

    def test_requires_sustained_speech(self):
        app = self._app([True, True, True])

        self.assertFalse(app._barge_in_detected([1]))
        self.assertFalse(app._barge_in_detected([1]))
        self.assertTrue(app._barge_in_detected([1]))

    def test_echo_or_noise_breaks_the_speech_run(self):
        app = self._app([True, True, False, True, True, True])

        self.assertFalse(app._barge_in_detected([1]))
        self.assertFalse(app._barge_in_detected([1]))
        self.assertFalse(app._barge_in_detected([1]))
        self.assertFalse(app._barge_in_detected([1]))
        self.assertFalse(app._barge_in_detected([1]))
        self.assertTrue(app._barge_in_detected([1]))


if __name__ == "__main__":
    unittest.main()
