import unittest

from core.avatar import HoloAvatar


class HoloAvatarSpeechTests(unittest.TestCase):
    def test_microphone_mute_does_not_stop_assistant_lip_sync(self):
        avatar = HoloAvatar()

        for _ in range(10):
            avatar.step(
                0.02,
                0.5,
                speaking=True,
                muted=True,
                v_open=0.8,
                v_level=0.5,
            )

        self.assertGreater(avatar._mouth, 0.1)

    def test_user_microphone_audio_does_not_lip_sync_as_assistant_speech(self):
        avatar = HoloAvatar()

        for _ in range(10):
            avatar.step(
                0.02,
                0.5,
                speaking=False,
                muted=False,
                v_open=0.8,
                v_level=0.5,
            )

        self.assertEqual(avatar._mouth, 0.0)


if __name__ == "__main__":
    unittest.main()
