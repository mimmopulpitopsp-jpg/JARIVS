import time
import unittest
from unittest.mock import call, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dashboard.server import DashboardServer, _pointer_args


class PointerTests(unittest.TestCase):
    def setUp(self):
        self.server = DashboardServer()
        self.server._tokens["test"] = time.time()
        self.client = TestClient(self.server.app)
        self.headers = {"Authorization": "Bearer test"}

    def test_move_frames_preserve_click_order(self):
        with patch("dashboard.server._remote_pointer") as pointer:
            with self.client.websocket_connect("/ws?token=test") as ws:
                for i in range(30):
                    ws.send_json(dict(type="pointer", action="move_relative", dx=i/1000, dy=-.01))
                ws.send_json(dict(type="pointer", action="right"))
                self.assertEqual(ws.receive_json(), {"type":"pointer_click", "action":"right"})
            self.assertEqual(pointer.call_args_list, [
                call("move_relative", i/1000, -.01) for i in range(30)
            ] + [call("right", None, None)])
            self.assertTrue(self.server._command_queue.empty())

    def test_invalid_moves_and_lock(self):
        with patch("dashboard.server._remote_pointer") as pointer:
            with self.client.websocket_connect("/ws?token=test") as ws:
                for dx in (True, None, "1", 2.01, -3):
                    msg = dict(type="pointer", action="move_relative", dx=dx, dy=.1)
                    ws.send_json(msg)
                    self.assertEqual(ws.receive_json()["type"], "pointer_error")
                    res = self.client.post("/api/remote/mouse", json=msg, headers=self.headers)
                    self.assertEqual(res.status_code, 400)
                with patch("core.inputlock.held", return_value=True):
                    ws.send_json(dict(type="pointer", action="left"))
                    self.assertEqual(ws.receive_json()["type"], "pointer_error")
                self.server._tokens.clear()
                ws.send_json(dict(type="pointer", action="left"))
                with self.assertRaises(WebSocketDisconnect) as error:
                    ws.receive_json()
                self.assertEqual(error.exception.code, 4001)
            pointer.assert_not_called()
        for value in (float("nan"), float("inf"), 10**400):
            with self.assertRaises(ValueError):
                _pointer_args(dict(action="move_relative", dx=value, dy=0))

    def test_legacy_http(self):
        with patch("dashboard.server._remote_pointer") as pointer:
            msg = dict(action="move", x=.75, y=.5)
            self.assertEqual(self.client.post("/api/remote/mouse", json=msg).status_code, 401)
            self.assertEqual(self.client.post("/api/remote/mouse", json=msg, headers=self.headers).status_code, 200)
            pointer.assert_called_once_with("move", .75, .5)

    def test_phone_keyboard_and_tap(self):
        with patch("dashboard.server._remote_key") as key, patch("dashboard.server._remote_pointer") as pointer:
            with self.client.websocket_connect("/ws?token=test") as ws:
                for bad in ("WIN+R", "text", "abc", 9, ["tab"]):
                    ws.send_json(dict(type="pointer", action="key", key=bad))
                    self.assertEqual(ws.receive_json()["type"], "pointer_error")
                with patch("core.inputlock.held",return_value=True):
                    ws.send_json(dict(type="pointer", action="key", key="tab"))
                    self.assertEqual(ws.receive_json()["type"], "pointer_error")
                ws.send_json(dict(type="pointer",action="tap",x=.7,y=.1))
                self.assertEqual(ws.receive_json()["action"],"tap")
                ws.send_json(dict(type="pointer",action="key",key="enter"))
                self.assertEqual(ws.receive_json()["action"],"key")
            key.assert_called_once_with("enter")
            self.assertEqual(pointer.call_args_list,[call("move",.7,.1),call("left",None,None)])

    def test_locked_screen_cannot_stream(self):
        with patch("core.inputlock.held",return_value=True), patch("dashboard.server._open_remote_screen_capture") as capture:
            with self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect("/ws/remote-screen?token=test"):
                    pass
            capture.assert_not_called()
            self.assertEqual(self.client.get("/api/remote/screen",headers=self.headers).status_code,423)
