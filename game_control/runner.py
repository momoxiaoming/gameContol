from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .keys import KeyCombination, parse_key_combination
from .models import KeyAction, RunOptions


@dataclass(frozen=True, slots=True)
class Progress:
    round_number: int
    action_index: int
    press_number: int
    total_sent: int
    key: str


class SequenceRunner:
    def __init__(
        self,
        sender: Callable[[int, KeyCombination], None],
        is_target_valid: Callable[[int], bool],
    ) -> None:
        self._sender = sender
        self._is_target_valid = is_target_valid
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        hwnd: int,
        actions: Sequence[KeyAction],
        options: RunOptions,
        on_progress: Callable[[Progress], None] | None = None,
        on_finished: Callable[[str | None], None] | None = None,
    ) -> None:
        parsed = [(action, parse_key_combination(action.key)) for action in actions]
        if not parsed:
            raise ValueError("请至少添加一个键位")
        if not self._is_target_valid(hwnd):
            raise ValueError("目标窗口已关闭或句柄无效")
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("按键序列正在运行")
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                args=(hwnd, parsed, options, on_progress, on_finished),
                name="key-sequence-runner",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def wait(self, timeout: float | None = None) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _run(
        self,
        hwnd: int,
        parsed_actions: Sequence[tuple[KeyAction, KeyCombination]],
        options: RunOptions,
        on_progress: Callable[[Progress], None] | None,
        on_finished: Callable[[str | None], None] | None,
    ) -> None:
        error: str | None = None
        sent = 0
        round_number = 1
        try:
            while not self._stop_event.is_set() and (options.rounds == -1 or round_number <= options.rounds):
                for action_index, (action, combination) in enumerate(parsed_actions):
                    press_number = 1
                    while action.count == -1 or press_number <= action.count:
                        if self._stop_event.is_set():
                            break
                        if not self._is_target_valid(hwnd):
                            raise ValueError("目标窗口已关闭，任务已停止")
                        self._sender(hwnd, combination)
                        sent += 1
                        if on_progress:
                            on_progress(Progress(round_number, action_index, press_number, sent, action.key))
                        has_more_in_action = action.count == -1 or press_number < action.count
                        has_more_in_round = has_more_in_action or action_index < len(parsed_actions) - 1
                        if has_more_in_round and self._wait_ms(action.interval_ms):
                            break
                        press_number += 1
                    if self._stop_event.is_set():
                        break
                if self._stop_event.is_set() or (options.rounds != -1 and round_number >= options.rounds):
                    break
                round_number += 1
                if self._wait_ms(options.round_interval_ms):
                    break
        except Exception as exc:  # Worker failures are surfaced through the UI callback.
            error = str(exc)
        finally:
            if on_finished:
                on_finished(error)

    def _wait_ms(self, milliseconds: int) -> bool:
        return self._stop_event.wait(milliseconds / 1000)
