"""Which account a supervised session is on, and its moves to another one.

On a quota Stop the session moves to a same-family account with quota; when that family has no
usable quota it tries the other family with the mapped default model (fallback: any listed
same-family model). agy is stopped and a fresh agy reopens the conversation with a first message.
An automatic session with nothing usable waits in `exhausted` for the earliest 5-hour/weekly
reset while agy stays alive; `/swap` reopens on the requested account without a first message.

[INPUT]
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.agy_process::AgyProcess (POS: agy 进程)
- agylib.argv::resume_args (POS: 命令行参数判定)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError, with_detail (POS: 面向用户的错误)
- agylib.events::StopEvent, SwapRequest, classify (POS: 钩子事件解析)
- agylib.exhausted_wait::WaitRecovery (POS: 额度耗尽等待)
- agylib.exhaustion::QuotaIncidents, limit_family (POS: 额度报错处置)
- agylib.failover::Failure, Target, select_expiring, select_failover, select_swap
  (POS: 换号目标决策)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.ranking::family_of, weekly_reset_at (POS: 额度排序规则)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::Picker (POS: 换号选择)
- agylib.session_status::SessionState, SessionStatus (POS: 会话状态文件)
- agylib.supervisor_messages::expiring_switched, pinned_exhausted, recovered_after_wait, short,
  stuck_words, swapped, switched, switching (POS: 监管提示文案)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.turn_tracker::TurnTracker (POS: 会话活动追踪器)
- agylib.usage_accounts::AccountRecorder (POS: 用量账号归属)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- Switcher: 会话当前账号及换号/临期/等待恢复动作；Report: 会话状态汇报函数类型
[POS] 会话换号。额度用尽、周额度临期、等待恢复或用户要求时选出账号与模型并续接会话；固定或无人
      接手的会话留在原处说明原因并等待恢复。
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
from agylib.exhausted_wait import WaitRecovery
from agylib.exhaustion import QuotaIncidents, limit_family
from agylib.failover import Failure, Target, select_expiring, select_failover, select_swap
from agylib.journal import Journal
from agylib.paths import QUOTA_CACHE
from agylib.ranking import family_of, weekly_reset_at
from agylib.rotation_groups import RotationGroups
from agylib.selection import Picker
from agylib.session_status import SessionState, SessionStatus
from agylib.supervisor_messages import (
    expiring_switched,
    pinned_exhausted,
    recovered_after_wait,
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
        self._failover_at: float | None = None
        self._fast_failures = 0
        self._cross_family_moves = 0
        self._cooldown_until = 0.0
        self._recovery = WaitRecovery(
            settings=settings,
            groups=groups,
            journal=journal,
            report_exhausted=lambda message: self._report("exhausted", message),
            pinned=pinned,
            stop=stop,
            alive=self._session_alive,
            account=lambda: self.account,
            conversation=lambda: self._tracker.conversation_id,
            model=self._current_model,
            prepare=self._retry_decision,
            move=self._retry_move,
            cache_path=cache_path,
        )

    @property
    def _stopping(self) -> bool:
        return self._stop.is_set()

    @property
    def wait_due(self) -> float | None:
        """When the all-exhausted wait tries again; None when not waiting."""
        return self._recovery.due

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
        """Move because the user asked (`/swap`, pinned included), no first message; cancel wait."""
        self._tracker.set_conversation(request.conversation_id)
        was_waiting = self._recovery.active
        wait_base = self._recovery.base
        before = (self._status.state, self._status.message) if self._status is not None else None
        if before is not None and was_waiting and before[0] == "exhausted":
            before = (before[0], wait_base)
        self.clear_wait()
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
        """Move an idle session to an expiring weekly window; qualified other-family targets use
        the mapped model, and only a freshly confirmed <20% same-family tail is swept."""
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
        model = self._current_model()
        if not conversation or not model:
            return False
        catalog = self._catalog()
        now = time.time()
        known = UsageCache.load(self._cache_path).last_known()
        try:
            target = select_expiring(
                store=self._store,
                pick=self._pick,
                cancel=self._stop,
                groups=self._groups(),
                catalog=catalog,
                account=self.account,
                model_name=model,
                known=known,
                now=now,
            )
        except (ProbeCancelledError, AccountError):
            return False
        if target is None or not still_idle():
            return False
        target_reset = weekly_reset_at(known.get(target.email), target.family, now)
        left = int(target_reset - now) if target_reset is not None else None
        try:
            with self._store.locked(self._settings.lock_timeout_seconds):
                if not still_idle():
                    return False
                return self._move(
                    target.email,
                    args,
                    conversation_id=conversation,
                    model=target.model_id,
                    prompt=self._settings.continue_prompt,
                    notice=expiring_switched(
                        self.account,
                        target.choice,
                        conversation,
                        left,
                        model_label=target.model_label if target.cross_family else None,
                    ),
                    arms_breaker=False,
                )
        except AccountError:
            return False

    def clear_wait(self, *, reset_cooldown: bool = True) -> None:
        """Cancel the all-exhausted wait (normal turn, user action, or a successful retry)."""
        self._recovery.clear()
        if reset_cooldown:
            self._cooldown_until = 0.0

    def tick_wait(self) -> None:
        """Refresh the exhausted status countdown when its minute text changed."""
        self._recovery.tick()

    def retry_exhausted(self, args: Sequence[str], still_idle: Callable[[], bool]) -> bool:
        """Try to reopen and continue the conversation once the waited-for reset arrived."""
        moved = self._recovery.retry(args, still_idle)
        if moved:
            self._cooldown_until = 0.0
            self.note_turn_completed()
        return moved

    def note_turn_completed(self) -> None:
        """A normal turn went through: it is no longer a fast-failing switch chain."""
        self._failover_at = None
        self._fast_failures = 0
        self._cross_family_moves = 0

    def _current_model(self) -> str:
        return self._tracker.model_id or (self._status.model if self._status is not None else "")

    def _retry_decision(self, model: str) -> Target | Failure:
        return select_failover(
            store=self._store,
            pick=self._pick,
            cancel=self._stop,
            groups=self._groups(),
            catalog=self._catalog(),
            exhausted=self.account,
            model_name=model,
            family=family_of(model),
            include_current=True,
        )

    def _retry_move(
        self, target: Target, args: Sequence[str], still_idle: Callable[[], bool]
    ) -> bool:
        before = self.account
        conversation = self._tracker.conversation_id
        with self._store.locked(self._settings.lock_timeout_seconds):
            if not self._session_alive() or not still_idle():
                return False
            return self._move(
                target.email,
                args,
                conversation_id=conversation,
                model=target.model_id,
                prompt=self._settings.continue_prompt,
                notice=recovered_after_wait(
                    before,
                    target.choice,
                    conversation,
                    model_label=target.model_label if target.cross_family else None,
                ),
                arms_breaker=False,
            )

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
            self._failover_at is not None
            and time.monotonic() - self._failover_at < self._settings.fast_fail_seconds
        )
        if recent:
            self._fast_failures += 1
        else:
            self._fast_failures = 0
            self._cross_family_moves = 0
        budget = max(1, len(self._groups().peers(self.account).others)) + self._cross_family_moves
        return self._fast_failures < budget

    def _switch(self, event: StopEvent, args: Sequence[str]) -> None:
        exhausted = self.account
        self._report("switching", switching(event))
        try:
            decision = select_failover(
                store=self._store,
                pick=self._pick,
                cancel=self._stop,
                groups=self._groups(),
                catalog=self._catalog(),
                exhausted=exhausted,
                model_name=event.model_name,
                family=limit_family(event, classify(event)),
            )
        except ProbeCancelledError:
            return  # told to stop while choosing: nothing was decided, nothing to report
        if isinstance(decision, Failure):
            self._give_up(
                decision.reason,
                decision.detail,
                event=event,
                quota_exhausted=decision.quota_exhausted,
            )
            return
        with self._store.locked(self._settings.lock_timeout_seconds):
            self._move(
                decision.email,
                args,
                conversation_id=event.conversation_id,
                model=decision.model_id,
                prompt=self._settings.continue_prompt,
                notice=switched(
                    exhausted,
                    decision.choice,
                    event,
                    model_label=decision.model_label if decision.cross_family else None,
                ),
                arms_breaker=True,
                cross_family=decision.cross_family,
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
        arms_breaker: bool,
        cross_family: bool = False,
    ) -> bool:
        """Stop agy and reopen on `email`; `model` replaces and syncs tracker/status model."""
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
        self._recovery.clear()
        self.account = email
        self._tracker.reset_for_switch(conversation_id)
        if model is not None:
            self._tracker.set_model(model)
        self._report("running", account=email)
        if model is not None and self._status is not None:
            self._status.update_conversation(model=model)
        self._usage.relaunched(email, conversation_id)
        self._agy.spawn(resume_args(args, conversation_id, prompt, model=model), email)
        self._relaunched_at = time.monotonic()
        if arms_breaker:
            self._failover_at = self._relaunched_at
            if cross_family:
                self._cross_family_moves += 1
        else:
            self.note_turn_completed()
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
        if request.target == current:
            return False, ""
        decision = select_swap(
            store=self._store,
            pick=self._pick,
            cancel=self._stop,
            groups=self._groups(),
            catalog=self._catalog(),
            current=current,
            model_name=request.model_name,
            requested=request.target,
        )
        if isinstance(decision, Failure):
            if decision.reason:
                self._journal.alert(decision.reason, decision.detail)
            return False, decision.reason
        if decision.email == current:
            return False, ""
        with self._store.locked(self._settings.lock_timeout_seconds):
            moved = self._move(
                decision.email,
                args,
                conversation_id=request.conversation_id,
                model=decision.model_id,
                prompt=None,
                notice=swapped(current, decision.email, request.conversation_id),
                arms_breaker=False,
            )
        return moved, ""

    def _announce(self, message: str) -> None:
        self._journal.record(message)
        self._say(f"[agy-auto] {message}")

    def _give_up(
        self,
        reason: str,
        detail: str = "",
        *,
        event: StopEvent,
        quota_exhausted: bool = False,
    ) -> None:
        self._cooldown_until = time.monotonic() + self._settings.give_up_cooldown_seconds
        base_words = self.tell_stuck(reason, detail, event=event)
        if quota_exhausted and not self._pinned and self._session_alive():
            message = self._recovery.arm(event, base_words, time.time())
        else:
            message = base_words
        self._report("exhausted", message)

    def _session_alive(self) -> bool:
        """False once the user quit agy (or asked us to stop) while accounts were probed."""
        return not self._stopping and self._agy.running()
