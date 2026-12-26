import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, AsyncMock

import numpy as np
from fastapi.testclient import TestClient
from core import alerts, audio_devices, phone_agenda, notch, speakers
from core.stop_listener import StopWindow
from dashboard.server import DashboardServer


class SharedHome(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name)
        for override in (patch.object(alerts,"DB",base/"data"/"alerts.sqlite3"),
                         patch.object(notch,"ROOT",base/"shelf"),
                         patch.object(phone_agenda,"SECRET",base/"fake"),
                         patch.object(phone_agenda,"data_dir",return_value=base),
                         patch.object(speakers,"DB",base/"data"/"speakers.json"),
                         patch.object(speakers,"_profiles",None),
                         patch("core.inputlock.held",return_value=False)):
            override.start()
            self.addCleanup(override.stop)

    def test_existing_alerts_and_edited_routine(self):
        due=time.time()+1800
        alerts.schedule(due,"Uno","alarm")
        self.assertEqual(alerts.phone_status(),"")
        phone_agenda.SECRET.touch()
        event=dict(id="a",kind="say",text="Due",enabled=True,next_ts=due+5)
        alerts.reconcile_phone([event])
        alerts.reconcile_phone([event])
        self.assertEqual([x[-1] for x in alerts.agenda_rows()],["alarm","routine"])
        with patch.object(phone_agenda,"request",return_value={"ok":True,"subscribed":True}) as request:
            self.assertTrue(phone_agenda.sync())
            self.assertTrue(phone_agenda.sync())
            self.assertIsNone(phone_agenda.sync())
            tag=request.call_args.args[1]["id"]
            alerts.reconcile_phone([dict(event,next_ts=due+600)])
            phone_agenda.sync()
            request.assert_called_with("delete",{"id":tag})
            phone_agenda.sync()
            self.assertNotEqual(request.call_args.args[1]["id"],tag)
            alerts.reconcile_phone([])
            phone_agenda.sync()
            self.assertEqual(request.call_args.args[0],"delete")
            self.assertEqual(len(alerts.agenda_rows()),1)

    def test_late_retry_after_local_delivery(self):
        phone_agenda.SECRET.touch()
        key=alerts.schedule(time.time()-60,"Prova","timer")
        alerts.cancel(key,delivered=True)
        with patch.object(phone_agenda,"request",return_value={"ok":True}) as send:
            phone_agenda.sync()
            self.assertEqual(send.call_args.args[0],"save")
            self.assertIsNone(phone_agenda.sync())

    def test_notch_copy_duplicates_lock_and_paths(self):
        server=DashboardServer()
        server._tokens["valid"]=time.time()
        auth={"Authorization":"Bearer valid"}
        with TestClient(server.app) as client:
            def post(op,**kwargs):
                return client.post("/api/shelf/"+op,headers=auth,**kwargs)
            self.assertEqual(client.post("/api/shelf/list").status_code,401)
            with patch("core.inputlock.held",return_value=True):
                self.assertEqual(post("list").status_code,423)
            for value in (b"abc",b"def"):
                result=post("put",files={"file":("../file.txt",value)})
                self.assertEqual(result.status_code,200)
                meta=result.json()
                self.assertEqual(meta["name"],"file.txt")
                self.assertEqual(post("read",json=meta).content,value)
            self.assertEqual(len(post("list").json()["items"]),2)
            self.assertEqual(post("read",json={"id":"../x"}).status_code,404)
            self.assertEqual(post("delete",json=meta).status_code,200)
            self.assertEqual(post("read",json=meta).status_code,404)
            self.assertEqual(len(notch.items()),1)
            self.assertTrue(server._command_queue.empty())

    def test_speaker_profile_private_persistence_and_uncertainty(self):
        a,b=np.eye(2,192,dtype=np.float32)
        with self.assertRaises(ValueError):
            speakers.save("Prova",[a,b,b])
        with patch("core.secretstore.protect",return_value="plain"):
            self.assertRaises(ValueError,speakers.save,"Prova",[a,a,a])
            self.assertFalse(speakers.DB.exists())
        if not speakers.secretstore.available():
            self.skipTest("No platform key store")
        speakers.save("Prova",[a,a,a])
        self.assertRaises(ValueError,speakers.save,"Altra persona",[a,a,a])
        self.assertNotIn("Prova",speakers.DB.read_text())
        speakers._profiles=None
        rows=speakers.profiles()
        self.assertEqual(speakers.identify(a,rows),"Prova")
        self.assertEqual(speakers.identify(b,rows),"")
        self.assertEqual(speakers.identify(a,dict(rows,Altro=a)),"")
        speakers.save("Prova")
        self.assertFalse(speakers.DB.exists())

    def test_real_model_with_shipped_demo(self):
        import soundfile as sf
        vectors=[]
        samples=[]
        for name in ("jarvis-charon","jarvis-algieba"):
            audio,rate=sf.read(Path(__file__).parents[1]/"docs"/(name+".wav"),dtype="int16")
            pcm=audio_devices.PCM16Resampler(rate,16000).process(audio)
            vectors.append(speakers.embedding(pcm.tobytes()))
            samples.append([speakers.embedding(chunk.tobytes()) for chunk in np.array_split(pcm,3)])
        enrolled={str(i):speakers.unit(np.mean(row[:2],axis=0)) for i,row in enumerate(samples)}
        for i,row in enumerate(samples):
            self.assertEqual(speakers.identify(row[2],enrolled),str(i))
        self.assertEqual(speakers.identify(vectors[1],{"demo":vectors[0]}),"")
        self.assertRaises(ValueError,speakers.embedding,bytes(128000))

    def test_spotify_controls_and_fallback(self):
        from core import spotify_session
        plugin=Mock()
        with patch.object(spotify_session,"_desktop",new=AsyncMock(side_effect=ImportError)):
            spotify_session.control("next",None,plugin)
            plugin.run.assert_called_once_with({"action":"next"})
            spotify_session.control("stop",None,plugin)
            plugin.run.assert_called_with({"action":"pause"})
            spotify_session.control("now_playing","previous",plugin)
            plugin.playback_info.assert_called_once_with("previous")
        track={"title":"Demo","artist":"Prova","position":45,"duration":185}
        with patch.object(spotify_session,"_desktop",new=AsyncMock(return_value=track)):
            self.assertEqual(spotify_session.control("now_playing",None,plugin),track)
            plugin.playback_info.assert_called_once()

    def test_command_and_local_diagnostics(self):
        from main import _speaker_setup_command
        from core.startup_clap import check_gesture
        self.assertTrue(_speaker_setup_command("Jarvis, iniziamo il processo di riconoscimento vocale!"))
        self.assertTrue(_speaker_setup_command("Apri profi li vocali."))
        self.assertFalse(_speaker_setup_command("Non aprire il profilo vocale."))
        clap=np.random.default_rng(42).normal(0,4000,450)*np.exp(-np.arange(450)/170)
        pcm=np.concatenate((np.zeros(3200),clap,np.zeros(5100),clap,np.zeros(6500),
                            np.full(12000,500),np.zeros(18000))).astype(np.int16)
        with patch("core.startup_clap.matches_phrase",return_value=True) as recognize:
            self.assertIn("Riconosciuti",check_gesture(pcm))
            recognize.assert_called_once()
            self.assertIn("Non ho rilevato",check_gesture(np.zeros(24000,np.int16)))

    def test_mic_gain_and_stop_window(self):
        gain=audio_devices.SpeechGain()
        quiet=np.full(320,35,np.int16)
        np.testing.assert_array_equal(gain.apply(quiet),quiet)
        for i in range(10):
            raised=gain.apply(np.full(320,500,np.int16))
        self.assertGreater(raised.mean(),900)
        self.assertGreaterEqual(gain.apply(np.full(320,32767,np.int16)).min(),0)
        gate=StopWindow()
        for i in range(40):
            self.assertIsNone(gate.feed(bytes(640),False))
        for i in range(12):
            self.assertIsNone(gate.feed(bytes(640),True))
        self.assertEqual(sum(bool(gate.feed(bytes(640),False)) for i in range(20)),1)

    def test_offscreen_notch_and_profile_wizard(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from plugins._lens_dock import Chat
        from gui.speakers import Speakers
        app=QApplication.instance() or QApplication([])
        chat=Chat(Mock(),Mock(),Mock())
        chat.show()
        chat._muted=False
        try:
            chat.pages.select(6)
            chat.expand(True)
            QTest.qWait(370)
            self.assertTrue(chat.pages.shelf.isVisible())
            chat.pages.shelf.store([],"Test")
            QTest.qWait(100)
            self.assertEqual(notch.read(notch.items()[0]["id"]),b"Test")
            QTest.mouseDClick(chat.tab,Qt.MouseButton.LeftButton)
            QTest.qWait(260)
            self.assertLess(chat.width(),100)
            chat.tab.click()
            QTest.qWait(350)
            self.assertTrue(chat.expanded)
            chat.pages.receive("spotify_control",dict(key="1",title="demo",artist="test",duration=180,
                                                       position=15,playing=False,stamp=time.monotonic()))
            self.assertEqual(chat.pages.position.text(),"0:15")
            self.assertEqual(chat.pages.duration.text(),"3:00")
            dialog=Speakers(chat)
            dialog.show()
            chat.on_intro_config=Mock(return_value=True)
            dialog.clap_mode.setCurrentIndex(dialog.clap_mode.findData("sensitive"))
            dialog.clap_apply.click()
            chat.on_intro_config.assert_called_once_with("sensitive")
            dialog.test_command("stop")
            with patch("core.startup_clap.matches_phrase",return_value=True) as recognize:
                speakers.capture.feed(np.full(48000,500,np.int16))
                QTest.qWait(250)
                self.assertIn("Stop riconosciuto",dialog.hint.text())
                recognize.assert_called_once()
            dialog.name.setText("Demo")
            dialog.start()
            self.assertTrue(speakers.capture.feed(np.zeros(320,np.int16)))
            self.assertTrue(dialog.idle.isActive())
            dialog.idle.timeout.emit()
            self.assertFalse(speakers.capture.feed(np.zeros(320,np.int16)))
        finally:
            chat.close()
            app.processEvents()
