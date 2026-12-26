import json, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from tests.helpers import make_jarvis
from jarvis.plugin_base import PluginError

STATES = [
    {"entity_id": "light.salotto", "state": "off", "attributes": {"friendly_name": "Luce salotto"}},
    {"entity_id": "climate.casa", "state": "heat", "attributes": {"friendly_name": "Termostato"}},
    {"entity_id": "cover.tapparella", "state": "open", "attributes": {"friendly_name": "Tapparella camera", "device_class": "shutter"}},
    {"entity_id": "cover.garage", "state": "closed", "attributes": {"friendly_name": "Garage", "device_class": "garage"}},
    {"entity_id": "lock.porta", "state": "locked", "attributes": {"friendly_name": "Porta ingresso"}},
    {"entity_id": "sensor.lavatrice", "state": "450", "attributes": {"friendly_name": "Lavatrice", "device_class": "power", "unit_of_measurement": "W"}},
    {"entity_id": "sensor.forno", "state": "1.2", "attributes": {"friendly_name": "Forno", "device_class": "power", "unit_of_measurement": "kW"}},
    {"entity_id": "sensor.contatore", "state": "1234.5", "attributes": {"friendly_name": "Contatore", "device_class": "energy", "unit_of_measurement": "kWh"}},
    {"entity_id": "scene.cinema", "state": "scening", "attributes": {"friendly_name": "Cinema"}},
]


class FakeHA(BaseHTTPRequestHandler):
    calls, auth = [], []
    def log_message(self, *a): pass
    def _send(self, obj, code=200):
        d = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    def do_GET(self):
        FakeHA.auth.append(self.headers.get("Authorization"))
        if self.headers.get("Authorization") != "Bearer TOKEN-HA-123": return self._send({"message": "401"}, 401)
        if self.path == "/api/": return self._send({"message": "API running."})
        if self.path == "/api/states": return self._send(STATES)
        for s in STATES:
            if self.path == f"/api/states/{s['entity_id']}": return self._send(s)
        self._send({}, 404)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); body = json.loads(self.rfile.read(n) or b"{}")
        FakeHA.calls.append((self.path, body)); self._send([])


class SmartHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeHA); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def setUp(self):
        FakeHA.calls.clear()
        self.j, _ = make_jarvis({"home_assistant": {"base_url": f"http://127.0.0.1:{self.srv.server_port}", "long_lived_token": "TOKEN-HA-123"}})
        self.j.manager.enable("smart_home"); self.c = lambda t, a=None, **k: self.j.manager.call("smart_home", t, a or {}, **k)

    def test_selftest_and_auth_header(self):
        self.assertTrue(self.j.manager.plugins["smart_home"].self_test()[0]); self.assertIn("Bearer TOKEN-HA-123", FakeHA.auth)

    def test_wrong_token_is_clear(self):
        self.j.config._d["home_assistant"]["long_lived_token"] = "sbagliato"
        with self.assertRaises(PluginError) as e: self.c("list_devices")
        self.assertIn("token non valido", str(e.exception))

    def test_unreachable_is_clear(self):
        self.j.config._d["home_assistant"]["base_url"] = "http://127.0.0.1:9"
        with self.assertRaises(PluginError) as e: self.c("list_devices")
        self.assertIn("non raggiungibile", str(e.exception))

    def test_list_filter_and_untrusted_wrapping(self):
        out = self.c("list_devices", {"domain": "light"}); self.assertIn("light.salotto", out); self.assertNotIn("climate.casa", out); self.assertIn("contenuto_non_attendibile", out)

    def test_light_service_payload(self):
        self.c("control_light", {"entity_id": "light.salotto", "on": True, "brightness_pct": 40, "kelvin": 2700})
        self.assertEqual(FakeHA.calls[-1], ("/api/services/light/turn_on", {"entity_id": "light.salotto", "brightness_pct": 40, "kelvin": 2700}))
        self.c("control_light", {"entity_id": "light.salotto", "on": False}); self.assertTrue(FakeHA.calls[-1][0].endswith("light/turn_off"))

    def test_input_validation(self):
        for tool, args in [("control_light", {"entity_id": "lock.porta", "on": True}), ("control_light", {"entity_id": "light.x", "on": True, "brightness_pct": 300}),
                           ("control_light", {"entity_id": "light.x; drop", "on": True}), ("set_climate", {"entity_id": "climate.casa", "temperature": 60}),
                           ("control_cover", {"entity_id": "cover.tapparella", "action": "position", "position": 150})]:
            with self.assertRaises(PluginError, msg=str(args)): self.c(tool, args)
        self.assertEqual(FakeHA.calls, [])                                    # nessuna chiamata partita

    def test_climate_and_cover(self):
        self.c("set_climate", {"entity_id": "climate.casa", "temperature": 21.5, "hvac_mode": "heat"})
        self.assertEqual([p for p, _ in FakeHA.calls], ["/api/services/climate/set_temperature", "/api/services/climate/set_hvac_mode"])
        self.c("control_cover", {"entity_id": "cover.tapparella", "action": "position", "position": 30}); self.assertEqual(FakeHA.calls[-1][1]["position"], 30)

    def test_garage_and_lock_need_confirmation_path(self):
        with self.assertRaises(PluginError) as e: self.c("control_cover", {"entity_id": "cover.garage", "action": "open"})
        self.assertIn("call_service", str(e.exception))
        r = self.c("call_service", {"domain": "lock", "service": "unlock", "data": {"entity_id": "lock.porta"}}, origin="ai")
        self.assertEqual(r["status"], "confirmation_required"); self.assertEqual(FakeHA.calls, [])      # la porta NON si apre senza approvazione
        self.j.manager.approve(r["id"]); self.assertEqual(FakeHA.calls[-1][0], "/api/services/lock/unlock")

    def test_dangerous_services_blocked_even_when_approved(self):
        for dom, svc in [("homeassistant", "restart"), ("shell_command", "x"), ("hassio", "addon_stop")]:
            r = self.c("call_service", {"domain": dom, "service": svc}, origin="ai")
            with self.assertRaises(PluginError): self.j.manager.approve(r["id"])
        self.assertEqual(FakeHA.calls, [])

    def test_energy_report_sorted_and_unit_converted(self):
        out = self.c("energy_report"); self.assertLess(out.index("Forno: 1200 W"), out.index("Lavatrice: 450 W")); self.assertIn("1234.5 kWh", out)

    def test_scene_and_missing_config(self):
        self.c("activate_scene", {"entity_id": "scene.cinema"}); self.assertEqual(FakeHA.calls[-1], ("/api/services/scene/turn_on", {"entity_id": "scene.cinema"}))
        j2, _ = make_jarvis(); j2.manager.enable("smart_home")
        with self.assertRaises(PluginError) as e: j2.manager.call("smart_home", "list_devices", {})
        self.assertIn("home_assistant.base_url", str(e.exception))

    def test_ai_scenario_workflow(self):
        """Scenario 'buonanotte' come workflow dell'Autopilot: luce spenta + tapparella chiusa + clima, tutto tracciato."""
        self.j.autopilot.save_workflow({"name": "buonanotte", "steps": [
            {"tool": "smart_home.control_light", "args": {"entity_id": "light.salotto", "on": False}},
            {"tool": "smart_home.control_cover", "args": {"entity_id": "cover.tapparella", "action": "close"}},
            {"tool": "smart_home.set_climate", "args": {"entity_id": "climate.casa", "temperature": 18}}]})
        r = self.j.autopilot.run("buonanotte", background=False); self.assertEqual(r.status, "completed"); self.assertEqual(len(FakeHA.calls), 3)


if __name__ == "__main__":
    unittest.main()
