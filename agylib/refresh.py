"""Refreshing the stale part of the quota cache and of the per-account model catalog.

Each due account is asked through the official `agy` (`agylib.account_probe`), in a private
gemini dir of its own: no session slot is read or written, so sessions keep running untouched.
At most `_MAX_WORKERS` agy processes run at once, because each one weighs ~170 MB and a bad
network stretches every one of them.

[INPUT]
- agylib.account_probe::ProbeResult, probe_account (POS: 单账号探测)
- agylib.accounts::AccountError, AccountStore (POS: 账号与槽位仓库)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::ProbeCancelledError (POS: 面向用户的错误)
- agylib.paths::MODELS_CACHE, PROBE_HOMES_DIR, QUOTA_CACHE (POS: 文件路径常量)
- agylib.probe_home::ProbeHome (POS: 探测专用配置目录)
- agylib.quota::AccountQuota (POS: 额度模型与解析)
- agylib.quota_observations::observations_path, record (POS: 额度观察日志)
- agylib.usage_cache::changing, needs_probe, UsageCache (POS: 额度缓存)
[OUTPUT]
- refresh_stale: 并发刷新过期的额度与清单；need_report 时最新回答不是额度报告的账号也重新询问
- Progress / ProgressCallback: 刷新进度
[POS] 额度与清单刷新。并发用官方 agy 刷新账号额度与模型清单，不碰会话槽位、不打断任何会话。
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import NamedTuple

from agylib.account_probe import ProbeResult, probe_account
from agylib.accounts import AccountError, AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.errors import ProbeCancelledError
from agylib.paths import MODELS_CACHE, PROBE_HOMES_DIR, QUOTA_CACHE
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota
from agylib.quota_observations import observations_path
from agylib.quota_observations import record as record_observation
from agylib.usage_cache import UsageCache, changing, needs_probe

# Answers that prove the network reaches Google: failures next to them are worth a retry.
_REACHED_GOOGLE = frozenset({"ok", "ineligible", "unsupported_region"})
_MAX_WORKERS = 2
# How often a refresh looks for its caller having given up on it.
_ABANDON_POLL_SECONDS = 0.1


class Progress(NamedTuple):
    position: int
    total: int
    email: str
    retry: bool


ProgressCallback = Callable[[Progress], None]


def _catalog_misses_members(
    catalog_models: Sequence[Model] | None, members: Mapping[str, tuple[str, ...]] | None
) -> bool:
    """Whether quota reports models in its members that the catalog does not yet know."""
    if not members or not catalog_models:
        return False
    catalog_names = {m.name.lower() for m in catalog_models}
    for group_members in members.values():
        for member in group_members:
            m_lower = member.lower()
            if not any(m_lower in c_name for c_name in catalog_names):
                return True
    return False


def _should_fetch_models(
    catalog: ModelCatalog,
    email: str,
    members: Mapping[str, tuple[str, ...]] | None,
    now: float,
) -> bool:
    """Whether an account's model list is missing, due for retry, expired, or out of sync."""
    if catalog.failures(email) > 0:
        return catalog.needs_fetch(email, now)  # a failing fetch follows its backoff, nothing else
    if catalog.needs_fetch(email, now):
        return True
    return _catalog_misses_members(catalog.models(email), members)


def _retry_candidates(first_pass: Mapping[str, AccountQuota]) -> list[str]:
    """Accounts worth retrying immediately when another probe proved reachability."""
    failed = [email for email, quota in first_pass.items() if quota.failed]
    reached = any(quota.status in _REACHED_GOOGLE for quota in first_pass.values())
    return failed if reached or len(first_pass) == 1 else []


