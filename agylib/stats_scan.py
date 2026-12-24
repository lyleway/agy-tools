"""Read the model requests out of one of agy's conversation databases, without ever writing to it.

A model request is a step of one of two kinds, whatever state the step is in: the model's reply,
or the summary agy has the model make of a long conversation (a checkpoint, which takes tokens
as a reply does). agy marks the steps it has cleared out of a conversation (status "cleared") and
keeps their usage, so counting only the finished ones would leave most of a long conversation's
usage out. Requests are summed into quarter-hour buckets per account and model: the offset of
every time zone is a whole number of quarters, so the sums are exact for the days of any zone
and a long conversation stays a few dozen rows.

[INPUT]
- agylib.stats_records::ModelName, read_call, read_model_name (POS: 用量记录的含义)
- agylib.stats_wire::WireError (POS: protobuf 字段读取)
[OUTPUT]
- BUCKET_MS / Row / AccountRows: 汇总的时间粒度、一行汇总与某个账号的全部汇总行
- DatabaseUsage / Unreadable: 读出的用量，或读不了的原因（暂时的，还是格式不认识）
- scan_database: 只读地读出一个对话库里的全部模型请求，按账号归组（缺归属为空账号）
- version_stamp: 对话库有没有变过的凭证
[POS] 对话库的读取。把 agy 保存的步骤记录汇总成按时间段与模型的几行数字。
"""

from __future__ import annotations

import contextlib
import sqlite3
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib.stats_records import Call, ModelName, read_call, read_model_name
from agylib.stats_wire import WireError

# A quarter of an hour.
BUCKET_MS = 900_000
# (bucket, model number, requests, input, output, cache read, thinking,
#  requests whose wait is known, their wait in ms,
#  output tokens of the requests whose stream time is known, their stream time in ms)
Row = tuple[int, int, int, int, int, int, int, int, int, int, int]

# The kinds of step that call a model, as agy's own step type enum numbers them: the model's reply
# and the summary of a long conversation. No other kind of step records usage.
_PLANNER_RESPONSE, _CHECKPOINT = 15, 23
_SELECT_REQUESTS = (
    f"SELECT metadata FROM steps WHERE step_type IN ({_PLANNER_RESPONSE}, {_CHECKPOINT})"
)
_BUSY_SECONDS = 0.5
# The clock is looked at this often while reading, so a deadline is kept to within a moment.
_CLOCK_EVERY = 256
_MISSING_LAYOUT = ("no such table", "no such column")


@dataclass(slots=True)
class _Sum:
    requests: int = 0
    input: int = 0
    output: int = 0
    cache_read: int = 0
    thinking: int = 0
    timed: int = 0
    wait_ms: int = 0
    streamed: int = 0
    stream_ms: int = 0

    def add(self, call: Call) -> None:
        self.requests += 1
        self.input += call.input
        self.output += call.output
        self.cache_read += call.cache_read
        self.thinking += call.thinking
        if call.wait_ms:
            self.timed += 1
            self.wait_ms += call.wait_ms
        if call.stream_ms:
            self.streamed += call.output
            self.stream_ms += call.stream_ms

    def row(self, bucket: int, model: int) -> Row:
        return (
            bucket,
            model,
            self.requests,
            self.input,
            self.output,
            self.cache_read,
            self.thinking,
            self.timed,
            self.wait_ms,
            self.streamed,
            self.stream_ms,
        )


@dataclass(frozen=True, slots=True)
class AccountRows:
    # The account the requests ran as; empty when no attribution covers them.
    account: str
    rows: tuple[Row, ...]


@dataclass(frozen=True, slots=True)
class DatabaseUsage:
    # Attributed accounts first, unattributed last.
    accounts: tuple[AccountRows, ...]
    # The names found for the models its rows use that the caller did not know yet.
    names: Mapping[int, ModelName]
    # Steps that looked like requests but could not be read, so are not in `accounts`.
    damaged: int

    @property
    def rows(self) -> tuple[Row, ...]:
        """Every summed row of every account, in account order."""
        return tuple(row for block in self.accounts for row in block.rows)


