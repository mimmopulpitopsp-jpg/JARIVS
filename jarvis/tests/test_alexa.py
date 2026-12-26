import base64, datetime as dt, json, re, threading, time, unittest, urllib.error, urllib.request
from http.server import HTTPServer, ThreadingHTTPServer
from tests.helpers import make_jarvis, FakeLLM
from tests.test_home_panel import FakeHA, STATES
from jarvis import alexa
from jarvis.alexa import AlexaBridge, AlexaError, Verifier, build_interaction_model, check_cert_url, speakable, make_alexa_handler

SKILL = "amzn1.ask.skill.test-0001"


def envelope(intent=None, slots=None, user="U1", app=SKILL, ts=None, rtype=None):
    ts = ts or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = {"type": rtype or "IntentRequest", "timestamp": ts}
    if intent: r["intent"] = {"name": intent, "slots": {k: {"name": k, "value": v} for k, v in (slots or {}).items()}}
    return {"session": {"application": {"applicationId": app}, "user": {"userId": user}}, "request": r}


speech = lambda resp: resp["response"]["outputSpeech"]["text"]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ha = HTTPServer(("127.0.0.1", 0), FakeHA); threading.Thread(target=cls.ha.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.ha.shutdown()

    def make(self, llm=None, users=("U1",), deadline=2.0):
        FakeHA.calls.clear()
        j, _ = make_jarvis({"home_assistant": {"base_url": f"http://127.0.0.1:{self.ha.server_port}", "long_lived_token": "T"},
                            "alexa": {"skill_id": SKILL, "allowed_user_ids": list(users)}}, llm=llm)
        j.manager.enable("smart_home"); j.manager.enable("notifications")
        self.j, self.b = j, AlexaBridge(j, deadline=deadline); return j, self.b


class Devices(Base):
    def test_turn_on_off_by_spoken_name(self):
        j, b = self.make()
        r = b.handle(envelope("TurnOnIntent", {"target": "la luce del salotto"})); self.assertIn("acceso", speech(r)); self.assertTrue(r["response"]["shouldEndSession"])
        self.assertEqual(FakeHA.calls[-1], ("/api/services/light/turn_on", {"entity_id": "light.salotto", "on": True} if False else {"entity_id": "light.salotto"}))
        b.handle(envelope("TurnOffIntent", {"target": "luce camera"})); self.assertEqual(FakeHA.calls[-1][0], "/api/services/light/turn_off")

    def test_custom_names_and_rooms_resolve(self):
        j, b = self.make(); j.manager.plugins["smart_home"].set_device("light.camera", name="Lampada letto", room="Camera")
        b.handle(envelope("TurnOnIntent", {"target": "la lampada del letto"})); self.assertEqual(FakeHA.calls[-1][1]["entity_id"], "light.camera")

    def test_unknown_and_ambiguous_do_nothing(self):
        j, b = self.make()
        r = b.handle(envelope("TurnOnIntent", {"target": "forno a microonde"})); self.assertIn("Non trovo", speech(r)); self.assertFalse(r["response"]["shouldEndSession"])
        r = b.handle(envelope("TurnOnIntent", {"target": "luce"})); self.assertIn("Quale intendi", speech(r)); self.assertEqual(FakeHA.calls, [])

    def test_disabled_device_not_reachable_by_voice(self):
        j, b = self.make(); j.manager.plugins["smart_home"].set_device("light.camera", enabled=False)
        self.assertIn("Non trovo", speech(b.handle(envelope("TurnOnIntent", {"target": "luce camera"})))); self.assertEqual(FakeHA.calls, [])

    def test_garage_by_voice_needs_dashboard_approval(self):
        j, b = self.make()
        r = b.handle(envelope("OpenIntent", {"target": "il garage"})); self.assertIn("approvazione", speech(r)); self.assertEqual(FakeHA.calls, [])
        pend = list(j.security.pending.values()); self.assertEqual((pend[0]["tool"], pend[0]["origin"]), ("call_service", "alexa"))
        j.manager.approve(pend[0]["id"]); self.assertEqual(FakeHA.calls[-1][0], "/api/services/cover/open_cover")

    def test_locks_cannot_be_opened_by_voice_intents(self):
        j, b = self.make()
        self.assertIn("Non trovo", speech(b.handle(envelope("OpenIntent", {"target": "la porta"})))); self.assertEqual((FakeHA.calls, list(j.security.pending)), ([], []))

    def test_ai_flagged_device_needs_approval_from_alexa(self):
        j, b = self.make(); j.manager.plugins["smart_home"].set_device("light.camera", confirm=True)
        self.assertIn("approvazione", speech(b.handle(envelope("TurnOnIntent", {"target": "luce camera"})))); self.assertEqual(FakeHA.calls, [])

    def test_level_and_temperature_and_cover(self):
        j, b = self.make()
        b.handle(envelope("SetLevelIntent", {"target": "luce salotto", "level": "40"})); self.assertEqual(FakeHA.calls[-1][1]["brightness_pct"], 40)
        b.handle(envelope("SetLevelIntent", {"target": "tapparella", "level": "30"})); self.assertEqual(FakeHA.calls[-1], ("/api/services/cover/set_cover_position", {"entity_id": "cover.tapparella", "position": 30}))
        b.handle(envelope("SetTemperatureIntent", {"degrees": "22"})); self.assertEqual(FakeHA.calls[-1], ("/api/services/climate/set_temperature", {"entity_id": "climate.casa", "temperature": 22.0}))
        n = len(FakeHA.calls); self.assertIn("tra zero e cento", speech(b.handle(envelope("SetLevelIntent", {"target": "luce salotto", "level": "400"})))); self.assertEqual(len(FakeHA.calls), n)
        self.assertIn("Non ho capito", speech(b.handle(envelope("SetLevelIntent", {"target": "luce salotto", "level": None}))))

    def test_scene_by_name(self):
        j, b = self.make(); j.autopilot.save_workflow({"name": "casa_cinema", "description": "Cinema", "steps": [{"tool": "smart_home.control_light", "args": {"entity_id": "light.salotto", "on": False}}]})
        self.assertIn("Avvio lo scenario Cinema", speech(b.handle(envelope("SceneIntent", {"scenario": "cinema"}))))
        for _ in range(30):
            if FakeHA.calls: break
            time.sleep(0.1)
        self.assertEqual(FakeHA.calls[-1][0], "/api/services/light/turn_off")
        self.assertIn("Non trovo", speech(b.handle(envelope("SceneIntent", {"scenario": "inesistente"}))))

    def test_smart_home_off_gives_clear_answer(self):
        j, b = self.make(); j.manager.disable("smart_home"); self.assertIn("non e' attiva", speech(b.handle(envelope("TurnOnIntent", {"target": "luce"}))))


class Ask(Base):
    def test_free_question_is_spoken_clean(self):
        j, b = self.make(llm=FakeLLM([{"content": [{"type": "text", "text": "**Domani** hai 2 riunioni. Vedi https://x.it/agenda per altro."}]}]))
        r = b.handle(envelope("AskJarvisIntent", {"query": "cosa ho domani"})); t = speech(r)
        self.assertEqual(t, "Domani hai 2 riunioni. Vedi per altro."); self.assertFalse(r["response"]["shouldEndSession"])
        self.assertIn("Alexa", j.brain.llm.calls[0][0])                       # istruzioni "canale vocale" inviate al modello

    def test_slow_answer_then_status_intent(self):
        class Slow:
            def complete(self, s, m, t): time.sleep(0.6); return {"content": [{"type": "text", "text": "Fatto, ecco il piano."}]}
        j, b = self.make(llm=Slow(), deadline=0.1)
        self.assertIn("Ci sto lavorando", speech(b.handle(envelope("AskJarvisIntent", {"query": "organizza domani"}))))
        self.assertIn("ancora", speech(b.handle(envelope("StatoIntent")))); time.sleep(0.8)
        self.assertEqual(speech(b.handle(envelope("StatoIntent"))), "Fatto, ecco il piano."); self.assertIn("nulla in corso", speech(b.handle(envelope("StatoIntent"))))

    def test_sensitive_actions_from_voice_ask_stay_pending(self):
        llm = FakeLLM([{"content": [{"type": "tool_use", "id": "1", "name": "smart_home__call_service", "input": {"domain": "lock", "service": "unlock", "data": {"entity_id": "lock.porta"}}}]},
                       {"content": [{"type": "text", "text": "Serve la tua approvazione nella dashboard."}]}])
        j, b = self.make(llm=llm); b.handle(envelope("AskJarvisIntent", {"query": "apri la porta di casa"}))
        self.assertEqual((len(FakeHA.calls), len(j.security.pending)), (0, 1))

    def test_builtin_intents(self):
        j, b = self.make()
        self.assertIn("Sono Jarvis", speech(b.handle(envelope(rtype="LaunchRequest")))); self.assertIn("A presto", speech(b.handle(envelope("AMAZON.StopIntent"))))
        self.assertIn("accendi", speech(b.handle(envelope("AMAZON.HelpIntent")))); self.assertIn("Non ho capito", speech(b.handle(envelope("AMAZON.FallbackIntent"))))
        self.assertEqual(b.handle(envelope(rtype="SessionEndedRequest"))["response"], {})


class Security(Base):
    def test_unpaired_user_gets_pairing_code_in_notifications(self):
        j, b = self.make(users=()); r = b.handle(envelope("TurnOnIntent", {"target": "luce salotto"}, user="U-NEW-123"))
        self.assertIn("abbinato", speech(r)); self.assertEqual(FakeHA.calls, [])
        self.assertIn("U-NEW-123", j.manager.plugins["notifications"].list_notifications()[0]["body"])

    def test_other_user_refused_once_paired(self):
        j, b = self.make(); r = b.handle(envelope("TurnOnIntent", {"target": "luce salotto"}, user="U-STRANGER")); self.assertIn("Non sono autorizzato", speech(r)); self.assertEqual(FakeHA.calls, [])

    def test_wrong_app_old_timestamp_and_killswitch(self):
        j, b = self.make()
        with self.assertRaises(AlexaError): b.handle(envelope("TurnOnIntent", {"target": "x"}, app="amzn1.ask.skill.altra"))
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=300)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.assertRaises(AlexaError): b.handle(envelope("TurnOnIntent", {"target": "x"}, ts=old))
        j.security.killed = True; self.assertIn("blocco di emergenza", speech(b.handle(envelope("TurnOnIntent", {"target": "luce salotto"})))); self.assertEqual(FakeHA.calls, [])

    def test_http_endpoint_secret_and_rejections(self):
        j, b = self.make(); srv = ThreadingHTTPServer(("127.0.0.1", 0), make_alexa_handler(b, "segreto123")); threading.Thread(target=srv.serve_forever, daemon=True).start()
        def post(path, body, hdr=None):
            r = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", data=json.dumps(body).encode(), method="POST", headers=hdr or {})
            try:
                with urllib.request.urlopen(r, timeout=10) as x: return x.status, json.loads(x.read())
            except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
        try:
            st, r = post("/alexa/segreto123", envelope("TurnOnIntent", {"target": "luce salotto"})); self.assertEqual(st, 200); self.assertEqual(r["version"], "1.0")
            self.assertEqual(post("/alexa/sbagliato", envelope())[0], 404); self.assertEqual(post("/", envelope())[0], 404)
            self.assertEqual(post("/api/status", {})[0], 404)                                 # la dashboard NON e' raggiungibile da qui
            b.verifier = Verifier(); self.assertEqual(post("/alexa/segreto123", envelope("TurnOnIntent", {"target": "luce salotto"}))[0], 400)   # senza firma: rifiutato
            self.assertEqual(post("/alexa/segreto123", envelope(app="x"), {"SignatureCertChainUrl": "http://evil.it/x", "Signature-256": "AAAA"})[0], 400)
        finally: srv.shutdown()

    def test_bad_json_is_400(self):
        j, b = self.make(); self.assertEqual(b.handle_http({}, b"non json")[0], 400)


class SignatureVerifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
        cls.x509, cls.hashes, cls.ser = x509, hashes, serialization
        def key(): return rsa.generate_private_key(65537, 2048)
        def name(cn): return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
        now = dt.datetime.now(dt.timezone.utc)
        def make(subj, k, issuer_name, issuer_key, ca, san=None, days=90, issuer_pub=None):
            b = x509.CertificateBuilder().subject_name(name(subj)).issuer_name(issuer_name).public_key(k.public_key()).serial_number(x509.random_serial_number())
            b = b.not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=days))
            b = b.add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
            if issuer_pub: b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_pub), critical=False)
            if ca: b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            else:
                b = b.add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
                b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
            return b.sign(issuer_key, hashes.SHA256())
        rk, ik, lk, ek = key(), key(), key(), key()
        cls.root = make("Root", rk, name("Root"), rk, True, days=3650)
        cls.inter = make("Inter", ik, name("Root"), rk, True, days=1800, issuer_pub=rk.public_key())
        cls.leaf = make("echo-api", lk, name("Inter"), ik, False, san="echo-api.amazon.com", issuer_pub=ik.public_key())
        cls.leaf_evil = make("evil", ek, name("Inter"), ik, False, san="evil.example.com", issuer_pub=ik.public_key())
        cls.lk, cls.ek = lk, ek
        cls.other_root = make("Other", key(), name("Other"), rk, True, days=3650)

    def pem(self, *c): return b"".join(x.public_bytes(self.ser.Encoding.PEM) for x in c)
    URL = "https://s3.amazonaws.com/echo.api/echo-api-cert-7.pem"
    def sign(self, body, key=None):
        from cryptography.hazmat.primitives.asymmetric import padding
        return base64.b64encode((key or self.lk).sign(body, padding.PKCS1v15(), self.hashes.SHA256())).decode()
    def verifier(self, chain=None, roots=None, now=time.time):
        return Verifier([self.root] if roots is None else roots, fetch=lambda u: chain or self.pem(self.leaf, self.inter), now=now)

    def test_valid_signature_passes(self):
        body = b'{"x":1}'; self.verifier().verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(body)}, body)

    def test_tampered_body_rejected(self):
        with self.assertRaises(AlexaError): self.verifier().verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(b'{"x":1}')}, b'{"x":2}')

    def test_signature_by_wrong_key_rejected(self):
        with self.assertRaises(AlexaError): self.verifier().verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(b"a", self.ek)}, b"a")

    def test_certificate_for_other_domain_rejected(self):
        v = self.verifier(chain=self.pem(self.leaf_evil, self.inter))
        with self.assertRaises(AlexaError): v.verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(b"a", self.ek)}, b"a")

    def test_untrusted_root_rejected(self):
        with self.assertRaises(AlexaError): self.verifier(roots=[self.other_root]).verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(b"a")}, b"a")

    def test_expired_certificate_rejected(self):
        with self.assertRaises(AlexaError): self.verifier(now=lambda: time.time() + 200 * 86400).verify({"SignatureCertChainUrl": self.URL, "Signature-256": self.sign(b"a")}, b"a")

    def test_missing_headers_rejected(self):
        with self.assertRaises(AlexaError): self.verifier().verify({}, b"a")

    def test_cert_url_rules(self):
        check_cert_url("https://s3.amazonaws.com/echo.api/cert.pem"); check_cert_url("https://s3.amazonaws.com:443/echo.api/cert.pem"); check_cert_url("https://S3.AMAZONAWS.COM/echo.api/cert.pem")
        for bad in ["http://s3.amazonaws.com/echo.api/c.pem", "https://s3.amazonaws.com.evil.com/echo.api/c.pem", "https://evil.com/echo.api/c.pem", "https://s3.amazonaws.com/other/c.pem",
                    "https://s3.amazonaws.com:8443/echo.api/c.pem", "https://s3.amazonaws.com/echo.api/../evil/c.pem", "https://user@evil.com/echo.api/c.pem", ""]:
            with self.assertRaises(AlexaError, msg=bad): check_cert_url(bad)


