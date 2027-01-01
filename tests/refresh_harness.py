"""Shared setup for `refresh_stale` tests: scripted agy answers, temp caches."""

from __future__ import annotations

import threading
from collections.abc import Callable
from unittest import mock

from agylib import refresh
from agylib.account_probe import ProbeResult, models_from_result, quota_from_result
from agylib.accounts import AccountStore, email_of
from agylib.catalog import Model, ModelCatalog, parse_models
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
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
        self.warmup_path = self.tmp / "cache" / "warmup.json"
        self.home_root = self.tmp / "homes"
        self.lock_path = self.tmp / "slot.lock"
        self.keychain = FakeKeychain()
        self.store = seed_store(AccountStore(self.keychain, self.lock_path), ACCOUNTS, live=A)
        self.live_raw = self.store.slot_raw()
        self.keychain.writes.clear()
        self.now = NOW
        self._lock = threading.Lock()
        self.script: dict[str, list[AgyResult | ProbeResult | BaseException]] = {}
        self.models_script: dict[str, list[AgyResult | BaseException]] = {}
        self.calls: list[tuple[str, str]] = []
        self.runs: list[tuple[str, str]] = []
        self.cancels: list[threading.Event | None] = []
        self.before_probe: Callable[[str], None] | None = None
        self._seed_catalog(*ACCOUNTS)
        patcher = mock.patch.object(refresh, "probe_account", side_effect=self._probe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _probe(
        self,
        home: ProbeHome,
        raw: str,
        *,
        models_due: Callable[[AccountQuota], bool],
        warm: Callable[[ProbeHome, AccountQuota, tuple[Model, ...] | None], AccountQuota]
        | None = None,
        on_wait: Callable[[], None] | None = None,
        still_due: Callable[[], bool] | None = None,
        cancel: threading.Event | None = None,
    ) -> ProbeResult | None:
        _ = on_wait
        if still_due is not None and not still_due():
            return None
        email = email_of(raw)
        if self.before_probe is not None:
            self.before_probe(email)
        with self._lock:
            self.calls.append((email, raw))
            self.runs.append(("usage", email))
            self.cancels.append(cancel)
            queue = self.script.get(email)
            step = queue.pop(0) if queue else GOOD
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, ProbeResult):
            return step
        quota = quota_from_result(step)
        if quota.status != "ok":
            return ProbeResult(quota)
        models: tuple[Model, ...] | None = None
        models_fetched = False
        if models_due(quota):
            with self._lock:
                self.runs.append(("models", email))
                m_queue = self.models_script.get(email)
                m_step = m_queue.pop(0) if m_queue else MODELS_OK
            if isinstance(m_step, BaseException):
                raise m_step
            fetched = models_from_result(m_step)
            models = tuple(fetched) if fetched else None
            models_fetched = True
        if warm is not None:
            quota = warm(home, quota, models)
        return ProbeResult(quota, models, models_fetched)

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
        ok = quota_from_result(GOOD)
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
        retain_accounts: list[str] | None = None,
        force: bool = False,
        need_report: bool = False,
        with_models: bool = True,
        with_warmup: bool = True,
        requested_at: float | None = None,
        on_progress: ProgressCallback | None = None,
        on_warmup: Callable[[str], None] | None = None,
        on_wait: Callable[[], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> UsageCache:
        return refresh.refresh_stale(
            self.store,
            accounts or ACCOUNTS,
            retain_accounts=retain_accounts,
            force=force,
            need_report=need_report,
            with_models=with_models,
            with_warmup=with_warmup,
            requested_at=requested_at,
            on_progress=on_progress,
            on_warmup=on_warmup,
            on_wait=on_wait,
            cache_path=self.cache_path,
            catalog_path=self.catalog_path,
            warmup_path=self.warmup_path,
            home_root=self.home_root,
            clock=lambda: self.now,
            cancel=cancel,
        )

    def _status(self, cache: UsageCache, email: str) -> tuple[str, int]:
        entry = cache.get(email)
        assert entry is not None
        return entry.latest.quota.status, entry.failures

    @staticmethod
    def backup_token(email: str) -> str:
        return make_token(email, access="backup")
