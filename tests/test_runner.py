import unittest

from game_control.models import KeyAction, RunOptions
from game_control.runner import SequenceRunner


class FixedRandom:
    def __init__(self, choices: list[int] | None = None, values: list[int] | None = None) -> None:
        self._choices = iter(choices or [])
        self._values = iter(values or [])
        self.randint_calls: list[tuple[int, int]] = []

    def choice(self, population: object) -> object:
        values = tuple(population)
        try:
            index = next(self._choices)
        except StopIteration:
            index = 0
        return values[index]

    def randint(self, lower: int, upper: int) -> int:
        self.randint_calls.append((lower, upper))
        try:
            value = next(self._values)
        except StopIteration:
            value = lower
        if not lower <= value <= upper:
            raise AssertionError(f"固定随机值 {value} 不在 [{lower}, {upper}] 内")
        return value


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

    def test_action_runs_only_on_its_matching_rounds(self) -> None:
        sent: list[str] = []
        rounds: list[tuple[int, str]] = []
        runner = SequenceRunner(
            lambda _hwnd, combination: sent.append(combination.display),
            lambda _hwnd: True,
            FixedRandom(values=[0] * 10),
        )

        runner.start(
            100,
            [KeyAction("A", 0, 1, every_n_rounds=1), KeyAction("B", 0, 1, every_n_rounds=2)],
            RunOptions(rounds=6, round_interval_ms=0),
            on_progress=lambda progress: rounds.append((progress.round_number, progress.key)),
        )
        runner.wait(1)

        self.assertEqual(sent, ["A", "B", "A", "A", "B"])
        self.assertEqual(rounds, [(2, "A"), (3, "B"), (4, "A"), (6, "A"), (6, "B")])

    def test_random_candidates_are_selected_per_press_and_reported(self) -> None:
        sent: list[str] = []
        progress: list[str] = []
        runner = SequenceRunner(
            lambda _hwnd, combination: sent.append(combination.display),
            lambda _hwnd: True,
            FixedRandom(choices=[1, 0, 1]),
        )

        runner.start(
            100,
            [KeyAction(keys=("A", "CTRL+B"), interval_ms=0, count=3)],
            RunOptions(),
            on_progress=lambda value: progress.append(value.key),
        )
        runner.wait(1)

        self.assertEqual(sent, ["CTRL+B", "A", "CTRL+B"])
        self.assertEqual(progress, sent)

    def test_wait_randomization_uses_the_required_bounds_and_fixed_source(self) -> None:
        class RecordingEvent:
            def __init__(self) -> None:
                self.timeout: float | None = None

            def wait(self, timeout: float) -> bool:
                self.timeout = timeout
                return False

        random_source = FixedRandom(values=[0, 600])
        runner = SequenceRunner(lambda _hwnd, _combination: None, lambda _hwnd: True, random_source)
        event = RecordingEvent()
        runner._stop_event = event  # type: ignore[assignment]

        runner._wait_ms(50)
        self.assertEqual(event.timeout, 0)
        runner._wait_ms(500)
        self.assertEqual(event.timeout, 0.6)
        self.assertEqual(random_source.randint_calls, [(0, 150), (400, 600)])

    def test_minus_one_starts_only_on_matching_round_and_blocks_later_actions(self) -> None:
        sent: list[str] = []
        runner: SequenceRunner

        def send(_hwnd: int, combination: object) -> None:
            sent.append(getattr(combination, "display"))
            if sent == ["B", "A", "A"]:
                runner.stop()

        runner = SequenceRunner(send, lambda _hwnd: True, FixedRandom(values=[0] * 10))
        runner.start(
            100,
            [KeyAction("A", 0, -1, every_n_rounds=1), KeyAction("B", 0, 1)],
            RunOptions(rounds=3, round_interval_ms=0),
        )
        runner.wait(1)

        self.assertEqual(sent, ["B", "A", "A"])

    def test_rejects_empty_sequence(self) -> None:
        runner = SequenceRunner(lambda _hwnd, _combination: None, lambda _hwnd: True)

        with self.assertRaisesRegex(ValueError, "至少添加一个键位"):
            runner.start(100, [], RunOptions())


if __name__ == "__main__":
    unittest.main()
