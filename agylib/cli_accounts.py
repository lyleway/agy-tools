"""agy-core's commands that say something about one account: its weight, alias and subscription.

[INPUT]
- agylib.account_aliases (POS: 账号别名)
- agylib.account_subscriptions (POS: 账号订阅档案)
- agylib.account_weights (POS: 账号权重)
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
[OUTPUT]
- listed: 账号在名单里则返回 True，否则输出错误并返回 False
- add_account_commands: 把 weight、alias、subscription 命令登记到命令行解析器
[POS] agy-core 的账号属性命令。查看或设置一个账号的权重、别名、订阅套餐与付款信息。
"""

from __future__ import annotations

import argparse

from agylib import account_aliases, account_subscriptions, account_weights
from agylib.account_subscriptions import Subscription, SubscriptionError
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


_SUBSCRIPTION_FIELDS = ("plan", "price", "period", "next_payment", "payment_card")


def _subscription_json(subscription: Subscription | None) -> dict[str, object]:
    return {"subscription": None if subscription is None else subscription.to_json()}


def _period_argument(value: str) -> str:
    if value in account_subscriptions.PERIODS:
        return value
    raise argparse.ArgumentTypeError("choose month or year, or '' to clear it")


def _subscription(args: argparse.Namespace, env: Environment) -> int:
    if not listed(args.email, env):
        return 1
    path = env.account_subscriptions_file
    provided: dict[str, str | None] = {
        field: getattr(args, field) for field in _SUBSCRIPTION_FIELDS
    }
    changing = any(value is not None for value in provided.values())
    if args.clear:
        if changing:
            raise SubscriptionError("--clear 不能和其他订阅字段一起使用")
        account_subscriptions.set_subscription(args.email, path=path)
        emit(_subscription_json(None))
        return 0

    current = account_subscriptions.load_subscriptions(path).get(args.email, Subscription())
    if changing:
        values = {
            field: value if value is not None else getattr(current, field)
            for field, value in provided.items()
        }
        saved = account_subscriptions.set_subscription(args.email, path=path, **values)
        emit(_subscription_json(None if saved.empty else saved))
        return 0
    emit(_subscription_json(None if current.empty else current))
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

    subscription = commands.add_parser(
        "subscription", help="show or set an account's subscription and payment details"
    )
    subscription.add_argument("email")
    subscription.add_argument("--plan", help="plan name, e.g. 'Google AI Pro (5 TB)'; '' clears it")
    subscription.add_argument("--price", help="price with currency, e.g. '¥720'; '' clears it")
    subscription.add_argument(
        "--period",
        type=_period_argument,
        metavar="month|year",
        help="month or year; '' clears it",
    )
    subscription.add_argument(
        "--next-payment",
        help="next payment date as YYYY-MM-DD, e.g. 2027-01-08; '' clears it",
    )
    subscription.add_argument(
        "--payment-card",
        help="payment card label or last digits (never a full number); '' clears it",
    )
    subscription.add_argument("--clear", action="store_true", help="remove all saved details")
    subscription.set_defaults(run=_subscription)
