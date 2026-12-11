import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from plugins import god_eye, gods_eye_view


class GodsEyeViewPluginTests(unittest.TestCase):
    def setUp(self):
        self.previous_state = (
            gods_eye_view._PROCESS,
            gods_eye_view._SERVER_URL,
            gods_eye_view._LOG_HANDLE,
        )
        gods_eye_view._PROCESS = None
        gods_eye_view._SERVER_URL = ""
        gods_eye_view._LOG_HANDLE = None
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.app_dir = self.root / "apps" / "gods-eye-view"
        vite_cli = self.app_dir / "node_modules" / "vite" / "bin" / "vite.js"
        vite_cli.parent.mkdir(parents=True)
        vite_cli.write_text("", encoding="utf-8")
        (self.app_dir / "package.json").write_text("{}", encoding="utf-8")

    def tearDown(self):
        if gods_eye_view._LOG_HANDLE is not None:
            gods_eye_view._LOG_HANDLE.close()
        (
            gods_eye_view._PROCESS,
            gods_eye_view._SERVER_URL,
            gods_eye_view._LOG_HANDLE,
        ) = self.previous_state
        self.temp_dir.cleanup()

    def test_launch_binds_only_to_loopback_and_reuses_starting_process(self):
        process = Mock()
        process.poll.return_value = None
        with (
            patch.object(gods_eye_view, "_APP_DIR", self.app_dir),
            patch.object(gods_eye_view, "_LOG_PATH", self.root / "memory" / "app.log"),
            patch.object(gods_eye_view, "_node_executable", return_value=Path("node.exe")),
            patch.object(gods_eye_view.subprocess, "Popen", return_value=process) as popen,
            patch.object(gods_eye_view.threading, "Thread") as thread,
        ):
            result = gods_eye_view.run({})
            command = popen.call_args.args[0]
            self.assertIn("--host", command)
            self.assertEqual(command[command.index("--host") + 1], "127.0.0.1")
            self.assertIn("--strictPort", command)
            self.assertIn("starting", result)
            thread.return_value.start.assert_called_once()

            repeated = gods_eye_view.run({})
            self.assertIn("already starting", repeated)
            popen.assert_called_once()

    def test_missing_node_returns_clear_setup_error_without_launching(self):
        with (
            patch.object(gods_eye_view, "_APP_DIR", self.app_dir),
            patch.object(gods_eye_view, "_node_executable", return_value=None),
            patch.object(gods_eye_view.subprocess, "Popen") as popen,
        ):
            result = gods_eye_view.run({})

        self.assertIn("Node.js 24.14+ or 26.x", result)
        popen.assert_not_called()

    def test_god_eye_plugin_delegates_to_gods_eye_view(self):
        player = Mock()
        with patch.object(gods_eye_view, "run", return_value="started") as run:
            result = god_eye.run({"test": True}, player=player)

        self.assertEqual(result, "started")
        run.assert_called_once_with(
            {"test": True},
            player=player,
            session_memory=None,
        )


if __name__ == "__main__":
    unittest.main()
