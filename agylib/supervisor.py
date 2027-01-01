"""Run agy under supervision; when its account runs out of quota, continue or wait.

agy reads its login once at startup, so a running session cannot change account. The
supervisor is agy's parent: when the Stop hook reports a quota limit (the account's own, or
the one its Claude and GPT models share) it picks a same-family account with quota, or falls
back to the other family's mapped model, stops agy and starts a fresh agy that reopens the
conversation (`--conversation=<id>`) with a first message. The same move is made for `/swap`.

A session may instead be anchored to one account (see `launch`), and pinned to it: then
an exhausted quota is reported, never worked around. An automatic session with no usable quota
in either family stays in `exhausted` with a countdown and retries at the earliest 5-hour/weekly
reset while agy stays alive; a normal completed turn or user action clears that wait.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.agy_process::AgyProcess, Launch (POS: agy 子进程)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.events::classify, SessionEvent, SwapRequest, Verdict (POS: 钩子事件解析)
- agylib.exhaustion::QuotaIncidents, QuotaLedger (POS: 额度报错处置)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.launch::Anchor, LaunchError, put_back, wait_authenticated (POS: 会话启动)
- agylib.live_quota::LiveQuota (POS: 会话实时额度)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::Picker (POS: 换号选择)
- agylib.session_status::SessionState, SessionStatus (POS: 会话状态文件)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.switcher::Switcher (POS: 会话换号)
- agylib.turn_tracker::TurnTracker (POS: 会话活动追踪器)
- agylib.usage_accounts::AccountJournal, AccountRecorder, conversation_from_args (POS: 用量账号归属)
[OUTPUT]
- Supervisor: 监管一个 agy 会话直到它结束
[POS] 会话监管器。在监管下运行 agy，盯着它的事件，额度用完或用户要求换号时交给 Switcher 换账号
      续接，全部耗尽时在 _watch 中驱动倒计时与到期重试；确认起始账号，止损并为交互场景让出槽位。
"""

from __future__ import annotations

import contextlib
import json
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
from agylib.catalog import ModelCatalog
from agylib.events import SessionEvent, SwapRequest, Verdict, classify
from agylib.exhaustion import QuotaIncidents, QuotaLedger
from agylib.journal import Journal
from agylib.launch import Anchor, LaunchError, put_back, wait_authenticated
from agylib.live_quota import LiveQuota
from agylib.paths import QUOTA_CACHE
from agylib.rotation_groups import RotationGroups
from agylib.selection import Picker
from agylib.session_status import SessionState, SessionStatus
from agylib.supervisor_settings import Settings
from agylib.switcher import Switcher
from agylib.turn_tracker import TurnTracker
from agylib.usage_accounts import AccountJournal, AccountRecorder, conversation_from_args

