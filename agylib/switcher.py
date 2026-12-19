"""Which account a supervised session is on, and its moves to another one.

When the Stop hook reports a quota limit the session moves on to an account of its group that
has quota left: the candidate is chosen, the login is put into the slot, agy is stopped, and a
fresh agy reopens the same conversation (`--conversation=<id>`) and sends a first message. A
session pinned to its account is never moved, and a session that finds nobody to take over stays
where it is: its status says what ran out and when it comes back.

[INPUT]
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.agy_process::AgyProcess (POS: agy 子进程)
- agylib.argv::resume_args (POS: 命令行参数判定)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError, with_detail (POS: 面向用户的错误)
- agylib.events::StopEvent, classify (POS: Stop 事件解析)
- agylib.exhaustion::QuotaIncidents, limit_family (POS: 额度报错处置)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::Picker, Shortfall, need_of (POS: 换号选择)
- agylib.session_status::SessionState, SessionStatus (POS: 会话状态文件)
- agylib.supervisor_messages::pinned_exhausted, short, stuck_words, switched, switching
  (POS: 监管提示文案)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.turn_tracker::TurnTracker (POS: 会话活动追踪器)
[OUTPUT]
- Switcher: 会话当前所在的账号，以及额度用尽时把会话换到另一个账号
- Report: 向会话状态汇报的函数类型
[POS] 会话换号。记着监管中的会话在哪个账号上，额度用尽时选出下一个账号并把会话续接过去，
      固定账号的会话与找不到接手账号的会话则留在原处并说明原因。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from typing import Protocol

from agylib.accounts import AccountError, AccountStore
from agylib.agy_process import AgyProcess
from agylib.argv import resume_args
from agylib.catalog import ModelCatalog
from agylib.errors import ProbeCancelledError, with_detail
from agylib.events import StopEvent, classify
from agylib.exhaustion import QuotaIncidents, limit_family
from agylib.journal import Journal
from agylib.rotation_groups import RotationGroups
from agylib.selection import Picker, Shortfall, need_of
from agylib.session_status import SessionState, SessionStatus
from agylib.supervisor_messages import pinned_exhausted, short, stuck_words, switched, switching
from agylib.supervisor_settings import Settings
from agylib.turn_tracker import TurnTracker

_NO_CONVERSATION = "没能找到当前对话的记录，无法自动接着继续"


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
            elif self._session_alive():
                # From here the slot deliberately belongs to the new account: even if the
                # relaunch fails, the hand-run `agy --conversation=…` the user is pointed
                # to needs an account that still has quota.
                self._store.activate(choice.email)
                self._agy.stop()
                if self._stopping:
                    return
                self._announce(switched(exhausted, choice, event))
                self.account = choice.email
                self._tracker.reset_for_switch(event.conversation_id)
                self._report("running", account=choice.email)
                resumed = resume_args(
                    args,
                    event.conversation_id,
                    self._settings.continue_prompt,
                    model=need.model_id,
                )
                self._agy.spawn(resumed)
                self._relaunched_at = time.monotonic()
                if self._status is not None:
                    self._tracker.snapshot_startup_detached(self._agy.current())
                time.sleep(self._settings.credential_grace_seconds)

    def _announce(self, message: str) -> None:
        self._journal.record(message)
        self._say(f"[agy-auto] {message}")

    def _give_up(self, reason: str, detail: str = "", *, event: StopEvent) -> None:
        self._cooldown_until = time.monotonic() + self._settings.give_up_cooldown_seconds
        self._report("exhausted", self.tell_stuck(reason, detail, event=event))

    def _session_alive(self) -> bool:
        """False once the user quit agy (or asked us to stop) while accounts were probed."""
        return not self._stopping and self._agy.running()
