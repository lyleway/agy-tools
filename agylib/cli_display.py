"""agy-core's `hud` and `title` commands: what supervised sessions add to agy's own screen.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.display_switch::is_enabled, set_enabled (POS: 会话显示开关)
[OUTPUT]
- set_hud: `hud [on|off]` 命令
- set_title: `title [on|off]` 命令
[POS] agy-core 的显示命令。打开或关闭会话的 HUD、终端标题，并报告现在是开是关；已在运行的会话在
      agy 下一次启动（含自动换号）时生效。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agylib.cli_env import Environment, emit
from agylib.display_switch import is_enabled, set_enabled


def _switch(args: argparse.Namespace, path: Path) -> int:
    if args.mode:
        set_enabled(path, args.mode == "on")
    emit({"enabled": is_enabled(path)})
    return 0


def set_hud(args: argparse.Namespace, env: Environment) -> int:
    return _switch(args, env.hud_file)


def set_title(args: argparse.Namespace, env: Environment) -> int:
    return _switch(args, env.title_file)
