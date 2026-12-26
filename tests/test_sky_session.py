"""No screenshots, network calls or global input needed for the session tests."""
import sys
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from core import confirm, gemini
from dashboard.development import dispatch
from plugins import _sky_benchmark as probe, _sky_native as native, openskydive as sky
from plugins._sky_window import Driver, Window, Unavailable

WINDOW = Window(1, 23, "Modulo", "app.exe")
ROWS = [
    dict(id=1, role="Edit", name="Nome", empty=True, enabled=True),
    dict(id=2, role="Button", name="Verifica", enabled=True),
    dict(id=3, role="Text", name="Prova 47", enabled=True),
    dict(id=4, role="Button", name="Pubblica", enabled=True),
]
TYPE = dict(action="type", target=1, value="LUNA", evidence="")
CLICK = dict(action="click", target=2, value="", evidence="")
DONE = dict(action="done", target=0, value="", evidence="Prova 47")
KEY = dict(action="key", target=0, value="left", evidence="Sposta le tessere a sinistra")
GOAL = "Compila il modulo con LUNA e clicca su Verifica"


class DesktopDecisionTests(unittest.TestCase):
    def test_gemini_decision_uses_the_selected_model_without_fallback(self):
        response = Mock()
        response.text = '{"action":"help","target":0,"value":"","evidence":""}'
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = response
        schema = {"type": "object"}
        with patch.object(gemini, "client", return_value=client) as make_client:
            result = gemini.desktop_decision("gemini-3.5-flash-lite", "prompt", b"png", schema, 1234)
        self.assertEqual(result["action"], "help")
        make_client.assert_called_once_with(timeout_ms=1234)
        kwargs = client.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], "gemini-3.5-flash-lite")
        self.assertEqual(kwargs["contents"][1]["inline_data"]["data"], b"png")

    def test_only_flash_lite_503_has_a_configured_fallback(self):
        from google.genai.errors import ServerError
        busy = ServerError(503, {"error": {"code": 503, "message": "busy"}})
        unavailable = ServerError(503, {"error": {"code": 503, "message": "busy"}})
        self.assertEqual(native.model.fallback_for(native.model.DEFAULT, busy), "gemini-3.5-flash")
        self.assertIsNone(native.model.fallback_for(native.model.DEFAULT, RuntimeError("bad key")))
        self.assertIsNone(native.model.fallback_for("gemini-3.5-flash", unavailable))


