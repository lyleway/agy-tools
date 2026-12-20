"""The PreInvocation hook's answer to a command typed in a session (`agy-auto --inline`).

The reply carries the answer as an error row and ends the turn, so the model is not called for the
command. (agy itself still names a new conversation after its first message, with one small call
of its own.) Only the first invocation of a turn is looked at: the ones after it (the model's own
tool steps) carry the same user message again.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.hooks::ACCOUNT_ENV, EVENTS_ENV, PASSTHROUGH_ENV (POS: agy 钩子配置)
- agylib.inline_accounts::Roster, load_roster (POS: 会话内看到的账号)
- agylib.inline_actions::Session, swap, weight (POS: 会话内账号命令的执行)
- agylib.inline_commands (POS: 会话内命令解析)
- agylib.inline_doctor::Health, collect_health, report (POS: 会话内的自检)
- agylib.inline_stats::answer (POS: 会话内的用量统计)
- agylib.inline_view (POS: 会话内命令的文案与排版)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.selection::family_of (POS: 换号选择)
- agylib.stats_query::Query (POS: 用量报告的选项)
[OUTPUT]
- respond: 对一次 PreInvocation 事件的回答；不是 agy-auto 的命令则返回 None
- run: `agy-auto --inline` 的入口
[POS] 会话内命令的钩子入口。把用户输入的命令解析、执行并包成钩子回复；出了意外也只回一句说明，
      不让命令落到模型上。
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from agylib import inline_view as view
from agylib.accounts import AccountStore
from agylib.errors import UserFacingError
from agylib.hooks import ACCOUNT_ENV, EVENTS_ENV, PASSTHROUGH_ENV
from agylib.inline_accounts import Roster, load_roster
from agylib.inline_actions import Session, swap, weight
from agylib.inline_commands import (
    Command,
    Doctor,
    Help,
    ListAccounts,
    Misused,
    SetWeight,
    ShowStats,
    Swap,
    parse,
)
from agylib.inline_doctor import Health, collect_health, report
from agylib.inline_stats import answer
from agylib.journal import Journal
from agylib.selection import family_of
from agylib.stats_query import Query

# The report a `/stats` asks for, as the text to show.
StatsReader = Callable[[Query], str]

_HOOK_EVENT = "PreInvocation"
_FIRST_INVOCATION = 0
_FAILED = "agy管家 没能处理这个命令，请稍后再试"


def _text(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    return value if isinstance(value, str) else ""


def _session_of(payload: Mapping[str, object], environ: Mapping[str, str]) -> Session:
    events = environ.get(EVENTS_ENV, "")
    return Session(
        conversation_id=_text(payload, "conversationId"),
        model_name=_text(payload, "modelName"),
        account=environ.get(ACCOUNT_ENV, ""),
        events_file=Path(events) if events else None,
        one_shot=bool(environ.get(PASSTHROUGH_ENV)),
    )


def _answer(
    command: Command,
    session: Session,
    roster: Callable[[], Roster],
    health: Callable[[], Health],
    stats: StatsReader,
    weights_file: Path | None,
) -> str:
    match command:
        case ListAccounts():
            return view.accounts(roster(), session.account, family_of(session.model_name))
        case Swap(target):
            return swap(session, roster, target)
        case SetWeight(target, typed):
            return weight(roster(), target, typed, weights_file)
        case Doctor():
            return report(session, roster(), health())
        case ShowStats(query):
            return stats(query)
        case Misused(usage):
            return view.misused(usage)
        case Help():
            return view.help_text()


def _reply(text: str) -> str:
    step = {"errorMessage": {"userMessage": text}}
    return json.dumps({"injectSteps": [step], "terminationBehavior": "terminate"})


def respond(
    raw_payload: str,
    environ: Mapping[str, str],
    roster: Callable[[], Roster],
    health: Callable[[], Health],
    journal: Journal,
    stats: StatsReader,
    weights_file: Path | None = None,
) -> str | None:
    """The hook's stdout for one event; None when it is not a command of ours."""
    try:
        payload: object = json.loads(raw_payload)
    except ValueError:
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("hookEventName") != _HOOK_EVENT
        or payload.get("invocationNum") != _FIRST_INVOCATION
    ):
        return None
    command = parse(_text(payload, "lastUserInput"))
    if command is None:
        return None
    session = _session_of(payload, environ)
    try:
        return _reply(_answer(command, session, roster, health, stats, weights_file))
    except UserFacingError as exc:
        journal.record(exc.for_journal())
        return _reply(view.refusal(str(exc)))
    except Exception as exc:
        # Whatever went wrong, the command must not fall through to the model.
        journal.record(f"会话内命令 {command!r} 出错: {exc!r}")
        return _reply(view.refusal(_FAILED))


def run() -> int:
    """Entry of `agy-auto --inline`: print the reply and return 0 for one of our commands.

    Returns 1 with nothing printed for anything else, so the hook goes on as if this had not
    been asked.
    """
    reply = respond(
        sys.stdin.buffer.read().decode("utf-8", "replace"),
        os.environ,
        lambda: load_roster(AccountStore(), time.time()),
        lambda: collect_health(os.environ),
        Journal(),
        answer,
    )
    if reply is None:
        return 1
    print(reply)
    return 0