@dataclass(frozen=True, slots=True)
class Unreadable:
    # True when trying again later may work (busy, vanished, out of time); False when this is
    # not a layout this code knows, which only a change of the file can alter.
    transient: bool


def version_stamp(path: Path) -> str | None:
    """Different whenever the database or its write-ahead log was changed; None when it is gone."""
    try:
        main = path.stat()
    except OSError:
        return None
    try:
        log = path.with_name(f"{path.name}-wal").stat()
        written = f"{log.st_mtime_ns}:{log.st_size}"
    except OSError:
        written = "0:0"
    return f"{main.st_mtime_ns}:{main.st_size}:{written}"


def _learn_names(conn: sqlite3.Connection, wanted: set[int]) -> dict[int, ModelName]:
    found: dict[int, ModelName] = {}
    with contextlib.suppress(sqlite3.DatabaseError):
        for (data,) in conn.execute("SELECT data FROM gen_metadata"):
            named = read_model_name(data) if isinstance(data, bytes) else None
            if named is not None and named[0] in wanted and named[0] not in found:
                found[named[0]] = named[1]
                if len(found) == len(wanted):
                    break
    return found


def _read(
    conn: sqlite3.Connection,
    known: Mapping[int, ModelName],
    deadline: float | None,
    account_at: Callable[[int], str] | None,
) -> DatabaseUsage | Unreadable:
    columns = {str(column[1]) for column in conn.execute("PRAGMA table_info(steps)")}
    if not {"step_type", "metadata"} <= columns:
        return Unreadable(transient=False)
    sums: dict[tuple[str, int, int], _Sum] = {}
    damaged = 0
    steps = conn.execute(_SELECT_REQUESTS)
    for count, (metadata,) in enumerate(steps):
        if deadline is not None and count % _CLOCK_EVERY == 0 and time.monotonic() > deadline:
            return Unreadable(transient=True)
        if not isinstance(metadata, bytes):
            continue
        try:
            request = read_call(metadata)
        except WireError:
            damaged += 1
            continue
        if request is not None:
            account = account_at(request.time_ms) if account_at is not None else ""
            key = (account, request.time_ms // BUCKET_MS, request.model)
            sums.setdefault(key, _Sum()).add(request)
    if damaged and not sums:
        return Unreadable(transient=False)
    grouped: dict[str, list[Row]] = {}
    for (account, bucket, model), total in sorted(sums.items()):
        grouped.setdefault(account, []).append(total.row(bucket, model))
    accounts = tuple(
        AccountRows(account, tuple(rows))
        for account, rows in sorted(grouped.items(), key=lambda item: (item[0] == "", item[0]))
    )
    unnamed = {model for _, _, model in sums} - known.keys()
    return DatabaseUsage(accounts, _learn_names(conn, unnamed) if unnamed else {}, damaged)


def scan_database(
    path: Path,
    known: Mapping[int, ModelName],
    deadline: float | None = None,
    account_at: Callable[[int], str] | None = None,
) -> DatabaseUsage | Unreadable:
    """The requests in the database at `path`, read-only; `known` are the model names to skip.

    With a `deadline` (a `time.monotonic()` reading) a database that takes longer is given up as
    a transient failure, so a caller with little time never waits on a very large one. `account_at`
    gives the account active at a request's epoch milliseconds; without it all are unattributed.
    """
    uri = f"{path.resolve().as_uri()}?mode=ro"
    try:
        with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=_BUSY_SECONDS)) as conn:
            return _read(conn, known, deadline, account_at)
    except sqlite3.OperationalError as exc:
        return Unreadable(transient=not any(text in str(exc) for text in _MISSING_LAYOUT))
    except sqlite3.DatabaseError:
        return Unreadable(transient=False)
    except OSError:
        return Unreadable(transient=True)
