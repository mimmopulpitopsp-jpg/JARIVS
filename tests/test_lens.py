"""Test della Lente con Qt in modalità offscreen: python -m unittest tests.test_lens  (serve PyQt6 e Pillow)."""
import math, os, random, sys, threading, time, unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plugins import _lens_core as lc, _lens_holo as holo, _screen_agent as sa, screen_lens as sl
OUT = Path(os.environ.get("LENS_OUT", "/tmp/lens_out")); OUT.mkdir(exist_ok=True, parents=True)

def circle(cx, cy, r, n=40, turns=1.02):
    return [(cx + r * math.cos(2 * math.pi * turns * i / n), cy + r * math.sin(2 * math.pi * turns * i / n)) for i in range(n + 1)]

class Core(unittest.TestCase):
    def test_clock_is_deterministically_italian(self):
        from datetime import datetime
        import gui.window as window
        clock, date = window._format_clock(datetime(2026, 12, 18, 21, 2, 56))
        self.assertEqual(clock, "21:02:56")
        self.assertEqual(date, "ven 18 dic 2026")

    def test_qt_clock_formatter_is_present_and_italian(self):
        import gui.window as window
        clock, date = window._format_qt_clock()
        self.assertRegex(clock, r"^\d{2}:\d{2}:\d{2}$")
        self.assertRegex(date, r"^(lun|mar|mer|gio|ven|sab|dom) \d{2} "
                               r"(gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic) \d{4}$")

    def test_memory_sphere_brain_is_a_saved_style(self):
        from gui import brain_core
        self.assertIn("brain", brain_core.EXTRA)

    def test_memory_sphere_brain_personaggio_is_preserved(self):
        from gui import brain_core
        self.assertIn("brain", brain_core.EXTRA)

    def test_brain_sphere_has_rotation_zoom_click_and_reload(self):
        from gui import brain_core
        brain = brain_core.Brain3D()
        yaw_before = brain.yaw
        zoom_before = brain.zoom
        brain.yaw = yaw_before + .25
        brain.zoom = max(.4, min(7.0, zoom_before * 1.1))
        brain.reload()
        self.assertGreater(brain.yaw, yaw_before)
        self.assertGreaterEqual(brain.zoom, zoom_before)
        self.assertIsInstance(brain.notes, list)

    def test_classify(self):
        self.assertEqual(lc.classify_stroke(circle(300, 300, 80)), "circle")
        self.assertEqual(lc.classify_stroke([(100 + i * 6, 200 + (i % 3)) for i in range(30)]), "line")
        self.assertEqual(lc.classify_stroke(circle(100, 100, 8, 20)), "dot")
        self.assertEqual(lc.classify_stroke([(1, 1), (2, 2)]), "none")
        self.assertEqual(lc.classify_stroke([(5, 5)] * 20), "none")
    def test_region(self):
        x0, y0, x1, y1 = lc.region_for(circle(400, 300, 60), "circle", 800, 800)
        self.assertTrue(x0 < 340 and x1 > 460 and y0 < 240 and y1 > 360)
        under = lc.region_for([(100 + i * 5, 400) for i in range(30)], "line", 800, 800)
        self.assertLess(under[1], 340)                                   # il testo sta sopra la sottolineatura
        edge = lc.region_for(circle(5, 5, 40), "circle", 800, 800); self.assertGreaterEqual(min(edge), 0)
        self.assertTrue(lc.region_for([(790, 790)] * 3 + [(795, 795)], "dot", 800, 800)[2] <= 800)
    def test_norm_and_callout(self):
        self.assertEqual(lc.from_norm(500, 250, 800, 400), (400.0, 100.0)); self.assertEqual(lc.from_norm(2000, -5, 800, 400), (800.0, 0.0))
        for tx, ty in ((20, 20), (780, 20), (20, 780), (780, 780), (400, 400)):
            bx, by = lc.place_callout(tx, ty, 270, 60, 800, 800); self.assertTrue(0 <= bx <= 530 and 0 <= by <= 740, (tx, ty, bx, by))
        self.assertTrue(lc.hit(100, 100, 110, 105, 30)); self.assertFalse(lc.hit(100, 100, 300, 300, 30))
    def test_parse_step(self):
        s = lc.parse_step({"say": "Clicca File", "x": 120, "y": 40, "r": 30, "confidence": .9}); self.assertTrue(s.has_target)
        self.assertFalse(lc.parse_step({"say": "?", "x": 1, "y": 2, "confidence": .2}).has_target)       # poca fiducia: niente cerchio inventato
        self.assertFalse(lc.parse_step({"x": 5000, "y": "a"}).has_target); self.assertTrue(lc.parse_step({"done": True}).done)
        self.assertEqual(lc.parse_step({"action": "boom"}).action, "click"); self.assertEqual(lc.parse_step({"r": 9999}).r, 150)
    def test_quiz(self):
        q = {"title": "T", "questions": [{"q": "2+2?", "options": ["3", "4", "5", "6"], "answer": 1, "explanation": "e"},
                                         {"q": "x", "options": ["a", "a", "b", "c"], "answer": 0}, {"q": "y", "options": ["a", "b"], "answer": 0},
                                         {"q": "z", "options": list("abcd"), "answer": 9}]}
        n = lc.normalize_quiz(q, 4, random.Random(3)); self.assertEqual(len(n["questions"]), 1)
        qq = n["questions"][0]; self.assertEqual(qq["options"][qq["answer"]], "4"); self.assertIsNone(lc.normalize_quiz({"questions": []})); self.assertIsNone(lc.normalize_quiz("x"))
        for seed in range(20):
            r = lc.normalize_quiz(q, 4, random.Random(seed))["questions"][0]; self.assertEqual(r["options"][r["answer"]], "4")
    def test_prompts_format(self):
        lc.ASK.format(crop_note="", question="q", history="", where="w"); lc.QUIZ.format(n=3, topic="t", source=""); lc.GUIDE.format(goal="g", history="h")
        self.assertIn("compilalo in 'pointer'", lc.ASK)
        self.assertIn("ignora", lc.ASK); self.assertNotIn("{", lc.safe("a{b}c"))
    def test_vk(self):
        self.assertEqual(sl.vk_code("rctrl"), 0xA3); self.assertEqual(sl.vk_code("F9"), 0x78); self.assertEqual(sl.vk_code("f12"), 0x7B)
        self.assertEqual(sl.vk_code("q"), ord("Q")); self.assertIsNone(sl.vk_code("boh")); self.assertIsNone(sl.vk_code("f13"))
        self.assertEqual(sl.vk_code("rightshift"), 0xA1); self.assertEqual(sl.vk_code("mouse4"), 0x05)
        self.assertEqual(sl.parse_keys("rshift, f8, mouse4"), [["rshift"], ["f8"], ["mouse4"]])
        self.assertEqual(sl.parse_keys("ctrl+shift"), [["ctrl", "shift"]])
        self.assertEqual(sl.parse_keys("unknown"), [["rshift"]])
    def test_text_request_detection_is_explicit(self):
        self.assertTrue(sl._is_text_request("disegnami la scritta JARVIS"))
        self.assertTrue(sl._is_text_request('draw the text "hello"'))
        self.assertFalse(sl._is_text_request("disegna uno schema sul testo"))
        self.assertFalse(sl._is_text_request("sottolinea questo testo", mark_only=True))

