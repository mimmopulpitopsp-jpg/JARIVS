import unittest

from plugins import chat_takeover


class ChatTakeoverTests(unittest.TestCase):
    def test_polling_continues_often_for_small_bubbles(self):
        self.assertLessEqual(chat_takeover._POLL_SECONDS, 3)
        self.assertGreaterEqual(chat_takeover._MAX_MISSES, 8)

    def test_message_burst_split_is_limited(self):
        verdict = "Sono qui NEXTMSG va bene NEXTMSG ti mando i dettagli NEXTMSG extra"
        parts = chat_takeover._split_messages(verdict)
        self.assertEqual(parts, [
            "Sono qui",
            "va bene",
            "ti mando i dettagli",
        ])

    def test_history_does_not_repeat_sent_reply(self):
        note = chat_takeover._history_note(["ciao", "sono libero"])
        self.assertIn("ciao", note)
        self.assertIn("sono libero", note)
        self.assertIn("STANDBY", note)


if __name__ == "__main__":
    unittest.main()
