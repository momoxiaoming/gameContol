from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class KeyAction:
    key: str
    interval_ms: int = 500
    count: int = 1

    def __post_init__(self) -> None:
        normalized_key = self.key.strip().upper()
        if not normalized_key:
            raise ValueError("键位不能为空")
        if self.interval_ms < 0:
            raise ValueError("按键间隔不能小于 0")
        if self.count == 0 or self.count < -1:
            raise ValueError("按键次数必须为 -1 或大于 0")
        object.__setattr__(self, "key", normalized_key)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "KeyAction":
        return cls(
            key=str(value["key"]),
            interval_ms=int(value.get("interval_ms", 500)),
            count=int(value.get("count", 1)),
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
