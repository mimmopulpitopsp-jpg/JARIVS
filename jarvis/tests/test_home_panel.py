import json, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from tests.helpers import make_jarvis
from jarvis.plugin_base import PluginError
from jarvis.server import make_handler

S = lambda eid, st, **a: {"entity_id": eid, "state": st, "attributes": a}
STATES = [
    S("light.salotto", "on", friendly_name="Luce salotto", brightness=128), S("light.camera", "off", friendly_name="Luce camera"),
    S("climate.casa", "heat", friendly_name="Termostato", temperature=21, current_temperature=20, hvac_modes=["off", "heat", "cool"], min_temp=7, max_temp=30),
    S("cover.tapparella", "open", friendly_name="Tapparella", current_position=80), S("cover.garage", "closed", friendly_name="Garage", device_class="garage"),
    S("lock.porta", "locked", friendly_name="Porta"), S("switch.presa", "on", friendly_name="Presa TV"), S("scene.cinema", "scening", friendly_name="Cinema"),
    S("sensor.temp", "21.5", friendly_name="Temperatura", device_class="temperature", unit_of_measurement="C"),
    S("sensor.lavatrice", "450", friendly_name="Lavatrice", device_class="power", unit_of_measurement="W"),
]


class FakeHA(BaseHTTPRequestHandler):
    calls = []
    def log_message(self, *a): pass
    def _send(self, obj, code=200):
        d = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    def do_GET(self):
        if self.path == "/api/states": return self._send(STATES)
        for s in STATES:
            if self.path == f"/api/states/{s['entity_id']}": return self._send(s)
        self._send({}, 404)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); FakeHA.calls.append((self.path, json.loads(self.rfile.read(n) or b"{}"))); self._send([])


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ha = HTTPServer(("127.0.0.1", 0), FakeHA); threading.Thread(target=cls.ha.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.ha.shutdown()

    def setUp(self):
        FakeHA.calls.clear()
        self.j, _ = make_jarvis({"home_assistant": {"base_url": f"http://127.0.0.1:{self.ha.server_port}", "long_lived_token": "TOKEN-HA-123"}})
        self.j.manager.enable("smart_home"); self.sh = self.j.manager.plugins["smart_home"]
        self.call = lambda t, a=None, **k: self.j.manager.call("smart_home", t, a or {}, **k)


class Registry(Base):
    def test_names_rooms_and_find(self):
        self.sh.set_device("light.salotto", name="Lampada grande", room="Salotto")
        v = {d["entity_id"]: d for d in self.sh.devices_view()["devices"]}
        self.assertEqual((v["light.salotto"]["name"], v["light.salotto"]["room"], v["light.salotto"]["brightness_pct"]), ("Lampada grande", "Salotto", 50))
        self.assertIn("light.salotto", self.call("find_device", {"query": "lampada salotto"})); self.assertIn("Lampada grande [Salotto]", self.call("list_devices", {"domain": "light"}))
        self.assertTrue(v["lock.porta"]["secure"] and v["cover.garage"]["secure"] and not v["cover.tapparella"]["secure"])

    def test_disabled_device_is_blocked_and_hidden(self):
        self.sh.set_device("light.camera", enabled=False)
        self.assertNotIn("light.camera", self.call("list_devices", {})); self.assertNotIn("light.camera", self.call("find_device", {"query": "camera"}))
        with self.assertRaises(PluginError): self.call("control_light", {"entity_id": "light.camera", "on": True}, origin="dashboard")
        self.assertEqual(FakeHA.calls, [])

    def test_strict_mode_only_enabled(self):
        self.sh.set_strict(True)
        with self.assertRaises(PluginError): self.call("control_light", {"entity_id": "light.salotto", "on": False})
        self.sh.set_device("light.salotto", enabled=True); self.call("control_light", {"entity_id": "light.salotto", "on": False})
        self.assertEqual(len(FakeHA.calls), 1)

    def test_confirm_flag_applies_to_ai_not_to_user_clicks(self):
        self.sh.set_device("light.camera", confirm=True)
        r = self.call("control_light", {"entity_id": "light.camera", "on": True}, origin="ai"); self.assertEqual(r["status"], "confirmation_required"); self.assertEqual(FakeHA.calls, [])
        self.call("control_light", {"entity_id": "light.camera", "on": True}, origin="dashboard"); self.assertEqual(len(FakeHA.calls), 1)       # click dell'utente: eseguito
        self.call("control_light", {"entity_id": "light.salotto", "on": False}, origin="ai"); self.assertEqual(len(FakeHA.calls), 2)             # non marcato: eseguito

    def test_plan_action_mapping(self):
        pa = self.sh.plan_action
        self.assertEqual(pa("light.salotto", "brightness", 30), ("control_light", {"entity_id": "light.salotto", "on": True, "brightness_pct": 30}))
        self.assertEqual(pa("climate.casa", "temperature", 22.5)[1]["temperature"], 22.5)
        self.assertEqual(pa("cover.tapparella", "position", 40)[0], "control_cover")
        t, a = pa("cover.garage", "open"); self.assertEqual((t, a["service"]), ("call_service", "open_cover"))        # garage: sempre conferma
        self.assertEqual(pa("lock.porta", "unlock")[0], "call_service")
        for bad in [("light.salotto", "explode"), ("sensor.temp", "on"), ("cover.garage", "position"), ("light.x; y", "on")]:
            with self.assertRaises(PluginError): pa(*bad)

    def test_scene_snapshot_excludes_accesses_and_sensors(self):
        steps, skipped = self.sh.build_scene_steps(["light.salotto", "light.camera", "climate.casa", "cover.tapparella", "switch.presa", "scene.cinema", "lock.porta", "cover.garage", "sensor.temp"])
        tools = [s["tool"].split(".")[1] for s in steps]
        self.assertEqual(tools, ["control_light", "control_light", "set_climate", "control_cover", "control_switch", "activate_scene"])
        self.assertEqual(steps[0]["args"]["brightness_pct"], 50); self.assertEqual(steps[1]["args"]["on"], False)
        self.assertEqual(set(skipped), {"lock.porta", "cover.garage", "sensor.temp"})


class Http(Base):
    def setUp(self):
        super().setUp(); self.srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.j, "tok")); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
    def tearDown(self): self.srv.shutdown()

    def req(self, method, path, body=None, auth=True):
        r = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                   headers={"Authorization": "Bearer tok"} if auth else {})
        try:
            with urllib.request.urlopen(r, timeout=10) as x: return x.status, json.loads(x.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

    def test_auth_required(self):
        self.assertEqual(self.req("GET", "/api/home/devices", auth=False)[0], 401)

    def test_devices_config_and_click_control(self):
        st, d = self.req("GET", "/api/home/devices"); self.assertEqual(st, 200); self.assertEqual(len(d["devices"]), len(STATES))
        self.assertEqual(self.req("POST", "/api/home/devices/light.salotto/config", {"name": "Lampada", "room": "Salotto", "enabled": True, "confirm": False})[0], 200)
        self.assertEqual(self.req("GET", "/api/home/devices")[1]["devices"][0]["room"], "Salotto")
        st, _ = self.req("POST", "/api/home/control", {"entity_id": "light.salotto", "action": "brightness", "value": 70}); self.assertEqual(st, 200)
        self.assertEqual(FakeHA.calls[-1], ("/api/services/light/turn_on", {"entity_id": "light.salotto", "brightness_pct": 70}))
        self.assertEqual(self.req("POST", "/api/home/devices/light.x;y/config", {"name": "a"})[0], 400)

    def test_lock_click_goes_through_confirmation(self):
        st, r = self.req("POST", "/api/home/control", {"entity_id": "lock.porta", "action": "unlock"})
        self.assertEqual((st, r["status"]), (200, "confirmation_required")); self.assertEqual(FakeHA.calls, [])                 # la porta NON si apre col solo click
        pend = self.req("GET", "/api/pending")[1]; self.assertEqual(pend[0]["tool"], "call_service")
        self.req("POST", f"/api/pending/{r['id']}/approve", {}); self.assertEqual(FakeHA.calls[-1][0], "/api/services/lock/unlock")

    def test_disabled_device_rejected_from_panel(self):
        self.req("POST", "/api/home/devices/light.camera/config", {"enabled": False})
        self.assertEqual(self.req("POST", "/api/home/control", {"entity_id": "light.camera", "action": "on"})[0], 400); self.assertEqual(FakeHA.calls, [])

    def test_energy(self):
        st, e = self.req("GET", "/api/home/energy"); self.assertEqual(e["power"][0], {"name": "Lavatrice", "watts": 450.0})

    def test_scene_create_run_delete(self):
        st, r = self.req("POST", "/api/home/scenes", {"label": "Cinema Sera!", "entity_ids": ["light.salotto", "light.camera", "lock.porta"]})
        self.assertEqual((st, r["name"], r["steps"], r["skipped"]), (200, "casa_cinema_sera", 2, ["lock.porta"]))
        self.assertEqual([s["label"] if "label" in s else s["name"] for s in self.req("GET", "/api/home/scenes")[1]], ["casa_cinema_sera"])
        st, run = self.req("POST", "/api/workflows/casa_cinema_sera/run", {})
        for _ in range(50):
            time.sleep(0.1); runs = self.req("GET", "/api/runs")[1]
            if runs and runs[0]["status"] != "running": break
        self.assertEqual(runs[0]["status"], "completed"); self.assertEqual(len(FakeHA.calls), 2)
        self.assertEqual(self.req("DELETE", "/api/home/scenes/casa_cinema_sera")[0], 200); self.assertEqual(self.req("GET", "/api/home/scenes")[1], [])

    def test_scene_validation_and_traversal(self):
        self.assertEqual(self.req("POST", "/api/home/scenes", {"label": "", "entity_ids": ["light.salotto"]})[0], 400)
        self.assertEqual(self.req("POST", "/api/home/scenes", {"label": "x", "entity_ids": ["lock.porta"]})[0], 400)
        st, r = self.req("POST", "/api/home/scenes", {"label": "../../etc/passwd", "entity_ids": ["light.salotto"]}); self.assertEqual(r["name"], "casa_etc_passwd")
        self.assertEqual(self.req("DELETE", "/api/home/scenes/organizza_domani")[0], 400)                      # solo gli scenari Casa
        self.assertEqual(self.req("DELETE", "/api/home/scenes/casa_..%2F..%2Fx")[0], 400)

    def test_plugin_off_gives_clear_message(self):
        self.j.manager.disable("smart_home"); st, r = self.req("GET", "/api/home/devices"); self.assertEqual(st, 400); self.assertIn("non attivo", r["error"])

    def test_workflow_name_validation(self):
        with self.assertRaises(ValueError): self.j.autopilot.save_workflow({"name": "../x", "steps": [{"tool": "a.b"}]})


if __name__ == "__main__":
    unittest.main()
