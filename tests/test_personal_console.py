import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

from core import notch, personal
from plugins import visual_scene


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        for obj, attr, value in ((personal,"DB",Path(path.name)/"test.db"),
                                 (notch,"ROOT",Path(path.name)/"shelf")):
            ctx = patch.object(obj,attr,value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.mail = personal.entry("Mail","1","Urgente, scadenza","Segreto_xyz",20)

    @patch("memory.config_manager.get_plugin_enabled",return_value=True)
    @patch("core.personal.windows")
    @patch("core.personal.gmail")
    def test_explicit_sources_and_local_decisions(self,gmail,windows,enabled):
        gmail.return_value = [self.mail.copy()]
        notch.put("notes.txt",b"example")
        personal.add_idea("Una prova")
        rows = personal.collect(True)["rows"]
        self.assertEqual({r["kind"] for r in rows},{"File","Idee"})
        gmail.assert_not_called()
        personal.configure("gmail",True)
        personal.configure("away",True)
        rows = personal.collect(True)["rows"]
        self.assertEqual(rows[0]["state"],"review")
        self.assertNotIn(b"Segreto_xyz",personal.DB.read_bytes())
        key = rows[0]["key"]
        for state in ("done","open"):
            personal.decide(key,state)
            self.assertEqual(next(r for r in personal.collect(True)["rows"] if r["key"]==key)["state"],state)
        gmail.side_effect = TimeoutError
        self.assertTrue(personal.collect(True,rows)["issues"])
        personal.configure("gmail",False)
        self.assertFalse(any(r["kind"]=="Mail" for r in personal.collect(False,rows)["rows"]))
        windows.assert_not_called()

    @patch("memory.config_manager.get_plugin_enabled",return_value=False)
    @patch("core.personal.windows")
    def test_disabled_plugin(self,windows,_):
        personal.configure("windows",True)
        self.assertTrue(personal.collect(True)["issues"])
        windows.assert_not_called()

    def test_animation_input(self):
        from core.plugin_loader import _validate
        self.assertTrue(_validate(visual_scene,"visual_scene.py").valid)
        player = Mock()
        for data in ({"kind":"shell"},{"kind":"chart","values":[1,float("inf")],"labels":["a","b"]},
                     {"kind":"path","values":[.2]*193},{"kind":"path","values":[0,1,2]*3}):
            visual_scene.run(data,player)
        player.visualize.assert_not_called()
        visual_scene.run(dict(kind="chart",labels=["A","B"],values=[0,5]),player)
        self.assertEqual(player.visualize.call_args.args[0]["values"],(0,5))
        self.assertEqual(visual_scene.infer("GMAIL"),"mail")
        self.assertEqual(visual_scene.infer("Ricerca web"),"globe")
        self.assertIsNone(visual_scene.infer("A domani"))
        self.assertEqual(visual_scene.infer("Mail e poi documenti"),"files")
        self.assertTrue(visual_scene.requests_report("Jarvis, fammi il report di oggi!"))
        self.assertFalse(visual_scene.requests_report("Non aprire il report"))
        self.assertFalse(visual_scene.requests_report("Fammi il report di fisica"))

    def test_report_counts(self):
        from gui.report import chapters
        board = SimpleNamespace(tasks=[{"status":"review"},{"status":"done"}],metrics={})
        snapshot = chapters(board,SimpleNamespace(rows=[],issues=[],settings={}))
        self.assertEqual(snapshot[0][3][0][1],1)
        self.assertEqual(snapshot[1][1],"—")
        self.assertEqual(snapshot[3][3][1][1],None)


class VisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_sphere_color_and_reflection(self):
        from gui.look import LOOK
        from gui.pearl import surface
        with patch.dict(LOOK, reflection="mint"):
            base = surface(64, 0., .2, "#a0d4ff", True)
            self.assertNotEqual(base, surface(64, 0., .2, "#bd83ff", True))
            LOOK["reflection"] = "peach"
            self.assertNotEqual(base, surface(64, 0., .2, "#a0d4ff", True))

    def test_particle_scenes(self):
        from gui.particles import Sculpture
        from PyQt6.QtGui import QImage, QPainter
        model = Sculpture()
        img = QImage(290,290,QImage.Format.Format_RGB32)
        for key in ("sphere","globe","mail","files","clock","atom","wave","path","chart","tasks","system"):
            values = (0,0,0,1,1,1,-1,0,0) if key=="path" else (0,1,15)
            img.fill(0)
            blank = img.copy()
            with QPainter(img) as p:
                model.draw(p,145,145,100,1,.4,"#50afff",key,values,motion=False)
            self.assertNotEqual(img,blank,key)

    @patch("gui.personal.Personal.run")
    def test_draft_survives_refresh(self,_):
        from gui.personal import Personal
        view = Personal(None)
        row = dict(personal.entry("Messaggi","1","Prova","Test",20),state="open")
        view.rows = [row]
        view.populate()
        view.compose()
        view.body.setPlainText("Risposta modificata")
        view.populate()
        self.assertEqual(view.body.toPlainText(),"Risposta modificata")
        view.select("Idee")
        view.select("Tutto")
        view.compose()
        self.assertEqual(view.body.toPlainText(),"Risposta modificata")
        view.deleteLater()
