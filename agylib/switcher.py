"""Which account a supervised session is on, and its moves to another one.

When the Stop hook reports a quota limit the session moves on to an account of its group that
has quota left: the candidate is chosen, the login is put into the slot, agy is stopped, and a
fresh agy reopens the same conversation (`--conversation=<id>`) and sends a first message. A
session pinned to its account is never moved for want of quota, and a session that finds nobody
to take over stays where it is: its status says what ran out and when it comes back. The user may
also ask for another account from inside the session (`/swap`): the same move, with nothing to
continue, so the conversation is reopened and waits for the next message.

[INPUT]
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.agy_process::AgyProcess (POS: agy 子进程)
- agylib.argv::resume_args (POS: 命令行参数判定)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError, with_detail (POS: 面向用户的错误)
- agylib.events::StopEvent, SwapRequest, classify (POS: 钩子事件解析)
- agylib.exhaustion::QuotaIncidents, limit_family (POS: 额度报错处置)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::MIN_GOOD_PCT, Picker, Shortfall, expiring_weekly_targets, need_of,
  weekly_reset_at (POS: 换号选择)
- agylib.session_status::SessionState, SessionStatus (POS: 会话状态文件)
- agylib.supervisor_messages::expiring_switched, pinned_exhausted, short, stuck_words, swapped,
  switched, switching (POS: 监管提示文案)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.turn_tracker::TurnTracker (POS: 会话活动追踪器)
- agylib.usage_accounts::AccountRecorder (POS: 用量账号归属)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- Switcher: 会话当前所在的账号，以及额度用尽、用户要求或周额度临期时把会话换到另一个账号
- Report: 向会话状态汇报的函数类型
[POS] 会话换号。记着监管中的会话在哪个账号上，额度用尽、周额度临期或用户要求时选出下一个账号
      并把会话续接过去，固定账号的会话与找不到接手账号的会话则留在原处并说明原因。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from agylib.accounts import AccountError, AccountStore
from agylib.agy_process import AgyProcess
from agylib.argv import resume_args
from agylib.catalog import ModelCatalog
from agylib.errors import ProbeCancelledError, with_detail
from agylib.events import StopEvent, SwapRequest, classify
from agylib.exhaustion import QuotaIncidents, limit_family
from agylib.journal import Journal
from agylib.paths import QUOTA_CACHE
from agylib.rotation_groups import RotationGroups
from agylib.selection import (
    MIN_GOOD_PCT,
    Picker,
    Shortfall,
    expiring_weekly_targets,
    need_of,
    weekly_reset_at,
)
from agylib.session_status import SessionState, SessionStatus
from agylib.supervisor_messages import (
    expiring_switched,
    pinned_exhausted,
    short,
    stuck_words,
    swapped,
    switched,
    switching,
)
from agylib.supervisor_settings import Settings
from agylib.turn_tracker import TurnTracker
from agylib.usage_accounts import AccountRecorder
from agylib.usage_cache import UsageCache

_NO_CONVERSATION = "没能找到当前对话的记录，无法自动接着继续"
_NO_CONVERSATION_TO_MOVE = "没能找到当前对话的记录，无法换号"
_SWAPPING = "正在换号…"


class Report(Protocol):
    """How the session's state reaches its status file (a no-op without one)."""

    def __call__(
        self, state: SessionState, message: str = "", *, account: str | None = None
    ) -> None: ...


