import json, sys, threading, os, tempfile
sys.path.insert(0, "/home/claude/jarvis")
os.environ["JARVIS_DATA"] = tempfile.mkdtemp()
from http.server import HTTPServer, ThreadingHTTPServer
import tests.test_home_panel as t
from jarvis.config import Config
from jarvis.app import Jarvis
from jarvis.server import make_handler
LOG = "/tmp/ha_calls.json"; open(LOG, "w").write("[]")
orig = t.FakeHA.do_POST
def post(self):
    n = int(self.headers.get("Content-Length") or 0); body = json.loads(self.rfile.read(n) or b"{}")
    c = json.load(open(LOG)); c.append([self.path, body]); json.dump(c, open(LOG, "w")); self._send([])
t.FakeHA.do_POST = post
ha = HTTPServer(("127.0.0.1", 8798), t.FakeHA); threading.Thread(target=ha.serve_forever, daemon=True).start()
j = Jarvis(Config(data={"anthropic": {"api_key": "k-000000"}, "home_assistant": {"base_url": "http://127.0.0.1:8798", "long_lived_token": "T"}}))
j.manager.enable("smart_home")
ThreadingHTTPServer(("127.0.0.1", 8799), make_handler(j, "tok")).serve_forever()
