from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import plugin_loader
from core.routines.engine import RoutineEngine
from plugins import body_lab
from plugins._holo import server


class TrainingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        files = patch.multiple(server, LOG=self.root/"sets.json", RUN_LOG=self.root/"runs.json",
                               focus={"muscle": "", "answer": "", "n": 0})
        files.start()
        self.addCleanup(files.stop)

    def test_runs_are_sorted_deduplicated_and_private(self):
        data = {"action": "run", "day": "2025-01-03", "seconds": 2100, "coordinates": [1, 2]}
        self.assertIn("5:00", body_lab.run(data))
        self.assertIn("già presente", body_lab.run(data))
        body_lab.run(dict(data, day="2025-01-01", seconds=1960))
        result = body_lab.run({"action": "record"})
        self.assertIn("32:40", result)
        self.assertIn("35:00", result)
        self.assertEqual(len(server.runs()), 2)
        self.assertNotIn("coordinates", server.RUN_LOG.read_text())
        for bad in (0, -10, 1.5, float("nan")):
            with self.assertRaises(ValueError):
                server.save_run(dict(data, seconds=bad))

    def test_log_and_summary(self):
        params = dict(action="log", exercise="squat", sets=3, reps=8, weight_kg="12,5")
        self.assertIn("Registrato", body_lab.run(params))
        self.assertIn("300 kg", body_lab.run(dict(action="summary", muscle="quadricipiti")))
        self.assertIn("squat", body_lab.run(dict(action="last")))
        for bad in (0, 1.5, float("inf")):
            self.assertIn("Errore", body_lab.run(dict(params, reps=bad)))
        self.assertEqual(len(server.workouts()), 1)

    def test_concurrent_writes_and_damaged_file(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: server.save_workout("petto", i, 0), range(1,21)))
        self.assertEqual(len(server.workouts()), 20)
        server.LOG.write_text("[")
        with self.assertRaises(json.JSONDecodeError):
            server.save_workout("petto", 5, 0)
        self.assertEqual(server.LOG.read_text(), "[")

    def test_weekly_alert_and_isolated_broken_routine(self):
        now = [datetime(2026,12,22,16,59).timestamp()]
        host = Mock()
        host.ready.return_value = False
        host.idle_seconds.return_value = 0
        eng = RoutineEngine(self.root/"r.json", host, clock=lambda:now[0], log=Mock(), autostart=False)
        eng._doc["routines"].append({"id": "bad", "enabled": True})
        trigger = dict(type="time", rule=dict(type="weekly", time="17:00", days=[2,4,6]))
        row = eng.add("7 km", "say", "Corsa", trigger, options={"alert": True})
        with self.assertRaises(ValueError):
            eng.update(row["id"], trigger={"type":"time","rule":{"type":"once","at_ts":1}})
        self.assertEqual(eng.get(row["id"])["trigger"], trigger)
        for day in (22,24,26,29):
            due = eng.get(row["id"])["next_ts"]
            self.assertEqual(datetime.fromtimestamp(due), datetime(2026,12,day,17))
            now[0] = due
            eng.tick()
            eng.tick()
        self.assertEqual(host.queue_reminder.call_count,4)

    def test_runtime_recovery_and_config_snapshot(self):
        record = plugin_loader.PluginRecord("sample", valid=True, run=Mock(side_effect=[None, "OK"]))
        registry = plugin_loader.PluginRegistry({"sample": record}, Mock())
        registry._all_records = [record]*10
        with patch("memory.config_manager.load_api_keys", return_value={}) as load:
            registry.list_for_ui()
            load.assert_called_once()
        with patch("core.security_center.is_plugin_action_allowed",return_value=True):
            self.assertIn("Nessuna conferma",registry.run("sample",{}))
            self.assertTrue(record.last_error)
            self.assertEqual(registry.run("sample",{}),"OK")
            self.assertEqual(record.last_error,"")
            self.assertEqual(record.active_calls,0)
            self.assertEqual(record.error_count,1)
