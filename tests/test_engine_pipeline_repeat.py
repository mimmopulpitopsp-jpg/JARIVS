import unittest
from unittest.mock import patch

from providers.engine_pipeline import PipelineEngine


class _LLM:
    caps = {}


class PipelineRepeatRequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_user_request_clears_previous_tool_deduplication(self):
        engine = PipelineEngine(_LLM(), log=lambda _message: None)
        engine._done_calls["open_app:{'app_name': 'Notepad'}"] = "Already open."

        with patch.object(engine, "_queue_generation") as queue_generation:
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "Open Notepad again."}]}
            )

        self.assertEqual(engine._done_calls, {})
        queue_generation.assert_called_once_with()
        self.assertEqual(
            engine._history[-1],
            {"role": "user", "content": "Open Notepad again."},
        )
