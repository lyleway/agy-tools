"""Parsing and classification of the Stop events agy's hook delivers.

[INPUT] 无项目内依赖
[OUTPUT]
- parse_event / classify: 解析并分类事件
- StopEvent / Verdict: 事件与判定结果
- ConnectionProblem / connection_problem_of: 事件携带的连接故障（认证失败、资格检查的网络故障）
  及其判定
- EventTail: 增量读取事件文件
- reset_hint / reset_seconds: 从错误信息里取出「Resets in …」的剩余时间文字及其秒数
[POS] Stop 事件解析。解析 agy 钩子送来的 Stop 事件并判定是否额度耗尽（个人额度，或 Claude / GPT
      共用的第三方额度）或遇到连接故障，按行增量读取事件文件。
"""

from __future__ import annotations

import enum
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ConnectionProblem = Literal["auth", "network"]

# The two quota failures agy words alike: the account's own limit, and the one its Claude and GPT
# models share. Anything else that merely mentions quota is reported as SUSPECT so message drift
# is noticed, never acted on.
_QUOTA = re.compile(r"RESOURCE_EXHAUSTED \(code 429\):\s*Individual quota reached", re.IGNORECASE)
_THIRD_PARTY = re.compile(
    r"RESOURCE_EXHAUSTED \(code 429\):\s*Third-party quota reached", re.IGNORECASE
)
_SUSPECT = re.compile(r"RESOURCE_EXHAUSTED|\b429\b|quota", re.IGNORECASE)
_RESET = re.compile(r"Resets in ((?:\d+[hms])+)")
_RESET_PART = re.compile(r"(\d+)([hms])")
_UNIT_SECONDS = {"h": 3600, "m": 60, "s": 1}
_AUTH_401 = re.compile(
    r"(?:UNAUTHENTICATED\s*\(code\s*401\)|Unauthenticated,\s*HTTP\s*401)",
    re.IGNORECASE,
)
_NETWORK_ELIGIBILITY = re.compile(
    r"(?:Eligibility check failed|failed to get load code assist response)",
    re.IGNORECASE,
)


class Verdict(enum.Enum):
    IGNORE = "ignore"
    QUOTA = "quota"  # the account's own limit: the session moves on to another account
    THIRD_PARTY = "third_party"  # the Claude / GPT limit: noted and told, the session stays put
    SUSPECT = "suspect"


@dataclass(frozen=True)
class StopEvent:
    conversation_id: str
    model_name: str
    termination_reason: str
    error: str
    last_user_input: str = ""
    transcript_path: str = ""
    fully_idle: bool = True


def parse_event(line: str) -> StopEvent | None:
    """A Stop event from one payload line; None for anything else."""
    try:
        payload: object = json.loads(line)
    except ValueError:
        return None
    if not isinstance(payload, dict) or payload.get("hookEventName") != "Stop":
        return None

    def text(key: str) -> str:
        value = payload.get(key)
        return value if isinstance(value, str) else ""

    raw_fully_idle = payload.get("fullyIdle")
    return StopEvent(
        conversation_id=text("conversationId"),
        model_name=text("modelName"),
        termination_reason=text("terminationReason"),
        error=text("error"),
        last_user_input=text("lastUserInput"),
        transcript_path=text("transcriptPath"),
        fully_idle=raw_fully_idle if isinstance(raw_fully_idle, bool) else True,
    )


def classify(event: StopEvent) -> Verdict:
    if event.termination_reason != "ERROR":
        return Verdict.IGNORE
    if _QUOTA.search(event.error):
        return Verdict.QUOTA
    if _THIRD_PARTY.search(event.error):
        return Verdict.THIRD_PARTY
    if _SUSPECT.search(event.error):
        return Verdict.SUSPECT
    return Verdict.IGNORE


def reset_hint(error: str) -> str | None:
    """The "33m32s" in "Resets in 33m32s", if present."""
    match = _RESET.search(error)
    return match.group(1) if match else None


def reset_seconds(error: str) -> int | None:
    """The time the error says is left until the reset, in seconds: "4h59m45s" is 17985."""
    hint = reset_hint(error)
    if hint is None:
        return None
    return sum(int(count) * _UNIT_SECONDS[unit] for count, unit in _RESET_PART.findall(hint))


def connection_problem_of(event: StopEvent) -> ConnectionProblem | None:
    """Auth or eligibility-network failure carried by an ERROR Stop event, if any."""
    if event.termination_reason != "ERROR":
        return None
    if _AUTH_401.search(event.error):
        return "auth"
    if _NETWORK_ELIGIBILITY.search(event.error):
        return "network"
    return None


class EventTail:
    """Incrementally reads the complete lines appended to an events file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._offset = 0
        self._pending: list[StopEvent] = []

    def requeue(self, events: Sequence[StopEvent]) -> None:
        """Preserve unconsumed events ahead of future reads after an early handler exit."""
        if events:
            self._pending = [*events, *self._pending]

    def poll(self) -> list[StopEvent]:
        buffered = self._pending
        self._pending = []
        try:
            with self._path.open("rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
        except OSError:
            return buffered
        # A line still being written has no newline yet; leave it for the next poll.
        complete = chunk.rfind(b"\n") + 1
        self._offset += complete
        parsed = (
            parse_event(line) for line in chunk[:complete].decode("utf-8", "replace").splitlines()
        )
        return [*buffered, *(event for event in parsed if event is not None)]
