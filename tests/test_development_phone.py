"""Opt-in mobile browser check. All endpoints are intercepted inside Chromium."""
import os
from pathlib import Path
import unittest
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]


class PhoneDevelopment(unittest.TestCase):
    def test_asset_is_shared(self):
        source = (ROOT / "dashboard/static/development.js").read_bytes()
        for folder in ("cloud/web", "agenda-worker/public"):
            self.assertEqual(source, (ROOT / folder / "development.js").read_bytes())

    @unittest.skipUnless(os.getenv("JARVIS_TEST_BROWSER") == "1", "requires Playwright Chromium")
    def test_cloud_phone_review_and_graphical_consent(self):
        from playwright.sync_api import sync_playwright
        calls = []
        errors = []
        task = dict(id="t1111111111", task="Aggiorna il notch", status="review", agent="development",
                    created=1, used=dict(rounds=5, seconds=2), version="a" * 40, changed=["gui/island.py"])
        def intercept(route):
            path = urlparse(route.request.url).path
            if path in ("/", "/development.js"):
                return route.fulfill(path=ROOT / "cloud/web" / (path[1:] or "index.html"))
            if path == "/api/session":
                return route.fulfill(json=dict(authed=True, remote=True, pc=True))
            if path != "/api/development":
                return route.abort()
            body = route.request.post_data_json
            calls.append(body)
            action = body["action"]
            if action == "list":
                data = dict(service=body["service"], tasks=[task])
                if not data["service"]:
                    data.update(sky=dict(active=False, phase="idle", steps=[]), schedule=dict(daily=False))
            elif action == "preview":
                data = dict(reason="Titolo", risks="Ricaricare", diff="+<button>Test</button>", reviewed="seen")
            elif action == "sky_connect":
                data = dict(ticket="test-ticket")
            else:
                data = dict(message="Ricevuto")
            route.fulfill(json=data)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport=dict(width=390, height=844), reduced_motion="reduce")
            page.set_default_timeout(6000)
            page.route("**/*", intercept)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: d.accept())
            page.goto("https://jarvis.test/")
            page.locator("#devOpen").click()
            root = page.locator("#development")
            def button(label):
                return root.get_by_role("button", name=label, exact=True)
            button("Confronta").click()
            self.assertIn("<button>Test</button>", root.locator("pre").inner_text())
            self.assertFalse(any(c["action"] in ("sky_connect", "sky_start", "install") for c in calls))
            button("Approva e applica").click()
            page.wait_for_function("!document.querySelector('#development pre')")
            self.assertEqual(next(c for c in calls if c["action"] == "install")["reviewed"], "seen")
            self.assertEqual(button("Avvia procedura grafica").count(), 0)
            button("Collegati al PC").click()
            root.locator("input").first.fill("Compila il modulo")
            button("Avvia procedura grafica").click()
            root.get_by_text("Ricevuto", exact=True).wait_for()
            self.assertEqual(next(c for c in calls if c["action"] == "sky_start")["ticket"], "test-ticket")
            page.locator("#devService").click()
            button("Confronta").click()
            button("Verifica sul PC").wait_for()
            self.assertEqual(button("Approva e applica").count(), 0)
            self.assertEqual(button("Collegati al PC").count(), 0)
            self.assertFalse(errors, errors)
            browser.close()
