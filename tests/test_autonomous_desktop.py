import asyncio
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch

from core.tasks.orchestrator import AgentOrchestrator
from core.tasks import connectors, upgrades
from core.voice_state import Voice, VoiceState, offer_audio
from providers.engine_pipeline import PipelineEngine
from remote.cloud_client import CloudLink


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp.name))
        self.file = self.root / "main.py"
        self.original = b"value = 1\r\n"
        self.file.write_bytes(self.original)
        self.env = {}
        config = patch.object(connectors, "get_key", self.env.get)
        config.start()
        self.addCleanup(config.stop)
        self.env.update(SKYVERN_URL="", HERMES_URL="")
        self.engine = self.new_engine()

    def new_engine(self):
        return AgentOrchestrator(self.root / "tasks", self.root / "reports",
                                 [Path(__file__).resolve().parents[1] / "agents"],
                                 project=self.root, autostart=False, max_parallel=1)

    def advance(self, tid):
        self.engine._dispatch()
        self.engine._workers[tid].join(6)
        self.assertFalse(self.engine._workers[tid].is_alive())
        return self.engine.get(tid)

    def test_isolated_review_and_restart(self):
        self.env["JARVIS_CODEX_ENABLED"] = "1"
        tid = self.engine.start("Codex migliora main.py", "auto")["id"]
        with patch.object(upgrades, "generate", return_value=dict(
                before="value = 1", after="value = 2", reason="reason", impact="impact")) as generate:
            self.assertEqual(self.advance(tid)["status"], "approval")
            generate.assert_not_called()
            self.engine.decide(tid, True)
            self.assertEqual(self.advance(tid)["status"], "review")
            generate.assert_called_once()
        self.assertEqual(self.file.read_bytes(), self.original)
        self.engine = self.new_engine()
        preview = self.engine.preview(tid)
        with self.assertRaises(ValueError):
            self.engine.decide(tid, True, dict(preview, after="value = 3"))
        self.engine.decide(tid, True, preview)
        self.assertEqual(self.file.read_bytes(), b"value = 2\r\n")
        self.assertEqual((self.root / ".jarvis_backup" / tid / "main.py.bak").read_bytes(), self.original)
        with self.assertRaises(ValueError):
            self.engine.decide(tid, True, preview)

    def test_decline_and_concurrent_edit(self):
        for reject in (True, False):
            tid = self.engine.start("migliora main.py", "codex")["id"]
            self.assertEqual(self.advance(tid)["status"], "review")
            if reject:
                self.engine.decide(tid, False)
                self.assertFalse(self.engine._proposal(tid).exists())
                self.assertEqual(self.file.read_bytes(), self.original)
            else:
                self.file.write_bytes(b"edited = True")
                with self.assertRaises(ValueError):
                    self.engine.decide(tid, True, self.engine.preview(tid))
                self.assertEqual(self.file.read_bytes(), b"edited = True")

    def test_stalled_runs_are_not_repeated(self):
        tid = self.engine.start("test", "hermes")["id"]
        self.engine.store.update(tid, status="running")
        restored = self.new_engine()
        self.assertEqual(restored.get(tid)["status"], "failed")

    def test_scheduled_job_and_ui_demo_only_change_disposable_copy(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.activity import Activity
        from gui.plasma import _cloud
        app = QApplication.instance() or QApplication([])
        self.assertFalse(_cloud(58, "#00d4ff").isNull())
        panel = Activity(self.engine)
        self.addCleanup(lambda: (panel.close(), app.processEvents()))
        panel.show()
        panel.agent.setCurrentText("Codex")
        panel.goal.setText("Migliora main.py")
        panel.when.setText("14:30")
        panel.submit()
        tid = panel.current["id"]
        self.assertEqual(panel.current["status"], "scheduled")
        self.engine._dispatch()
        self.assertNotIn(tid, self.engine._workers)
        self.engine._clock = lambda: panel.current["not_before"] + 1
        self.advance(tid)
        panel.refresh()
        app.processEvents()
        self.assertTrue(panel.compare.isVisible())
        self.assertIn("value = 1", panel.panes[0].toPlainText())
        panel.accept.click()
        self.assertEqual(panel.current["status"], "done")
        self.assertEqual(self.file.read_bytes(), self.original)
        copy = self.engine.store.workdir(tid) / "demo" / "main.py"
        self.assertIn("JARVIS", copy.read_text(encoding="utf-8"))

    def test_invalid_patch_never_reaches_disk(self):
        with patch.object(upgrades, "generate", return_value=dict(
                before="value = 1", after="value =", reason="x", impact="x")):
            with self.assertRaises(SyntaxError):
                upgrades.propose(self.root, "main.py", "test", False, 10)
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_routing_limits_and_demo(self):
        self.assertEqual(connectors.route("Migliora main.py"), "codex")
        self.assertEqual(connectors.route("Apri il browser"), "hermes")
        with self.assertRaisesRegex(ValueError, "Agente desktop disattivato"):
            self.engine.start("Apri il browser", "skyvern")
        with self.assertRaisesRegex(ValueError, "Agente desktop disattivato"):
            connectors.execute(
                {"agent": "skyvern", "endpoint": "https://example.org", "task": "Apri il sito"},
                lambda *_: None, lambda: 10,
            )
        with patch("requests.request") as request:
            for goal, target in [("Pianifica un viaggio", "hermes"), ("Apri il browser", "hermes")]:
                tid = self.engine.start(goal, "auto")["id"]
                done = self.advance(tid)
                self.assertEqual(done["agent"], target)
                self.assertIn("DEMO", done["result"])
                self.assertTrue(Path(done["report"]).is_file())
            request.assert_not_called()
        tid = self.engine.start("test", "hermes", rounds=2)["id"]
        self.assertEqual(self.advance(tid)["status"], "failed")
        for path in ("../main.py", "config/api_keys.json", "C:/main.py"):
            with self.assertRaises(ValueError):
                upgrades.source(self.root, path)

    def test_approval_is_bound_to_destination(self):
        self.env.update(HERMES_URL="https://first.example", HERMES_API_KEY="test")
        tid = self.engine.start("test", "hermes")["id"]
        self.assertEqual(self.advance(tid)["status"], "approval")
        self.env.update(HERMES_URL="https://second.example")
        with patch("requests.request") as request:
            self.engine.decide(tid, True)
            self.assertEqual(self.advance(tid)["status"], "failed")
            request.assert_not_called()

    def test_real_adapters_against_local_http(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path, body, self.headers))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"run_id":"tsk_1","status":"running"}' if self.path.endswith("tasks")
                                 else b'{"choices":[{"message":{"content":"piano"}}]}')

            def do_GET(self):
                calls.append((self.path, {}, self.headers))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"run_id":"tsk_1","status":"completed","output":"titolo"}')

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        host = f"http://127.0.0.1:{server.server_port}"
        self.env.update(HERMES_URL=host, HERMES_API_KEY="hermes-test")
        tid = self.engine.start("Leggi https://example.org", "hermes")["id"]
        total = len(calls)
        self.assertEqual(self.advance(tid)["status"], "approval")
        self.assertEqual(len(calls), total)
        self.engine.decide(tid, True)
        done = self.advance(tid)
        self.assertEqual(done["status"], "done", done["error"])
        self.assertIn("piano", done["result"])
        self.assertEqual([x[0] for x in calls], ["/v1/chat/completions"])
        self.assertEqual(calls[0][2]["Authorization"], "Bearer hermes-test")


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_interrupt_after_turn_end_does_not_discard_next_reply(self):
        from main import JarvisLive
        live = JarvisLive.__new__(JarvisLive)
        live._turn_done_event = asyncio.Event()
        live._turn_done_event.set()
        live._play_epoch = 0
        live.audio_in_queue = asyncio.Queue()
        live.audio_in_queue.put_nowait(b"old")
        live.set_speaking = Mock()
        live._speaker_playback_queue = None
        live._dashboard = None
        live._visemes = Mock()
        live.ui = Mock()
        live._engine = Mock()
        live.interrupt()
        self.assertEqual(live._play_epoch, 1)
        self.assertFalse(live._interrupted)
        self.assertTrue(live.audio_in_queue.empty())
        live._engine.interrupt.assert_not_called()

    async def test_failed_tts_keeps_the_text_engine_available(self):
        class NoVoice:
            async def speak(self, text):
                raise TimeoutError("offline")
                yield b""

        engine = PipelineEngine(Mock(caps={}), tts=NoVoice(), log=lambda _: None)
        with patch.object(engine, "_report") as report:
            await engine._speak("Questa frase rimane disponibile nella chat.")
        report.assert_called_once()
        self.assertFalse(engine._closed)
        await engine.close()

    async def test_ptt_release_is_ordered_and_transcribed_once(self):
        stt = Mock(transcribe=AsyncMock(return_value="ciao"))
        engine = PipelineEngine(Mock(caps={}), stt=stt, log=lambda _: None)
        engine.auto_turn = False
        with patch.object(engine, "_queue_generation"):
            await engine.send_realtime_input(audio={"data": b"\x01\x00"})
            await engine.send_realtime_input(audio_stream_end=True)
            await engine.send_realtime_input(audio_stream_end=True)
        stt.transcribe.assert_awaited_once_with(b"\x01\x00", 16000)
        await engine.close()

    async def test_interrupt_completes_pipeline_turn(self):
        engine = PipelineEngine(Mock(caps={}), log=lambda _: None)
        engine._gen = asyncio.create_task(asyncio.sleep(60))
        engine.interrupt()
        self.assertTrue(engine._queue.get_nowait().server_content.turn_complete)
        await engine.close()

    async def test_voice_recovers_and_queue_preserves_end(self):
        shown = []
        voice = VoiceState(shown.append)
        voice.change(Voice.LISTENING, muted=True)
        voice.mic_failed = True
        voice.change(Voice.LISTENING)
        voice.mic_failed = False
        voice.change(Voice.LISTENING)
        self.assertEqual(shown, ["MUTED", "RECOVERING", "LISTENING"])
        channel = asyncio.Queue(maxsize=1)
        offer_audio(channel, {"data": b"old"})
        offer_audio(channel, {"audio_stream_end": True})
        self.assertTrue(channel.get_nowait()["audio_stream_end"])


