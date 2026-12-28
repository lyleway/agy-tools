"""The wait state and retry loop after every account and both families were out of usable quota.

[INPUT]
- agylib.accounts::AccountError (POS: 面向用户的错误)
- agylib.errors::ProbeCancelledError, with_detail (POS: 面向用户的错误)
- agylib.events::StopEvent, reset_seconds (POS: 钩子事件解析)
- agylib.failover::Failure, Target (POS: 换号目标决策)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.ranking::earliest_window_reset (POS: 额度排序规则)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.supervisor_messages::waiting_words (POS: 监管提示文案)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- ExhaustedWait: 到时重试的时刻、无重置时间时的退避、会随倒计时变化的提示文字与清除方法
- WaitRecovery: 全部账号额度耗尽后的等待管理：按最近 5小时/周重置到期重试、失败退避、静默重试
[POS] 额度耗尽等待。记住何时自动重试、没给恢复时间时如何退避，生成带倒计时的状态文案，并在
      定时器到点时经由选择与换号回调恢复会话。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from agylib.accounts import AccountError
from agylib.errors import ProbeCancelledError, with_detail
from agylib.events import StopEvent, reset_seconds
from agylib.failover import Failure, Target
from agylib.journal import Journal
from agylib.paths import QUOTA_CACHE
from agylib.ranking import earliest_window_reset
from agylib.rotation_groups import RotationGroups
from agylib.supervisor_messages import waiting_words
from agylib.supervisor_settings import Settings
from agylib.usage_cache import UsageCache

_NO_MODEL = "没能确定当前会话的模型，无法自动重试"


class ExhaustedWait:
    """One all-exhausted wait: reset-based when a deadline is known, exponential otherwise."""

    def __init__(self, backoff_seconds: float, max_backoff_seconds: float) -> None:
        self._initial = max(0.0, backoff_seconds)
        self._max = max(self._initial, max_backoff_seconds)
        self._due: float | None = None
        self._backoff = self._initial
        self._reset_based = False
        self._base = ""
        self._shown = ""

    @property
    def active(self) -> bool:
        return self._due is not None

    @property
    def due(self) -> float | None:
        return self._due

    @property
    def base(self) -> str:
        """The status words without the countdown suffix."""
        return self._base

    def arm(self, deadline: float | None, base_words: str, now: float) -> float:
        """Start waiting until `deadline`, else one initial backoff step from `now`."""
        self._base = base_words
        self._backoff = self._initial
        if deadline is not None and deadline > now:
            self._reset_based = True
            self._due = deadline
        else:
            self._reset_based = False
            self._due = now + self._backoff
        self._shown = self.message(now)
        return self._due

    def rearm(self, deadline: float | None, now: float) -> float:
        """Wait again after a retry found no quota: next reset, or the next backoff step."""
        if deadline is not None and deadline > now:
            self._reset_based = True
            self._backoff = self._initial
            self._due = deadline
        else:
            if self._reset_based:
                self._backoff = self._initial
            else:
                self._backoff = min(self._max, max(self._initial, self._backoff * 2))
            self._reset_based = False
            self._due = now + self._backoff
        self._shown = self.message(now)
        return self._due

    def message(self, now: float) -> str:
        if self._due is None:
            return self._base
        return waiting_words(self._base, int(max(0.0, self._due - now)))

    def refresh_message(self, now: float) -> str | None:
        """The countdown text when it changed since the last report; None otherwise."""
        if self._due is None:
            return None
        text = self.message(now)
        if text == self._shown:
            return None
        self._shown = text
        return text

    def clear(self) -> None:
        self._due = None
        self._backoff = self._initial
        self._reset_based = False
        self._base = ""
        self._shown = ""


class WaitRecovery:
    """The all-exhausted wait for one session, with callbacks into its Switcher."""

    def __init__(
        self,
        *,
        settings: Settings,
        groups: Callable[[], RotationGroups],
        journal: Journal,
        report_exhausted: Callable[[str], None],
        pinned: bool,
        stop: threading.Event,
        alive: Callable[[], bool],
        account: Callable[[], str],
        conversation: Callable[[], str],
        model: Callable[[], str],
        prepare: Callable[[str], Target | Failure],
        move: Callable[[Target, Sequence[str], Callable[[], bool]], bool],
        cache_path: Path = QUOTA_CACHE,
    ) -> None:
        self._settings = settings
        self._groups = groups
        self._journal = journal
        self._report_exhausted = report_exhausted
        self._pinned = pinned
        self._stop = stop
        self._alive = alive
        self._account = account
        self._conversation = conversation
        self._model = model
        self._prepare = prepare
        self._move = move
        self._cache_path = cache_path
        self._wait = ExhaustedWait(
            settings.exhausted_wait_backoff_seconds,
            settings.exhausted_wait_backoff_max_seconds,
        )

    @property
    def active(self) -> bool:
        return self._wait.active

    @property
    def due(self) -> float | None:
        return self._wait.due if self._wait.active else None

    @property
    def base(self) -> str:
        return self._wait.base

    def deadline(self, event: StopEvent | None, now: float) -> float | None:
        account = self._account()
        peers = self._groups().peers(account)
        known = UsageCache.load(self._cache_path).last_known()
        cached = earliest_window_reset([account, *peers.others], known, now)
        event_at: float | None = None
        if event is not None:
            left = reset_seconds(event.error)
            event_at = now + left if left is not None else None
        moments = [moment for moment in (cached, event_at) if moment is not None]
        return min(moments) if moments else None

    def arm(self, event: StopEvent, base_words: str, now: float) -> str:
        self._wait.arm(self.deadline(event, now), base_words, now)
        return self._wait.message(now)

    def clear(self) -> None:
        self._wait.clear()

    def tick(self) -> None:
        if not self._wait.active:
            return
        text = self._wait.refresh_message(time.time())
        if text is not None:
            self._report_exhausted(text)

    def retry(self, args: Sequence[str], still_idle: Callable[[], bool]) -> bool:
        """Try to reopen and continue once the waited-for reset arrived; quiet on failure."""
        if self._pinned or not self._wait.active or self._stop.is_set():
            return False
        now = time.time()
        if self._wait.due is None or now < self._wait.due:
            return False
        if not self._alive() or not still_idle():
            return False
        conversation = self._conversation()
        model = self._model()
        if not conversation or not model:
            self._journal.record(_NO_MODEL)
            self._rearm(now)
            return False
        try:
            decision = self._prepare(model)
        except ProbeCancelledError:
            return False
        except AccountError as exc:
            self._journal.record(with_detail("等待恢复后重试失败", exc.detail))
            self._rearm(time.time())
            return False
        if isinstance(decision, Failure):
            self._journal.record(with_detail("等待恢复后仍无可用额度", decision.detail))
            self._rearm(time.time())
            return False
        try:
            moved = self._move(decision, args, still_idle)
        except AccountError as exc:
            self._journal.record(with_detail("等待恢复后换号失败", exc.detail))
            self._rearm(time.time())
            return False
        if moved:
            self._wait.clear()
        return moved

    def _rearm(self, now: float) -> None:
        self._wait.rearm(self.deadline(None, now), now)
        self._report_exhausted(self._wait.message(now))
