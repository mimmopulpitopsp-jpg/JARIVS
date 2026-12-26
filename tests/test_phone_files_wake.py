import socket
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil
from fastapi.testclient import TestClient
from dashboard import server


class PhoneToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.srv = server.DashboardServer()
        self.srv._uploads_dir = Path(tmp.name)
        self.srv._tokens["test"] = time.time()
        self.client = TestClient(self.srv.app)
        self.addCleanup(self.client.close)
        self.headers = {"Authorization":"Bearer test"}

    def test_require_authentication(self):
        self.assertEqual(self.client.post("/api/wake-profile").status_code,403)
        self.assertEqual(self.client.post("/api/upload",files={"file":("a.txt",b"a")}).status_code,401)
        self.assertFalse(list(self.srv._uploads_dir.iterdir()))

    @patch("core.inputlock.held",return_value=False)
    def test_wake_profile_on_active_interface(self, lock):
        self.srv._ip = "192.168.10.2"
        rows = [SimpleNamespace(family=socket.AF_INET,address=self.srv._ip,netmask="255.255.254.0"),
                SimpleNamespace(family=psutil.AF_LINK,address="02-00-00-00-00-02")]
        with patch.object(psutil,"net_if_addrs",return_value={"Ethernet":rows}):
            response = self.client.post("/api/wake-profile",headers=self.headers)
        self.assertEqual(response.json(),dict(ip=self.srv._ip,mac="02:00:00:00:00:02",
                                              name="Jarvis",port=9,broadcast="192.168.11.255"))
        self.assertEqual(response.headers["cache-control"],"no-store")

    def test_upload_limits_and_lock(self):
        files={"file":("doc.txt",b"data")}
        with patch("core.inputlock.held",return_value=True):
            self.assertEqual(self.client.post("/api/upload",files=files,headers=self.headers).status_code,423)
        with patch("core.inputlock.held",return_value=False), patch.object(server,"MAX_UPLOAD_MB",0):
            self.assertEqual(self.client.post("/api/upload",files=files,headers=self.headers).status_code,413)
        self.assertIsNone(self.srv.latest_upload_path())
        self.assertFalse(list(self.srv._uploads_dir.iterdir()))
