import tempfile
import unittest
from pathlib import Path

from dashboard import remote_control


class PermanentRemoteAccessTests(unittest.TestCase):
    def test_code_is_strong_unique_and_persistent_per_installation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first_path = Path(temp_dir) / "first" / "remote_key"
            first_path.parent.mkdir()
            first_path.write_text("VURPO", encoding="utf-8")
            second_path = Path(temp_dir) / "second" / "remote_key"

            first = remote_control.get_or_create_key(first_path)
            second = remote_control.get_or_create_key(second_path)

            self.assertEqual(len(first), 32)
            self.assertTrue(all(char in remote_control._ALPHA for char in first))
            self.assertNotEqual(first, "VURPO")
            self.assertEqual(len(second), 32)
            self.assertNotEqual(first, second)
            self.assertEqual(first, remote_control.get_or_create_key(first_path))
            self.assertEqual(first_path.read_text(encoding="utf-8"), first)

if __name__ == "__main__":
    unittest.main()
