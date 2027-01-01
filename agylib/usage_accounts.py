"""Which account a supervised session ran as, and when; usage statistics attribute requests by it.

agy stores no account in its conversation databases, and one conversation may move to another
account when quota runs out or the user swaps. The supervisor knows every launch's account and
conversation; it appends a small record before starting agy. The statistics read those records
once and attribute each request to the account active at its timestamp.

[INPUT]
- agylib.paths::USAGE_ACCOUNTS_FILE (POS: 文件路径常量)
- agylib.state_file::wait_exclusive (POS: 共享状态文件)
[OUTPUT]
- AccountSpan: 一个对话自某时刻起使用的账号
- AccountJournal: 追加一条归属记录、删除某个对话的全部归属，或读出全部记录的索引
- SpanIndex: 全部归属按对话查账号与摘要
- AccountRecorder: 监管器启动与换号时记录归属，新会话的对话号出现后回填
- conversation_from_args: 从 agy 的启动参数里取出对话号
[POS] 用量账号归属。只记录对话号、账号邮箱与开始时刻，不读对话内容，也不联网。
"""

from __future__ import annotations

import bisect
import contextlib
import hashlib
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib.paths import USAGE_ACCOUNTS_FILE
from agylib.state_file import wait_exclusive

_RECORD_WAIT_SECONDS = 2.0
_EMPTY_STAMP = hashlib.sha256(b"[]").hexdigest()


@dataclass(frozen=True, slots=True)
class AccountSpan:
    """The account a conversation used from `started_ms` until the next span."""

    started_ms: int
    account: str


def _parse(line: str) -> tuple[str, AccountSpan] | None:
    try:
        raw: object = json.loads(line)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    conversation = raw.get("conversation")
    account = raw.get("account")
    started = raw.get("started_ms")
    if (
        not isinstance(conversation, str)
        or not conversation
        or not isinstance(account, str)
        or not account
        or isinstance(started, bool)
        or not isinstance(started, int)
        or started <= 0
    ):
        return None
    return conversation, AccountSpan(started, account)


