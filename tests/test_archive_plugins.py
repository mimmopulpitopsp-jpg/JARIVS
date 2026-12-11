import json
import tempfile
import unittest
from pathlib import Path
from urllib.request import urlopen
from unittest.mock import Mock, patch

from core import gemini
from plugins import body_lab, discord_messenger, earth_globe, holo_desk, magi_system
from plugins import planet_watch, planet_watch_2
from plugins import god_eye, gods_eye_view, gods_eye_view_2
from plugins._holo import server


class EarthGlobeBrowserTests(unittest.TestCase):
    def test_alternate_plugin_names_delegate_to_existing_apps(self):
        with patch.object(gods_eye_view, "run", return_value="gods-eye-open") as gods_run:
            result = gods_eye_view_2.run(
                {"action": "open"},
                player=object(),
                session_memory=object(),
            )
        self.assertEqual(result, "gods-eye-open")
        gods_run.assert_called_once()

        with patch.object(planet_watch, "run", return_value="planet-open") as planet_run:
            result = planet_watch_2.run(
                {"action": "globe"},
                player=object(),
                session_memory=object(),
            )
        self.assertEqual(result, "planet-open")
        planet_run.assert_called_once()

    def test_browser_commands_are_validated_and_queued(self):
        raw = json.dumps({
            "map_mode": "dark",
            "layers": ["flights", "earthquakes"],
            "geo": {"lat": 42.0, "lon": 12.0, "zoom": 8, "sat_id": "</script>"},
        })

        calls = earth_globe._browser_commands(raw)
        self.assertEqual(calls[0], ("setMode", ["dark"]))
        self.assertEqual(calls[1][0], "setLayers")
        self.assertEqual(calls[-1], ("flyTo", [42.0, 12.0, 8.0, None, None]))

        html = earth_globe._inject_browser_commands(
            "<script>window.__MARK_QUEUE__ = [];</script>", calls
        )
        self.assertIn("setMode", html)
        self.assertNotIn("</script>", html.replace("</script>", "", 1))


class HoloPluginTests(unittest.TestCase):
    def test_owner_name_is_personalized_and_fallback_is_stable(self):
        self.assertEqual(holo_desk._owner_name(), "Signor Pulpito")

    def test_local_server_serves_holo_page_without_opening_a_browser(self):
        with patch.object(server.webbrowser, "open", return_value=True) as open_browser:
            server.open_page("desk.html")
            url = open_browser.call_args.args[0]
            with urlopen(url, timeout=3) as response:
                body = response.read().decode("utf-8")

        self.assertIn("Holo Desk", body)

    def test_workout_history_is_saved_and_read_from_configured_path(self):
        original_log = server.LOG
        with tempfile.TemporaryDirectory() as temp_dir:
            server.LOG = Path(temp_dir) / "workouts.json"
            try:
                row = {"exercise": "squat", "sets": 3, "reps": 8}
                server.append_workout(row)
                self.assertEqual(server.workouts(), [row])
            finally:
                server.LOG = original_log

    def test_invalid_workout_values_are_not_persisted(self):
        with patch.object(server, "append_workout") as append:
            result = body_lab.run({
                "action": "log",
                "exercise": "squat",
                "muscle": "petto",
                "sets": 0,
                "reps": 8,
                "weight_kg": 20,
            })
        self.assertIn("Errore Body Lab", result)
        append.assert_not_called()


class DiscordMessengerTests(unittest.TestCase):
    def test_parser_refuses_mentions(self):
        response = {"destination": "general in study server", "message": "@everyone"}
        with patch.object(discord_messenger.gemini, "as_json", return_value=response):
            with self.assertRaisesRegex(ValueError, "mentions are not supported"):
                discord_messenger._parse_request("Ping everyone in general.")

    def test_quick_switcher_opens_destination(self):
        pyautogui = Mock()
        pyperclip = Mock()
        pygetwindow = Mock()
        pygetwindow.getActiveWindow.return_value = Mock(
            title="Discord"
        )
        with patch.object(discord_messenger, "_paste_text"), \
             patch.object(discord_messenger, "_active_discord_window",
                          return_value=pygetwindow.getActiveWindow()):
            opened = discord_messenger._open_conversation(
                pyautogui, pyperclip, pygetwindow, "general"
            )
        self.assertTrue(opened)
        pyautogui.hotkey.assert_called_once_with("ctrl", "k")
        pyautogui.press.assert_called_once_with("enter")


class MagiProviderTests(unittest.TestCase):
    def test_vote_uses_configured_provider_and_rejects_disapprove_as_approval(self):
        response = {"verdict": "DISAPPROVE", "reasoning": "not recommended"}
        with patch.object(gemini, "as_json", return_value=response) as as_json:
            vote = magi_system._call_persona("question", "MELCHIOR-1")

        self.assertEqual(vote["verdict"], "DENY")
        self.assertTrue(vote["error"])
        as_json.assert_called_once()


if __name__ == "__main__":
    unittest.main()