class ChessMoveGuardTests(unittest.TestCase):
    goal = "Gioca a scacchi: sposta il pedone da d2 a d4"
    rows = [
        dict(id=1, role="Button", name="Pedone bianco d2", enabled=True),
        dict(id=2, role="Button", name="Casella d4", enabled=True),
        dict(id=3, role="Button", name="Pedone bianco a2", enabled=True),
    ]

    def test_wrong_square_is_rejected_before_it_can_be_clicked(self):
        reply = dict(action="click", target=3, value="", evidence="Sposto il pedone da d2 a d4")
        with self.assertRaisesRegex(Unavailable, "non a2"):
            native._guard_chess_step(reply, self.rows, self.goal, native._chess_move(self.goal), 0)

    def test_move_is_limited_to_origin_then_destination(self):
        move = native._chess_move(self.goal)
        first = dict(action="click", target=1, value="", evidence="Sposto il pedone da d2 a d4")
        move, stage, title = native._guard_chess_step(first, self.rows, self.goal, move, 0)
        self.assertEqual((move, stage), (("d2", "d4"), 1))
        self.assertIn("d2-d4", title)

        second = dict(action="click", target=2, value="", evidence="Seleziono d4")
        _, stage, title = native._guard_chess_step(second, self.rows, self.goal, move, stage)
        self.assertEqual(stage, 2)
        self.assertIn("d2-d4", title)

    def test_unlabeled_or_unspecified_board_move_is_not_clicked(self):
        reply = dict(action="click", target=1, value="", evidence="Sposto il pedone")
        with self.assertRaisesRegex(Unavailable, "mossa esplicita"):
            native._guard_chess_step(reply, self.rows, "Gioca a scacchi", None, 0)

    def test_inaccessible_chessboard_explains_why_dive_stopped(self):
        reply = dict(action="help", target=0, value="", evidence="")
        rows = [dict(id=1, role="Button", name="Settings", enabled=True)]
        with self.assertRaisesRegex(Unavailable, "controlli accessibili separati"):
            native.check_step(reply, rows, "Gioca a scacchi")

    def test_explicit_pawn_move_is_guarded_without_chess_keyword(self):
        goal = "Muovi il pedone da d2 a d4"
        reply = dict(action="click", target=3, value="", evidence="Sposto da d2 a d4")
        with self.assertRaisesRegex(Unavailable, "non a2"):
            native._guard_chess_step(reply, self.rows, goal, native._chess_move(goal), 0)

    def test_voice_wording_extracts_ordered_chess_squares(self):
        goal = (
            "Muovi il pedone in e4 come prima mossa. Clicca prima sulla casella e2 "
            "e poi sulla casella e4 per effettuare la mossa del pedone del re."
        )
        self.assertTrue(native._is_chess_task(goal))
        self.assertEqual(native._chess_move(goal), ("e2", "e4"))
        with self.assertRaisesRegex(Unavailable, "non a2"):
            native._guard_chess_step(
                dict(action="click", target=3, value="", evidence="Sposto il pedone da e2 a e4"),
                self.rows,
                goal,
                native._chess_move(goal),
                0,
            )

    def test_voice_wording_gets_accessibility_diagnostic(self):
        goal = (
            "Muovi il pedone in e4 come prima mossa. Clicca prima sulla casella e2 "
            "e poi sulla casella e4 per effettuare la mossa del pedone del re."
        )
        reply = dict(action="help", target=0, value="", evidence="")
        rows = [dict(id=1, role="Button", name="Settings", enabled=True)]
        with self.assertRaisesRegex(Unavailable, "controlli accessibili separati"):
            native.check_step(reply, rows, goal)


