"""agy-core's `terminal` command: the agy管家 commands in the terminal, shown, set up and removed.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.terminal_setup::install, status, uninstall (POS: 终端命令)
[OUTPUT]
- ACTIONS: `terminal` 命令的子动作
- run_terminal: `terminal [status|install|uninstall]` 命令
[POS] agy-core 的终端命令。让终端里的 agy 经过 agy-auto、把 agy-auto 与 agy-core 放到命令行里，
      或者撤销；每个动作都回报修改后的现状，不支持的系统只回报 `supported: false`。
"""

from __future__ import annotations

import argparse

from agylib import terminal_setup
from agylib.cli_env import Environment, emit

ACTIONS = ("status", "install", "uninstall")


def run_terminal(args: argparse.Namespace, env: Environment) -> int:
    setup = env.terminal
    if args.action == "install":
        current = terminal_setup.install(setup)
    elif args.action == "uninstall":
        current = terminal_setup.uninstall(setup)
    elif not setup.supported:
        emit({"supported": False})
        return 0
    else:
        current = terminal_setup.status(setup)
    emit({"supported": True, **current.to_json()})
    return 0
