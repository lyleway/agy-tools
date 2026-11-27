"""Shared setup for `refresh_stale` tests: scripted direct-HTTP probe answers, temp caches."""

from __future__ import annotations

import threading
from collections.abc import Callable
from unittest import mock

from agylib import refresh
from agylib.accounts import AccountStore, email_of
from agylib.catalog import Model, ModelCatalog, parse_models
from agylib.cloud_probe import CloudProbeResult
from agylib.probe import AgyResult
from agylib.quota import AccountQuota
from agylib.refresh import ProgressCallback
from agylib.usage_cache import UsageCache
from tests.probe_results import GOOD, MODELS_OK, STANDARD_LIST
from tests.support import ACCOUNTS, FakeKeychain, make_token, seed_store
from tests.tmpdir import TempDirTestCase

NOW = 50_000.0
A, B, C = ACCOUNTS
STANDARD_MODELS: tuple[Model, ...] = tuple(parse_models(STANDARD_LIST))


class RefreshHarness(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cache_path = self.tmp / "cache" / "quota_cache.json"
        self.catalog_path = self.tmp / "cache" / "models.json"
        self.lock_path = self.tmp / "slot.lock"
        self.keychain = FakeKeychain()
        self.store = seed_store(AccountStore(self.keychain, self.lock_path), ACCOUNTS, live=A)
        self.live_raw = self.store.slot_raw()
        self.keychain.writes.clear()
        self.now = NOW
        self._lock = threading.Lock()
        self.script: dict[str, list[AgyResult | CloudProbeResult | BaseException]] = {}
        self.models_script: dict[str, list[AgyResult | BaseException]] = {}
        self.calls: list[tuple[str, str]] = []
        self.runs: list[tuple[str, str]] = []
        self._seed_catalog(*ACCOUNTS)
        patcher = mock.patch.object(refresh, "probe_account", side_effect=self._probe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _probe(
        self, raw: str, *, need_models: bool = True, **_kwargs: object
    ) -> CloudProbeResult:
        email = email_of(raw)
        with self._lock:
            self.calls.append((email, raw))
            self.runs.append(("usage", email))
            queue = self.script.get(email)
            step = queue.pop(0) if queue else GOOD
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, CloudProbeResult):
            return step
        quota = refresh.quota_from_result(step)
        if quota.status != "ok" or not need_models:
            return CloudProbeResult(quota=quota, models_fetched=False)
        with self._lock:
            self.runs.append(("models", email))
            m_queue = self.models_script.get(email)
            m_step = m_queue.pop(0) if m_queue else MODELS_OK
        if isinstance(m_step, BaseException):
            raise m_step
        mods = refresh.models_from_result(m_step)
        meta = m_step.meta
        default_model = meta.default_model if meta is not None else ""
        return CloudProbeResult(
            quota=quota,
            models=tuple(mods) if mods else None,
            default_model=default_model,
            models_fetched=True,
        )

    @property
    def probed(self) -> list[str]:
        return [email for email, _ in self.calls]

    @property
    def listed(self) -> list[str]:
        """Accounts whose model list was asked for, in order."""
        return [email for what, email in self.runs if what == "models"]

    def _seed_cache(self, **entries: tuple[AccountQuota, float]) -> None:
        cache = UsageCache(path=self.cache_path)
        for name, (quota, at) in entries.items():
            cache.record(f"{name}@x.com", quota, at)
        cache.save()

    def _seed_settled_quota(self, at: float = NOW - 5) -> None:
        """Every account has a good quota from `at`."""
        ok = refresh.quota_from_result(GOOD)
        self._seed_cache(a=(ok, at), b=(ok, at), c=(ok, at))

    def _seed_catalog(self, *emails: str, at: float = NOW - 5) -> None:
        """Leave exactly `emails` with a list that was fetched at `at`."""
        catalog = ModelCatalog(path=self.catalog_path)
        for email in emails:
            catalog.record(email, STANDARD_MODELS, at)
        catalog.save()

    def _refresh(
        self,
        accounts: list[str] | None = None,
        *,
        force: bool = False,
        requested_at: float | None = None,
        on_progress: ProgressCallback | None = None,
        on_wait: Callable[[], None] | None = None,
        background: bool = False,
    ) -> UsageCache:
        return refresh.refresh_stale(
            self.store,
            accounts or ACCOUNTS,
            force=force,
            requested_at=requested_at,
            on_progress=on_progress,
            on_wait=on_wait,
            background=background,
            cache_path=self.cache_path,
            catalog_path=self.catalog_path,
            clock=lambda: self.now,
        )

    def _status(self, cache: UsageCache, email: str) -> tuple[str, int]:
        entry = cache.get(email)
        assert entry is not None
        return entry.latest.quota.status, entry.failures

    @staticmethod
    def backup_token(email: str) -> str:
        return make_token(email, access="backup")
