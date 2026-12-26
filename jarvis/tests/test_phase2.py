import json, time, unittest
from pathlib import Path
from tests.helpers import make_jarvis, FakeLLM
from jarvis.plugin_base import PluginError
from jarvis.voice_loop import VoiceLoop

TXT = lambda t: {"content": [{"type": "text", "text": t}]}


class Vision(unittest.TestCase):
    def test_image_block_sent_and_sandboxed(self):
        llm = FakeLLM([TXT("un gatto")]); j, tmp = make_jarvis(llm=llm); j.manager.enable("computer_control"); j.manager.enable("vision")
        img = Path(tmp, "a.png"); img.write_bytes(b"\x89PNG fake")
        out = j.manager.call("vision", "analyze_image", {"path": str(img), "question": "cosa vedi?"})
        self.assertIn("un gatto", out)
        blocks = llm.calls[0][1][0]["content"]; self.assertEqual(blocks[0]["type"], "image"); self.assertEqual(blocks[0]["source"]["media_type"], "image/png")
        with self.assertRaises(PluginError): j.manager.call("vision", "analyze_image", {"path": "/etc/hosts"})
        Path(tmp, "x.txt").write_text("x")
        with self.assertRaises(PluginError): j.manager.call("vision", "analyze_image", {"path": f"{tmp}/x.txt"})

    def test_screen_analysis_needs_confirmation(self):
        j, _ = make_jarvis(llm=FakeLLM([])); j.manager.enable("computer_control"); j.manager.enable("vision")
        self.assertEqual(j.manager.call("vision", "analyze_screen", {}, origin="ai")["status"], "confirmation_required")


class Code(unittest.TestCase):
    def setUp(self):
        self.llm = FakeLLM([]); cfg = {}
        self.j, self.tmp = make_jarvis(cfg, llm=self.llm)
        self.j.config._d["code_assistant"] = {"project_roots": [self.tmp], "test_commands": ["python -m unittest discover"]}
        self.j.manager.enable("code_assistant")
        Path(self.tmp, "app.py").write_text("def somma(a, b):\n    return a - b\n")
        Path(self.tmp, "test_app.py").write_text("import unittest\nfrom app import somma\nclass T(unittest.TestCase):\n    def test(self): self.assertEqual(somma(1,2),3)\n")

    def test_search_tree_read_are_wrapped(self):
        c = self.j.manager.call
        self.assertIn("app.py", c("code_assistant", "list_tree", {"path": self.tmp}))
        self.assertIn("return a - b", c("code_assistant", "search_code", {"path": self.tmp, "pattern": r"return"}))
        self.assertIn("contenuto_non_attendibile", c("code_assistant", "read_code", {"path": f"{self.tmp}/app.py"}))

    def test_propose_patch_never_applies(self):
        self.llm.script.append(TXT("def somma(a, b):\n    return a + b"))
        r = self.j.manager.call("code_assistant", "propose_patch", {"path": f"{self.tmp}/app.py", "instruction": "correggi"})
        self.assertFalse(r["applicata"]); self.assertIn("+    return a + b", r["diff"])
        self.assertIn("a - b", Path(self.tmp, "app.py").read_text())          # file originale intatto
        self.assertTrue(Path(r["proposal"]).exists())

    def test_outside_roots_and_tests_allowlist(self):
        with self.assertRaises(PluginError): self.j.manager.call("code_assistant", "read_code", {"path": "/etc/passwd"})
        r = self.j.manager.call("code_assistant", "run_tests", {"path": self.tmp, "command": "rm -rf /"}, origin="ai")
        with self.assertRaises(PluginError): self.j.manager.approve(r["id"])

    def test_run_tests_after_approval_reports_failure(self):
        r = self.j.manager.call("code_assistant", "run_tests", {"path": self.tmp, "command": "python -m unittest discover"}, origin="ai")
        self.assertEqual(r["status"], "confirmation_required")
        out = self.j.manager.approve(r["id"]); self.assertNotEqual(out["returncode"], 0)    # il bug a-b fa fallire il test


