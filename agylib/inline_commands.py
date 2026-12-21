"""The commands a user types into an agy session that agy-auto answers by itself.

A message starting with `/` that names one of these never reaches the model: the PreInvocation
hook answers it and ends the turn. Anything else, including every other `/name` (agy's own
commands, the user's skills), is left to agy.

[INPUT]
- agylib.stats_query::Query, parse_options (POS: 用量报告的选项)
[OUTPUT]
- parse: 把用户输入的一行解析成命令；不是 agy-auto 的命令则返回 None
- ListAccounts / Swap / SetWeight / Doctor / ShowStats / Help / Misused: 各种命令
[POS] 会话内命令解析。只做文字到命令的转换，不碰账号、文件与进程。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from agylib.stats_query import Query, parse_options

# A command typed behind a second prefix is the same command: `/agy-bar swap` is `/swap`.
_PREFIXES = ("agy-auto", "agy-bar")
# Words that mean the command itself and are never looked for in an e-mail address: `ls` and its
# kin list the accounts, `next` is the best account. `refresh`, `cancel` and the flags name things
# `/swap` does not do (a switch happens at once), so they get the usage, not an account search.
_LIST_WORDS = frozenset({"ls", "list", "status", "?"})
_AUTOMATIC_WORDS = frozenset({"auto", "next"})
_WEIGHT_WORDS = frozenset({"weight", "priority", "wt"})
_UNSUPPORTED_WORDS = frozenset({"refresh", "cancel", "abort", "clear"})

SWAP_USAGE = "/swap [序号 | 别名 | 邮箱片段 | auto]"
WEIGHT_USAGE = "/weight <序号、别名或邮箱片段> <1-100>"
STATS_USAGE = (
    "/stats [today|7d|30d|all] [--model 名称] [--source cli|desktop]"
    " [--palette purple|green|cyan|amber] [--width 60-240] [--52w] [--plain] [--no-cache]"
)
_ACCOUNTS_USAGE = "/accounts"
_DOCTOR_USAGE = "/doctor"


@dataclass(frozen=True)
class ListAccounts:
    """Show every account with what is left of its quota."""


@dataclass(frozen=True)
class Swap:
    """Move the session to another account and reopen its conversation there."""

    # The account as typed (a number from the list, an alias, or part of an e-mail); empty
    # leaves the choice to the user's weights and the quota.
    target: str = ""


@dataclass(frozen=True)
class SetWeight:
    """Say how strongly automatic switching prefers an account (as typed; checked later)."""

    target: str
    weight: str


@dataclass(frozen=True)
class Doctor:
    """Report whether agy-auto is working for this session."""


@dataclass(frozen=True)
class ShowStats:
    """Report how much agy has been used."""

    query: Query


@dataclass(frozen=True)
class Help:
    """List the commands."""


@dataclass(frozen=True)
class Misused:
    """A command of ours typed the wrong way; `usage` is the right way."""

    usage: str


Command = ListAccounts | Swap | SetWeight | Doctor | ShowStats | Help | Misused


def _swap(args: Sequence[str]) -> Command:
    if not args:
        return ListAccounts()
    word = args[0].lower()
    if word in _WEIGHT_WORDS:
        return _weight(args[1:])
    if len(args) > 1 or word in _UNSUPPORTED_WORDS or word.startswith("-"):
        return Misused(SWAP_USAGE)
    if word in _LIST_WORDS:
        return ListAccounts()
    return Swap("" if word in _AUTOMATIC_WORDS else args[0])


def _weight(args: Sequence[str]) -> Command:
    return SetWeight(args[0], args[1]) if len(args) == 2 else Misused(WEIGHT_USAGE)


def _stats(args: Sequence[str]) -> Command:
    query = parse_options(args)
    return Misused(STATS_USAGE) if query is None else ShowStats(query)


def _only(command: Command, usage: str) -> Callable[[Sequence[str]], Command]:
    """A command that takes no arguments."""
    return lambda args: command if not args else Misused(usage)


_COMMANDS: dict[str, Callable[[Sequence[str]], Command]] = {
    "swap": _swap,
    "accounts": _only(ListAccounts(), _ACCOUNTS_USAGE),
    "weight": _weight,
    "doctor": _only(Doctor(), _DOCTOR_USAGE),
    "stats": _stats,
}


def parse(text: str) -> Command | None:
    """The command `text` is, or None when it is not one of ours (agy keeps it).

    Behind our own prefix nothing is left to agy: a name we do not know gets the list of commands.
    """
    words = text.split()
    if not words or not words[0].startswith("/"):
        return None
    name, args = words[0][1:].lower(), words[1:]
    prefixed = name in _PREFIXES
    if prefixed:
        if not args:
            return Help()
        name, args = args[0].lower(), args[1:]
    handler = _COMMANDS.get(name)
    if handler is not None:
        return handler(args)
    return Help() if prefixed else None
