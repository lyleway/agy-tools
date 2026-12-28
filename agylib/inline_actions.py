"""What the account commands typed in a session do: ask for a move, set a weight.

[INPUT]
- agylib.account_weights::DEFAULT_WEIGHT, WeightError, set_weight (POS: 账号权重)
- agylib.events::SwapRequest, swap_request_line (POS: 钩子事件解析)
- agylib.inline_accounts::AccountRow, Roster, resolve (POS: 会话内看到的账号)
- agylib.inline_commands::WEIGHT_USAGE (POS: 会话内命令解析)
- agylib.inline_view (POS: 会话内命令的文案与排版)
- agylib.quota::bucket_key, bucket_pct (POS: 额度模型与解析)
- agylib.selection::family_of, need_of (POS: 换号选择)
[OUTPUT]
- Session: 命令是在哪个会话里输入的
- swap / set_weight: 换号与调整权重，返回要告诉用户的话
[POS] 会话内账号命令的执行。换号只做能立刻判断的检查，然后把请求交给监管会话的 agy-auto，由它
      去查额度并真正换号；没有监管的会话只会得到说明。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agylib import inline_view as view
from agylib.account_weights import DEFAULT_WEIGHT, WeightError, set_weight
from agylib.events import SwapRequest, swap_request_line
from agylib.inline_accounts import AccountRow, Ambiguous, Roster, resolve
from agylib.inline_commands import WEIGHT_USAGE
from agylib.quota import bucket_key, bucket_pct
from agylib.selection import Family, family_of, need_of

# What `int()` would also take (`1_0`, full-width digits) is not something a user means as a weight.
_WHOLE_NUMBER = re.compile(r"[+-]?[0-9]+")
_NO_CONVERSATION = "没能找到当前对话的记录，不能换号"
_NOT_SAVED = "没能把换号请求交给 agy管家，请再试一次"
_WINDOW_NAMES = {"5h": "5 小时", "weekly": "每周"}
_FAMILY_NAMES: dict[Family, str] = {"gemini": "Gemini", "claude": "Claude / GPT"}


@dataclass(frozen=True)
class Session:
    """The session a command was typed in, as far as the hook can tell."""

    conversation_id: str
    model_name: str
    # The account its agy runs on; empty when that is not known.
    account: str
    # Where an agy-auto supervising the session reads its requests; None when none does.
    events_file: Path | None
    # agy-auto left it alone on purpose (print mode, a subcommand).
    one_shot: bool


def _named(roster: Roster, target: str) -> AccountRow | str:
    """The account `target` names, or what to tell the user when it names none."""
    found = resolve(roster.rows, target)
    if found is None:
        return view.refusal(f"没有找到「{target}」。先用 /swap 看看有哪些账号")
    if isinstance(found, Ambiguous):
        return view.ambiguous(found)
    return found


def _unfit(row: AccountRow, session: Session, roster: Roster) -> str:
    """Why the session cannot move to `row`; empty when it can."""
    if row.email == session.account:
        return f"已经在用 {row.email} 了"
    if not row.has_login:
        return f"{row.email} 没有保存登录，换不过去。先在 agy管家 里重新登录这个账号"
    need = need_of(session.model_name, roster.catalog, [session.account] if session.account else [])
    if not need.capable([row.email], roster.catalog):
        if roster.catalog.models(row.email) is None:
            return (
                f"还不知道 {row.email} 能用哪些模型，"
                f"没法确认它能接着用这个会话的模型（{need.label}）"
            )
        return f"{row.email} 用不了这个会话的模型（{need.label}）"
    return ""


def _runs_dry(row: AccountRow, family: Family | None, now: float) -> str:
    """A warning when `row` shows a window of the session's family as used up at `now`."""
    if row.view is None or row.view.stale_for is not None:
        return ""
    shown: Family = family or "gemini"
    for window, name in _WINDOW_NAMES.items():
        bucket = row.view.quota.buckets.get(bucket_key(shown, window))
        if bucket_pct(bucket, now) == 0:
            return (
                f"{row.email} 的 {_FAMILY_NAMES[shown]} {name}额度显示已经用完，"
                "换过去可能马上又用尽"
            )
    return ""


def _no_automatic_choice(session: Session, roster: Roster) -> str:
    """Why nothing can be picked automatically for the session; empty when something can."""
    if not session.account:
        return (
            "没能确认这个会话用的是哪个账号，不能自动挑选。用 /swap 看序号，再用 /swap <序号> 指定"
        )
    peers = roster.groups.peers(session.account)
    if peers.group is None:
        return (
            f"{session.account} 还没有加入轮换分组，自动挑选不知道在哪些账号里选。"
            "用 /swap <序号> 指定一个，或先在 agy管家 里把账号加入分组"
        )
    if not peers.others:
        return f"分组「{peers.group}」里没有其它账号可换"
    need = need_of(session.model_name, roster.catalog, [session.account])
    if need.model is not None and not need.capable(peers.others, roster.catalog):
        return f"分组「{peers.group}」里没有其它账号支持 {need.label}，不能自动换号"
    return ""


def _hand_over(events_file: Path, request: SwapRequest) -> bool:
    """Leave `request` for the agy-auto that supervises the session; False when it cannot be."""
    try:
        with events_file.open("a", encoding="utf-8") as events:
            events.write(swap_request_line(request) + "\n")
    except OSError:
        return False
    return True


def swap(session: Session, load_roster: Callable[[], Roster], target: str) -> str:
    """Ask for the session to move to `target` (empty: whichever suits best).

    The accounts are read only once the session is known to be one that can be moved.
    """
    if session.events_file is None:
        return view.unsupervised(session.conversation_id, one_shot=session.one_shot)
    if not session.conversation_id:
        return view.refusal(_NO_CONVERSATION)
    roster = load_roster()
    family = family_of(session.model_name)
    chosen, warning = "", ""
    if target:
        row = _named(roster, target)
        if isinstance(row, str):
            return row
        if problem := _unfit(row, session, roster):
            return view.refusal(problem)
        chosen, warning = row.email, _runs_dry(row, family, time.time())
    elif problem := _no_automatic_choice(session, roster):
        return view.refusal(problem)
    request = SwapRequest(session.conversation_id, session.model_name, chosen)
    if not _hand_over(session.events_file, request):
        return view.refusal(_NOT_SAVED)
    return view.swap_started(chosen or None, warning)


def weight(roster: Roster, target: str, typed: str, weights_file: Path | None) -> str:
    """Set how strongly automatic switching prefers the account `target` names."""
    row = _named(roster, target)
    if isinstance(row, str):
        return row
    if not _WHOLE_NUMBER.fullmatch(typed):
        return view.misused(WEIGHT_USAGE)
    try:
        stored = set_weight(row.email, int(typed), weights_file)
    except WeightError as exc:
        return view.refusal(str(exc))
    return view.weight_set(row.email, stored, DEFAULT_WEIGHT)
