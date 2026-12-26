import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

import unittest
from unittest.mock import Mock, patch
from PyQt6.QtWidgets import QApplication
from core import incoming_calls as calls


class VoiceTests(unittest.TestCase):
    def test_ring_requires_audio_answer_and_decline(self):
        self.assertEqual(calls.classify({"rispondi", "rifiuta"}),"ring")
        self.assertEqual(calls.classify({"accept call","decline call"}),"ring")
        self.assertEqual(calls.classify({"answer with video","decline call"}),"")
        self.assertEqual(calls.classify({"rispondi"}),"")
        self.assertEqual(calls.classify({"end call"}),"active")

    @unittest.skipUnless(os.name=="nt","Windows UI Automation")
    def test_native_buttons_verified_again_after_decision(self):
        import psutil
        from threading import Event
        from types import SimpleNamespace
        client=SimpleNamespace(info={"name":"Discord.exe","pid":77})
        window = Mock(handle=42)
        window.process_id.return_value=77
        window.window_text.return_value="Discord"
        buttons = [Mock(),Mock()]
        for b,name in zip(buttons,("Accept call","Decline call")):
            b.window_text.return_value=name
        window.descendants.return_value=buttons
        with patch.object(psutil,"process_iter",return_value=[client]), patch("pywinauto.Desktop") as desktop:
            desktop.return_value.windows.return_value=[window]
            call, = calls.scan()
            stop=Event()
            self.assertTrue(calls.invoke(call,"decline",stop))
            buttons[1].invoke.assert_called_once()
            buttons[0].invoke.assert_not_called()
            stop.set()
            self.assertFalse(calls.invoke(call,"answer",stop))
            stop.clear()
            window.handle=92
            self.assertFalse(calls.invoke(call,"answer",stop))
            buttons[0].invoke.assert_not_called()

    def test_model_audio_is_a_standalone_wav_without_tools(self):
        from core import gemini
        with patch.object(gemini,"text",return_value='{"testo":"ciao","risposta":"Ciao"}') as model:
            self.assertEqual(calls.reply(bytes(8000),[])["testo"],"ciao")
            prompt, part = model.call_args.args[0]
            self.assertTrue(part.inline_data.data.startswith(b"RIFF"))
            self.assertEqual(part.inline_data.mime_type,"audio/wav")
            self.assertNotIn("tools",model.call_args.kwargs)

    def test_voice_report_and_stop(self):
        line = Mock()
        line.live.return_value = True
        line.hear.return_value = b"synthetic"
        report = []
        reply = Mock(side_effect=[
            dict(testo="Chiama Carlo",risposta="Quando?",riepilogo="Carlo"),
            dict(testo="Domani",risposta="Grazie",riepilogo="Carlo, domani",fine=True)])
        calls.converse(line,report.append,reply)
        self.assertEqual(report,["Carlo","Carlo, domani"])
        self.assertEqual(line.say.call_count,3)
        self.assertEqual(line.hear.call_count,2)

    def test_hangup_during_inference_drops_late_speech(self):
        line = Mock()
        line.live.return_value = True
        def respond(*_):
            line.live.return_value=False
            return dict(testo="test",risposta="no",riepilogo="no")
        done = Mock()
        calls.converse(line,done,respond)
        line.say.assert_called_once()
        done.assert_not_called()

    def test_revocation_removes_report(self):
        line = Mock()
        line.live.return_value=True
        done=Mock()
        calls.converse(line,done,lambda *_:dict(revoca=True))
        done.assert_called_once_with("")
        self.assertEqual(line.hear.call_count,1)

    def test_never_use_default_audio(self):
        with self.assertRaises(ValueError):
            calls.audio_pair("","")
        with patch.object(calls,"routes",return_value={
                "input":{"Cable A Output":3},"output":{"Cable A Input":7}}):
            with self.assertRaisesRegex(ValueError,"distinti"):
                calls.audio_pair("Cable A Output","Cable A Input")


class CallPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        from gui.calls import Calls
        from gui.island import row
        prefs=Mock()
        prefs.value.return_value=True
        panel=self.panel=Calls(prefs,row)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.shutdown)
        panel.worker=Mock()
        self.ring=calls.Call("WhatsApp",11,12,"ring","App")
        self.active=calls.Call("WhatsApp",11,12,"active","App")
        panel.update_calls([self.ring],"")

    def test_pick_up_requires_click_and_consent(self):
        p=self.panel
        self.assertEqual(p.phase,"ring")
        self.assertEqual(p.worker.call_args.args[0],"prompt")
        p.agree()
        self.assertEqual(p.worker.call_count,1)
        p.decide("delegate")
        gen=p.generation
        self.assertEqual(p.worker.call_args.args[0],"prepare")
        p.receive(gen,"prepare",Mock())
        self.assertEqual(p.phase,"accepting")
        p.update_calls([self.active],"")
        self.assertEqual(p.worker.call_args.args[0],"intro")
        p.receive(gen,"intro",None)
        self.assertEqual(p.phase,"consent")
        self.assertEqual(p.worker.call_args.args[0],"intro")
        p.agree()
        self.assertEqual(p.worker.call_args.args[0],"talk")
        p.receive(gen,"summary","Riepilogo")
        p.update_calls([],"")
        self.assertIn("Riepilogo",p.last)
        self.assertTrue(p.stop.is_set())
        self.assertFalse(calls.occupied.is_set())
        p.receive(gen,"summary","residuo")
        self.assertEqual(p.summary,"")

    def test_personal_call_has_no_capture(self):
        p=self.panel
        p.decide("answer")
        p.update_calls([self.active],"")
        self.assertEqual(p.phase,"manual")
        self.assertIsNone(p.line)
        p.agree()
        self.assertEqual(p.worker.call_count,2)
        p.update_calls([],"")
        self.assertFalse(p.last)

    def test_missing_audio_does_not_answer(self):
        p=self.panel
        p.decide("delegate")
        p.receive(p.generation,"prepare",ValueError("Nessuna linea"))
        self.assertEqual(p.phase,"ring")
        self.assertEqual(p.worker.call_args.args[0],"prepare")

    def test_decline_checks_state(self):
        p=self.panel
        p.decide("decline")
        self.assertEqual(p.phase,"declining")
        p.update_calls([],"")
        self.assertEqual(p.phase,"idle")
        self.assertIsNone(p.line)
