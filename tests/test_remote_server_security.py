import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remote import server


class RemoteServerSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        self.config_path = root / "remote_config.json"
        self.sessions_path = root / ".sessions.json"
        self.config_patch = patch.object(server, "CFG_PATH", self.config_path)
        self.sessions_patch = patch.object(server, "SESS_PATH", self.sessions_path)
        self.config_patch.start()
        self.sessions_patch.start()
        self.addCleanup(self.config_patch.stop)
        self.addCleanup(self.sessions_patch.stop)

    def test_gateway_requires_explicit_password_configuration(self):
        cfg = server.load_cfg()

        self.assertNotIn("pw_hash", cfg)
        self.assertNotIn("pw_salt", cfg)
        with self.assertRaisesRegex(RuntimeError, "--set-password"):
            server.App("gateway")

    def test_load_cfg_accepts_and_normalizes_utf8_bom(self):
        self.config_path.write_text(
            json.dumps({"pc_host": "127.0.0.1"}),
            encoding="utf-8-sig",
        )

        cfg = server.load_cfg()

        self.assertEqual(cfg["pc_host"], "127.0.0.1")
        self.assertFalse(self.config_path.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_legacy_password_hash_is_not_accepted_until_reset(self):
        salt = secrets.token_bytes(16)
        self.config_path.write_text(json.dumps({
            "pw_salt": salt.hex(),
            "pw_hash": server._hash(secrets.token_urlsafe(24), salt),
        }), encoding="utf-8")

        with self.assertRaisesRegex(RuntimeError, "--set-password"):
            server.App("gateway")

        server.set_password(secrets.token_urlsafe(24))
        self.assertTrue(server.password_is_configured(server.load_cfg()))
        server.App("gateway")

    def test_set_password_rejects_short_password(self):
        with self.assertRaisesRegex(ValueError, "almeno 16"):
            server.set_password("short")

    def test_pc_mode_does_not_require_gateway_login_password(self):
        server.App("pc")


if __name__ == "__main__":
    unittest.main()
