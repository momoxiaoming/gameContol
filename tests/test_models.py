import unittest

from game_control.models import KeyAction


class KeyActionTests(unittest.TestCase):
    def test_legacy_constructor_and_json_remain_compatible(self) -> None:
        action = KeyAction(" ctrl+a ", 250, 2)

        self.assertEqual(action.key, "CTRL+A")
        self.assertEqual(action.keys, ())
        self.assertEqual(
            KeyAction.from_dict({"key": "A", "interval_ms": 125, "count": 3}),
            KeyAction("A", 125, 3),
        )

    def test_random_candidate_group_serializes_and_normalizes(self) -> None:
        action = KeyAction(keys=(" a ", "CTRL+b"), every_n_rounds=2)

        self.assertEqual(action.key, "A")
        self.assertEqual(action.keys, ("A", "CTRL+B"))
        self.assertEqual(
            action.to_dict(),
            {
                "key": "A",
                "interval_ms": 500,
                "count": 1,
                "every_n_rounds": 2,
                "keys": ["A", "CTRL+B"],
            },
        )
        self.assertEqual(KeyAction.from_dict(action.to_dict()), action)

    def test_rejects_invalid_candidate_groups_and_round_skip(self) -> None:
        with self.assertRaisesRegex(ValueError, "至少需要 2 个"):
            KeyAction(keys=("A",))
        with self.assertRaisesRegex(ValueError, "不能重复"):
            KeyAction(keys=("A", "a"))
        with self.assertRaisesRegex(ValueError, "必须包含默认键位"):
            KeyAction("C", keys=("A", "B"))
        with self.assertRaisesRegex(ValueError, "不能小于 0"):
            KeyAction("A", every_n_rounds=-1)


if __name__ == "__main__":
    unittest.main()
