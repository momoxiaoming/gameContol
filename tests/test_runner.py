import unittest

from game_control.models import KeyAction, RunOptions
from game_control.runner import SequenceRunner


class SequenceRunnerTests(unittest.TestCase):
    def test_runs_actions_in_order_for_each_round(self) -> None:
        sent: list[str] = []
        progress: list[tuple[int, str]] = []
        finished: list[str | None] = []
        runner = SequenceRunner(
            lambda _hwnd, combination: sent.append(combination.display),
            lambda _hwnd: True,
        )

        runner.start(
            100,
            [KeyAction("A", 0, 2), KeyAction("CTRL+B", 0, 1)],
            RunOptions(rounds=2, round_interval_ms=0),
            on_progress=lambda value: progress.append((value.round_number, value.key)),
            on_finished=finished.append,
        )
        runner.wait(1)

        self.assertEqual(sent, ["A", "A", "CTRL+B", "A", "A", "CTRL+B"])
        self.assertEqual(progress[-1], (2, "CTRL+B"))
        self.assertEqual(finished, [None])

    def test_waits_after_each_action_before_the_next_instruction(self) -> None:
        class RecordingRunner(SequenceRunner):
            def __init__(self) -> None:
                super().__init__(lambda _hwnd, _combination: None, lambda _hwnd: True)
                self.waits: list[int] = []

            def _wait_ms(self, milliseconds: int) -> bool:
                self.waits.append(milliseconds)
                return False

        runner = RecordingRunner()

        runner.start(
            100,
            [KeyAction("A", 125, 1), KeyAction("B", 250, 1)],
            RunOptions(rounds=2, round_interval_ms=900),
        )
        runner.wait(1)

        self.assertEqual(runner.waits, [125, 900, 125])

    def test_stops_when_target_becomes_invalid(self) -> None:
        checks = iter([True, False])
        finished: list[str | None] = []
        runner = SequenceRunner(lambda _hwnd, _combination: None, lambda _hwnd: next(checks, False))

        runner.start(
            100,
            [KeyAction("A", 0, 2)],
            RunOptions(),
            on_finished=finished.append,
        )
        runner.wait(1)

        self.assertEqual(finished, ["目标窗口已关闭，任务已停止"])

    def test_minus_one_repeats_current_action_until_stopped(self) -> None:
        sent: list[str] = []
        finished: list[str | None] = []
        runner: SequenceRunner

        def send(_hwnd: int, combination: object) -> None:
            sent.append(getattr(combination, "display"))
            if len(sent) == 3:
                runner.stop()

        runner = SequenceRunner(send, lambda _hwnd: True)
        runner.start(
            100,
            [KeyAction("A", 0, -1), KeyAction("B", 0, 1)],
            RunOptions(),
            on_finished=finished.append,
        )
        runner.wait(1)

        self.assertEqual(sent, ["A", "A", "A"])
        self.assertEqual(finished, [None])

    def test_rejects_zero_and_values_below_minus_one(self) -> None:
        for count in (0, -2):
            with self.subTest(count=count):
                with self.assertRaisesRegex(ValueError, "必须为 -1 或大于 0"):
                    KeyAction("A", 0, count)

    def test_rounds_minus_one_is_infinite_and_zero_is_invalid(self) -> None:
        self.assertEqual(RunOptions(rounds=-1).rounds, -1)
        with self.assertRaisesRegex(ValueError, "必须为 -1 或大于 0"):
            RunOptions(rounds=0)
        with self.assertRaisesRegex(ValueError, "必须为 -1 或大于 0"):
            RunOptions(rounds=-2)

    def test_rejects_empty_sequence(self) -> None:
        runner = SequenceRunner(lambda _hwnd, _combination: None, lambda _hwnd: True)

        with self.assertRaisesRegex(ValueError, "至少添加一个键位"):
            runner.start(100, [], RunOptions())


if __name__ == "__main__":
    unittest.main()