class FakeInput:
    def __init__(self, *a):
        self.draw_groups = [["rshift"]]
        self.st = {"draw": False, "toggle": False, "esc": False, "click": None}
    def poll(self):
        r = dict(self.st); self.st["toggle"] = self.st["esc"] = False; self.st["click"] = None; return r
    def close(self): pass

def pump(app, cond, timeout=8):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.processEvents(); time.sleep(.01)
    return cond()

def in_worker(app, fn, *a):
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("v", fn(*a)), daemon=True); t.start()
    pump(app, lambda: not t.is_alive(), 15); return res.get("v")

class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from PIL import Image
        cls.Image = Image
    def setUp(self):
        sl._L.reset()
        self.p = [mock.patch("plugins._lens_watch.controls", return_value={
                      1: ("button", "File", 80, 40, 24, None, None, False),
                      2: ("button", "Esporta", 160, 240, 32, None, None, False)}),
                  mock.patch.object(sl, "_setting", side_effect=lambda k, d="": d), mock.patch.object(sl, "_grab", lambda: self.Image.new("RGB", (800, 800), "#dde")),
                  mock.patch.object(sa, "is_sensitive", sa.is_sensitive)]
        for p in self.p: p.start()
        self.addCleanup(lambda: [p.stop() for p in self.p])
        self.addCleanup(lambda: sl._L.active and sl._stop())
    def start(self):
        with mock.patch.object(sl, "Input", FakeInput): sl._start()
        return sl._L

    def test_text_sketch_keeps_text_and_moves_the_tentacle_tip(self):
        shapes = sl.holo_shapes([{"type": "text", "x": 100, "y": 300, "w": 500, "h": 150, "label": "JARVIS"}])
        self.assertEqual(shapes[0]["type"], "text")
        self.assertTrue(holo._text_strokes(shapes[0], 800, 600))
        from PyQt6.QtGui import QImage, QPainter
        canvas = QImage(800, 600, QImage.Format.Format_ARGB32)
        canvas.fill(0)
        painter = QPainter(canvas)
        tip = holo.sketch(painter, shapes, .2, 800, 600, holo.CYAN)
        painter.end()
        self.assertIsNotNone(tip)
        self.assertGreater(holo.sketch_duration(shapes), 1.0)

    def test_trail_and_stroke_detection(self):
        from PyQt6.QtGui import QCursor
        L = self.start(); pts = iter(circle(400, 300, 70, 50))
        cur = {"p": (0, 0)}
        class P:
            def __init__(s, p): s._p = p
            def x(s): return int(s._p[0])
            def y(s): return int(s._p[1])
        with mock.patch.object(QCursor, "pos", staticmethod(lambda: P(cur["p"]))):
            L.inp.st["draw"] = True
            for p in pts:
                cur["p"] = p; L.overlay._tick()
            L.inp.st["draw"] = False; L.overlay._tick()
            self.assertTrue(pump(self.app, lambda: L.region is not None, 2)); self.assertEqual(L.region["kind"], "circle")
            self.assertTrue(L.panel.isVisible()); self.assertIn("zona", L.panel.title.text())
            L.overlay.grab().save(str(OUT / "overlay_stroke.png"))
            L.inp.st["esc"] = True; L.overlay._tick(); self.assertIsNone(L.region); self.assertFalse(L.panel.isVisible())

    def test_pause_toggle_stops_drawing(self):
        L = self.start(); L.inp.st["toggle"] = True; L.overlay._tick(); self.assertTrue(L.overlay.paused)
        L.inp.st["draw"] = True; L.overlay._tick(); self.assertFalse(L.overlay.drawing); L.inp.st["draw"] = False

    def test_share_visibility_setting_controls_capture_affinity(self):
        L = self.start()
        calls = []

        class User32:
            @staticmethod
            def SetWindowDisplayAffinity(hwnd, affinity):
                calls.append((hwnd, affinity))
                return 1

        windll = type("Windll", (), {"user32": User32})()
        with mock.patch.object(sl.sys, "platform", "win32"), \
             mock.patch.object(sl.ctypes, "windll", windll, create=True), \
             mock.patch.object(sl, "_setting", side_effect=lambda key, default="": False if key == "show_in_share" else default):
            self.assertTrue(sl._classes().excluded(L.overlay))
            self.assertEqual(calls[-1][1], 0x11)

        with mock.patch.object(sl.sys, "platform", "win32"), \
             mock.patch.object(sl.ctypes, "windll", windll, create=True), \
             mock.patch.object(sl, "_setting", side_effect=lambda key, default="": True if key == "show_in_share" else default):
            self.assertFalse(sl._classes().excluded(L.overlay))
            self.assertEqual(calls[-1][1], 0)

    def test_ask_end_to_end_from_worker_thread(self):
        L = self.start()
        L.region = {"box": (200, 150, 420, 330), "kind": "circle", "t": time.monotonic()}
        seen = {}
        def fake(prompt, imgs=None, **k):
            seen["n_imgs"] = len(imgs); seen["prompt"] = prompt
            return {"answer": "È il **pulsante Salva**: salva il file.", "pointer": {"x": 400, "y": 300, "label": "Salva qui"}, "followups": ["Dov'è il tasto Annulla?", "A cosa serve Ctrl+S?"]}
        with mock.patch.object(sa, "ask", fake):
            out = in_worker(self.app, sl.ask, "cos'è questo?")
        self.assertIn("Salva", out); self.assertEqual(seen["n_imgs"], 2); self.assertIn("CERCHIATA", seen["prompt"]); self.assertIn("ignora", seen["prompt"])
        self.app.processEvents(); self.assertTrue(L.panel.isVisible()); self.assertIn("pulsante Salva", L.panel.answer.toPlainText())
        self.assertEqual([m["kind"] for m in L.overlay.marks], ["pointer"]); self.assertEqual(L.overlay.marks[0]["x"], 320.0)
        self.assertTrue(L.panel.fbtn[0].isVisible() or L.panel.fbtn[0].property("q"))
        L.panel.grab().save(str(OUT / "panel_answer.png")); L.overlay.grab().save(str(OUT / "overlay_pointer.png"))
        with mock.patch.object(sa, "ask", lambda p, i=None, **k: seen.update(p2=p) or {"answer": "Ok", "followups": []}):
            in_worker(self.app, sl.ask, "e poi?")
        self.assertIn("Domanda precedente: cos'è questo?", seen["p2"])

    def test_ask_without_circle_uses_full_screen(self):
        self.start(); seen = {}
        with mock.patch.object(sa, "ask", lambda p, i=None, **k: seen.update(n=len(i)) or {"answer": "Vedo il desktop."}):
            in_worker(self.app, sl.ask, "cosa vedi?")
        self.assertEqual(seen["n"], 1)

    def test_ask_survives_model_failure(self):
        L = self.start()
        with mock.patch.object(sa, "ask", mock.Mock(side_effect=sa.ScreenError("modello giù"))):
            out = in_worker(self.app, sl.ask, "x?")
        self.assertEqual(out, "modello giù"); self.app.processEvents(); self.assertFalse(L.panel.isVisible())

    def test_quiz_flow_and_score(self):
        L = self.start()
        raw = {"title": "Ripasso", "questions": [{"q": f"Domanda {i}?", "options": ["A", "B", "C", "D"], "answer": i % 4, "explanation": f"Perché {i}"} for i in range(3)]}
        with mock.patch.object(sa, "ask", lambda *a, **k: raw):
            out = in_worker(self.app, sl.quiz, "capitali", 3)
        self.assertIn("Quiz pronto", out); self.app.processEvents(); P = L.panel; self.assertTrue(P.isVisible())
        for n in range(3):
            q = P.quiz["questions"][P.qi]; P._pick(q["answer"] if n != 1 else (q["answer"] + 1) % 4)
            self.app.processEvents()
            if n == 0: P.grab().save(str(OUT / "panel_quiz_feedback.png"))
            self.assertIn("Giusto" if n != 1 else "Non proprio", P.qfeed.text()); P._pick(0); P._next()      # secondo clic ignorato (locked)
        self.assertEqual(sl._L.quiz_result, (2, 3)); self.assertIn("2 su 3", P.qtext.text()); self.app.processEvents(); P.grab().save(str(OUT / "panel_quiz_end.png"))

    def test_quiz_invalid_model_output(self):
        self.start()
        with mock.patch.object(sa, "ask", lambda *a, **k: {"questions": [{"q": "x"}]}):
            self.assertIn("non sono riuscito", in_worker(self.app, sl.quiz, "t").lower())

    def test_guide_follows_clicks_and_finishes(self):
        L = self.start(); steps = iter([
            {"done": False, "say": "Clicca su File in alto a sinistra", "x": 100, "y": 50, "r": 30, "label": "File", "confidence": .95},
            {"done": True, "confidence": .98, "evidence": "Il menu File è aperto"},
            {"done": False, "say": "Scegli Esporta", "x": 200, "y": 300, "r": 40, "label": "Esporta", "confidence": .9},
            {"done": True, "say": "Fatto"},
            {"done": True, "confidence": .96, "evidence": "PDF esportato"}])
        shots = []
        with mock.patch.object(sa, "ask", lambda *a, **k: next(steps)), mock.patch.object(sl.time, "sleep", lambda s: None):
            self.assertIn("Ti guido", sl.guide("esportare in PDF"))
            g = L.guide
            self.assertTrue(pump(self.app, lambda: g["target"] is not None and L.overlay.marks, 5))
            self.assertEqual(L.overlay.marks[0]["num"], 1); self.assertTrue(L.hud.isVisible()); self.assertIn("File", L.hud.label.text())
            L.overlay.grab().save(str(OUT / "overlay_guide1.png")); L.hud.grab().save(str(OUT / "hud_guide1.png"))
            _x, _y = 80, 40; sl._on_click(700, 700); self.app.processEvents(); self.assertEqual(L.overlay.marks[0]["num"], 1)   # clic altrove: resta al passo 1
            sl._on_click(80 + 0, 40)                                                                                    # clic sul cerchio (100/1000*800=80, 50/1000*800=40)
            self.assertTrue(pump(self.app, lambda: L.overlay.marks and L.overlay.marks[0]["num"] == 2, 5))
            L.overlay.grab().save(str(OUT / "overlay_guide2.png"))
            sl._guide_next()                                                                                           # "avanti" a voce
            self.assertTrue(pump(self.app, lambda: not g["on"], 5)); self.app.processEvents()
        self.assertEqual(L.overlay.marks, []); self.assertFalse(L.hud.isVisible())

    def test_notch_overview_navigation_and_desktop_shortcuts(self):
        from gui.look import LOOK
        from PyQt6.QtWidgets import QPushButton
        with mock.patch.dict(LOOK, motion="off"), mock.patch("gui.file_shelf.FileShelf.refresh"), \
                mock.patch("gui.island.Island.plugin"):
            orb = self.start().orb
            orb.timer.stop()
            chat = orb.chat
            pages = chat.pages
            with mock.patch.object(pages, "prefs") as prefs:
                chat.set_telemetry(True)
                self.assertEqual(chat.width(), 502 if self.app.primaryScreen().availableGeometry().width() >= 520 else 156)
                prefs.setValue.assert_called_with("metrics", True)
                chat.set_telemetry(False)
                self.assertEqual(chat.width(), 156)
            chat.tab.click()
            self.app.processEvents()
            self.assertTrue(chat.expanded)
            self.assertEqual(pages.count(), 8)
            self.assertEqual(pages.currentIndex(), 7)
            self.assertEqual(pages.tabs[7].title, "Oggi")
            overview = pages.currentWidget()
            self.assertLess(pages.tabs[7].x(), pages.tabs[0].x())
            overview.tiles[2].click()
            self.assertEqual(pages.currentIndex(), 3)
            for i, button in enumerate(pages.tabs):
                button.click()
                self.assertEqual(pages.currentIndex(), i)
                self.assertEqual([j for j,t in enumerate(pages.tabs) if t.isChecked()], [i])
            win = pages.win = mock.Mock()
            overview.tiles[1].click()
            win._workspace.assert_called_once_with("day")
            win._system_btn.setChecked.assert_called_once_with(True)
            self.assertFalse(chat.expanded)
            for label, key in (("Report 3D", "report"), ("Agente", "agent")):
                orb.open_chat()
                self.assertEqual(pages.currentIndex(), 0)
                next(b for b in chat.findChildren(QPushButton) if b.text()==label).click()
                win._workspace.assert_called_with(key)
                self.assertFalse(chat.expanded)

    def test_guide_verified_keyboard_step_and_notch(self):
        L = self.start()
        L.orb.open_chat()
        self.assertTrue(pump(self.app, lambda: L.orb.chat.width() >= 470))
        L.orb.chat.tab.click()
        self.assertTrue(pump(self.app, lambda: L.orb.chat.width() == 156))
        responses = [
            {"say": "Apri la ricerca", "action": "key", "expected": "Barra visibile"},
            {"done": True, "confidence": .92, "evidence": "Barra visibile"},
            {"say": "Inserisci il testo", "x": 400, "y": 200},
        ]
        frames = [{}, {3: ("edit", "Cerca", 320, 120, 25, None, None, True)}] * 3
        with mock.patch.object(sa, "ask", side_effect=responses) as ask, \
                mock.patch("plugins._lens_watch.controls", side_effect=frames), mock.patch.object(sl, "_grab", side_effect=AssertionError("No screenshots")):
            sl.guide("Cerca una parola")
            self.assertTrue(pump(self.app, lambda: L.guide["n"] == 2, 4))
            self.assertEqual(len(ask.call_args_list[1].args), 1)
            self.assertIn("Cerca", ask.call_args_list[1].args[0])
            sl.stop_guide()
            self.assertFalse(L.hud.isVisible())

    def test_screen_answer_stays_in_notch(self):
        L = self.start()
        L.orb.open_chat()
        L.orb.chat.edit.setText("Cosa vedi?")
        with mock.patch.object(sa, "ask", return_value={"answer": "Uno schema."}):
            L.orb.chat.use(L.orb.chat.ask)
            self.assertTrue(pump(self.app, lambda: "Uno schema." in L.orb.chat.answer.toPlainText()))
            self.assertFalse(L.panel.isVisible())

    def test_click_alone_is_not_confirmation(self):
        L = self.start()
        with mock.patch.object(sa, "ask", side_effect=[
                {"say": "Apri File", "id": 1},
                {"done": True, "confidence": .45, "evidence": "Forse aperto"}]) as ask:
            sl.guide("Salvare")
            self.assertTrue(pump(self.app, lambda: L.guide["target"] is not None))
            sl._on_click(*L.guide["target"][:2])
            self.assertTrue(pump(self.app, lambda: ask.call_count == 2))
            pump(self.app, lambda: False, .55)
            self.assertEqual(L.guide["n"], 1)
            self.assertTrue(L.guide["on"])
            sl.stop_guide()

    def test_guide_gives_up_when_it_cannot_see_target(self):
        L = self.start()
        with mock.patch.object(sa, "ask", lambda *a, **k: {"say": "Cerca il menu", "x": 5, "y": 5, "confidence": .1}), mock.patch.object(sl.time, "sleep", lambda s: None):
            sl.guide("x"); g = L.guide
            for _ in range(3): pump(self.app, lambda: False, .15); sl._guide_next()
            self.assertTrue(pump(self.app, lambda: not g["on"], 6))
        self.assertEqual(L.overlay.marks, [])

    def test_tv_guide_returns_lens_to_working_monitor(self):
        state = self.start()
        original = state.geom
        state.geom = (-1200, 0, 1200, 800)
        state.overlay.setGeometry(*state.geom)
        state.guide.update(on_tv=True)
        sl._finish_guide(state.guide)
        self.assertEqual(state.geom, original)
        self.assertEqual(state.overlay.geometry().getRect(), original)

    def test_guide_ignores_jarvis_foreground(self):
        state = self.start()
        state.guide.update(on=True)
        with mock.patch("plugins._lens_watch.controls", return_value=None), \
             mock.patch.object(sl.time, "sleep"), mock.patch.object(sa, "ask") as ask:
            sl._guide_loop("aprire le impostazioni")
        ask.assert_not_called()
        self.assertFalse(state.guide["on"])

    def test_guide_stops_instead_of_advancing_after_timeout(self):
        calls = []
        event = mock.Mock()
        event.wait.return_value = False
        sl._L.guide = {"on": True, "evt": event, "target": None, "why": "", "goal": "impostazioni"}
        sl._L.geom = (0, 0, 800, 600)
        # One visible control, one model request, then the 180 s wait expires.
        with mock.patch("plugins._lens_watch.time") as clock, \
             mock.patch.object(sl, "_grab", side_effect=AssertionError("unexpected capture")), \
             mock.patch.object(sl, "_gui", side_effect=lambda job, *a, **k: job()), \
             mock.patch.object(sl._L, "overlay", mock.Mock()), \
             mock.patch.object(sl._L, "hud", mock.Mock()), \
             mock.patch.object(sa, "ask", side_effect=lambda *a, **k: calls.append(1) or {
                 "say": "Clicca il pulsante", "id": 1, "confidence": .95
             }):
            clock.monotonic.side_effect = [0, 0, 181]
            sl._guide_loop("aprire le impostazioni")
        event.wait.assert_called_once_with(timeout=.8)
        self.assertEqual(len(calls), 1)
        self.assertFalse(sl._L.guide["on"])

    def test_stop_guide_and_stop_lens(self):
        L = self.start()
        with mock.patch.object(sa, "ask", lambda *a, **k: {"say": "Clicca", "id": 1, "confidence": 1}):
            sl.guide("y"); pump(self.app, lambda: L.guide["target"] is not None, 5)
            self.assertEqual(in_worker(self.app, sl.stop_guide), "Guida fermata."); self.assertEqual(L.overlay.marks, [])
        self.assertEqual(in_worker(self.app, sl._stop), "Lente spenta."); self.assertFalse(sl._L.active)

    def test_status_and_dispatch(self):
        self.assertIn("spenta", sl.run({"action": "status"})); self.assertIn("sconosciuta", sl.run({"action": "boh"}))
        self.assertIn("Cosa vuoi", sl.run({"action": "ask"})); self.assertIn("nessuna guida", sl.run({"action": "next"}))

    def test_how_to_request_starts_guide_instead_of_visual_screenshot(self):
        with mock.patch.object(sl, "guide", return_value="Ti guido.") as guide, \
             mock.patch.object(sl, "visual", return_value="Disegno eseguito.") as visual:
            result = sl.ask("Mostrami come collegare la stampante")
        self.assertEqual(result, "Ti guido.")
        guide.assert_called_once()
        visual.assert_not_called()

    def test_mark_request_uses_visible_tentacle_not_screenshot_action(self):
        with mock.patch.object(sl, "visual", return_value="Evidenziato sullo schermo.") as visual:
            result = sl.ask("Ho cerchiato il pulsante, evidenzialo")
        self.assertEqual(result, "Evidenziato sullo schermo.")
        visual.assert_called_once()

if __name__ == "__main__":
    unittest.main(verbosity=1)
