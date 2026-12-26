import asyncio
import unittest
from unittest.mock import Mock

from core.live_output import finish_turn


class LiveOutputTests(unittest.TestCase):
    def test_discards_preamble_when_turn_calls_a_tool(self):
        audio = bytearray(b"announcement")
        transcript = ["Procedo con la mossa."]
        audio_queue = asyncio.Queue()
        ui, visemes = Mock(), Mock()

        finish_turn(audio, transcript, audio_queue, ui, visemes, discard=True)

        self.assertTrue(audio_queue.empty())
        self.assertEqual(audio, bytearray())
        self.assertEqual(transcript, [])
        ui.stream_caption.assert_not_called()
        visemes.feed_text.assert_not_called()

    def test_publishes_output_only_for_a_turn_without_tool_call(self):
        audio = bytearray(b"x" * 2401)
        transcript = ["Risultato verificato."]
        audio_queue = asyncio.Queue()
        ui, visemes = Mock(), Mock()

        finish_turn(audio, transcript, audio_queue, ui, visemes, discard=False)

        self.assertEqual(len(audio_queue.get_nowait()), 2400)
        self.assertEqual(len(audio_queue.get_nowait()), 1)
        self.assertTrue(audio_queue.empty())
        self.assertEqual(audio, bytearray())
        ui.stream_caption.assert_called_once_with("Risultato verificato.")
        visemes.feed_text.assert_called_once_with("Risultato verificato.")


if __name__ == "__main__":
    unittest.main()
