"""agy-core's `compaction` command: which auto-compaction threshold sessions use.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.compaction::load_mode, save_mode (POS: 上下文压缩设置)
[OUTPUT]
- set_compaction: `compaction [recommended|default]` 命令
[POS] agy-core 的压缩命令。报告或切换会话的上下文自动压缩阈值；新会话立即生效，已运行的会话在
      agy 下一次启动（含换号）时生效。
"""

from __future__ import annotations

import argparse

from agylib.cli_env import Environment, emit
from agylib.compaction import load_mode, save_mode


def set_compaction(args: argparse.Namespace, env: Environment) -> int:
    if args.mode == "default":
        save_mode(env.compaction_file, "default")
    elif args.mode == "recommended":
        save_mode(env.compaction_file, "recommended")
    emit({"mode": load_mode(env.compaction_file)})
    return 0
