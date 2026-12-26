from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import confirm, plugin_loader
from core.tasks.routing import route, split_app_task
from plugins import openskydive


class OpenSkydivePluginTests(unittest.TestCase):
    def setUp(self):
        self.original = openskydive._snapshot()
        with openskydive._lock:
            openskydive._state.update(
                active=False,
                task_id="",
                task="",
                phase="idle",
                steps=[],
                summary="",
                failure="",
                player=None,
            )
        self.addCleanup(self._restore_state)

    def _restore_state(self):
        with openskydive._lock:
            openskydive._state.clear()
            openskydive._state.update(self.original)

    def test_plugin_is_discoverable_without_starting_mcp(self):
        record = plugin_loader._validate(openskydive, "openskydive.py")
        self.assertTrue(record.valid, record.error)
        self.assertEqual(record.name, "openskydive")
        self.assertIn("OpenSkydive", record.description)
        self.assertIn("driver JARVIS locale è disattivato", record.description)

    def test_naming_dive_does_not_override_a_native_tool(self):
        self.assertEqual(route("Apri Calcolatrice con JARVIS Dive"), "open_app")
        self.assertEqual(route("Usa modalità Dive anche per aprire Calcolatrice"), "open_app")
        self.assertEqual(route("Gioca a 2048 in questa finestra"), "openskydive")
        self.assertEqual(route("Usa OpenSkydive per aprire Calcolatrice"), "open_app")

    def test_composite_open_and_interact_routes_to_dive(self):
        task = "Apri Blocco note e scrivi Ciao"
        self.assertEqual(route(task), "openskydive")
        self.assertEqual(split_app_task(task), ("Blocco note", "scrivi Ciao"))
        self.assertEqual(route("Apri Calcolatrice"), "open_app")

    def test_explicit_engine_cannot_force_gui_for_daily_or_development_tasks(self):
        cases = [
            ("JARVIS, metti in pausa Spotify", "spotify_control"),
            ("Usa Open Sky Dive per aprire Calcolatrice", "open_app"),
            ("Imposta una sveglia alle 7:30", "reminder"),
            ("Sviluppa un plugin e clicca su Salva", "background_tasks"),
            ("Controlla perché questa funzionalità non funziona", "background_tasks"),
            ("Come faccio a compilare un modulo?", "risposta diretta"),
        ]
        with patch.object(openskydive, "_launch") as launch:
            for task, tool in cases:
                with self.subTest(task=task):
                    player = Mock()
                    result = openskydive.run(dict(action="start", task=task, engine="openskydive"), player)
                    if tool == "risposta diretta":
                        self.assertIn(tool, result)
                    else:
                        self.assertEqual(player.run_tool.call_args.args[0], tool)
            launch.assert_not_called()

    def test_sensitive_graphical_task_requires_human_and_rejects_spoken_approval(self):
        with patch.object(confirm, "_pending", None), patch.object(confirm, "_show_cb", Mock()), \
                patch.object(openskydive, "_check_settings", return_value="provider/model"), \
                patch.object(openskydive, "_launch") as launch:
            params = dict(action="start", task="Compila il modulo e clicca Invia", engine="openskydive")
            result = openskydive.run(params)
            self.assertIn("CONFIRMATION_PENDING", result)
            self.assertIsNone(confirm.voice_answer("Sì, confermo"))
            self.assertEqual(openskydive.public_status()["phase"], "waiting_for_user")
            self.assertIn("annullata", openskydive.run({"action":"stop"}))
            self.assertIn("personalmente", openskydive.run(dict(params, task="Clicca e inserisci la password")))
            launch.assert_not_called()

    def test_model_inventory_is_explicit_and_never_switches_a_provider(self):
        from plugins import _sky_benchmark as benchmark
        models = {"a:free":True, "b:free":False, "c":True}
        with patch.object(benchmark, "_models", return_value=models):
            report = benchmark.inventory("openrouter/d", ["openrouter"])
        self.assertIn("2 modelli", report)
        self.assertIn("a:free", report)
        self.assertNotIn("b:free", report)
        self.assertIn("assente", report)

    def test_start_uses_remote_engine_without_preparing_native_window(self):
        task = "Gioca a 2048 in questa finestra"
        with patch("plugins._sky_native.prepare") as prepare, \
                patch.object(confirm, "pending_title", return_value=""), \
                patch.object(openskydive, "_check_settings", return_value="provider/model"), \
                patch.object(openskydive, "_launch", return_value="started") as launch:
            result = openskydive.run(
                {"action": "start", "task": task}
            )
        self.assertEqual(result, "started")
        launch.assert_called_once_with(task, "act", None, "provider/model")
        prepare.assert_not_called()

    def test_local_engine_is_rejected(self):
        with patch("plugins._sky_native.prepare") as prepare:
            result = openskydive.run({
                "action": "start",
                "task": "Apri Blocco note",
                "engine": "local",
            })
        self.assertIn("motore locale", result)
        prepare.assert_not_called()

    def test_mcp_disabled_error_explains_how_to_enable_it(self):
        response = SimpleNamespace(
            isError=True,
            content=[SimpleNamespace(
                type="text",
                text="Error executing tool task_status: openSkydive is not running, or MCP is off in Settings",
            )],
        )
        with self.assertRaisesRegex(RuntimeError, "Let other agents use openSkydive"):
            openskydive._decode_tool_result(response)

    def test_nested_mcp_error_keeps_the_actionable_detail(self):
        group_type = getattr(__builtins__, "ExceptionGroup", None)
        if group_type is None and isinstance(__builtins__, dict):
            group_type = __builtins__.get("ExceptionGroup")
        if group_type is None:
            self.skipTest("ExceptionGroup is available from Python 3.11")
        error = group_type("stdio session failed", [RuntimeError("enable MCP in openSkydive")])
        self.assertIn("enable MCP in openSkydive", openskydive._exception_text(error))

    def test_stop_only_stops_the_task_started_by_jarvis(self):
        openskydive._update_state(
            None, active=True, task_id="jarvis-task", task="Compito", phase="working"
        )
        player = Mock()
        with patch.object(
            openskydive,
            "_remote_call",
            side_effect=[{"task": "external-task", "phase": "working"}],
        ) as remote:
            result = openskydive.run({"action": "stop"}, player)
        self.assertIn("non fermerò", result)
        remote.assert_called_once_with("task_status", {})

    def test_stop_calls_mcp_only_after_matching_task_status(self):
        openskydive._update_state(
            None, active=True, task_id="jarvis-task", task="Compito", phase="working"
        )
        with patch.object(
            openskydive,
            "_remote_call",
            side_effect=[
                {"task": "jarvis-task", "phase": "working"},
                {"task": "jarvis-task", "phase": "stopped"},
            ],
        ) as remote:
            result = openskydive.run({"action": "stop"})
        self.assertIn("Ho chiesto", result)
        self.assertEqual(
            [call.args[0] for call in remote.call_args_list],
            ["task_status", "stop"],
        )
        self.assertFalse(openskydive._snapshot()["active"])


if __name__ == "__main__":
    unittest.main()
