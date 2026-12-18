"""Run agy under supervision; when its account runs out of quota, continue on another.

agy reads its login once at startup, so a running session cannot change account. The
supervisor is agy's parent: when the Stop hook reports a quota limit (the account's own, or
the one its Claude and GPT models share) it picks an account with quota left for that limit,
stops agy, and starts a fresh agy that reopens the same conversation (`--conversation=<id>`)
and sends a first message.

A session may instead be anchored to one account (see `launch`), and pinned to it: then
an exhausted quota is reported, never worked around. So is a session that finds no account
to take over: it stays where it is, and its status says what ran out and when it comes back.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.agy_process::AgyProcess, Launch (POS: agy 子进程)
- agylib.argv::resume_args (POS: 命令行参数判定)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError, with_detail (POS: 面向用户的错误)
- agylib.events::classify, StopEvent, Verdict (POS: Stop 事件解析)
- agylib.exhaustion::QuotaIncidents, QuotaLedger, limit_family (POS: 额度报错处置)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.launch::Anchor, LaunchError, put_back, wait_authenticated (POS: 会话启动)
- agylib.live_quota::LiveQuota (POS: 会话实时额度)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::Picker, Shortfall, need_of (POS: 换号选择)
- agylib.session_status::SessionState, SessionStatus (POS: 会话状态文件)
- agylib.supervisor_messages::pinned_exhausted, short, stuck_words, switched, switching
  (POS: 监管提示文案)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.turn_tracker::TurnTracker (POS: 会话活动追踪器)
[OUTPUT]
- Supervisor: 监管一个 agy 会话直到它结束
[POS] 会话监管器。在监管下运行 agy，额度用完时换账号续接；确认起始账号，区分固定账号与自动轮换，
      止损并为交互场景让出槽位。
"""

from __future__ import annotations

import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import FrameType

from agylib import _platform
from agylib.accounts import AccountError, AccountStore
from agylib.agy_process import AgyProcess, Launch
from agylib.argv import resume_args
from agylib.catalog import ModelCatalog
from agylib.errors import ProbeCancelledError, with_detail
from agylib.events import StopEvent, Verdict, classify
from agylib.exhaustion import QuotaIncidents, QuotaLedger, limit_family
from agylib.journal import Journal
from agylib.launch import Anchor, LaunchError, put_back, wait_authenticated
from agylib.live_quota import LiveQuota
from agylib.rotation_groups import RotationGroups
from agylib.selection import Picker, Shortfall, need_of
from agylib.session_status import SessionState, SessionStatus
from agylib.supervisor_messages import pinned_exhausted, short, stuck_words, switched, switching
from agylib.supervisor_settings import Settings
from agylib.turn_tracker import TurnTracker

_HANDLED_SIGNALS = _platform.supervisor_signals()
_SWITCHABLE = frozenset({Verdict.QUOTA, Verdict.THIRD_PARTY})  # limits a session moves on from
_NO_CONVERSATION = "没能找到当前对话的记录，无法自动接着继续"


