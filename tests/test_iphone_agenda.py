import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import alerts, phone_agenda


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        cfg = base / "fake"
        cfg.touch()
        for p in (patch.object(alerts, "DB", base/"data"/"alerts.sqlite3"),
                  patch.object(phone_agenda, "data_dir", return_value=base),
                  patch.object(phone_agenda, "SECRET", cfg)):
            p.start()
            self.addCleanup(p.stop)

    def test_retry_and_cancellation(self):
        key = alerts.schedule(time.time()+600, "Pausa", "timer")
        self.assertIn("corso", alerts.phone_status())
        with patch.object(phone_agenda, "request", side_effect=TimeoutError):
            self.assertRaises(TimeoutError, phone_agenda.sync)
        with patch.object(phone_agenda, "request", return_value={"ok":True,"subscribed":True}) as send:
            phone_agenda.sync()
            self.assertEqual(alerts.phone_status(), "Sincronizzato")
            first = send.call_args.args[1]["id"]
            self.assertIsNone(phone_agenda.sync())
            alerts.cancel(key)
            phone_agenda.sync()
            send.assert_called_with("delete", {"id":first})
            self.assertEqual(alerts.phone_status(), "")

    def test_cancel_during_upload(self):
        key = alerts.schedule(time.time()+600, "Test", "reminder")
        def cancel(*args):
            alerts.cancel(key)
            return {"ok": True}
        with patch.object(phone_agenda, "request", side_effect=cancel):
            phone_agenda.sync()
        with patch.object(phone_agenda, "request") as send:
            phone_agenda.sync()
            self.assertEqual(send.call_args.args[0], "delete")

    def test_delivered_on_pc_does_not_cancel_iphone(self):
        key = alerts.schedule(time.time()+600, "Test", "alarm")
        with patch.object(phone_agenda, "request", return_value={"ok": True}) as send:
            phone_agenda.sync()
            alerts.cancel(key, delivered=True)
            phone_agenda.sync()
            send.assert_called_once()

    def test_subscription_and_confirmation_are_separate(self):
        alerts.schedule(time.time()+600, "Pausa", "alarm")
        with patch.object(phone_agenda, "request", return_value={"ok":False}):
            self.assertRaises(RuntimeError, phone_agenda.sync)
        alerts.update_subscription(True)
        self.assertEqual(alerts.phone_status(), "Invio in corso")
        with patch.object(phone_agenda, "request", return_value={"ok":True,"subscribed":False}):
            self.assertTrue(phone_agenda.sync())
        self.assertIn("Attiva", alerts.phone_status())
        with patch.object(phone_agenda, "request", return_value={"ok":True,"subscribed":True}):
            phone_agenda.presence()
        self.assertEqual(alerts.phone_status(), "Sincronizzato")
        with patch.object(phone_agenda, "request", return_value={"ok":True,"subscribed":True,"tags":[]}):
            phone_agenda.presence()
        self.assertEqual(alerts.phone_status(), "Solo PC")
