"""Small state files that several sessions share: read, replace in one step, and take turns on.

Every session reads and writes the same few files, so a reader must never meet half of a write,
and a job all of them would repeat (a check, a notice) is done by one of them at a time.

[INPUT]
- agylib._platform::DefaultFileLock (POS: 平台分发入口)
[OUTPUT]
- read_object / replace_object / update_object: 读取、整体替换、依次修改一个 JSON 状态文件
- try_exclusive / wait_exclusive: 同一时刻只让一个进程做某件事，抢不到时放弃或限时等待
[POS] 共享状态文件。多个会话读写同一份小状态时，不会读到写了一半的文件，也不会重复做同一件事。
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from agylib._platform import DefaultFileLock

_LOCK_POLL_SECONDS = 0.02


def read_object(path: Path) -> dict[str, object] | None:
    """The JSON object in `path`; None when it is missing, unreadable or not an object."""
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def replace_object(path: Path, payload: Mapping[str, object]) -> None:
    """Make `path` hold exactly `payload`, never a half of it. Raises OSError on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # One name per process: two writers never share a half-written file.
    staged = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        staged.write_text(json.dumps(payload), encoding="utf-8")
        staged.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)
        raise


def update_object(
    path: Path,
    change: Callable[[dict[str, object]], Mapping[str, object]],
    wait_seconds: float,
) -> bool:
    """Make `path` hold what `change` makes of its current object (an empty one when it has none).

    Editors take turns, so none of them loses another's edit. False, with nothing written, when
    another editor still held the file after `wait_seconds`. Raises OSError when it cannot write.
    """
    with wait_exclusive(path.with_suffix(".lock"), wait_seconds) as held:
        if held:
            replace_object(path, change(read_object(path) or {}))
        return held


@contextlib.contextmanager
def try_exclusive(lock_file: Path) -> Iterator[bool]:
    """True while this process alone holds `lock_file`; False when another one already does."""
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    lock = DefaultFileLock()
    with lock_file.open("a") as handle:
        if not lock.try_lock(handle, exclusive=True):
            yield False
            return
        try:
            yield True
        finally:
            lock.unlock(handle)


@contextlib.contextmanager
def wait_exclusive(lock_file: Path, wait_seconds: float) -> Iterator[bool]:
    """Like `try_exclusive`, but a lock another process holds is waited for up to `wait_seconds`."""
    deadline = time.monotonic() + wait_seconds
    while True:
        with try_exclusive(lock_file) as held:
            if held or time.monotonic() >= deadline:
                yield held
                return
        time.sleep(_LOCK_POLL_SECONDS)
