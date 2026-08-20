import tempfile
import unittest
from pathlib import Path

from game_control.config_store import ConfigStore


class ConfigStoreTests(unittest.TestCase):
    def test_round_trip_utf8_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "config.json")
            expected = {"actions": [{"key": "空格", "interval_ms": 200, "count": 3}]}

            store.save(expected)

            self.assertEqual(store.load(), expected)

    def test_invalid_json_returns_empty_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("not-json", encoding="utf-8")

            self.assertEqual(ConfigStore(path).load(), {})


if __name__ == "__main__":
    unittest.main()
