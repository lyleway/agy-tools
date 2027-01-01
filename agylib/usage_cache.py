"""Per-account quota cache: what each probe found, how fresh it is, what to show when one fails.

[INPUT]
- agylib.backoff::retry_delay (POS: 失败退避)
- agylib.paths::QUOTA_CACHE (POS: 文件路径常量)
- agylib.quota::AccountQuota, Bucket (POS: 额度模型与解析)
[OUTPUT]
- UsageCache: 读写缓存、记下某个额度窗口已用尽，并给出各账号的展示视图
- Entry / AccountView / Snapshot: 一个账号的缓存记录、展示视图与一次探测结果
- needs_probe: 判断一次刷新请求是否需要重新探测该账号；只认报告的调用方，非报告的回答也重探
- advance: 用新的探测结果推进一个账号的记录
- CacheBusyError: 额度缓存的文件锁超时
- changing / cache_lock / updating: 改写缓存的轮次（同一进程里各线程排队，并跨进程持文件锁，
  读、改、存连成一段）；updating 在轮次和文件锁里读出缓存
[POS] 额度缓存。每个账号的额度缓存：每次探测的结果、按结果分档的新鲜度，以及某次失败时显示什么。
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from agylib.backoff import retry_delay
from agylib.paths import QUOTA_CACHE
from agylib.quota import AccountQuota, Bucket
from agylib.state_file import wait_exclusive

# A quota answer, "no credentials" or a refused location is reused this long. Quota only moves
# while the account is used, so the number of an idle account can only be older than the truth,
# never too generous; a refused location follows the network, so it can lift at any time.
CACHE_TTL_SECONDS = 1800
# A refusal of the account itself only the user can lift: a forced refresh, or a caller that
# needs a quota report (see `needs_probe`), asks again sooner.
REFUSAL_TTL_SECONDS = 24 * 3600
# Bump it whenever probing learns to judge differently: every outcome an older version cached is
# probed once more (see `_distrusted`).
CACHE_VERSION = 5
# Writers hold the cache's file lock for one read-modify-save; a lock held this long means
# another process is stuck, not merely busy.
_CACHE_LOCK_WAIT_SECONDS = 5.0


class CacheBusyError(RuntimeError):
    """The quota cache file lock stayed busy for too long."""


@dataclass(frozen=True)
class Snapshot:
    """One probe outcome and when it finished."""

    quota: AccountQuota
    at: float


@dataclass(frozen=True)
class Entry:
    latest: Snapshot  # newest probe, whatever its outcome
    good: Snapshot | None = None  # newest successful probe, kept while later ones fail
    failures: int = 0  # consecutive failed probes, latest included
    legacy: bool = False  # written by another cache version, so probe once more before trusting


@dataclass(frozen=True)
class AccountView:
    """What agyq draws for one account.

    `quota` is the newest probe, or the last good one when newer probes failed; in that case
    `stale_for` is its age and `failure` is the newest probe's failure.
    """

    quota: AccountQuota
    stale_for: float | None = None
    failure: AccountQuota | None = None
    failures: int = 0


def _with_known_plan(quota: AccountQuota, previous: Entry | None) -> AccountQuota:
    """`quota` with the plan learned earlier: a usage report says nothing about the plan."""
    if previous is None or quota.tier_id or quota.tier_name:
        return quota
    known = previous.latest.quota
    if not (known.tier_id or known.tier_name):
        return quota
    return replace(quota, tier_id=known.tier_id, tier_name=known.tier_name)


def advance(previous: Entry | None, quota: AccountQuota, at: float) -> Entry:
    """The entry after a probe finished with `quota`."""
    snapshot = Snapshot(_with_known_plan(quota, previous), at)
    if quota.status == "ok":
        return Entry(snapshot, good=snapshot)
    if not quota.failed:
        # A settled answer (a refusal, no credentials) supersedes whatever was known before.
        return Entry(snapshot)
    return Entry(
        snapshot,
        good=previous.good if previous else None,
        failures=(previous.failures if previous else 0) + 1,
    )


def _lifetime(entry: Entry) -> float:
    """How long the newest probe of an account answers a refresh request."""
    quota = entry.latest.quota
    if quota.failed:
        return retry_delay(entry.failures)
    return REFUSAL_TTL_SECONDS if quota.refused else CACHE_TTL_SECONDS


def needs_probe(
    entry: Entry | None,
    now: float,
    requested_at: float,
    force: bool,
    *,
    need_report: bool = False,
) -> bool:
    """Whether a refresh requested at `requested_at` has to probe this account.

    A probe finished after the request already answers it, which is how refreshes running in
    parallel avoid repeating each other's work. `need_report` is for a caller that can act only
    on a quota report: whatever else the account last answered (a failure, a refusal, no login)
    is asked again however fresh it is, since the network may have changed since.
    """
    if entry is None:
        return True
    checked = entry.latest.at
    if checked > now:
        return True  # dated in the future: the clock was set back, so the age is meaningless
    if checked >= requested_at:
        return False
    if force or entry.legacy:
        return True
    if need_report and entry.latest.quota.status != "ok":
        return True
    return now - checked >= _lifetime(entry)


def _view_of(entry: Entry, now: float) -> AccountView:
    latest = entry.latest.quota
    if not latest.failed or entry.good is None:
        return AccountView(latest, failures=entry.failures)
    return AccountView(
        entry.good.quota,
        stale_for=max(0.0, now - entry.good.at),
        failure=latest,
        failures=entry.failures,
    )


def _best_known(entry: Entry) -> AccountQuota:
    latest = entry.latest.quota
    return entry.good.quota if latest.failed and entry.good else latest


def _snapshot_to_json(snapshot: Snapshot) -> dict[str, object]:
    return {"at": snapshot.at, "result": snapshot.quota.to_json()}


def _entry_to_json(entry: Entry) -> dict[str, object]:
    data = _snapshot_to_json(entry.latest)
    if entry.failures:
        data["failures"] = entry.failures
    # A successful latest probe is its own good snapshot, so only an older one is stored.
    if entry.latest.quota.failed and entry.good is not None:
        data["good"] = _snapshot_to_json(entry.good)
    return data


def _snapshot_from_json(obj: object) -> Snapshot | None:
    if not isinstance(obj, dict):
        return None
    at, quota = obj.get("at"), AccountQuota.from_json(obj.get("result"))
    if isinstance(at, bool) or not isinstance(at, int | float) or quota is None:
        return None
    return Snapshot(quota, float(at))


def _entry_from_json(obj: object) -> Entry | None:
    latest = _snapshot_from_json(obj)
    if latest is None or not isinstance(obj, dict):
        return None
    failures = obj.get("failures", 0)
    if isinstance(failures, bool) or not isinstance(failures, int) or failures < 0:
        return None
    good = latest if latest.quota.status == "ok" else _snapshot_from_json(obj.get("good"))
    return Entry(latest, good, failures)


def _distrusted(entry: Entry) -> Entry:
    """An entry another cache version wrote, flagged for one more probe.

    Which of its outcomes were wrong is exactly what the version change may have been about, so
    none is trusted: a refusal can have been the caller's own doing and a failure can have been
    a wrong guess. The failures it counted are dropped for the same reason.
    """
    return Entry(entry.latest, entry.good, legacy=True)


class UsageCache:
    """Entries by account email, persisted as one JSON file.

    Several processes may write it: a writer merges what the others saved first (`absorb`).
    """

    def __init__(
        self,
        entries: Mapping[str, Entry] | None = None,
        path: Path = QUOTA_CACHE,
        *,
        disk_stamp: tuple[int, int] | None = None,
    ) -> None:
        self._entries = dict(entries or {})
        self._path = path
        self._disk_stamp = disk_stamp

    @classmethod
    def load(cls, path: Path = QUOTA_CACHE) -> UsageCache:
        """The saved cache; a missing or unreadable file gives an empty one.

        Entries that fail validation are dropped one by one, not the whole file.
        """
        try:
            st = path.stat()
            stamp: tuple[int, int] | None = (int(st.st_mtime_ns), int(st.st_size))
            content: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls(path=path)
        legacy_file = isinstance(content, dict) and content.get("version") != CACHE_VERSION
        raw = content.get("accounts") if isinstance(content, dict) else None
        entries: dict[str, Entry] = {}
        if isinstance(raw, dict):
            for email, item in raw.items():
                entry = _entry_from_json(item)
                if isinstance(email, str) and entry is not None:
                    entries[email] = _distrusted(entry) if legacy_file else entry
        return cls(entries, path, disk_stamp=stamp)

    @property
    def path(self) -> Path:
        return self._path

    def get(self, email: str) -> Entry | None:
        return self._entries.get(email)

    def absorb(self, other: UsageCache) -> None:
        """Take over what another process learned since this cache was loaded."""
        for email, entry in other._entries.items():
            mine = self._entries.get(email)
            if mine is None or entry.latest.at > mine.latest.at:
                self._entries[email] = entry

    def absorb_disk_changes(self) -> None:
        """Reload and merge external disk updates only if the file stat changed."""
        try:
            st = self._path.stat()
            stamp = (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return
        if stamp == self._disk_stamp:
            return
        disk = UsageCache.load(self._path)
        self.absorb(disk)
        self._disk_stamp = disk._disk_stamp

    def record(self, email: str, quota: AccountQuota, at: float) -> None:
        self._entries[email] = advance(self._entries.get(email), quota, at)

    def exhaust(self, email: str, bucket: str, reset: str, at: float) -> bool:
        """Record that `bucket` of `email` ran out and comes back at `reset`; whether it was.

        The rest of the quota stays as it was known. Only an account whose quota is known can be
        updated that way: one never probed, or whose entry another cache version wrote, has
        nothing to build on, and is left for its own probe.
        """
        entry = self._entries.get(email)
        if entry is None or entry.legacy:
            return False
        known = _best_known(entry)
        if known.status != "ok":
            return False
        self.record(email, replace(known, buckets={**known.buckets, bucket: Bucket(0, reset)}), at)
        return True

    def retain(self, accounts: Iterable[str]) -> None:
        """Forget accounts that are no longer configured."""
        keep = set(accounts)
        self._entries = {email: entry for email, entry in self._entries.items() if email in keep}

    def save(self) -> None:
        """Atomic replace, so a concurrent reader never sees a half-written file.

        Called within `changing()`: writers of one process share the temp file name.
        A cache that cannot be written only costs the next run a refresh, so errors are dropped.
        """
        payload: dict[str, object] = {
            "accounts": {email: _entry_to_json(e) for email, e in self._entries.items()}
        }
        if not any(entry.legacy for entry in self._entries.values()):
            payload["version"] = CACHE_VERSION
        with contextlib.suppress(OSError):
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_name(f".{self._path.name}.{os.getpid()}.tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self._path)
            st = self._path.stat()
            self._disk_stamp = (int(st.st_mtime_ns), int(st.st_size))

    def views(self, accounts: Sequence[str], now: float) -> dict[str, AccountView]:
        """Display state of each account; every one of them must have been probed."""
        return {email: _view_of(self._entries[email], now) for email in accounts}

    def age_seconds(self, accounts: Sequence[str], now: float) -> int:
        """Age of the oldest probe among `accounts`."""
        oldest = min((self._entries[email].latest.at for email in accounts), default=now)
        return int(max(0.0, now - oldest))

    def last_known(self) -> dict[str, AccountQuota]:
        """Best known quota per account, for ranking: a failed probe keeps older data usable."""
        return {email: _best_known(entry) for email, entry in self._entries.items()}


_CHANGING = threading.RLock()


@contextlib.contextmanager
def changing() -> Iterator[None]:
    """This process's turn to change the quota cache: read, change and save as one.

    The threads of a process take turns: a save of a cache read before another thread's change
    would undo that change. Reentrant, so a turn may be taken inside another one.
    """
    with _CHANGING:
        yield


@contextlib.contextmanager
def cache_lock(path: Path = QUOTA_CACHE) -> Iterator[None]:
    """Serialize cache writers across processes; raises CacheBusyError after a bounded wait."""
    lock_file = path.with_name(f"{path.name}.lock")
    with wait_exclusive(lock_file, _CACHE_LOCK_WAIT_SECONDS) as held:
        if not held:
            raise CacheBusyError(f"额度缓存正被另一个进程写入：{path}")
        yield


@contextlib.contextmanager
def updating(path: Path = QUOTA_CACHE) -> Iterator[UsageCache]:
    """The saved cache at `path` under both the in-process and cross-process writers' locks."""
    with changing(), cache_lock(path):
        yield UsageCache.load(path)
