"""Move the Antigravity app to another account of its group once the account it uses runs out.

The app's own language server says which account the app serves and what is left of it
(`AppEngine`). Only when that account is in the group the user chose and nearly nothing is left in
some quota window does anything else happen: a group-mate with enough left in every window is
picked (the model the user is working with is not known, so every family counts) and the app is
moved to it in place. The app is never quit for this: when it cannot be moved in place the user is
told, and moves it by hand. CLI sessions are not involved: this reads the group's members and
nothing else of their switching.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.app_engine::AppEngine, AppEngineError, QuotaBucket (POS: app 语言服务)
- agylib.app_switch::AppSwitch (POS: app 切号编排)
- agylib.errors::UserFacingError, with_detail (POS: 面向用户的错误)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.selection::MIN_GOOD_PCT, Picker, Shortfall, UnjudgedAccountsError (POS: 换号选择)
[OUTPUT]
- AppAutoSwitch: 看一眼 app 的额度，用完了就换到分组里额度充足的账号
- AutoSources: 每次检查时重新读取的设定、分组成员与模型清单
- AutoEvent: 需要告诉用户的结果：已换号，或该换而没换成
[POS] 桌面应用自动换号。只在 app 当前账号属于用户选定的分组、且某个额度窗口见底时才动作；
      在原地换到别的账号，换不了就只提醒；同一件事只提醒一次，每次尝试之后歇一阵再试。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from agylib.accounts import AccountStore
from agylib.app_engine import AppEngine, AppEngineError, QuotaBucket
from agylib.app_switch import AppSwitch
from agylib.errors import UserFacingError, with_detail
from agylib.journal import Journal
from agylib.selection import MIN_GOOD_PCT, Picker, Shortfall, UnjudgedAccountsError

# A window with this share or less left counts as used up: the last few percent last minutes, and
# the server does not always report a window that has run dry as zero.
_USED_UP_AT = 0.05
# After an attempt, switched or not, nothing is tried again for this long: a switch should prove
# itself first, and asking the candidates means a look at each of them.
_REST_SECONDS = 300.0


@dataclass(frozen=True)
class AutoSources:
    """What every check reads afresh, so a choice the user makes applies from the next one."""

    group: Callable[[], str | None]
    members: Callable[[str], tuple[str, ...]]
    # Whether the candidate offers every model the current account does.
    covers: Callable[[str, str], bool]


@dataclass(frozen=True)
class AutoEvent:
    """Something the user has to know: the app was moved, or should have been and was not."""

    kind: Literal["switched", "stuck"]
    message: str
    # The account the app uses now; empty when it was not moved.
    email: str = ""

    def to_json(self) -> dict[str, str]:
        return {"event": self.kind, "message": self.message, "email": self.email}


def _used_up(remaining: float | None) -> bool:
    return remaining is not None and remaining <= _USED_UP_AT


def _lowest(buckets: Iterable[QuotaBucket]) -> float | None:
    return min((b.remaining for b in buckets if b.remaining is not None), default=None)


class AppAutoSwitch:
    def __init__(
        self,
        *,
        engine: AppEngine,
        switch: AppSwitch,
        sources: AutoSources,
        store: AccountStore,
        pick: Picker,
        journal: Journal,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._engine = engine
        self._switch = switch
        self._sources = sources
        self._store = store
        self._pick = pick
        self._journal = journal
        self._clock = clock
        self._rests_until = 0.0
        # The trouble the user was last told about, so it is told once and not at every check.
        self._told = ""

    def check(self, cancel: threading.Event) -> AutoEvent | None:
        """Look at the app once; move it to a group-mate if its account has run out."""
        group = self._sources.group()
        if group is None:
            return self._calm()
        members = self._sources.members(group)
        link = self._engine.connect() if len(members) >= 2 else None
        if link is None:
            return self._calm()
        try:
            status = link.status()
        except AppEngineError:
            # No answer is no verdict: the next check looks again.
            return None
        if status.email not in members or not _used_up(status.lowest):
            return self._calm()
        if self._clock() < self._rests_until:
            return None
        try:
            # The per-model figures are a hint; the quota windows the app shows are the verdict.
            if not _used_up(_lowest(link.quota())):
                return self._calm()
        except AppEngineError:
            return None
        return self._take_over(group, status.email, members, cancel)

    def _calm(self) -> AutoEvent | None:
        """Nothing to do: whatever trouble was told before is over, and may be told again."""
        self._told = ""
        return None

    def _take_over(
        self, group: str, current: str, members: tuple[str, ...], cancel: threading.Event
    ) -> AutoEvent | None:
        self._rests_until = self._clock() + _REST_SECONDS
        candidates = [
            email for email in members if email != current and self._sources.covers(email, current)
        ]
        if not candidates:
            return self._no_taker(group, "no other account offers the models of the one in use")
        try:
            choice = self._pick(self._store, candidates, current, None, cancel)
        except UnjudgedAccountsError as exc:
            return self._stuck(str(exc), exc.detail)
        if isinstance(choice, Shortfall):
            return self._no_taker(group, choice.detail)
        if choice.pct < MIN_GOOD_PCT:
            return self._no_taker(group, f"{choice.email} has only {choice.pct}% left")
        try:
            outcome = self._switch.run(choice.email, quit_running=False)
        except UserFacingError as exc:
            return self._stuck(str(exc), exc.detail)
        if outcome == "needs_quit":
            return self._stuck(
                "Antigravity 当前账号的额度快用完了，但它运行时没法自动换号，请自己换号",
                "the app could not be moved in place",
            )
        if outcome == "unchanged":
            return None
        message = f"Antigravity 的额度快用完了，已自动换到 {choice.email}"
        self._told = ""
        self._journal.alert(message, f"from {current}")
        return AutoEvent("switched", message, choice.email)

    def _no_taker(self, group: str, detail: str) -> AutoEvent | None:
        return self._stuck(
            f"Antigravity 当前账号的额度快用完了，分组「{group}」里没有额度充足的其它账号", detail
        )

    def _stuck(self, message: str, detail: str) -> AutoEvent | None:
        """The app should have been moved and was not; the user hears of it once."""
        if message == self._told:
            self._journal.record(with_detail(message, detail))
            return None
        self._told = message
        self._journal.alert(message, detail)
        return AutoEvent("stuck", message)