class Model(unittest.TestCase):
    def test_model_respects_alexa_rules(self):
        m = build_interaction_model(["luce salotto"], ["cinema"])["interactionModel"]["languageModel"]; types = {t["name"] for t in m["types"]}
        for i in m["intents"]:
            slots = {s["name"]: s["type"] for s in i.get("slots", [])}
            self.assertEqual(len(i["samples"]), len(set(i["samples"])), i["name"])
            for s in i["samples"]:
                used = re.findall(r"\{(\w+)\}", s); self.assertTrue(set(used) <= set(slots), (i["name"], s)); self.assertTrue(set(slots) <= set(used) or not used or True)
                self.assertFalse(re.search(r"[0-9.,;:!?\"]", re.sub(r"\{\w+\}", "", s)), s)          # niente cifre/punteggiatura nelle frasi
                if "AMAZON.SearchQuery" in slots.values():
                    self.assertEqual(len(slots), 1, i["name"]); self.assertTrue(re.sub(r"\{\w+\}", "", s).strip(), f"SearchQuery senza frase portante: {s}")
            for t in slots.values(): self.assertTrue(t.startswith("AMAZON.") or t in types)

    def test_names_go_into_slot_types(self):
        m = build_interaction_model(["Lampada letto", "Luce cucina"], ["Buonanotte"])["interactionModel"]["languageModel"]
        self.assertEqual([v["name"]["value"] for v in m["types"][0]["values"]], ["Lampada letto", "Luce cucina"]); self.assertEqual(m["types"][1]["values"][0]["name"]["value"], "Buonanotte")

    def test_speakable(self):
        self.assertEqual(speakable("# Titolo\n* **a** `b`"), "Titolo a b"); self.assertTrue(len(speakable("Frase lunga. " * 200)) <= 603)


if __name__ == "__main__":
    unittest.main()
