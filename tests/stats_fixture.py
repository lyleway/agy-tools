"""Conversation databases as agy keeps them, built byte by byte for the usage statistics tests."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from agylib.stats_records import Call

# The step types that call a model (its reply, and the summary of a long conversation), and the
# statuses agy gives a step (DONE, CLEARED).
MODEL_REQUEST = 15
CHECKPOINT = 23
DONE, CLEARED = 3, 5
# A step type that is no call of a model, whatever its metadata holds.
GENERIC = 132

# Noon of a Friday, UTC: the tests' own days are counted from here.
NOON_MS = int(datetime(2026, 12, 18, 12, tzinfo=timezone.utc).timestamp() * 1000)
HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS


def varint(value: int) -> bytes:
    out = bytearray()
    while True:
        low = value & 0x7F
        value >>= 7
        if value:
            out.append(low | 0x80)
        else:
            out.append(low)
            return bytes(out)


def field(number: int, value: int | bytes | str) -> bytes:
    """One field: a number is a varint, bytes (or text) are length-delimited."""
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    payload = value.encode() if isinstance(value, str) else value
    return varint(number << 3 | 2) + varint(len(payload)) + payload


def timestamp(ms: int) -> bytes:
    return field(1, ms // 1000) + field(2, ms % 1000 * 1_000_000)


def usage(call: Call) -> bytes:
    parts = [field(1, call.model), field(2, call.input), field(3, call.output)]
    if call.cache_read:
        parts.append(field(5, call.cache_read))
    if call.thinking:
        parts += [field(9, call.output - call.thinking), field(10, call.thinking)]
    return b"".join(parts)


def step_metadata(call: Call, *, started_ms: int | None = None) -> bytes:
    """A step's metadata: when it began and was done (a request takes a few seconds), its usage.

    The first text comes `call.wait_ms` after the beginning and the text ends `call.stream_ms`
    after that; a call without either has no such time in its record.
    """
    began = call.time_ms - 5000 if started_ms is None else started_ms
    first = began + call.wait_ms
    return b"".join(
        [
            field(1, timestamp(began)),
            field(6, timestamp(first)) if call.wait_ms or call.stream_ms else b"",
            field(7, timestamp(first + call.stream_ms)) if call.stream_ms else b"",
            field(8, timestamp(call.time_ms)),
            field(9, usage(call)),
        ]
    )


def generation(model: int, label: str = "", model_id: str = "") -> bytes:
    """A generation record, which names the model a request ran on."""
    body = field(3, model) + field(4, field(1, model))
    if model_id:
        body += field(19, model_id)
    if label:
        body += field(21, label)
    return field(1, body)


def call(
    when_ms: int = NOON_MS,
    *,
    model: int = 1532,
    input: int = 100,
    output: int = 50,
    cache_read: int = 0,
    thinking: int = 0,
    wait_ms: int = 0,
    stream_ms: int = 0,
) -> Call:
    return Call(when_ms, model, input, output, cache_read, thinking, wait_ms, stream_ms)


def make_database(
    path: Path,
    steps: Iterable[tuple[int, int, bytes | None]] = (),
    names: Mapping[int, tuple[str, str]] | None = None,
    *,
    generations: Iterable[bytes] = (),
) -> Path:
    """A conversation database holding `steps` (type, status, metadata) and the model `names`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE steps (idx INTEGER PRIMARY KEY, step_type INTEGER NOT NULL, "
            "status INTEGER NOT NULL, has_subtrajectory INTEGER NOT NULL DEFAULT 0, "
            "metadata BLOB, step_payload BLOB)"
        )
        conn.execute("CREATE TABLE gen_metadata (idx INTEGER PRIMARY KEY, data BLOB, size INTEGER)")
        conn.executemany(
            "INSERT INTO steps (idx, step_type, status, metadata) VALUES (?, ?, ?, ?)",
            [(i, kind, status, meta) for i, (kind, status, meta) in enumerate(steps)],
        )
        records = [generation(model, *name) for model, name in (names or {}).items()]
        records.extend(generations)
        conn.executemany(
            "INSERT INTO gen_metadata (idx, data, size) VALUES (?, ?, ?)",
            [(i, data, len(data)) for i, data in enumerate(records)],
        )
    return path


def database_of_calls(
    path: Path,
    calls: Iterable[Call],
    names: Mapping[int, tuple[str, str]] | None = None,
    *,
    status: int = DONE,
) -> Path:
    """A database where each of `calls` is one finished model request."""
    return make_database(
        path, [(MODEL_REQUEST, status, step_metadata(item)) for item in calls], names
    )


def add_call(path: Path, item: Call, status: int = DONE) -> None:
    """One more finished model request in an existing database, as agy writes one while it runs."""
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        (index,) = conn.execute("SELECT COALESCE(MAX(idx), -1) + 1 FROM steps").fetchone()
        conn.execute(
            "INSERT INTO steps (idx, step_type, status, metadata) VALUES (?, ?, ?, ?)",
            (index, MODEL_REQUEST, status, step_metadata(item)),
        )


def foreign_database(path: Path) -> Path:
    """A database that is not one of agy's conversations."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT)")
    return path