class SpanIndex:
    """All attribution records read once, with fast lookup by conversation and timestamp."""

    def __init__(self, spans: dict[str, tuple[AccountSpan, ...]]) -> None:
        self._timeline: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
        self._stamps: dict[str, str] = {}
        for conversation, records in spans.items():
            merged = _coalesce(records)
            if not merged:
                continue
            self._timeline[conversation] = (
                tuple(span.started_ms for span in merged),
                tuple(span.account for span in merged),
            )
            canonical = json.dumps(
                [[span.started_ms, span.account] for span in merged],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            self._stamps[conversation] = hashlib.sha256(canonical).hexdigest()

    def spans(self, conversation: str) -> tuple[AccountSpan, ...]:
        starts, accounts = self._timeline.get(conversation, ((), ()))
        return tuple(
            AccountSpan(start, account) for start, account in zip(starts, accounts, strict=True)
        )

    def stamp(self, conversation: str) -> str:
        """Changes whenever the attribution for `conversation` changes, so its data is re-read."""
        return self._stamps.get(conversation, _EMPTY_STAMP)

    def account_at(self, conversation: str, time_ms: int) -> str:
        """The account active for `conversation` at `time_ms`; empty when no record covers it."""
        starts, accounts = self._timeline.get(conversation, ((), ()))
        if not starts:
            return ""
        index = bisect.bisect_right(starts, time_ms) - 1
        return accounts[index] if index >= 0 else ""


def _coalesce(records: Sequence[AccountSpan]) -> tuple[AccountSpan, ...]:
    ordered = sorted(records, key=lambda span: span.started_ms)
    merged: list[AccountSpan] = []
    for span in ordered:
        if merged and merged[-1].account == span.account:
            continue
        if merged and merged[-1].started_ms == span.started_ms:
            merged[-1] = span  # the later record wins when two were written for one moment
        else:
            merged.append(span)
    return tuple(merged)


class AccountJournal:
    """The append-only attribution file shared by every supervisor on this machine."""

    def __init__(self, path: Path = USAGE_ACCOUNTS_FILE) -> None:
        self._path = path
        self._lock_path = path.with_suffix(".lock")

    @property
    def path(self) -> Path:
        return self._path

    def record(self, conversation: str, account: str, started_ms: int) -> bool:
        """Append one attribution record; False when it is invalid or could not be written."""
        if not conversation or not account or started_ms <= 0:
            return False
        line = (
            json.dumps(
                {
                    "conversation": conversation,
                    "account": account,
                    "started_ms": started_ms,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        )
        try:
            with wait_exclusive(self._lock_path, _RECORD_WAIT_SECONDS) as held:
                if not held:
                    return False
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
                    handle.flush()
                    os.fsync(handle.fileno())
            return True
        except OSError:
            return False

    def forget(self, conversation: str) -> bool:
        """Drop every record of `conversation`; True when none remain or the file is absent."""
        if not conversation:
            return False
        try:
            with wait_exclusive(self._lock_path, _RECORD_WAIT_SECONDS) as held:
                if not held:
                    return False
                if not self._path.is_file():
                    return True
                kept: list[str] = []
                changed = False
                with self._path.open(encoding="utf-8") as handle:
                    for line in handle:
                        parsed = _parse(line) if line.strip() else None
                        if parsed is not None and parsed[0] == conversation:
                            changed = True
                            continue
                        kept.append(line)
                if not changed:
                    return True
                staged = self._path.with_name(f"{self._path.name}.{os.getpid()}.tmp")
                try:
                    with staged.open("w", encoding="utf-8") as handle:
                        handle.writelines(kept)
                        handle.flush()
                        os.fsync(handle.fileno())
                    staged.replace(self._path)
                except OSError:
                    with contextlib.suppress(OSError):
                        staged.unlink(missing_ok=True)
                    return False
            return True
        except OSError:
            return False

    def index(self) -> SpanIndex:
        """Read every record now; damaged lines are skipped, an absent file has no spans."""
        collected: dict[str, list[AccountSpan]] = {}
        try:
            with self._path.open(encoding="utf-8") as handle:
                for line in handle:
                    parsed = _parse(line) if line.strip() else None
                    if parsed is not None:
                        conversation, span = parsed
                        collected.setdefault(conversation, []).append(span)
        except OSError:
            pass
        return SpanIndex({key: tuple(value) for key, value in collected.items()})


def conversation_from_args(args: Sequence[str]) -> str:
    """The conversation named on agy's command line, if it names one."""
    for index, token in enumerate(args):
        if token.startswith("--conversation="):
            return token.partition("=")[2]
        if token == "--conversation" and index + 1 < len(args):
            return args[index + 1]
    return ""


def _now_ms() -> int:
    return int(time.time() * 1000)


class AccountRecorder:
    """Writes the running account's span before agy starts, retrying a pending bind when needed."""

    def __init__(
        self,
        journal: AccountJournal | None = None,
        *,
        clock: Callable[[], int] = _now_ms,
    ) -> None:
        self._journal = journal
        self._clock = clock
        self._pending: tuple[str, int, str] | None = None

    def launched(self, account: str, conversation_id: str = "") -> None:
        """A fresh agy starts on `account`; name the conversation now, or bind it when known."""
        if self._journal is None or not account:
            self._pending = None
            return
        self._pending = (account, self._clock(), conversation_id)
        self._flush()

    def relaunched(self, account: str, conversation_id: str) -> None:
        """A switched agy starts on `account` in a known conversation."""
        self.launched(account, conversation_id)

    def bind(self, conversation_id: str) -> None:
        """A new session learned its conversation id; fill it in and retry a failed write."""
        if self._pending is not None and not self._pending[2] and conversation_id:
            account, started, _ = self._pending
            self._pending = (account, started, conversation_id)
        self._flush()

    def _flush(self) -> None:
        if self._pending is None or self._journal is None:
            return
        account, started, conversation = self._pending
        if conversation and self._journal.record(conversation, account, started):
            self._pending = None
