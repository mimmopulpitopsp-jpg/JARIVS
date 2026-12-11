import unittest

from main import _exception_detail


class ConnectionDiagnosticTests(unittest.TestCase):
    def test_nested_task_errors_report_the_leaf_causes(self):
        error = ExceptionGroup(
            "task group failed",
            [OSError("connection reset"), RuntimeError("audio callback failed")],
        )

        self.assertEqual(
            _exception_detail(error),
            "OSError: connection reset; RuntimeError: audio callback failed",
        )

    def test_api_key_is_redacted_from_error_detail(self):
        api_key = "AIza" + "A" * 35

        detail = _exception_detail(RuntimeError(f"request failed with {api_key}"))

        self.assertNotIn(api_key, detail)
        self.assertIn("[redacted]", detail)


if __name__ == "__main__":
    unittest.main()
