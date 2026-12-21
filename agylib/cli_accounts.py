"""agy-core's commands that say something about one account: its weight and its alias.

[INPUT]
- agylib.account_aliases (POS: 账号别名)
- agylib.account_weights (POS: 账号权重)
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
[OUTPUT]
- listed: 账号在名单里则返回 True，否则输出错误并返回 False
- add_account_commands: 把 weight、alias 命令登记到命令行解析器
[POS] agy-core 的账号属性命令。查看或设置一个账号的权重与别名。
"""

from __future__ import annotations

import argparse

from agylib import account_aliases, account_weights
from agylib.accounts import load_accounts
from agylib.cli_env import Environment, emit


def listed(email: str, env: Environment) -> bool:
    """Whether `email` is in the account list; when it is not, the app is told so."""
    if email in load_accounts(env.accounts_file):
        return True
    emit({"error": f"账号 {email} 不在账号列表中"})
    return False


def _weight(args: argparse.Namespace, env: Environment) -> int:
    if not listed(args.email, env):
        return 1
    if args.weight is not None:
        account_weights.set_weight(args.email, args.weight, env.account_weights_file)
    weights = account_weights.load_weights(env.account_weights_file)
    emit({"weight": weights.get(args.email, account_weights.DEFAULT_WEIGHT)})
    return 0


def _alias(args: argparse.Namespace, env: Environment) -> int:
    if not listed(args.email, env):
        return 1
    if args.alias is not None:
        account_aliases.set_alias(args.email, args.alias, env.account_aliases_file)
    aliases = account_aliases.load_aliases(env.account_aliases_file)
    emit({"alias": aliases.get(args.email, "")})
    return 0


def add_account_commands(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    weight = commands.add_parser(
        "weight", help="show or set how strongly automatic switching prefers an account"
    )
    weight.add_argument("email")
    weight.add_argument(
        "weight",
        nargs="?",
        type=int,
        help=f"{account_weights.MIN_WEIGHT} to {account_weights.MAX_WEIGHT}, "
        f"{account_weights.DEFAULT_WEIGHT} by default; omitted: only report",
    )
    weight.set_defaults(run=_weight)

    alias = commands.add_parser(
        "alias", help="show or set the short name that stands for an account"
    )
    alias.add_argument("email")
    alias.add_argument(
        "alias",
        nargs="?",
        help=f"letters, digits, '.', '_' and '-', up to {account_aliases.MAX_LENGTH} characters, "
        "not only digits; an empty one takes the alias away; omitted: only report",
    )
    alias.set_defaults(run=_alias)