class Agents(unittest.TestCase):
    def test_agent_cannot_use_foreign_plugin(self):
        llm = FakeLLM([{"content": [{"type": "tool_use", "id": "1", "name": "tasks__add_task", "input": {"title": "hack"}}]}, TXT("fatto")])
        j, _ = make_jarvis(llm=llm); j.manager.enable("tasks"); j.manager.enable("multi_agent")
        j.manager.call("multi_agent", "delegate", {"role": "ricercatore", "task": "x"})
        self.assertEqual(j.manager.call("tasks", "list_tasks", {}), [])
        results = [b["content"] for m in llm.calls[1][1] if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
        self.assertTrue(results and "non consentito" in results[0], results)
        self.assertEqual([t["name"] for t in llm.calls[0][2]], [])       # nessun tool dei plugin del ruolo e' attivo -> lista vuota

    def test_team_run_parallel_and_synthesis(self):
        class Echo:
            def complete(self, system, messages, tools):
                role = system.split("RUOLO:")[1][:12].strip() if "RUOLO:" in system else "SINTESI"
                return TXT(f"<{role}>")
        j, _ = make_jarvis(llm=Echo()); j.manager.enable("multi_agent")
        r = j.manager.call("multi_agent", "team_run", {"goal": "obiettivo", "roles": ["ricercatore", "revisore"]})
        self.assertEqual(set(r["contributi"]), {"ricercatore", "revisore"}); self.assertEqual(r["sintesi"], "<SINTESI>")
        with self.assertRaises(PluginError): j.manager.call("multi_agent", "team_run", {"goal": "x", "roles": ["hacker"]})


class Meetings(unittest.TestCase):
    def test_minutes_and_tasks(self):
        verbale = {"riassunto": "ok", "decisioni": ["a"], "azioni": [{"titolo": "Inviare offerta", "responsabile": "Luca", "scadenza": "2026-12-22"}]}
        j, _ = make_jarvis(llm=FakeLLM([TXT("Ecco: " + json.dumps(verbale))])); j.manager.enable("tasks"); j.manager.enable("meetings")
        mid = j.manager.call("meetings", "create_meeting", {"title": "Kickoff"})["id"]
        j.manager.call("meetings", "add_transcript", {"id": mid, "text": "Luca invia l'offerta entro il 22"})
        r = j.manager.call("meetings", "summarize_meeting", {"id": mid, "create_tasks": True})
        self.assertEqual(r["verbale"]["decisioni"], ["a"])
        t = j.manager.call("tasks", "list_tasks", {})[0]; self.assertIn("Inviare offerta", t["title"]); self.assertEqual(t["due"], "2026-12-22 18:00")

    def test_empty_meeting_rejected(self):
        j, _ = make_jarvis(llm=FakeLLM([])); j.manager.enable("tasks"); j.manager.enable("meetings")
        mid = j.manager.call("meetings", "create_meeting", {"title": "x"})["id"]
        with self.assertRaises(PluginError): j.manager.call("meetings", "summarize_meeting", {"id": mid})


class Social(unittest.TestCase):
    def test_publish_confirmation_and_two_step_api(self):
        cfg = {"instagram": {"access_token": "TOK-123456", "ig_user_id": "999"}}; j, _ = make_jarvis(cfg); j.manager.enable("social_media")
        r = j.manager.call("social_media", "publish_photo", {"image_url": "https://x.it/a.jpg", "caption": "ciao"}, origin="ai")
        self.assertEqual(r["status"], "confirmation_required")
        p = j.manager.plugins["social_media"]; g = type(p).publish_photo.__globals__; orig, calls = g["request"], []
        g["request"] = lambda m, u, **k: (calls.append(u), {"id": "42"})[1]
        try: out = j.manager.approve(r["id"])
        finally: g["request"] = orig
        self.assertEqual(out["media_id"], "42"); self.assertTrue(calls[0].endswith("/999/media") and calls[1].endswith("/999/media_publish"))

    def test_http_url_rejected(self):
        j, _ = make_jarvis({"instagram": {"access_token": "TOK-123456", "ig_user_id": "9"}}); j.manager.enable("social_media")
        r = j.manager.call("social_media", "publish_photo", {"image_url": "http://x.it/a.jpg", "caption": "c"}, origin="ai")
        with self.assertRaises(PluginError): j.manager.approve(r["id"])


class Browser(unittest.TestCase):
    def test_domain_allowlist(self):
        j, _ = make_jarvis({"browser_automation": {"allowed_domains": ["wikipedia.org"]}}); p = j.manager.plugins["browser_automation"]
        p._check("https://it.wikipedia.org/wiki/X")
        for bad in ("https://evil.com", "https://wikipedia.org.evil.com", "file:///etc/passwd"):
            with self.assertRaises(PluginError): p._check(bad)
        j2, _ = make_jarvis(); 
        with self.assertRaises(PluginError): j2.manager.plugins["browser_automation"]._check("https://google.com")   # default: tutto bloccato


class Reminders(unittest.TestCase):
    def test_tick_notifies_once_and_publishes(self):
        j, _ = make_jarvis(); j.manager.enable("tasks"); j.manager.enable("notifications"); seen = []
        j.manager.subscribe("task.due", seen.append)
        j.manager.call("tasks", "add_task", {"title": "Telefonare", "due": "2020-01-01 09:00"})
        tk = j.manager.plugins["tasks"]; self.assertEqual(len(tk.tick()), 1); self.assertEqual(tk.tick(), [])
        self.assertEqual(len(seen), 1)
        self.assertEqual(j.manager.call("notifications", "list_notifications", {})[0]["title"], "Promemoria")

    def test_context_snapshot_is_read_only(self):
        j, _ = make_jarvis(); [j.manager.enable(n) for n in ("tasks", "notifications", "context_awareness")]
        j.manager.call("tasks", "add_task", {"title": "x", "due": "2020-01-01 09:00"})
        j.manager.call("context_awareness", "snapshot", {})
        self.assertEqual(len(j.manager.plugins["tasks"].tick()), 1)      # lo snapshot non ha "consumato" il promemoria


class VoiceLoopTests(unittest.TestCase):
    def _loop(self, phrases, speaking_script=None):
        said, stops, it, asked = [], [], iter(phrases), []
        sp = iter(speaking_script or [])
        loop = VoiceLoop(lambda t: next(it, None), lambda t: said.append(t), lambda: stops.append(1), lambda: next(sp, False),
                         lambda c: (asked.append(c), f"risposta a {c}")[1])
        return loop, said, stops, asked

    def test_ignores_without_wake_word(self):
        loop, said, _, asked = self._loop(["che bel tempo"]); self.assertEqual(loop.step(), "ignored"); self.assertEqual(asked, [])

    def test_wake_word_with_command_then_followup_without_wake(self):
        loop, said, _, asked = self._loop(["Jarvis, che ore sono", "e domani?"])
        self.assertEqual(loop.step(), "replied"); self.assertEqual(loop.step(), "replied")
        self.assertEqual(asked, ["che ore sono", "e domani?"])

    def test_wake_only_prompts_then_listens(self):
        loop, said, _, asked = self._loop(["jarvis", "apri le note"])
        self.assertEqual(loop.step(), "woke"); self.assertEqual(said, ["Dimmi."]); loop.step(); self.assertEqual(asked, ["apri le note"])

    def test_barge_in_stops_speaking(self):
        loop, said, stops, _ = self._loop(["jarvis fammi un riassunto", "basta"], speaking_script=[True, True, False])
        loop.step(); self.assertEqual(len(stops), 1)

    def test_goodbye_returns_to_wake_mode(self):
        loop, _, _, asked = self._loop(["jarvis ciao", "arrivederci", "parole a caso"])
        loop.step(); self.assertEqual(loop.step(), "sleep"); self.assertEqual(loop.step(), "ignored")


class Docx(unittest.TestCase):
    def test_create_and_read_back(self):
        j, tmp = make_jarvis(); j.manager.enable("computer_control"); j.manager.enable("documents")
        r = j.manager.call("documents", "create_docx", {"path": f"{tmp}/r.docx", "title": "Report", "content": "# Intro\nTesto uno\nTesto due"}, origin="ai")
        self.assertEqual(r["status"], "confirmation_required"); j.manager.approve(r["id"])
        txt = j.manager.call("documents", "read_document", {"path": f"{tmp}/r.docx"}); self.assertIn("Testo due", txt)
        r = j.manager.call("documents", "create_docx", {"path": "/tmp/fuori/r.docx", "title": "x", "content": "y"}, origin="ai")
        with self.assertRaises(PluginError): j.manager.approve(r["id"])


class AllPlugins(unittest.TestCase):
    def test_all_load_and_have_docs_and_permissions(self):
        j, _ = make_jarvis(); self.assertEqual(j.manager.errors, {})
        self.assertEqual(len(j.manager.plugins), 24, sorted(j.manager.plugins))
        for n, p in j.manager.plugins.items():
            self.assertTrue(p.description, n); self.assertTrue(p.tools(), n)
            for t in p.tools():
                if t.permission: self.assertIn(t.permission, p.permissions, f"{n}.{t.name}")


if __name__ == "__main__":
    unittest.main()
