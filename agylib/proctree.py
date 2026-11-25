"""Process-tree helpers: stopping agy must not leave its helper processes behind.

[INPUT]
- agylib._platform (POS: 平台进程树实现)
[OUTPUT]
- descendants / detached_children / live_pids / reap: 列出、检测独立进程并回收后代进程
[POS] 进程树工具。取进程的后代并回收，确保停止 agy 不留辅助进程，并识别后台脚本子进程。
"""

from __future__ import annotations

from collections.abc import Iterable

from agylib import _platform


def descendants(root: int) -> list[int]:
    """Live descendants of `root`, deepest first (a parent is never listed before its child)."""
    return _platform.descendants(root)


def detached_children(parent: int) -> set[int]:
    """Live detached direct children of `parent`."""
    return _platform.detached_children(parent)


def live_pids(pids: Iterable[int]) -> set[int]:
    """Subset of `pids` that still exist and are live."""
    return _platform.live_pids(pids)


def reap(pids: Iterable[int], grace_seconds: float) -> None:
    """Stop the processes still alive, escalating after `grace_seconds`."""
    _platform.reap(pids, grace_seconds)
