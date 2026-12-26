import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import alerts
from dashboard.phones import Phones, digest


class PushTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        db=patch.object(alerts,"DB",self.root/"alerts.db")
        db.start()
        self.addCleanup(db.stop)
        self.store=Phones(self.root)
        self.store.remember(digest("my-device"),"session")
        self.sub=dict(endpoint="https://fcm.googleapis.com/fake",keys=dict(auth="test",p256dh="test"))
        self.store.subscribe("session",self.sub)

    def test_persistence_and_revocation(self):
        other=Phones(self.root)
        self.assertIn(digest("my-device"),other.load())
        self.assertEqual(self.store.public_key(),other.public_key())
        other.forget()
        self.assertEqual(self.store.load(),{})

    def test_timer_after_voice_delivery_and_retry(self):
        from actions.reminder import reminder
        with patch("time.time",return_value=100):
            self.assertIn("avviato",reminder({"kind":"timer","seconds":5}))
            key,due,_,kind=alerts.pending()[0]
            self.assertEqual((due,kind),(105,"timer"))
        with patch("time.time",return_value=104),patch("pywebpush.webpush") as send:
            alerts.dispatch_push(self.store)
            send.assert_not_called()
        alerts.cancel(key,delivered=True)
        with patch("time.time",return_value=106),patch("pywebpush.webpush",side_effect=TimeoutError) as send:
            alerts.dispatch_push(self.store)
            send.assert_called_once()
        with patch("time.time",return_value=170),patch("pywebpush.webpush") as send:
            alerts.dispatch_push(Phones(self.root))
            alerts.dispatch_push(self.store)
            send.assert_called_once()
            self.assertIn("Timer terminato",send.call_args.kwargs["data"])

    def test_cancelled_and_unsubscribed(self):
        alerts.cancel(alerts.schedule(time.time()-1,"test","alarm"))
        with patch("pywebpush.webpush") as send:
            alerts.dispatch_push(self.store)
            self.store.subscribe("session",None)
            alerts.schedule(time.time()-1,"test","alarm")
            alerts.dispatch_push(self.store)
            send.assert_not_called()

    def test_only_push_services(self):
        with self.assertRaises(ValueError):
            self.store.subscribe("session",dict(self.sub,endpoint="https://localhost/send"))
