import unittest
from unittest.mock import patch

from core.tasks.desktop import _max_parallel


class TaskSerializationTests(unittest.TestCase):
    def test_only_one_background_task_runs_even_if_config_allows_more(self):
        with patch(
            "memory.config_manager.load_api_keys",
            return_value={"tasks_max_parallel": 4},
        ):
            self.assertEqual(_max_parallel(), 1)


if __name__ == "__main__":
    unittest.main()
