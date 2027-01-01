"""A quota error taken into the quota cache, and the news of it the user has already heard.

[INPUT]
- agylib.accounts::listed_as (POS: 账号与槽位仓库)
- agylib.events::StopEvent, Verdict, reset_seconds (POS: Stop 事件解析)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.quota::bucket_key (POS: 额度模型与解析)
- agylib.selection::Family, family_of (POS: 换号选择)
- agylib.usage_cache::updating (POS: 额度缓存)
[OUTPUT]
- Exhausted / exhausted_by / limit_family: 一条额度报错说明哪个窗口用尽、何时恢复、属于哪个家族
- QuotaLedger: 把用尽的额度窗口记进额度缓存，让额度展示当场与事实一致
- QuotaIncidents: 监管器对额度报错的记账；措辞不认识的报错只提醒一次；Claude / GPT 额度用尽
  在每个窗口内只提醒一次
[POS] 额度报错处置。额度报错发生的当场把事实写进额度缓存，并记下用户已经听过哪些提醒。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from agylib.accounts import listed_as
from agylib.events import StopEvent, Verdict, reset_seconds
from agylib.journal import Journal
from agylib.paths import QUOTA_CACHE
from agylib.quota import bucket_key
from agylib.selection import Family, family_of
from agylib.usage_cache import CacheBusyError, updating

# The 5-hour window never has more than five hours to go and the weekly one never more than a
# week; the slack is for a countdown that rounds up. Anything longer is no countdown of ours.
_SLACK_SECONDS = 300
_SHORT_WINDOW_SECONDS = 5 * 3600 + _SLACK_SECONDS
_LONG_WINDOW_SECONDS = 7 * 86400 + _SLACK_SECONDS
_EXHAUSTING = frozenset({Verdict.QUOTA, Verdict.THIRD_PARTY})


@dataclass(frozen=True)
class Exhausted:
    """One quota window that ran out, and the moment (epoch seconds) it comes back."""

    bucket: str
    until: float

    @property
    def reset(self) -> str:
        """`until` as the quota cache spells a reset time."""
        return datetime.fromtimestamp(self.until, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def limit_family(event: StopEvent, verdict: Verdict) -> Family | None:
    """The quota family a limit draws on: the Claude / GPT one for a third-party limit."""
    return "claude" if verdict is Verdict.THIRD_PARTY else family_of(event.model_name)


def exhausted_by(event: StopEvent, verdict: Verdict, now: float) -> Exhausted | None:
    """The window an error at `now` says ran out; None when it does not say which, or until when.

    The Claude and GPT models share one limit, and an account-wide error names the family by the
    model that was running. The time left tells the window: only the weekly one has more than
    five hours to go, and no window has more than a week.
    """
    if verdict not in _EXHAUSTING:
        return None
    family = limit_family(event, verdict)
    left = reset_seconds(event.error)
    if family is None or left is None or left > _LONG_WINDOW_SECONDS:
        return None
    window = "5h" if left <= _SHORT_WINDOW_SECONDS else "weekly"
    return Exhausted(bucket_key(family, window), now + left)


class QuotaLedger:
    """Writes the quota windows a session ran into the end of into the quota cache."""

    def __init__(
        self, accounts: Callable[[], Sequence[str]], cache_path: Path = QUOTA_CACHE
    ) -> None:
        """Only the `accounts` listed now are written."""
        self._accounts = accounts
        self._cache_path = cache_path

    def record(self, email: str, gone: Exhausted, at: float) -> None:
        """Note at `at` that `gone` ran out for `email`, as far as its quota is known."""
        listed = listed_as(self._accounts(), email)
        if listed is None:
            return
        try:
            with updating(self._cache_path) as cache:
                if cache.exhaust(listed, gone.bucket, gone.reset, at):
                    cache.save()
        except (CacheBusyError, OSError):
            return


class QuotaIncidents:
    """What a session's quota errors lead to besides a switch: the record, and the news told."""

    def __init__(self, journal: Journal, ledger: QuotaLedger | None = None) -> None:
        """With a `ledger`, the window an error says ran out is written to the quota cache."""
        self._journal = journal
        self._ledger = ledger
        self._told: dict[tuple[str, str], float] = {}  # (account, window) -> when it comes back
        self._unconfirmed: set[str] = set()

    def handle(self, event: StopEvent, verdict: Verdict, account: str, now: float) -> None:
        """Take in `event`, judged `verdict`, which `account`'s session reported at `now`.

        The window it says ran out is written to the quota cache first, so the cache already shows
        it when the session's status changes. A wording nobody knows is warned about once.
        """
        gone = exhausted_by(event, verdict, now)
        if gone is not None and self._ledger is not None:
            self._ledger.record(account, gone, now)
        if verdict is Verdict.SUSPECT:
            self._warn_unconfirmed(event)

    def is_news(self, event: StopEvent, verdict: Verdict, account: str, now: float) -> bool:
        """Whether the user has yet to hear of the limit `event` reports for `account`.

        An account's own limit is news every time. A Claude / GPT limit is news once per window:
        a repeat of it is quiet until the window it names comes back.
        """
        if verdict is not Verdict.THIRD_PARTY:
            return True
        gone = exhausted_by(event, verdict, now)
        if gone is None:
            return True
        key = (account, gone.bucket)
        if self._told.get(key, 0.0) > now:
            return False
        self._told[key] = gone.until
        return True

    def _warn_unconfirmed(self, event: StopEvent) -> None:
        if event.error not in self._unconfirmed:
            self._unconfirmed.add(event.error)
            self._journal.alert(
                "额度可能已用完，但没能确认原因，自动切换没有启动", event.error[:160]
            )