class _Run:
    """Concurrent agy probe runner persisting each arrival atomically."""

    def __init__(
        self,
        store: AccountStore,
        cache: UsageCache,
        catalog: ModelCatalog,
        accounts: Sequence[str],
        *,
        retain_accounts: Sequence[str] | None = None,
        asked_at: float,
        force: bool,
        need_report: bool,
        with_models: bool,
        home_root: Path,
        on_progress: ProgressCallback | None,
        on_wait: Callable[[], None] | None,
        clock: Callable[[], float],
        abandoned: threading.Event | None,
    ) -> None:
        self._store = store
        self._cache = cache
        self._catalog = catalog
        self._accounts = list(retain_accounts if retain_accounts is not None else accounts)
        self._asked_at = asked_at
        self._force = force
        self._need_report = need_report
        self._with_models = with_models
        self._home_root = home_root
        self._on_progress = on_progress
        self._on_wait = on_wait
        self._clock = clock
        self._state_lock = threading.Lock()
        self._abandoned = abandoned
        self._cancel = threading.Event()

    def is_due(self, email: str) -> bool:
        entry, now = self._cache.get(email), self._clock()
        if needs_probe(entry, now, self._asked_at, self._force, need_report=self._need_report):
            return True
        if not self._with_models or entry is None or entry.latest.quota.status != "ok":
            return False
        return _should_fetch_models(self._catalog, email, entry.latest.quota.members, now)

    def _still_due(self, email: str) -> bool:
        """Due even after whatever other processes saved while this one waited its turn."""
        with self._state_lock:
            self._cache.absorb_disk_changes()
            self._catalog.absorb_disk_changes()
            return self.is_due(email)

    def _still_failing(self, email: str) -> bool:
        """Still failing after whatever other processes saved while this one waited its turn."""
        with self._state_lock:
            self._cache.absorb_disk_changes()
            entry = self._cache.get(email)
            return entry is None or entry.latest.quota.failed

    def _models_due(self, email: str, quota: AccountQuota) -> bool:
        if not self._with_models:
            return False
        with self._state_lock:
            return _should_fetch_models(self._catalog, email, quota.members, self._clock())

    def _read_credential(self, email: str) -> tuple[str | None, AccountQuota | None]:
        try:
            raw = self._store.backup_raw(email)
        except AccountError as exc:
            return None, AccountQuota("error", message=exc.for_journal())
        if raw is None:
            return None, AccountQuota("no_keychain")
        return raw, None

    def _record_result(self, email: str, res: ProbeResult) -> AccountQuota:
        now = self._clock()
        with self._state_lock:
            # Another thread of this process may be changing the cache: the merge and the save
            # must not interleave with that change, or its save would undo this one or vice versa.
            with changing():
                self._cache.absorb_disk_changes()
                self._cache.record(email, res.quota, now)
                self._cache.retain(self._accounts)
                self._cache.save()
            if res.quota.status == "ok":
                values = {
                    key: (bucket.pct / 100.0, bucket.reset)
                    for key, bucket in res.quota.buckets.items()
                    if bucket.pct >= 0
                }
                if values:
                    record_observation(
                        observations_path(self._cache.path),
                        email,
                        round(now * 1000),
                        values,
                        exact=False,
                    )
            if res.quota.status == "ok" and res.models_fetched:
                self._catalog.absorb_disk_changes()
                self._catalog.record(email, res.models, now)
                self._catalog.retain(self._accounts)
                self._catalog.save()
            return res.quota

    def _answered_elsewhere(self, email: str) -> AccountQuota:
        """What another process saved for `email` while this one waited for its turn."""
        with self._state_lock:
            entry = self._cache.get(email)
        return entry.latest.quota if entry is not None else AccountQuota("error")

    def _probe_one(self, email: str, raw: str, *, retry: bool) -> AccountQuota:
        still_wanted = self._still_failing if retry else self._still_due
        try:
            res = probe_account(
                ProbeHome(email, self._home_root),
                raw,
                models_due=lambda quota: self._models_due(email, quota),
                on_wait=self._on_wait,
                still_due=lambda: still_wanted(email),
                cancel=self._cancel,
            )
        except AccountError as exc:
            # One account's home failing must not end the refresh of the others.
            return self._record_result(
                email, ProbeResult(AccountQuota("error", message=exc.for_journal()))
            )
        return self._answered_elsewhere(email) if res is None else self._record_result(email, res)

    def _report(self, completed: int, total: int, email: str, retry: bool) -> None:
        if self._on_progress is not None:
            self._on_progress(Progress(completed, total, email, retry))

    def probe(self, emails: Sequence[str], *, retry: bool) -> dict[str, AccountQuota]:
        results: dict[str, AccountQuota] = {}
        total = len(emails)
        work: list[tuple[str, str]] = []
        completed = 0

        for email in emails:
            raw, immediate = self._read_credential(email)
            if raw is None:
                quota = immediate or AccountQuota("no_keychain")
                results[email] = self._record_result(email, ProbeResult(quota))
                completed += 1
                self._report(completed, total, email, retry)
                continue
            work.append((email, raw))

        if not work:
            return results

        with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(work))) as executor:
            futures = {
                executor.submit(self._probe_one, email, raw, retry=retry): email
                for email, raw in work
            }
            pending = set(futures)
            try:
                while pending:
                    done, pending = wait(
                        pending, timeout=_ABANDON_POLL_SECONDS, return_when=FIRST_COMPLETED
                    )
                    if self._abandoned is not None and self._abandoned.is_set():
                        raise ProbeCancelledError
                    for future in done:
                        email = futures[future]
                        results[email] = future.result()
                        completed += 1
                        self._report(completed, total, email, retry)
            except BaseException:
                # Running probes see the flag within a poll and kill their agy; the rest never
                # start. Leaving the pool waits for them, so nothing writes after we return.
                self._cancel.set()
                for future in futures:
                    future.cancel()
                raise
        return results


def refresh_stale(
    store: AccountStore,
    accounts: Sequence[str],
    *,
    retain_accounts: Sequence[str] | None = None,
    force: bool = False,
    need_report: bool = False,
    with_models: bool = True,
    requested_at: float | None = None,
    on_progress: ProgressCallback | None = None,
    on_wait: Callable[[], None] | None = None,
    cache_path: Path = QUOTA_CACHE,
    catalog_path: Path = MODELS_CACHE,
    home_root: Path = PROBE_HOMES_DIR,
    clock: Callable[[], float] = time.time,
    cancel: threading.Event | None = None,
) -> UsageCache:
    """Concurrently probe accounts whose cached answer or model catalog is out of date.

    `retain_accounts` is the full account list when `accounts` is only a part of it: whatever the
    caches hold for accounts outside it is dropped. `need_report` also asks again every account
    whose newest answer is not a quota report (see `needs_probe`). `with_models` False leaves the
    model lists alone (a switch in progress must not wait for them). Setting `cancel` abandons
    the refresh: running agy processes are killed and ProbeCancelledError is raised.
    """
    with contextlib.suppress(AccountError):
        store.harvest_slot()
    asked_at = clock() if requested_at is None else requested_at
    cache = UsageCache.load(cache_path)
    run = _Run(
        store,
        cache,
        ModelCatalog.load(catalog_path),
        accounts,
        retain_accounts=retain_accounts,
        asked_at=asked_at,
        force=force,
        need_report=need_report,
        with_models=with_models,
        home_root=home_root,
        on_progress=on_progress,
        on_wait=on_wait,
        clock=clock,
        abandoned=cancel,
    )
    targets = [a for a in accounts if run.is_due(a)]
    if not targets:
        return cache
    first_pass = run.probe(targets, retry=False)
    if retry_emails := _retry_candidates(first_pass):
        run.probe(retry_emails, retry=True)
    return cache
