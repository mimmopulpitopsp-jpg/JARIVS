import unittest

from core import confirm


class ConfirmVoiceTests(unittest.TestCase):
    def setUp(self):
        confirm._pending = None
        confirm.bind(lambda *_: None, lambda: None)

    def tearDown(self):
        confirm._pending = None
        confirm._show_cb = None
        confirm._hide_cb = None
        confirm._log_cb = None

    def test_clear_italian_and_english_answers(self):
        confirm.request("test", "Test action", "", lambda: "done")
        self.assertTrue(confirm.voice_answer("Sì, procedi"))

        confirm.request("test", "Test action", "", lambda: "done")
        self.assertFalse(confirm.voice_answer("Annulla"))

        confirm.request("test", "Test action", "", lambda: "done")
        self.assertTrue(confirm.voice_answer("Yes, confirm"))

        confirm.request("test", "Test action", "", lambda: "done")
        self.assertFalse(confirm.voice_answer("Cancel"))

    def test_ambiguous_text_is_not_an_answer(self):
        confirm.request("test", "Test action", "", lambda: "done")
        self.assertIsNone(confirm.voice_answer("Tell me more"))
        self.assertIsNotNone(confirm.pending_title())

    def test_no_pending_confirmation(self):
        self.assertIsNone(confirm.voice_answer("yes"))


if __name__ == "__main__":
    unittest.main()
