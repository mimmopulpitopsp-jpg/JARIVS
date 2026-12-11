import unittest

from main import JarvisLive


class _FailingDashboard:
    _bind_error = ""

    async def serve(self):
        raise RuntimeError("socket setup failed")


class _FakeUI:
    def __init__(self):
        self.messages = []

    def write_log(self, message):
        self.messages.append(message)


class DashboardStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_exception_is_reported_to_dashboard_and_ui(self):
        app = object.__new__(JarvisLive)
        app._dashboard = _FailingDashboard()
        app.ui = _FakeUI()

        await app._serve_dashboard()

        self.assertIn("RuntimeError: socket setup failed", app._dashboard._bind_error)
        self.assertEqual(len(app.ui.messages), 1)
        self.assertIn("RuntimeError: socket setup failed", app.ui.messages[0])


if __name__ == "__main__":
    unittest.main()
