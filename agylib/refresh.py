"""Refreshing the stale part of the quota cache and of the per-account model catalog.

Probes run concurrently via direct Cloud Code HTTPS (`agylib.cloud_probe`) using each
account's saved backup token directly—zero `agy` subprocess launches, zero active-slot
writes, and zero lock contention with running or starting interactive sessions.

[INPUT]
- agylib.accounts::AccountError, AccountStore, email_of (POS: 账号与槽位仓库)
- agylib.catalog::Model, ModelCatalog, parse_models (POS: 每账号模型清单)
- agylib.cloud_probe::CloudProbeResult, probe_account (POS: 直连云端额度探测)
- agylib.paths::MODELS_CACHE, QUOTA_CACHE (POS: 文件路径常量)
- agylib.probe::AbortCheck, AgyResult (POS: agy 探测运行)
- agylib.quota::AccountQuota, parse_usage (POS: 额度模型与解析)
- agylib.usage_cache::needs_probe, UsageCache (POS: 额度缓存)
[OUTPUT]
- refresh_stale: 并发直连刷新过期的额度与清单
- probe_token: 在给定凭据下直连探测额度并回收刷新后的令牌
- quota_from_result / models_from_result: 把单次 agy /usage 或 models 输出解析为结构化结果
- RefreshYieldedError: 保留供上层兼容捕获的异常类型
[POS] 额度与清单刷新。并发直连 Cloud Code 刷新账号额度与模型清单，零锁零切号且不打断任何会话。
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import NamedTuple

from agylib.accounts import AccountError, AccountStore, email_of
from agylib.catalog import Model, ModelCatalog, parse_models
from agylib.cloud_probe import CloudProbeResult, probe_account
from agylib.paths import MODELS_CACHE, QUOTA_CACHE
from agylib.probe import AbortCheck, AgyResult
from agylib.quota import AccountQuota, parse_usage
from agylib.usage_cache import UsageCache, needs_probe

# Answers that prove the network reaches Google: failures next to them are worth a retry.
_REACHED_GOOGLE = frozenset({"ok", "ineligible", "unsupported_region"})
_REGION_REFUSAL = re.compile(r"not (?:currently )?available in your location")
_VERIFY_URL = re.compile(r"https://accounts\.google\.com/[^\s\"'\\]+")
_MAX_WORKERS = 4


class Progress(NamedTuple):
    position: int
    total: int
    email: str
    retry: bool


ProgressCallback = Callable[[Progress], None]


class RefreshYieldedError(Exception):
    """Kept as a boundary type for callers handling interrupted background refreshes."""


def quota_from_result(result: AgyResult) -> AccountQuota:
    """Interpret how `agy /usage` ended."""
    meta = result.meta
    tier_id = meta.tier_id if meta is not None else ""
    tier_name = meta.tier_name if meta is not None else ""
    region_code = meta.region_code if meta is not None else ""
    if result.outcome == "oauth_prompt":
        return AccountQuota(
            "auth_failed", tier_id=tier_id, tier_name=tier_name, region_code=region_code
        )
    if result.outcome == "timeout":
        return AccountQuota(
            "timeout", tier_id=tier_id, tier_name=tier_name, region_code=region_code
        )
    if result.code == 0:
        usage = parse_usage(result.stdout)
        return (
            AccountQuota(
                "ok",
                usage.buckets(),
                usage.members,
                tier_id=tier_id,
                tier_name=tier_name,
                region_code=region_code,
            )
            if usage
            else AccountQuota(
                "parse_err", tier_id=tier_id, tier_name=tier_name, region_code=region_code
            )
        )
    lowered = result.stderr.lower()
    if _REGION_REFUSAL.search(lowered):
        return AccountQuota(
            "unsupported_region", tier_id=tier_id, tier_name=tier_name, region_code=region_code
        )
    if "not eligible" in lowered:
        verify_match = _VERIFY_URL.search(result.stderr)
        return AccountQuota(
            "ineligible",
            message=verify_match.group(0) if verify_match else "",
            tier_id=tier_id,
            tier_name=tier_name,
            region_code=region_code,
        )
    return AccountQuota(
        "error",
        message=" ".join(result.stderr.split()),
        tier_id=tier_id,
        tier_name=tier_name,
        region_code=region_code,
    )


def models_from_result(result: AgyResult) -> list[Model] | None:
    """The models `agy models` listed, or None when it did not get to list any."""
    if result.outcome != "exited" or result.code != 0:
        return None
    tags = result.meta.model_tags if result.meta is not None else None
    return parse_models(result.stdout, tags=tags) or None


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
    listing = catalog._listings.get(email)
    if listing is not None and listing.failures > 0:
        return catalog.needs_fetch(email, now)
    if catalog.needs_fetch(email, now):
        return True
    return _catalog_misses_members(catalog.models(email), members)


def probe_token(
    store: AccountStore,
    token: str | None,
    abort: AbortCheck | None = None,
    *,
    email: str = "",
) -> AccountQuota:
    """Quota of the account behind `token` via direct Cloud Code HTTP without touching any slot."""
    _ = abort
    if not token:
        return AccountQuota("no_keychain")
    result = probe_account(token, need_models=False)
    if result.updated_login_raw:
        with contextlib.suppress(AccountError):
            target = email or email_of(token)
            if target and target != "unknown":
                store.write_backup(target, result.updated_login_raw)
    return result.quota


def _retry_candidates(first_pass: Mapping[str, AccountQuota]) -> list[str]:
    """Accounts worth retrying immediately when another probe proved reachability."""
    failed = [email for email, quota in first_pass.items() if quota.failed]
    reached = any(quota.status in _REACHED_GOOGLE for quota in first_pass.values())
    return failed if reached or len(first_pass) == 1 else []


class _Run:
    """Concurrent direct-HTTP probe runner persisting each arrival atomically."""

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
        on_progress: ProgressCallback | None,
        clock: Callable[[], float],
    ) -> None:
        self._store = store
        self._cache = cache
        self._catalog = catalog
        self._accounts = list(retain_accounts if retain_accounts is not None else accounts)
        self._asked_at = asked_at
        self._force = force
        self._on_progress = on_progress
        self._clock = clock
        self._state_lock = threading.Lock()

    def is_due(self, email: str) -> bool:
        entry, now = self._cache.get(email), self._clock()
        if needs_probe(entry, now, self._asked_at, self._force):
            return True
        if entry is None or entry.latest.quota.status != "ok":
            return False
        return _should_fetch_models(self._catalog, email, entry.latest.quota.members, now)

    def _need_models_for(self, email: str) -> bool:
        entry = self._cache.get(email)
        members = entry.latest.quota.members if entry is not None else None
        return _should_fetch_models(self._catalog, email, members, self._clock())

    def _read_credential(self, email: str) -> tuple[str | None, AccountQuota | None]:
        try:
            raw = self._store.backup_raw(email)
        except AccountError as exc:
            return None, AccountQuota("error", message=exc.for_journal())
        if raw is None:
            return None, AccountQuota("no_keychain")
        return raw, None

    def _record_result(self, email: str, res: CloudProbeResult) -> AccountQuota:
        now = self._clock()
        with self._state_lock:
            if res.updated_login_raw:
                with contextlib.suppress(AccountError):
                    self._store.write_backup(email, res.updated_login_raw)
            self._cache.absorb(UsageCache.load(self._cache.path))
            self._cache.record(email, res.quota, now)
            self._cache.retain(self._accounts)
            self._cache.save()
            if res.quota.status == "ok" and res.models_fetched:
                self._catalog.absorb(ModelCatalog.load(self._catalog.path))
                self._catalog.record(email, res.models, now, default_model=res.default_model)
                self._catalog.retain(self._accounts)
                self._catalog.save()
            return res.quota

    def _probe_one(self, email: str, raw: str, need_models: bool) -> CloudProbeResult:
        res = probe_account(raw, need_models=need_models)
        if res.quota.status == "ok" and not res.models_fetched:
            with self._state_lock:
                missed = _catalog_misses_members(
                    self._catalog.models(email), res.quota.members
                )
            if missed:
                next_raw = res.updated_login_raw or raw
                follow = probe_account(next_raw, need_models=True)
                if follow.quota.status == "ok":
                    return CloudProbeResult(
                        quota=follow.quota,
                        models=follow.models,
                        default_model=follow.default_model,
                        updated_login_raw=follow.updated_login_raw or res.updated_login_raw,
                        models_fetched=True,
                    )
        return res

    def probe(self, emails: Sequence[str], *, retry: bool) -> dict[str, AccountQuota]:
        results: dict[str, AccountQuota] = {}
        total = len(emails)
        work: list[tuple[str, str, bool]] = []
        completed = 0

        for email in emails:
            raw, immediate = self._read_credential(email)
            if immediate is not None or raw is None:
                quota = immediate or AccountQuota("no_keychain")
                results[email] = self._record_result(email, CloudProbeResult(quota=quota))
                completed += 1
                if self._on_progress is not None:
                    self._on_progress(Progress(completed, total, email, retry))
                continue
            with self._state_lock:
                need_models = self._need_models_for(email)
            work.append((email, raw, need_models))

        if not work:
            return results

        workers = min(_MAX_WORKERS, len(work))
        executor = ThreadPoolExecutor(max_workers=workers)
        try:
            futures = {
                executor.submit(self._probe_one, email, raw, need_models): email
                for email, raw, need_models in work
            }
            for future in as_completed(futures):
                email = futures[future]
                res = future.result()
                quota = self._record_result(email, res)
                results[email] = quota
                completed += 1
                if self._on_progress is not None:
                    self._on_progress(Progress(completed, total, email, retry))
        except BaseException:
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        else:
            executor.shutdown(wait=True)
        return results


def refresh_stale(
    store: AccountStore,
    accounts: Sequence[str],
    *,
    retain_accounts: Sequence[str] | None = None,
    force: bool = False,
    requested_at: float | None = None,
    on_progress: ProgressCallback | None = None,
    on_wait: Callable[[], None] | None = None,
    background: bool = False,
    cache_path: Path = QUOTA_CACHE,
    catalog_path: Path = MODELS_CACHE,
    clock: Callable[[], float] = time.time,
) -> UsageCache:
    """Concurrently probe accounts whose cached answer or model catalog is out of date."""
    _ = (on_wait, background)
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
        on_progress=on_progress,
        clock=clock,
    )
    targets = [a for a in accounts if run.is_due(a)]
    if not targets:
        return cache
    first_pass = run.probe(targets, retry=False)
    if retry_emails := _retry_candidates(first_pass):
        run.probe(retry_emails, retry=True)
    return cache
