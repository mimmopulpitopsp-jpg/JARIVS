import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dashboard.server import DashboardServer
from main import JarvisLive


class RemoteInfoTests(unittest.TestCase):
    def test_home_address_is_independent_of_lan(self):
        from core.phone_agenda import ORIGIN
        live = SimpleNamespace(_dashboard=DashboardServer())
        with patch("core.phone_agenda.SECRET") as secret:
            secret.is_file.return_value=True
            self.assertEqual(JarvisLive._remote_info(live), (ORIGIN,"",ORIGIN,ORIGIN,"",False))

    @patch("core.phone_agenda.SECRET", Mock(is_file=lambda:False))
    def test_address_needs_no_live_loop_or_pairing_key(self):
        srv = DashboardServer()
        srv._server = SimpleNamespace(started=True)
        existing = srv.new_key()
        live = SimpleNamespace(_dashboard=srv, _loop=None)
        url, code, qr, manual, _, _ = JarvisLive._remote_info(live)
        self.assertEqual(qr, url)
        self.assertEqual(code, "")
        self.assertIn(".local:", manual)
        self.assertEqual(list(srv._pending_keys), [existing])
        srv._bind_error = "Porta occupata"
        self.assertEqual(JarvisLive._remote_info(live), srv._bind_error)

    @patch("core.phone_agenda.SECRET", Mock(is_file=lambda:False))
    def test_server_starting(self):
        srv = DashboardServer()
        live = SimpleNamespace(_dashboard=srv)
        with patch("main.time.sleep", side_effect=lambda _: setattr(srv, "_server", SimpleNamespace(started=True))):
            self.assertEqual(JarvisLive._remote_info(live)[0], srv.get_url())


class SheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_no_anonymous_access(self):
        from fastapi.testclient import TestClient
        server = DashboardServer()
        client = TestClient(server.app)
        self.assertEqual(client.post("/api/trust",headers={"X-Jarvis":"pair"}).status_code,404)
        self.assertEqual(client.post("/login",json={"pin":"invalid"}).status_code,401)
        self.assertFalse(server.has_connected_clients())

    def test_locked_pc_does_not_launch_home(self):
        from gui.window import MainWindow
        with patch("core.inputlock.held",return_value=True), \
                patch("PyQt6.QtGui.QDesktopServices.openUrl") as launch:
            MainWindow._open_home_browser(SimpleNamespace(),"once")
            launch.assert_not_called()

    def test_timer_and_delete(self):
        from gui.agenda import Agenda
        from PyQt6.QtWidgets import QWidget, QPushButton
        from PyQt6.QtTest import QTest
        from core import alerts
        board = SimpleNamespace(win=QWidget(), refresh=Mock())
        with patch.object(alerts, "pending", return_value=[]) as pending, \
                patch.object(alerts, "create") as create, patch.object(alerts, "cancel") as cancel:
            sheet = Agenda(board)
            sheet.show()
            QTest.qWait(60)
            self.assertTrue(sheet.list.isHidden())
            sheet.add.click()
            self.assertFalse(sheet.error.isHidden())
            sheet.tabs.button(2).click()
            sheet.presets[1][1].click()
            sheet.title.setText("Pasta")
            pending.return_value = [(7, 2400000000, "Pasta", "timer")]
            sheet.add.click()
            QTest.qWait(80)
            self.assertEqual(create.call_args.args[0]["seconds"], 900)
            self.assertEqual(sheet.list.count(), 1)
            sheet.title.setText("Bozza")
            pending.return_value = []
            sheet.list.itemWidget(sheet.list.item(0)).findChild(QPushButton).click()
            QTest.qWait(80)
            cancel.assert_called_once_with(7)
            self.assertEqual(sheet.title.text(), "Bozza")
            self.assertTrue(sheet.list.isHidden())
            sheet.close()
            sheet.deleteLater()
