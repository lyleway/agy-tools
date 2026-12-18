"""agy-core's `hud` command: whether sessions show the HUD below agy's status line.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.hud_setting::is_enabled, set_enabled (POS: HUD 开关)
[OUTPUT]
- set_hud: `hud [on|off]` 命令
[POS] agy-core 的 HUD 命令。打开或关闭会话的 HUD，并报告现在是开是关；已在运行的会话在 agy
      下一次启动（含自动换号）时生效。
"""

from __future__ import annotations

import argparse

from agylib.cli_env import Environment, emit
from agylib.hud_setting import is_enabled, set_enabled


def set_hud(args: argparse.Namespace, env: Environment) -> int:
    if args.mode:
        set_enabled(env.hud_file, args.mode == "on")
    emit({"enabled": is_enabled(env.hud_file)})
    return 0
