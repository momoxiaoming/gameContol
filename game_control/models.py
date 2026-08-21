from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class KeyAction:
    key: str = ""
    interval_ms: int = 500
    count: int = 1
    every_n_rounds: int = 0
    keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        normalized_key = self.key.strip().upper()
        normalized_keys = tuple(key.strip().upper() for key in self.keys)
        if normalized_keys:
            if len(normalized_keys) < 2:
                raise ValueError("随机候选键位至少需要 2 个")
            if any(not key for key in normalized_keys):
                raise ValueError("随机候选键位不能为空")
            if len(set(normalized_keys)) != len(normalized_keys):
                raise ValueError("随机候选键位不能重复")
            if not normalized_key:
                normalized_key = normalized_keys[0]
            elif normalized_key not in normalized_keys:
                raise ValueError("随机候选键位必须包含默认键位")
        elif not normalized_key:
            raise ValueError("键位不能为空")
        if self.interval_ms < 0:
            raise ValueError("按键间隔不能小于 0")
        if self.count == 0 or self.count < -1:
            raise ValueError("按键次数必须为 -1 或大于 0")
        if self.every_n_rounds < 0:
            raise ValueError("执行间隔轮数不能小于 0")
        object.__setattr__(self, "key", normalized_key)
        object.__setattr__(self, "keys", normalized_keys)

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "key": self.key,
            "interval_ms": self.interval_ms,
            "count": self.count,
            "every_n_rounds": self.every_n_rounds,
        }
        if self.keys:
            value["keys"] = list(self.keys)
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "KeyAction":
        raw_keys = value.get("keys", ())
        if raw_keys is None:
            raw_keys = ()
        if isinstance(raw_keys, str) or not isinstance(raw_keys, (list, tuple)):
            raise ValueError("随机候选键位必须是数组")
        return cls(
            key=str(value.get("key", "")),
            interval_ms=int(value.get("interval_ms", 500)),
            count=int(value.get("count", 1)),
            every_n_rounds=int(value.get("every_n_rounds", value.get("round_skip_count", 0))),
            keys=tuple(str(key) for key in raw_keys),
        )


@dataclass(frozen=True, slots=True)
class RunOptions:
    rounds: int = 1
    round_interval_ms: int = 1000

    def __post_init__(self) -> None:
        if self.rounds == 0 or self.rounds < -1:
            raise ValueError("序列轮数必须为 -1 或大于 0")
        if self.round_interval_ms < 0:
            raise ValueError("轮次间隔不能小于 0")