_HANDLED_SIGNALS = _platform.supervisor_signals()
_SWITCHABLE = frozenset({Verdict.QUOTA, Verdict.THIRD_PARTY})  # limits a session moves on from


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
        usage_accounts: AccountJournal | None = None,
        cache_path: Path = QUOTA_CACHE,
        compaction_file: Path | None = None,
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
        self._anchor = anchor
        self._status = status
        self._catalog = catalog
        self._journal = journal
        self._settings = settings or Settings()
        self._live = live
        self._agy = AgyProcess(agy_bin, events_dir, self._settings, live, compaction_file)
        self._usage = AccountRecorder(usage_accounts)
        self._stop = threading.Event()
        self._idle_since: float | None = None
        self._next_expiring_check = 0.0
        self._incidents = QuotaIncidents(journal, ledger)
        self._tracker = TurnTracker(
            log_file=anchor.log_file if anchor is not None else None,
            app_data_dir=app_data_dir,
            initial_conversation_id=initial_conversation_id,
            model_id_for_label=self._model_id_for_label,
        )
        self._switcher = Switcher(
            store=store,
            groups=groups,
            pick=pick,
            catalog=catalog,
            journal=journal,
            settings=self._settings,
            agy=self._agy,
            tracker=self._tracker,
            incidents=self._incidents,
            status=status,
            report=self._report,
            say=self._say,
            stop=self._stop,
            pinned=pinned,
            usage=self._usage,
            cache_path=cache_path,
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
            self._switcher.clear_wait(reset_cooldown=False)
            self._usage.bind(self._tracker.conversation_id)
            for signum, handler in previous:
                if handler is not None:
                    signal.signal(signum, handler)
            for note in self._switcher.notes:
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
            self._switcher.account = self.settled_account()
            self._usage.launched(
                self._switcher.account,
                conversation_from_args(args) or self._tracker.conversation_id,
            )
            self._agy.spawn(args, self._switcher.account)
            if self._status is not None:
                self._tracker.snapshot_startup_detached(self._agy.current())
        else:
            self._start_anchored(args, self._anchor)
        while True:
            incident = self._watch(args)
            if incident is None:
                return self._agy.exit_code()
            if isinstance(incident, SwapRequest):
                self._switcher.handle_swap(incident, args)
            else:
                self._switcher.handle_quota(incident, args)

    def _start_anchored(self, args: Sequence[str], anchor: Anchor) -> None:
        """Start agy on the anchor's account and give the slot back once agy has signed in."""
        self._report("starting", account=anchor.email)
        with self._store.locked(self._settings.lock_timeout_seconds):
            original = self._store.slot_raw()
            try:
                self._store.activate(anchor.email)
                anchor.discard_stale_log()
                self._usage.launched(
                    anchor.email,
                    conversation_from_args(args) or self._tracker.conversation_id,
                )
                self._agy.spawn([*args, "--log-file", str(anchor.log_file)], anchor.email)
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
        self._switcher.account = anchor.email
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

    def _drain_updates(self, launch: Launch) -> SessionEvent | None:
        # Poll log before Stop events so a normal Stop turn clears an earlier transient error.
        self._tracker.poll_log()
        self._usage.bind(self._tracker.conversation_id)
        self._observe_live()
        events = launch.tail.poll()
        for index, event in enumerate(events):
            if isinstance(event, SwapRequest):
                self._usage.bind(event.conversation_id)
                # A request that finds agy gone has no session left to move.
                if launch.child.poll() is None:
                    launch.tail.requeue(events[index + 1 :])
                    self._tracker.sync(self._status, write=False, poll_log=False)
                    return event
                continue
            self._tracker.observe_stop(event, launch)
            self._usage.bind(self._tracker.conversation_id)
            verdict = classify(event)
            self._incidents.handle(event, verdict, self._switcher.account, time.time())
            if verdict in _SWITCHABLE and launch.child.poll() is None:
                launch.tail.requeue(events[index + 1 :])
                self._tracker.sync(self._status, write=False, poll_log=False)
                return event
            if verdict is Verdict.THIRD_PARTY:
                # agy exited before the error was drained: there is no session left to move on.
                self._switcher.tell_stuck("agy 已经退出，没有会话可以切换", event=event)
            elif verdict is Verdict.IGNORE and self._tracker.observe_ignored_stop(event):
                self._switcher.note_turn_completed()
                if self._exhausted() or self._switcher.wait_due is not None:
                    # The agent got through a turn: whatever ran out has recovered.
                    self._switcher.clear_wait()
                    self._report("running")
                elif self._status is not None and self._status.message:
                    # The next normal turn completed: a failed /swap notice has been seen.
                    self._status.update_conversation(message="")
        self._tracker.sync(self._status, write=True, poll_log=False)
        self._usage.bind(self._tracker.conversation_id)
        return None

    def _session_idle(self) -> bool:
        """Whether the session is running and has no turn, subagent or pending question."""
        if self._status is not None:
            return self._status.state == "running" and self._status.activity == "idle"
        if self._live is None:
            return False
        return self._tracker.live_observed and self._tracker.idle()

    def _still_idle(self) -> bool:
        """Refresh activity from agy and answer whether the session is still idle."""
        self._observe_live()
        self._tracker.poll_log()
        if self._status is not None:
            self._tracker.sync(self._status, write=True, poll_log=False)
            return self._status.state == "running" and self._status.activity == "idle"
        if self._live is None:
            return False
        return self._tracker.live_observed and self._tracker.idle()

    def _maybe_use_expiring(self, args: Sequence[str]) -> bool:
        """Move after staying idle long enough when a group-mate's weekly window is expiring."""
        now = time.monotonic()
        if not self._session_idle() or not self._tracker.conversation_id:
            self._idle_since = None
            return False
        if self._idle_since is None:
            self._idle_since = now
            return False
        if now - self._idle_since < self._settings.expiring_idle_seconds:
            return False
        if now < self._next_expiring_check:
            return False
        self._next_expiring_check = now + self._settings.expiring_check_interval_seconds
        if not self._switcher.use_expiring_quota(args, self._still_idle):
            return False
        self._idle_since = None
        return True

    def _wait_idle(self) -> bool:
        """Refresh the session's live activity and answer whether a wait may try again."""
        self._observe_live()
        self._tracker.poll_log()
        if self._status is not None:
            self._tracker.sync(self._status, write=False, poll_log=False)
            return self._tracker.idle()
        if self._live is None:
            return False
        return self._tracker.live_observed and self._tracker.idle()

    def _still_wait_idle(self) -> bool:
        self._observe_live()
        self._tracker.poll_log()
        return self._tracker.idle()

    def _maybe_retry_exhausted(self, args: Sequence[str]) -> bool:
        if self._switcher.wait_due is None:
            return False
        self._switcher.tick_wait()
        due = self._switcher.wait_due
        if due is None or time.time() < due or not self._wait_idle():
            return False
        if not self._switcher.retry_exhausted(args, self._still_wait_idle):
            return False
        self._idle_since = None
        return True

    def _watch(self, args: Sequence[str]) -> SessionEvent | None:
        """Block until agy exits (None), reports an exhausted quota or is asked to swap."""
        launch = self._agy.current()
        while not self._stopping:
            try:
                launch.child.wait(timeout=self._settings.poll_interval_seconds)
                self._drain_updates(launch)
                return None
            except subprocess.TimeoutExpired:
                request = self._take_swap_request()
                if request is not None:
                    return request
                if (incident := self._drain_updates(launch)) is not None:
                    return incident
                if self._maybe_use_expiring(args) or self._maybe_retry_exhausted(args):
                    launch = self._agy.current()
        return None

    def _take_swap_request(self) -> SwapRequest | None:
        """A swap request the desktop window left beside the status file, once taken away.

        The window writes `{"target": <account>}` to `<status file>.swap` (atomically) to move
        a running session in place without reopening its terminal. Anything unreadable is
        dropped; the request needs a conversation and an account to move to.
        """
        if self._status is None:
            return None
        path = self._status.path.with_suffix(".swap")
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return None
        with contextlib.suppress(OSError):
            path.unlink()
        try:
            payload = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        target = payload.get("target")
        if not isinstance(target, str) or not target:
            return None
        conversation = self._tracker.conversation_id or self._status.conversation_id
        if not conversation:
            return None
        return SwapRequest(conversation, self._status.model, target)

    def _exhausted(self) -> bool:
        return self._status is not None and self._status.state == "exhausted"

    def _observe_live(self) -> None:
        if self._live is None:
            return
        self._live.sync()
        if status := self._live.status():
            self._usage.bind(status.conversation_id)
        if label := self._live.model_label():
            self._tracker.observe_model_label(label)
        self._tracker.observe_live(self._live.status())

    def _model_id_for_label(self, label: str) -> str | None:
        if not self._switcher.account:
            return None
        return self._catalog().id_for_label(self._switcher.account, label)

    # -- process management -----------------------------------------------------------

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
