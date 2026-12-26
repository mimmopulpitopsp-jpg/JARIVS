import json
import queue
import unittest
from unittest.mock import patch

from remote.cloud_client import CloudLink


class CloudRemoteBridgeTests(unittest.TestCase):
    def setUp(self):
        self.link = object.__new__(CloudLink)
        self.link.out = queue.Queue()
        self.link.url = "https://jarvis.example.workers.dev"

    def test_remote_input_returns_the_local_action_result(self):
        with patch("dashboard.remote_control.handle", return_value={"ok": True}):
            self.link._handle_remote_request({
                "id": "request-1",
                "action": "input",
                "payload": {"t": "click", "b": "left"},
            })

        response = self.link.out.get_nowait()
        self.assertEqual(response["type"], "remote_response")
        self.assertEqual(response["id"], "request-1")
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"], {"ok": True})

    def test_power_request_requires_explicit_confirmation(self):
        with patch("dashboard.remote_control.handle") as handle:
            self.link._handle_remote_request({
                "id": "request-2",
                "action": "input",
                "payload": {"t": "power", "k": "shutdown"},
            })

        response = self.link.out.get_nowait()
        self.assertFalse(response["ok"])
        self.assertIn("confirmation", response["error"])
        handle.assert_not_called()

    def test_screen_request_encodes_jpeg_for_the_cloud_relay(self):
        with patch("dashboard.remote_control.screenshot_jpeg", return_value=b"jpeg"):
            self.link._handle_remote_request({
                "id": "request-3",
                "action": "screen",
                "payload": {"width": 800},
            })

        response = self.link.out.get_nowait()
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["jpeg"], "anBlZw==")


if __name__ == "__main__":
    unittest.main()