def _print_to_terminal(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


class Supervisor:
    def __init__(
        self,
        *,
        agy_bin: Path,
        store: AccountStore,
        groups: Callable[[], RotationGroups],
        pick: Picker,
        catalog: Callable[[], ModelCatalog],
        journal: Journal,
        events_dir: Path,
        settings: Settings | None = None,
        anchor: Anchor | None = None,
        pinned: bool = False,
        status: SessionStatus | None = None,
        say: Callable[[str], None] | None = None,
        app_data_dir: Path | None = None,
        initial_conversation_id: str = "",
        live: LiveQuota | None = None,
        ledger: QuotaLedger | None = None,
    ) -> None:
        """`groups` is asked afresh at every switch, so changes to it apply to running sessions:
        a session only moves to another account of its current account's group.

        `catalog` is likewise read at every switch: a session only moves to an account whose
        model list contains the session's model.

        With an `anchor` the first agy starts on that account, confirmed by its log; `pinned`
        keeps the session on it. `status` receives the session's state for the desktop app.
        `say` takes each line meant for the terminal the supervisor shares with agy (stderr
        by default); the app passes one that prints nothing, as its banner says it instead.

        With `live`, each agy reports its quota through its status line, and the quota cache
        follows it while the session runs. With a `ledger`, a quota error also tells the cache
        which window ran out, as soon as it happens.
        """
        self._say = say or _print_to_terminal
        self._store = store
        self._groups = groups
        self._anchor = anchor
        self._pinned = pinned
        self._status = status
        self._pick = pick
        self._catalog = catalog
        self._journal = journal
        self._settings = settings or Settings()
        self._live = live
        self._agy = AgyProcess(agy_bin, events_dir, self._settings, live)
        self._account = ""
        self._stop = threading.Event()
        self._relaunched_at: float | None = None
        self._fast_failures = 0
        self._cooldown_until = 0.0
        self._notes: list[str] = []
        self._incidents = QuotaIncidents(journal, ledger)
        self._tracker = TurnTracker(
            log_file=anchor.log_file if anchor is not None else None,
            app_data_dir=app_data_dir,
            initial_conversation_id=initial_conversation_id,
            model_id_for_label=self._model_id_for_label,
        )

    @property
    def _stopping(self) -> bool:
        return self._stop.is_set()

    def run(self, args: Sequence[str]) -> int:
        """Supervise one agy session; returns agy's own exit status."""
        previous = [(sig, signal.getsignal(sig)) for sig in _HANDLED_SIGNALS]
        self._install_signal_handlers()
        if self._live is not None:
            self._live.start()
        try:
            return self._run(list(args))
        except OSError as exc:
            conv_id = self._tracker.conversation_id
            hint = f" 手动续接: agy --conversation={conv_id}" if conv_id else ""
            self._journal.record(f"无法启动 agy: {exc}")
            self._say(f"agy-auto: 无法启动 agy: {exc}.{hint}")
            self._report("failed", "没能启动 agy，请重试；一直失败的话，请确认它还装在原来的位置")
            return 1
        except (AccountError, LaunchError) as exc:
            self._journal.record(exc.for_journal())
            self._say(f"agy-auto: {exc.for_journal()}")
            self._report("failed", str(exc))
            return 1
        finally:
            # Whatever went wrong, no agy may outlive its supervisor: an orphan would keep
            # drawing on the terminal the shell is about to take back.
            if self._agy.started:
                self._agy.stop()
            self._agy.discard_events()
            if self._live is not None:
                self._live.finish()
            for signum, handler in previous:
                if handler is not None:
                    signal.signal(signum, handler)
            for note in self._notes:
                self._say(f"[agy-auto] {note}")

    def settled_account(self) -> str:
        """The slot's account once any switch or quota refresh under way has finished.

        Empty when the slot cannot be read.
        """
        self._wait_for_idle_slot()
        try:
            return self._store.current_email() or ""
        except AccountError:
            return ""

    def _run(self, args: list[str]) -> int:
        if self._anchor is None:
            self._account = self.settled_account()
            self._agy.spawn(args)
            if self._status is not None:
                self._tracker.snapshot_startup_detached(self._agy.current())
        else:
            self._start_anchored(args, self._anchor)
        while True:
            incident = self._watch()
            if incident is None:
                return self._agy.exit_code()
            self._handle_quota(incident, args)

    def _start_anchored(self, args: Sequence[str], anchor: Anchor) -> None:
        """Start agy on the anchor's account and give the slot back once agy has signed in."""
        self._report("starting", account=anchor.email)
        with self._store.locked(self._settings.lock_timeout_seconds):
            original = self._store.slot_raw()
            try:
                self._store.activate(anchor.email)
                anchor.discard_stale_log()
                self._agy.spawn([*args, "--log-file", str(anchor.log_file)])
                wait_authenticated(
                    self._agy.current().child,
                    anchor,
                    timeout=self._settings.auth_timeout_seconds,
                    stop=lambda: self._stopping,
                )
                if self._status is not None:
                    self._tracker.snapshot_startup_detached(self._agy.current())
            finally:
                put_back(self._store, original, self._settings.credential_grace_seconds)
        self._account = anchor.email
        self._tracker.sync(self._status, write=False)
        self._report("running")

    def _report(
        self, state: SessionState, message: str = "", *, account: str | None = None
    ) -> None:
        if self._status is not None:
            self._status.set(
                state,
                message,
                account=account,
                conversation_id=self._tracker.conversation_id or None,
            )

    # -- watching ---------------------------------------------------------------------

    def _drain_updates(self, launch: Launch) -> StopEvent | None:
        # Poll log before Stop events so a normal Stop turn clears an earlier transient error.
        self._tracker.poll_log()
        self._observe_live_model()
        events = launch.tail.poll()
        for index, event in enumerate(events):
            self._tracker.observe_stop(event, launch)
            verdict = classify(event)
            self._incidents.handle(event, verdict, self._account, time.time())
            if verdict in _SWITCHABLE and launch.child.poll() is None:
                launch.tail.requeue(events[index + 1 :])
                self._tracker.sync(self._status, write=False, poll_log=False)
                return event
            if verdict is Verdict.THIRD_PARTY:
                # agy exited before the error was drained: there is no session left to move on.
                self._tell_stuck("agy 已经退出，没有会话可以切换", event=event)
            elif (
                verdict is Verdict.IGNORE
                and self._tracker.observe_ignored_stop(event)
                and self._exhausted()
            ):
                # The agent got through a turn: whatever ran out has recovered.
                self._report("running")
        self._tracker.sync(self._status, write=True, poll_log=False)
        return None

    def _watch(self) -> StopEvent | None:
        """Block until agy exits (None) or reports an exhausted quota (the event)."""
        launch = self._agy.current()
        while not self._stopping:
            try:
                launch.child.wait(timeout=self._settings.poll_interval_seconds)
                self._drain_updates(launch)
                return None
            except subprocess.TimeoutExpired:
                if (incident := self._drain_updates(launch)) is not None:
                    return incident
        return None

    def _exhausted(self) -> bool:
        return self._status is not None and self._status.state == "exhausted"

    def _observe_live_model(self) -> None:
        if self._live is None:
            return
        self._live.sync()
        if label := self._live.model_label():
            self._tracker.observe_model_label(label)

    def _model_id_for_label(self, label: str) -> str | None:
        if not self._account:
            return None
        return self._catalog().id_for_label(self._account, label)

    # -- switching --------------------------------------------------------------------

    def _handle_quota(self, event: StopEvent, args: Sequence[str]) -> None:
        self._tracker.set_conversation(event.conversation_id)
        if time.monotonic() < self._cooldown_until:
            self._journal.record(f"{short(self._account)} 额度耗尽（冷却中，未处理）")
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

    def _switch_budget_left(self) -> bool:
        """Each consecutive failure right after a switch spends one of the other accounts."""
        recent = (
            self._relaunched_at is not None
            and time.monotonic() - self._relaunched_at < self._settings.fast_fail_seconds
        )
        self._fast_failures = self._fast_failures + 1 if recent else 0
        return self._fast_failures < max(1, len(self._groups().peers(self._account).others))

    def _switch(self, event: StopEvent, args: Sequence[str]) -> None:
        exhausted = self._account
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
                self._account = choice.email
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
        self._report("exhausted", self._tell_stuck(reason, detail, event=event))

    def _tell_stuck(self, reason: str, detail: str = "", *, event: StopEvent) -> str:
        """Tell why the session stays on its account; returns the words its status shows."""
        words, why = stuck_words(event, reason, detail)
        message = f"{short(self._account)}: {words}"
        if self._incidents.is_news(event, classify(event), self._account, time.time()):
            self._journal.alert(message, why)
            self._notes.append(message)
        else:  # told of this window already: the journal alone keeps the case
            self._journal.record(with_detail(message, why))
        return words

    # -- process management -----------------------------------------------------------

    def _session_alive(self) -> bool:
        """False once the user quit agy (or asked us to stop) while accounts were probed."""
        return not self._stopping and self._agy.running()

    def _wait_for_idle_slot(self) -> None:
        """Let a running quota refresh or switch finish before agy reads the slot."""

        def announce() -> None:
            self._say("[agy-auto] 正在等待其他账号操作完成…")

        try:
            with self._store.locked(self._settings.barrier_timeout_seconds, on_wait=announce):
                pass
        except AccountError:
            self._journal.record("等待账号锁超时，直接启动")

    # -- signals ----------------------------------------------------------------------

    def _install_signal_handlers(self) -> None:
        # Ctrl-C reaches agy through the terminal; the supervisor just must not die first.
        for sig in _HANDLED_SIGNALS:
            handler = (lambda *_: None) if sig == signal.SIGINT else self._forward_stop
            signal.signal(sig, handler)

    def _forward_stop(self, signum: int, _frame: FrameType | None) -> None:
        self._stop.set()
        self._agy.forward(signum)
