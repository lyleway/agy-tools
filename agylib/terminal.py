"""Terminal hygiene around agy child processes.

[INPUT]
- agylib._platform (POS: 平台分发入口)
[OUTPUT]
- sane: 复位终端
[POS] 终端复位。agy 子进程被杀或崩溃后复位终端模式。
"""

from __future__ import annotations

from agylib import _platform


def sane() -> None:
    """Reset terminal modes after a killed or crashed agy child."""
    _platform.terminal_sane()
