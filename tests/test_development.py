"""Exercise the actual scheduler, Git, installer, phone approval and standalone recovery."""
import json
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

from core import confirm
from core.development import build, index, providers, release, sandbox
from core.tasks.orchestrator import AgentOrchestrator
from core.tasks.routing import route
from dashboard.development import dispatch
from plugins import openskydive as sky

ROOT = Path(__file__).resolve().parents[1]
PLAN = dict(plan="Verificare il valore e la risposta", read=["main.py"])
ANSWER = dict(summary="Nuovo valore", risks="Ricaricare",
              edits=[dict(path="main.py", before="value = 1", after="value = 2"),
                     dict(path="docs/example.md", before="", after="# Esempio\n"),
                     dict(path="tests/test_example.py", before="",
                          after="import unittest\nimport main\nclass Check(unittest.TestCase):\n"
                                "    def test_change(self): self.assertEqual(main.value, 2)\n")])


class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        self.root.mkdir()
        (self.root / "main.py").write_bytes(b"value = 1\r\n")
        (self.root / "AGENTS.md").write_text("Preserva la UI.")
        (self.root / "config").mkdir()
        (self.root / "config/api_keys.json").write_text("CANARY")
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA":temp.name}))
        self.enterContext(patch.object(providers, "get_key", return_value=""))
        self.enterContext(patch.object(providers.config_manager,"get_coding_provider",return_value="gemini"))
        self.enterContext(patch.object(providers.config_manager,"get_provider_config",return_value={}))
        self.engine = self.new_engine()
        self.model = self.enterContext(patch.dict(providers.ADAPTERS, jarvis=Mock()))
        self.answers(PLAN, ANSWER)

    def new_engine(self):
        return AgentOrchestrator(self.root / "jobs", self.root / "reports", [ROOT/"agents"],
                                 project=self.root, autostart=False, max_parallel=1)

    def answers(self, *rows):
        self.model["jarvis"].side_effect = [json.dumps(row) for row in rows]

    def advance(self, tid):
        self.engine._dispatch()
        self.engine._workers[tid].join(45)
        self.assertFalse(self.engine._workers[tid].is_alive())
        return self.engine.get(tid)

    def command(self, action, **kwargs):
        return dispatch(dict(action=action, **kwargs), self.engine)

    def start(self):
        tid = self.command("start",task="Migliora il notch")["id"]
        self.assertEqual(self.advance(tid)["status"], "approval")
        self.model["jarvis"].assert_not_called()
        with self.assertRaises(ValueError):
            self.command("authorize",id=tid,approval="yes")
        data = self.command("list")["tasks"][0]
        self.command("authorize",id=tid,approval=data["approval"])
        return tid

    def review(self):
        tid = self.start()
        row = self.advance(tid)
        self.assertEqual(row["status"],"review",row["error"])
        self.assertTrue(row["tests"])
        for call in self.model["jarvis"].call_args_list:
            self.assertNotIn("CANARY",call.args[1])
            self.assertIn("Preserva le UI", call.args[1])
        self.assertEqual((self.root/"main.py").read_bytes(),b"value = 1\r\n")
        self.assertFalse((self.root/"docs/example.md").exists())
        self.engine = self.new_engine()
        return tid

    def test_git_isolation_and_phone_review(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
        data = self.command("preview",id=tid)
        self.assertIn("+value = 2", data["diff"])
        work = release.home(self.root) / "builds" / tid
        self.assertEqual(build.git(work, "branch","--show-current"), "jarvis/"+tid)
        self.assertFalse((work/"config").exists())
        self.assertTrue(work.with_suffix(".bundle").exists())
        with self.assertRaises(ValueError):
            self.command("install",id=tid,reviewed="yes")
        self.command("install",id=tid,reviewed=data["reviewed"])
        self.assertEqual((self.root/"main.py").read_bytes(),b"value = 2\r\n")
        self.engine.startup_check(Mock(list_for_ui=Mock(return_value=[])))
        self.assertEqual(self.engine.get(tid)["health"],"ready")
        self.command("rollback",id=tid,version=self.engine.get(tid)["version"])
        self.assertEqual((self.root/"main.py").read_bytes(),b"value = 1\r\n")
        self.assertFalse((self.root/"docs/example.md").exists())

    @unittest.skipUnless(os.getenv("JARVIS_TEST_DOCKER")=="1","integration requires a local Docker image")
    def test_real_docker_repair_then_standalone_rollback(self):
        self.answers(PLAN,dict(ANSWER,edits=[dict(ANSWER["edits"][0],after="value = 3"),*ANSWER["edits"][1:]]),ANSWER)
        tid = self.review()
        self.assertIn("AssertionError",self.engine.get(tid)["test_error"])
        self.engine.decide(tid,True,self.engine.preview(tid))
        base = release.home(self.root)
        subprocess.run([sys.executable,"-I",str(base/"recovery.py"),"rollback",tid],cwd=base,check=True)
        self.assertFalse((self.root/"tests/test_example.py").exists())
        self.assertEqual((self.root/"main.py").read_bytes(),b"value = 1\r\n")

    def test_invalid_change_never_applied(self):
        for name in ("../main.py","core/security_center.py","gui/activity.py","core/development/release.py",
                     "plugins/openskydive.py","config/api_keys.json","core/confirm.py","C:/main.py",
                     "core/tasks/orchestrator.py","docs/../../file.md","AGENTS.md","dashboard/server.py"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.target(self.root,name)

    def test_cloud_package_is_retested_on_pc_with_new_approval(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]) as verify:
            tid = self.review()
            packet = dispatch(dict(action="export",id=tid,reviewed=self.engine.get(tid)["reviewed"]),
                              self.engine,service=True)
            with self.assertRaises(ValueError):
                dispatch(dict(action="install",id=tid,reviewed=packet["reviewed"]),self.engine,service=True)
            new = self.engine.receive(packet)
            self.assertEqual(new,self.engine.receive(packet))
            task = self.advance(new)
            self.assertEqual(task["status"], "review",task["error"])
            self.assertEqual(verify.call_count,2)
            self.assertEqual((self.root/"main.py").read_bytes(),b"value = 1\r\n")
            self.assertNotEqual(tid,new)

    def test_tampering_and_concurrent_edit_fail_closed(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
        shown = self.engine.preview(tid)
        p = self.engine._proposal(tid)
        original = p.read_bytes()
        release.save(p,dict(shown,diff="inventato"))
        self.assertIsNone(self.engine.preview(tid))
        p.write_bytes(original)
        (self.root/"main.py").write_text("other = True")
        with self.assertRaises(ValueError):
            self.engine.decide(tid,True,shown)
        self.assertFalse((self.root/"docs/example.md").exists())
        self.assertEqual((self.root/"main.py").read_text(),"other = True")

    def test_repair_is_bounded_and_cancel_stops_before_writing(self):
        self.answers(PLAN, ANSWER, ANSWER)
        with patch.object(sandbox,"verify",side_effect=ValueError("test failed")) as verify:
            tid = self.start()
            self.assertEqual(self.advance(tid)["status"],"failed")
            self.assertEqual(verify.call_count,2)
            self.assertIsNone(self.engine.preview(tid))
        tid = self.command("start",task="Aggiungi plugin")["id"]
        self.command("cancel",id=tid)
        self.assertEqual(self.engine.get(tid)["status"],"cancelled")

    def test_partial_install_rolls_back(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
        shown = self.engine.preview(tid)
        original_write = release.write
        def fail(path,data):
            if path==self.root/"docs/example.md":
                raise OSError("disk")
            return original_write(path,data)
        with patch.object(release,"write",side_effect=fail), self.assertRaises(OSError):
            release.install(release.home(self.root),self.root,tid,shown,release.fingerprint(shown))
        self.assertEqual((self.root/"main.py").read_bytes(),b"value = 1\r\n")
        self.assertEqual(release.versions(release.home(self.root))[0]["status"],"restored")

    def test_external_installer_rebuilds_diff_even_with_a_matching_fingerprint(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
        shown = dict(self.engine.preview(tid), diff="Nessuna modifica")
        with self.assertRaisesRegex(ValueError, "confronto"):
            build.control(self.root, "install", tid, shown, release.fingerprint(shown))
        self.assertEqual((self.root / "main.py").read_bytes(), b"value = 1\r\n")

    @unittest.skipUnless(os.getenv("JARVIS_TEST_CODEX") == "1" and os.getenv("JARVIS_TEST_DOCKER") == "1",
                         "requires explicit access to Codex CLI and local Docker")
    def test_official_cli_builds_offline_plugin_on_synthetic_sources(self):
        # No user files or real plugin code go to the provider.
        (self.root / "plugins").mkdir()
        (self.root / "plugins/__init__.py").write_bytes(b"")
        (self.root / "core").mkdir()
        (self.root / "core/__init__.py").write_bytes(b"")
        (self.root / "core/plugin_loader.py").write_text(
            "from types import SimpleNamespace\n"
            "def _validate(mod, path):\n"
            "    assert callable(mod.run) and mod.PLUGIN['name'] == 'doppio'\n"
            "    return SimpleNamespace(valid=True)\n", encoding="utf-8")
        task = {"id":"t0123456789", "coding":{"adapter":"codex","model":"predefinito CLI"},
                "task":"Crea plugins/doppio.py, plugin offline con PLUGIN name doppio e description. "
                       "run(parameters) restituisce il doppio dell'intero parameters['n']. "
                       "Aggiungi test unittest e docs/doppio.md. Non modificare altri file."}
        deadline = time.monotonic() + 210
        def remaining():
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Prova Codex scaduta.")
            return left
        proposal = build.prepare(self.root, task, print, remaining, lambda **kw: None)
        self.assertIn("Plugin validato · doppio", proposal["tests"])
        self.assertFalse((self.root / "plugins/doppio.py").exists())
        # Only the local, offline container sees the real plugin loader.
        files = index.scan(ROOT)
        updated = build.edits(ROOT, files, build.imported(files, proposal))
        checks = sandbox.verify({**files, **updated}, updated, remaining)
        self.assertIn("Plugin validato · doppio", checks)

    def test_audit_no_provider(self):
        tid = self.engine.start("Analizza il tuo codice e individua problemi", "auto")["id"]
        record = self.advance(tid)
        self.assertIn("file analizzati",record["result"])
        self.model["jarvis"].assert_not_called()
        self.assertTrue(index.sensitive('api_key = "privatecredential"'))

    def test_daily_diagnosis_is_persistent_bounded_and_opt_in(self):
        self.assertFalse(self.command("list")["schedule"]["daily"])
        when = self.command("audit_schedule", enabled=True)["next"]
        self.engine = self.new_engine()
        self.engine._clock = lambda: when + 12345
        self.engine._dispatch()
        t = self.engine.list()[0]
        self.engine._workers[t["id"]].join(12)
        self.engine._dispatch()
        self.assertEqual(len(self.engine.list()), 1)
        self.assertEqual(self.engine.get(t["id"])["status"], "done")
        self.assertEqual(t["agent"], "audit")
        self.model["jarvis"].assert_not_called()
        self.command("audit_schedule", enabled=False)
        self.engine._clock = lambda: when + 999999
        self.engine._dispatch()
        self.assertEqual(len(self.engine.list()), 1)

    def test_diagnostics_use_real_counts_and_comparable_samples(self):
        samples = [dict(agent="audit", status="done", sample=dict(rss_mb=mb, process_started=1))
                   for mb in (180, 90)]
        counts = dict(microphone=2, agenda_sync=3, audio_queue=9)
        with patch("core.diagnostics.incident_counts", return_value=counts):
            report = index.audit({}, {}, recent=samples, metrics=dict(process_started=1, rss_mb=200))
            self.assertIn("2 errori del microfono", report)
            self.assertIn("3 errori di sincronizzazione", report)
            self.assertIn("tre campioni", report)
            self.assertNotIn("tre campioni", index.audit({}, {}, recent=samples,
                             metrics=dict(process_started=2, rss_mb=200)))

    def test_dependency_map_tracks_both_directions(self):
        files = {"core/a.py": b"from . import b", "core/b.py": b"def run(): pass"}
        graph = index.outline(files)
        self.assertEqual(graph["core/a.py"]["dependencies"], ["core/b.py"])
        self.assertEqual(graph["core/b.py"]["used_by"], ["core/a.py"])

    def test_status_returns_the_review_without_installing(self):
        from actions.dev_agent import dev_agent
        from core.tasks import desktop
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
        with patch.object(desktop, "_engine", self.engine):
            result = dev_agent({"mode":"status"})
        self.assertIn("Nuovo valore", result)
        self.assertEqual(self.engine.get(tid)["status"], "review")
        self.assertTrue(self.engine.cancel(tid))
        self.assertFalse(self.engine._proposal(tid).exists())
        self.assertEqual((self.root/"main.py").read_bytes(), b"value = 1\r\n")

    def test_rollback_order_and_standalone_restore_after_restart(self):
        with patch.object(sandbox, "verify", return_value=["unittest"]):
            tid = self.review()
            self.engine.decide(tid, True, self.engine.preview(tid))
            self.model["jarvis"].reset_mock()
            self.answers(PLAN, dict(ANSWER, edits=[dict(path="docs/another.md", before="", after="hello")]))
            other = self.start()
            self.assertEqual(self.advance(other)["status"], "review")
            self.engine.decide(other, True, self.engine.preview(other))
        with self.assertRaisesRegex(ValueError, "recente"):
            self.engine.rollback(tid, self.engine.get(tid)["version"])
        build.control(self.root, "rollback", other)
        self.engine = self.new_engine()
        self.assertTrue(self.engine.get(other)["restored"])
        self.engine.rollback(tid, self.engine.get(tid)["version"])
        self.assertEqual((self.root/"main.py").read_bytes(), b"value = 1\r\n")

    def test_dashboard_authorization(self):
        from fastapi.testclient import TestClient
        from dashboard.server import DashboardServer
        srv=DashboardServer()
        client=TestClient(srv.app)
        self.assertEqual(client.post("/api/development",json={}).status_code,401)
        srv._tokens["test"]=time.time()
        with patch("core.tasks.desktop.ensure",return_value=self.engine):
            resp=client.post("/api/development",json={"action":"list"},headers={"Authorization":"Bearer test"})
            self.assertEqual(resp.json()["tasks"],[])
            self.assertEqual(client.get("/development.js").status_code,200)
            with self.assertRaises(ValueError):
                self.command("sky_start", task="Compila il modulo")

    def test_build_service_auth_and_isolation(self):
        from fastapi.testclient import TestClient
        from tools import development_service
        secret = "1" * 36
        with patch.dict(os.environ,DEV_SECRET=secret), \
                patch.object(development_service,"AgentOrchestrator",return_value=self.engine), \
                TestClient(development_service.app) as client:
            self.assertEqual(client.post("/development",json={}).status_code,401)
            auth={"Authorization":"Bearer "+secret}
            result = client.post("/development",json={"action":"list"},headers=auth)
            self.assertTrue(result.json()["service"])
            self.assertNotIn("sky",result.json())
            self.assertEqual(client.post("/development",json={"action":"sky_start"},headers=auth).status_code,400)


class RoutingTests(unittest.TestCase):
    def test_codex_from_desktop_without_vscode_path(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)), \
             patch.object(providers.shutil, "which", return_value=None), patch.object(sys, "platform", "win32"):
            cli = Path(tmp) / ".vscode/extensions/openai.chatgpt-1.0/bin/windows-x86_64/codex.exe"
            cli.parent.mkdir(parents=True)
            cli.touch()
            self.assertEqual(providers.codex_executable(), str(cli))

    def test_priorities(self):
        for text, tool in (("Metti in pausa Spotify","spotify_control"),("Apri Calcolatrice","open_app"),
                           ("Imposta una sveglia","reminder"),("Consulta un documento","file_processor"),
                           ("Analizza il tuo codice","background_tasks"),("Sviluppa un plugin","background_tasks"),
                           ("Migliora il tuo sistema vocale","background_tasks"),
                           ("Compila un modulo e clicca su avanti","openskydive")):
            self.assertEqual(route(text),tool,text)

    def test_launch_uses_openskydive_without_preparing_the_native_driver(self):
        task = "Compila il modulo e clicca sul pulsante"
        with patch("plugins._sky_native.prepare") as prepare, \
             patch.object(confirm, "pending_title", return_value=""), \
             patch.object(sky, "_check_settings", return_value="provider/model"), \
             patch.object(sky, "_launch", return_value="started") as launch:
            result = sky.run(dict(action="start",task=task,engine="openskydive"))
            self.assertEqual(result,"started")
            launch.assert_called_once_with(task,"act",None,"provider/model")
            prepare.assert_not_called()

    def test_cached_status_and_actual_resume_capabilities(self):
        with patch.dict(sky._state,active=True,task_id="one",phase="paused"), \
             patch.object(sky._watching,"is_set",return_value=True), \
             patch.object(sky,"_remote_call") as remote:
            self.assertIn("pausa",sky.run({"action":"status"}))
            self.assertIn("overlay",sky.run({"action":"resume"}))
            remote.assert_not_called()

    def test_repeated_steps_stop_the_matching_task(self):
        from unittest.mock import AsyncMock, MagicMock
        mock=AsyncMock(side_effect=[dict(task="j",phase="working"),
                                    dict(task="j",phase="working",steps=["Click"]*5),
                                    dict(task="j",phase="stopped")])
        pipes=MagicMock()
        pipes.__aenter__.return_value=(None,None)
        with patch.dict(sky._state,active=True,since=time.monotonic()), \
             patch.object(sky,"_call_tool",mock),patch.object(sky,"_server_parameters"), \
             patch.object(sky,"_watching",threading.Event()), \
             patch.object(sky,"_finished"), \
             patch("mcp.ClientSession"),patch("mcp.client.stdio.stdio_client",return_value=pipes):
            asyncio.run(sky._start_and_watch("Compila form",None))
            self.assertEqual([x.args[1] for x in mock.await_args_list],["run_task","task_status","stop"])
            self.assertIn("ripetuti",sky._state["failure"])

    def test_spotify_misroute_is_corrected(self):
        player=Mock()
        with patch.object(sky,"_server_parameters") as setup:
            sky.run({"action":"start","task":"Metti in pausa Spotify"},player)
            setup.assert_not_called()
            player.run_tool.assert_called_once_with("spotify_control",{"action":"pause"})

    def test_explicit_stop_does_not_consume_a_bare_speech_stop(self):
        with patch.dict(sky._state,active=True), patch.object(sky.threading,"Thread") as thread:
            self.assertFalse(sky.stop_command("Stop",None))
            self.assertTrue(sky.stop_command("Interrompi l’attività",None))
            thread.return_value.start.assert_called_once()