class Switcher:
    def __init__(
        self,
        *,
        store: AccountStore,
        groups: Callable[[], RotationGroups],
        pick: Picker,
        catalog: Callable[[], ModelCatalog],
        journal: Journal,
        settings: Settings,
        agy: AgyProcess,
        tracker: TurnTracker,
        incidents: QuotaIncidents,
        status: SessionStatus | None,
        report: Report,
        say: Callable[[str], None],
        stop: threading.Event,
        pinned: bool,
        usage: AccountRecorder,
        cache_path: Path = QUOTA_CACHE,
    ) -> None:
        self._store = store
        self._groups = groups
        self._pick = pick
        self._catalog = catalog
        self._journal = journal
        self._settings = settings
        self._agy = agy
        self._tracker = tracker
        self._incidents = incidents
        self._status = status
        self._report = report
        self._say = say
        self._stop = stop
        self._pinned = pinned
        self._usage = usage
        self._cache_path = cache_path
        # The account the running agy signed in as; empty until the session has started.
        self.account = ""
        # What the user is told once the session is over (a limit that left it where it was).
        self.notes: list[str] = []
        self._relaunched_at: float | None = None
        self._fast_failures = 0
        self._cooldown_until = 0.0

    @property
    def _stopping(self) -> bool:
        return self._stop.is_set()

    def handle_quota(self, event: StopEvent, args: Sequence[str]) -> None:
        """Move the session on after `event`, an exhausted quota (or say why it stays)."""
        self._tracker.set_conversation(event.conversation_id)
        if time.monotonic() < self._cooldown_until:
            self._journal.record(f"{short(self.account)} 额度耗尽（冷却中，未处理）")
            self._report("exhausted", self._status.message if self._status else "")
            return
        if self._pinned:
            self._give_up(pinned_exhausted(event), event=event)
            return
        if not event.conversation_id:
            self._give_up(_NO_CONVERSATION, "the stop event has no conversation id", event=event)
            return
        if not self._switch_budget_left():
            self._give_up("切换后额度立即再次耗尽，已停止自动切换", event=event)
            return
        try:
            self._switch(event, args)
        except AccountError as exc:
            self._give_up(f"切换失败: {exc}", exc.detail, event=event)

    def handle_swap(self, request: SwapRequest, args: Sequence[str]) -> None:
        """Move the session because the user asked for it (`/swap`), not for want of quota.

        The session goes to the account asked for, or else the best other account of its group,
        and its conversation is reopened there without a first message. A session pinned to its
        account may still be moved by the user. When it cannot be moved it stays where it is,
        in the state it was in, and the user is told.
        """
        self._tracker.set_conversation(request.conversation_id)
        before = (self._status.state, self._status.message) if self._status is not None else None
        self._report("switching", _SWAPPING)
        problem = ""
        try:
            moved, problem = self._swap(request, args)
        except ProbeCancelledError:
            return  # told to stop while choosing: nothing was decided, nothing to report
        except AccountError as exc:
            self._journal.alert(f"换号失败: {exc}", exc.detail)
            moved = False
            problem = f"换号失败：{exc}"
        if not moved and before is not None and not self._stopping:
            if problem and before[0] == "running":
                self._report("running", problem)
            else:
                self._report(*before)

    def use_expiring_quota(self, args: Sequence[str], still_idle: Callable[[], bool]) -> bool:
        """Move an idle automatic session to a group-mate whose weekly window resets soon.

        The target's weekly window must reset within six hours and earlier than the current
        account's, with enough quota for the session's family; the move reopens the conversation
        and sends `continue_prompt`. `still_idle` is asked again just before stopping agy, so a
        turn started while choosing is never interrupted. Returns whether the move was made;
        quiet when there is no candidate or its quota could not be confirmed, so the next check
        can try again.
        """
        if self._pinned or not self._session_alive() or not self.account:
            return False
        now_mono = time.monotonic()
        if now_mono < self._cooldown_until:
            return False
        if (
            self._relaunched_at is not None
            and now_mono - self._relaunched_at < self._settings.expiring_cooldown_seconds
        ):
            return False
        conversation = self._tracker.conversation_id
        model = self._tracker.model_id or (self._status.model if self._status is not None else "")
        if not conversation or not model:
            return False
        catalog = self._catalog()
        need = need_of(model, catalog, [self.account])
        if need.family is None:
            return False
        peers = self._groups().peers(self.account)
        candidates = need.capable(peers.others, catalog)
        if not candidates:
            return False
        now = time.time()
        known = UsageCache.load(self._cache_path).last_known()
        targets = expiring_weekly_targets(candidates, self.account, known, need.family, now)
        if not targets:
            return False
        try:
            choice = self._pick(self._store, targets, self.account, need.family, self._stop)
        except (ProbeCancelledError, AccountError):
            return False
        if isinstance(choice, Shortfall) or not choice.confirmed or choice.pct < MIN_GOOD_PCT:
            return False
        if not still_idle():
            return False
        target_reset = weekly_reset_at(known.get(choice.email), need.family, now)
        left = int(target_reset - now) if target_reset is not None else None
        try:
            with self._store.locked(self._settings.lock_timeout_seconds):
                if not still_idle():
                    return False
                return self._move(
                    choice.email,
                    args,
                    conversation_id=conversation,
                    model=need.model_id,
                    prompt=self._settings.continue_prompt,
                    notice=expiring_switched(self.account, choice, conversation, left),
                )
        except AccountError:
            return False

    def tell_stuck(self, reason: str, detail: str = "", *, event: StopEvent) -> str:
        """Tell why the session stays on its account; returns the words its status shows."""
        words, why = stuck_words(event, reason, detail)
        message = f"{short(self.account)}: {words}"
        if self._incidents.is_news(event, classify(event), self.account, time.time()):
            self._journal.alert(message, why)
            self.notes.append(message)
        else:  # told of this window already: the journal alone keeps the case
            self._journal.record(with_detail(message, why))
        return words

    def _switch_budget_left(self) -> bool:
        """Each consecutive failure right after a switch spends one of the other accounts."""
        recent = (
            self._relaunched_at is not None
            and time.monotonic() - self._relaunched_at < self._settings.fast_fail_seconds
        )
        self._fast_failures = self._fast_failures + 1 if recent else 0
        return self._fast_failures < max(1, len(self._groups().peers(self.account).others))

    def _switch(self, event: StopEvent, args: Sequence[str]) -> None:
        exhausted = self.account
        self._report("switching", switching(event))
        catalog = self._catalog()
        need = need_of(event.model_name, catalog, [exhausted])
        family = limit_family(event, classify(event))
        peers = self._groups().peers(exhausted)
        candidates = need.capable(peers.others, catalog)
        # Choosing may wait seconds on agy for a candidate's quota; the slot lock is held only to
        # swap logins, so sessions starting meanwhile are not kept waiting.
        try:
            choice = (
                self._pick(self._store, candidates, exhausted, family, self._stop)
                if candidates
                else Shortfall()
            )
        except ProbeCancelledError:
            return  # told to stop while choosing: nothing was decided, nothing to report
        with self._store.locked(self._settings.lock_timeout_seconds):
            if isinstance(choice, Shortfall):
                self._give_up(need.shortage(candidates, peers), choice.detail, event=event)
            else:
                self._move(
                    choice.email,
                    args,
                    conversation_id=event.conversation_id,
                    model=need.model_id,
                    prompt=self._settings.continue_prompt,
                    notice=switched(exhausted, choice, event),
                )

    def _move(
        self,
        email: str,
        args: Sequence[str],
        *,
        conversation_id: str,
        model: str | None,
        prompt: str | None,
        notice: str,
    ) -> bool:
        """Stop agy and start it again on `email`'s account, reopening the conversation.

        The caller holds the slot lock. `prompt` is the first message of the reopened
        conversation (none: just reopen it); `notice` tells the user what was done. False when
        the session ended or was told to stop first, so nothing was moved.
        """
        if not self._session_alive():
            return False
        self._usage.bind(conversation_id)
        # From here the slot deliberately belongs to the new account: even if the relaunch
        # fails, the hand-run `agy --conversation=…` the user is pointed to needs an account
        # that still has quota.
        self._store.activate(email)
        self._agy.stop()
        if self._stopping:
            return False
        self._announce(notice)
        self.account = email
        self._tracker.reset_for_switch(conversation_id)
        self._report("running", account=email)
        self._usage.relaunched(email, conversation_id)
        self._agy.spawn(resume_args(args, conversation_id, prompt, model=model), email)
        self._relaunched_at = time.monotonic()
        if self._status is not None:
            self._tracker.snapshot_startup_detached(self._agy.current())
        time.sleep(self._settings.credential_grace_seconds)
        return True

    def _swap(self, request: SwapRequest, args: Sequence[str]) -> tuple[bool, str]:
        """Carry out `request`: whether it moved, and the reason shown to the user if not."""
        current = self.account
        if not request.conversation_id:
            self._journal.alert(_NO_CONVERSATION_TO_MOVE)
            return False, _NO_CONVERSATION_TO_MOVE
        catalog = self._catalog()
        need = need_of(request.model_name, catalog, [current])
        target = request.target
        if not target:
            peers = self._groups().peers(current)
            candidates = need.capable(peers.others, catalog)
            choice = (
                self._pick(self._store, candidates, current, need.family, self._stop)
                if candidates
                else Shortfall()
            )
            if isinstance(choice, Shortfall):
                reason = need.shortage(candidates, peers)
                self._journal.alert(reason, choice.detail)
                return False, reason
            target = choice.email
        if target == current:
            return False, ""
        if not need.capable([target], catalog):
            reason = f"{short(target)} 用不了当前会话的模型，没有换号"
            self._journal.alert(reason)
            return False, reason
        with self._store.locked(self._settings.lock_timeout_seconds):
            moved = self._move(
                target,
                args,
                conversation_id=request.conversation_id,
                model=need.model_id,
                prompt=None,
                notice=swapped(current, target, request.conversation_id),
            )
        return moved, ""

    def _announce(self, message: str) -> None:
        self._journal.record(message)
        self._say(f"[agy-auto] {message}")

    def _give_up(self, reason: str, detail: str = "", *, event: StopEvent) -> None:
        self._cooldown_until = time.monotonic() + self._settings.give_up_cooldown_seconds
        self._report("exhausted", self.tell_stuck(reason, detail, event=event))

    def _session_alive(self) -> bool:
        """False once the user quit agy (or asked us to stop) while accounts were probed."""
        return not self._stopping and self._agy.running()