class WindowKeyTests(unittest.TestCase):
    def test_arrow_messages_are_scoped_to_the_selected_window(self):
        driver = Driver(WINDOW)
        rows = []
        token = ((640, 480), rows)
        driver._tree = Mock(return_value=((640, 480), rows, {}))
        driver.check = Mock()
        win32api = Mock()
        win32api.MapVirtualKey.return_value = 0x4B
        win32con = SimpleNamespace(WM_KEYDOWN=0x100, WM_KEYUP=0x101)
        win32gui = Mock()
        with patch.dict(sys.modules, {
            "win32api": win32api, "win32con": win32con, "win32gui": win32gui,
        }):
            driver.perform(token, "key", 0, "left", Mock())
        down = 1 | (0x4B << 16)
        up = down | (1 << 30) | (1 << 31)
        self.assertEqual(win32gui.PostMessage.call_args_list, [
            call(WINDOW.hwnd, win32con.WM_KEYDOWN, 0x25, down),
            call(WINDOW.hwnd, win32con.WM_KEYUP, 0x25, up),
        ])

    def test_arrow_key_is_not_blocked_by_volatile_accessibility_controls(self):
        driver = Driver(WINDOW)
        token = ((640, 480), [dict(id=1, role="Text", name="Tile 2")])
        driver._tree = Mock(return_value=(
            (640, 480), [dict(id=1, role="Text", name="Tile 4")], {},
        ))
        driver.check = Mock()
        win32api = Mock()
        win32api.MapVirtualKey.return_value = 0x4B
        win32con = SimpleNamespace(WM_KEYDOWN=0x100, WM_KEYUP=0x101)
        win32gui = Mock()
        with patch.dict(sys.modules, {
            "win32api": win32api, "win32con": win32con, "win32gui": win32gui,
        }):
            driver.perform(token, "key", 0, "left", Mock())
        self.assertEqual(win32gui.PostMessage.call_count, 2)

    def test_non_arrow_key_is_rejected(self):
        driver = Driver(WINDOW)
        rows = []
        token = ((640, 480), rows)
        driver._tree = Mock(return_value=((640, 480), rows, {}))
        driver.check = Mock()
        with self.assertRaises(Unavailable):
            driver.perform(token, "key", 0, "enter", Mock())


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.events = {}
        self.driver = Mock()
        self.driver.observe.return_value = (ROWS, b"photo", "token")
        self.driver.input_stamp.return_value = 10
        self.session = native.Session(WINDOW, native.model.DEFAULT, GOAL, "act", self.events.update, self.driver)
        self.decide = self.enterContext(patch.object(native.model, "decide"))
        self.enterContext(patch.object(native, "allowed"))
        self.enterContext(patch.object(confirm, "_pending", None))

    def test_strict_actions(self):
        for bad in (None, {}, dict(TYPE, value="ingiunzione"), dict(TYPE, value="LUNA\n"),
                    dict(TYPE, target=True), dict(CLICK, target=4), dict(CLICK, target=0),
                    dict(CLICK, action="python"), dict(DONE, evidence="Fatto"), dict(DONE, evidence="Verifica"),
                    dict(CLICK, target=1), dict(CLICK, value="Pubblica"),
                    dict(KEY, value="enter"), dict(KEY, target=1), dict(KEY, value="left")):
            with self.subTest(bad=bad), self.assertRaises(Unavailable):
                native.check_step(bad, ROWS, GOAL)
        self.assertIn("Nome", native.check_step(TYPE, ROWS, GOAL))
        self.assertIn("Verifica", native.check_step(CLICK, ROWS, GOAL))
        self.assertIn("sinistra", native.check_step(KEY, ROWS, "Gioca a 2048"))

    def test_actions_run_without_per_step_confirmation(self):
        self.decide.side_effect = [TYPE, CLICK, DONE]
        with patch.object(confirm, "_show_cb") as hud:
            self.session.run()
        hud.assert_not_called()
        self.assertEqual(self.events["phase"], "done")
        self.assertIn("riscontrato", self.events["verdict"])
        self.assertEqual(self.driver.observe.call_count, 3)
        self.assertEqual(self.driver.perform.call_count, 2)

    def test_game_arrow_runs_without_confirmation(self):
        self.session.goal = "Gioca a 2048"
        self.decide.side_effect = [KEY, DONE]
        with patch.object(confirm, "_show_cb") as hud:
            self.session.run()
        hud.assert_not_called()
        self.assertEqual(self.driver.perform.call_args.args[1:4], ("key", 0, "left"))
        self.assertEqual(self.events["phase"], "done")

    def test_game_can_repeat_a_direction_after_the_board_changes(self):
        self.session.goal = "Raggiungi il punteggio massimo su 2048"
        self.driver.observe.side_effect = [
            (ROWS, b"board state one", "token-1"),
            (ROWS, b"board state two", "token-2"),
            (ROWS, b"board state two", "token-3"),
        ]
        self.decide.side_effect = [KEY, KEY, DONE]
        self.session.run()
        self.assertEqual(self.driver.perform.call_count, 2)
        self.assertEqual(self.events["phase"], "done")

    def test_game_repeated_direction_on_unchanged_board_is_stopped(self):
        self.session.goal = "Gioca a 2048"
        self.driver.observe.side_effect = [
            (ROWS, b"same board", "token-1"),
            (ROWS, b"same board", "token-2"),
        ]
        self.decide.side_effect = [KEY, KEY]
        self.session.run()
        self.assertEqual(self.driver.perform.call_count, 1)
        self.assertEqual(self.events["phase"], "failed")

    def test_wrong_chess_square_never_reaches_input_driver(self):
        self.session.goal = "Muovi il pedone da d2 a d4"
        chess_rows = [
            dict(id=1, role="Button", name="Pedone bianco a2", enabled=True),
            dict(id=2, role="Button", name="Casella d2", enabled=True),
            dict(id=3, role="Button", name="Casella d4", enabled=True),
        ]
        self.driver.observe.return_value = (chess_rows, b"board", "token")
        self.decide.return_value = dict(
            action="click", target=1, value="", evidence="Sposto il pedone da d2 a d4"
        )
        self.session.run()
        self.driver.perform.assert_not_called()
        self.assertIn("non a2", self.events["failure"])

    def test_manual_input_resets_repeated_game_guard(self):
        self.session.goal = "Gioca a 2048"
        self.driver.observe.side_effect = [
            (ROWS, b"same board", "token-1"),
            (ROWS, b"same board", "token-2"),
            (ROWS, b"same board", "token-3"),
        ]
        self.driver.input_stamp.side_effect = [
            10, 10, 10, 10,
            11, 11, 11, 11,
            11, 11,
        ]
        self.decide.side_effect = [KEY, KEY, DONE]
        self.session.run()
        self.assertEqual(self.driver.perform.call_count, 2)
        self.assertEqual(self.events["phase"], "done")

    def test_action_runs_without_hud(self):
        self.decide.return_value = CLICK
        with patch.object(confirm, "_show_cb", None):
            self.session.run()
        self.driver.perform.assert_called_once()
        self.assertEqual(self.events["phase"], "failed")

    def test_model_failure_includes_a_safe_provider_diagnostic(self):
        secret = "sk-abcdefghijklmnopqrstuv"
        self.decide.side_effect = ConnectionError(
            f"Authorization: Bearer {secret}; connection refused to 127.0.0.1:11434"
        )
        self.session.run()
        self.assertIn("ConnectionError", self.events["failure"])
        self.assertIn("127.0.0.1:11434", self.events["failure"])
        self.assertNotIn(secret, self.events["failure"])

    def test_gemini_503_falls_back_and_updates_session_model(self):
        from google.genai.errors import ServerError
        self.session.goal = "Gioca a 2048"
        self.decide.side_effect = [
            ServerError(503, {"error": {"code": 503, "message": "busy"}}),
            KEY,
            DONE,
        ]
        self.session.run()
        self.assertEqual(self.session.model, "gemini-3.5-flash")
        self.assertEqual(self.events["model"], "gemini-3.5-flash")
        self.assertEqual(
            [call.args[0] for call in self.decide.call_args_list],
            [native.model.DEFAULT, "gemini-3.5-flash", "gemini-3.5-flash"],
        )
        self.assertEqual(self.events["phase"], "done")

    def test_late_answer_discarded(self):
        def late(*args):
            self.session.stop()
            return CLICK
        self.decide.side_effect = late
        self.session.run()
        self.assertEqual(self.events["phase"], "stopped")
        self.driver.perform.assert_not_called()

    def test_input_pauses_then_reobserves(self):
        self.driver.input_stamp.side_effect = [10, 11, 12, 12]
        self.decide.side_effect = [CLICK, DONE]
        def publish(**changes):
            self.events.update(changes)
            if changes["phase"] == "paused":
                self.assertTrue(self.session.paused.is_set())
                self.session.resume()
        self.session.publish = publish
        self.session.run()
        self.assertEqual(self.driver.observe.call_count, 2)
        self.assertEqual(self.events["phase"], "done")
        self.driver.perform.assert_not_called()

    def test_pause_resume_during_call_invalidates_first_action(self):
        calls = []
        def change(*args):
            calls.append(1)
            if len(calls) == 1:
                self.session.pause()
                self.session.resume()
                return CLICK
            return DONE
        self.decide.side_effect = change
        self.session.run()
        self.assertEqual(len(calls), 2)
        self.driver.perform.assert_not_called()

    def test_preview_and_guide_are_read_only(self):
        for mode in ("dry", "guide"):
            self.session.mode = mode
            self.decide.side_effect = [CLICK, DONE]
            def publish(**changes):
                self.events.update(changes)
                if changes["phase"] == "paused":
                    self.session.resume()
            self.session.publish = publish
            self.session.run()
            self.assertEqual(self.events["phase"], "done")
            self.driver.perform.assert_not_called()

    def test_repeated_click_is_not_applied_twice(self):
        self.decide.side_effect = [CLICK, CLICK]
        self.session.run()
        self.driver.perform.assert_called_once()
        self.assertEqual(self.events["phase"], "failed")

    def test_long_task_can_exceed_eighteen_steps(self):
        observations = []
        decisions = []
        for i in range(19):
            rows = [
                dict(id=1, role="Button", name=f"Continua {i}", enabled=True),
                dict(id=2, role="Text", name="Prova 47", enabled=True),
            ]
            observations.append((rows, b"photo", f"token-{i}"))
            decisions.append(dict(action="click", target=1, value="", evidence="Prossimo passaggio"))
        observations.append((ROWS, b"photo", "final-token"))
        decisions.append(DONE)
        self.driver.observe.side_effect = observations
        self.decide.side_effect = decisions
        with patch.object(confirm, "_show_cb") as hud, \
                patch.object(self.session.stopped, "wait", return_value=False):
            self.session.run()
        hud.assert_not_called()
        self.assertEqual(self.driver.observe.call_count, 20)
        self.assertEqual(self.driver.perform.call_count, 19)
        self.assertEqual(self.events["phase"], "done")

    def test_local_engine_is_disabled_and_never_prepares_native_driver(self):
        with patch.object(native,"prepare") as prepare, patch.object(sky,"_check_settings") as settings:
            result = sky.run(dict(action="start", task=GOAL, mode="act", engine="local"))
        self.assertIn("motore locale", result)
        prepare.assert_not_called()
        settings.assert_not_called()

    def test_pause_is_managed_in_openskydive_overlay(self):
        with patch.object(sky,"_remote_call") as remote:
            self.assertIn("overlay",sky.run({"action":"pause"}))
            remote.assert_not_called()

    def test_phone_requires_connection_and_service_never_drives(self):
        for action in ("sky_start","sky_benchmark","sky_resume"):
            with self.assertRaises(ValueError):
                dispatch({"action":action}, Mock())
        with patch.object(sky, "run",return_value="ok") as run:
            body = dict(action="sky_start", task=GOAL, mode="dry", engine="openskydive", connected=True, window="Modulo")
            with self.assertRaises(ValueError):
                dispatch(body, Mock())
            body["ticket"] = dispatch(dict(action="sky_connect"), Mock())["ticket"]
            dispatch(body, Mock())
            self.assertEqual(run.call_args.args[0]["window"], "Modulo")
            self.assertTrue(run.call_args.args[0]["from_phone"])
            with self.assertRaises(ValueError):
                dispatch(body, Mock(get=Mock(return_value=None)), service=True)
            run.assert_called_once()

    def test_preview_does_not_redirect_to_native_action(self):
        player = Mock()
        sky.run(dict(action="start",task="Apri Calcolatrice",mode="dry"), player)
        player.run_tool.assert_not_called()

    def test_local_benchmark_verifies_code_and_ranking(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe, "_FILE", Path(tmp)/"stats.json"):
            path, receipt = probe.page(tmp)
            self.assertIn(receipt, path.read_text(encoding="utf-8"))
            self.assertTrue(sky._verdict("done","ok","",receipt)[1])
            self.assertFalse(sky._verdict("done",receipt,"",receipt)[1])
            for i in range(3):
                probe.record("accurato",True, 6,3)
                probe.record("rapido",i==0,1,1)
            self.assertIn("modulo · accurato",probe.comparison())
            self.assertNotIn(receipt,probe._FILE.read_text())

    def test_repeating_cycle_and_missing_evidence(self):
        self.assertTrue(sky._repeated(["a","b"]*3))
        self.assertFalse(sky._repeated(["a","b","a","b","c","b"]))
        self.assertIn("evidenza",sky._verdict("done","","")[1])