class RemoteTests(unittest.TestCase):
    def test_unresponsive_socket_is_pinged_and_closed(self):
        import websocket
        with patch("remote.cloud_client.S.load_cfg", return_value={
                "cloud_url": "https://example.org", "cloud_secret": "test"}):
            link = CloudLink()
        ws = Mock()
        ws.recv_data.side_effect = websocket.WebSocketTimeoutException()
        ws.close.side_effect = lambda **kwargs: setattr(link, "stop", True)
        clock = Mock()
        clock.monotonic.side_effect = [0, 16, 46]
        with patch("remote.cloud_client.time", clock), patch("remote.cloud_client.S.BRIDGE") as bridge, \
                patch.object(websocket, "create_connection", return_value=ws), \
                patch("dashboard.remote_control.get_or_create_key", return_value="test"):
            bridge.snapshot.return_value = ({}, [])
            bridge.since.return_value = []
            link.run()
        ws.ping.assert_called_once()
        ws.close.assert_called_once()
        self.assertFalse(link.connected)
        self.assertIn("TimeoutError", bridge.push.call_args.args[1])

    def test_replay_and_transport(self):
        with patch("remote.cloud_client.S.load_cfg", return_value={
                "cloud_url": "http://example.org", "cloud_secret": "test"}):
            link = CloudLink()
        self.assertFalse(link.enabled)
        link.url = "https://example.org"
        self.assertTrue(link.enabled)
        msg = dict(id="once", action="input", payload={"t": "click", "b": "left"})
        with patch("dashboard.remote_control.handle", return_value={}) as handle:
            link._handle_remote_request(msg)
            link._handle_remote_request(msg)
            link._handle_remote_request(dict(msg, id=""))
            handle.assert_called_once()
        self.assertTrue(link.out.get_nowait()["ok"])
        self.assertFalse(link.out.get_nowait()["ok"])
