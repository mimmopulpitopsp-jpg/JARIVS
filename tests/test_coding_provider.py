import unittest
from unittest.mock import patch

from actions import dev_agent


class CodingGeminiProviderTests(unittest.TestCase):
    def test_coding_model_uses_native_gemini_provider_sentinel(self):
        reply = type("Reply", (), {"text": "print('ok')"})()
        with patch.object(dev_agent, "_coding_provider", return_value="gemini"), \
             patch.object(dev_agent.gemini, "call", return_value=reply) as call:
            model = dev_agent._get_model()
            response = model.generate_content("Scrivi un file")

        self.assertEqual(response.text, "print('ok')")
        call.assert_called_once()
        self.assertEqual(call.call_args.kwargs["provider"], "gemini")


if __name__ == "__main__":
    unittest.main()
