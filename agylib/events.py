"""What agy's hooks tell the supervisor: Stop events, and the user's requests to move the session.

[INPUT] 无项目内依赖
[OUTPUT]
- parse_event / classify: 解析并分类 Stop 事件
- StopEvent / Verdict: 事件与判定结果
- SwapRequest / swap_request_line: 用户在会话里要求换号（/swap），及钩子写进事件文件的那一行
- SessionEvent / parse_session_event: 事件文件里的一行：Stop 事件或换号请求
- ConnectionProblem / connection_problem_of: 事件携带的连接故障（认证失败、资格检查的网络故障）
  及其判定
- EventTail: 增量读取事件文件
- reset_hint / reset_seconds: 从错误信息里取出「Resets in …」的剩余时间文字及其秒数
[POS] 钩子事件解析。解析 agy 钩子送来的 Stop 事件并判定是否额度耗尽（个人额度，或 Claude / GPT
      共用的第三方额度）或遇到连接故障，解析用户在会话里发出的换号请求，按行增量读取事件文件。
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

# The signature agy uses for an exhausted quota, the gRPC status in the Stop event and the
# transport wrapper carrying it. Matching these stable structures with quota semantics instead
# of whole sentences keeps classification working when agy rewords its messages.
_QUOTA_SIGNATURE = re.compile(
    r"(?:RESOURCE_EXHAUSTED\s*\(\s*code\s*429\s*\)|ResourceExhausted\s*,\s*HTTP\s+429)",
    re.IGNORECASE,
)
_QUOTA_WORDING = re.compile(r"\b(?:quota|usage[- ]limit)\b", re.IGNORECASE)
_LIMIT_FAMILY = re.compile(r"\b(?:third[- ]party|claude|gpt)\b", re.IGNORECASE)
_SUSPECT = re.compile(r"RESOURCE_EXHAUSTED|\b429\b|quota", re.IGNORECASE)
_RESET = re.compile(r"Resets in ((?:\d+[hms])+)", re.IGNORECASE)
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
    THIRD_PARTY = "third_party"  # the Claude / GPT limit: the session moves on too
    SUSPECT = "suspect"


# How agy words the end of a turn that a PreInvocation hook cut short with its own reply.
_HOOK_REPLY = "TERMINAL_CUSTOM_HOOK"


@dataclass(frozen=True)
class StopEvent:
    conversation_id: str
    model_name: str
    termination_reason: str
    error: str
    last_user_input: str = ""
    transcript_path: str = ""
    fully_idle: bool = True

    @property
    def ended_by_hook(self) -> bool:
        """A command typed in the session was answered by a hook: no model call was made."""
        return self.termination_reason == _HOOK_REPLY


@dataclass(frozen=True)
class SwapRequest:
    """The user asked from inside the session (`/swap`) to move it to another account."""

    conversation_id: str
    model_name: str
    # The account asked for; empty leaves the choice to the user's weights and the quota.
    target: str = ""


SessionEvent = StopEvent | SwapRequest

_SWAP_REQUEST = "SwapRequest"


def _payload(line: str) -> dict[str, object] | None:
    try:
        payload: object = json.loads(line)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _text(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    return value if isinstance(value, str) else ""


def parse_event(line: str) -> StopEvent | None:
    """A Stop event from one payload line; None for anything else."""
    payload = _payload(line)
    if payload is None or payload.get("hookEventName") != "Stop":
        return None
    raw_fully_idle = payload.get("fullyIdle")
    return StopEvent(
        conversation_id=_text(payload, "conversationId"),
        model_name=_text(payload, "modelName"),
        termination_reason=_text(payload, "terminationReason"),
        error=_text(payload, "error"),
        last_user_input=_text(payload, "lastUserInput"),
        transcript_path=_text(payload, "transcriptPath"),
        fully_idle=raw_fully_idle if isinstance(raw_fully_idle, bool) else True,
    )


def swap_request_line(request: SwapRequest) -> str:
    """The line the PreInvocation hook appends to the events file for `request`."""
    return json.dumps(
        {
            "hookEventName": _SWAP_REQUEST,
            "conversationId": request.conversation_id,
            "modelName": request.model_name,
            "target": request.target,
        },
        ensure_ascii=False,
    )


def parse_session_event(line: str) -> SessionEvent | None:
    """A Stop event or a swap request from one line of the events file; None for anything else."""
    if (stop := parse_event(line)) is not None:
        return stop
    payload = _payload(line)
    if payload is None or payload.get("hookEventName") != _SWAP_REQUEST:
        return None
    return SwapRequest(
        conversation_id=_text(payload, "conversationId"),
        model_name=_text(payload, "modelName"),
        target=_text(payload, "target"),
    )


def _quota_verdict(error: str) -> Verdict | None:
    """The quota limit `error` reports, or None when it is not a quota exhaustion.

    A quota error carries agy's 429 signature and either a quota / usage-limit wording or a
    reset countdown (the fallback for a reworded message). The Claude / GPT limit is named by
    the text when it mentions third-party models; otherwise the account's own limit is assumed,
    and `exhausted_by` still judges Claude / GPT by the running model's family.
    """
    if not _QUOTA_SIGNATURE.search(error):
        return None
    if not (_QUOTA_WORDING.search(error) or reset_hint(error) is not None):
        return None
    if _LIMIT_FAMILY.search(error):
        return Verdict.THIRD_PARTY
    return Verdict.QUOTA


def classify(event: StopEvent) -> Verdict:
    if event.termination_reason != "ERROR":
        return Verdict.IGNORE
    if (verdict := _quota_verdict(event.error)) is not None:
        return verdict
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
        self._pending: list[SessionEvent] = []

    def requeue(self, events: Sequence[SessionEvent]) -> None:
        """Preserve unconsumed events ahead of future reads after an early handler exit."""
        if events:
            self._pending = [*events, *self._pending]

    def poll(self) -> list[SessionEvent]:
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
            parse_session_event(line)
            for line in chunk[:complete].decode("utf-8", "replace").splitlines()
        )
        return [*buffered, *(event for event in parsed if event is not None)]
