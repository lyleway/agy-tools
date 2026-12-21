"""A scratch machine for the commands typed into a session: accounts, groups, quota, models."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.inline_accounts import Roster, load_roster
from agylib.quota import AccountQuota
from agylib.usage_cache import UsageCache
from tests.support import ACCOUNTS, FileKeychain
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS


class InlineTestCase(TempDirTestCase):
    """Three signed-in accounts in one rotation group, with no quota looked at yet."""

    NOW = 1_000_000.0

    def setUp(self) -> None:
        super().setUp()
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed(ACCOUNTS, live=A)
        self.store = AccountStore(self.keychain, self.tmp / "slot.lock")
        self.accounts_file = self.tmp / "accounts.txt"
        self.accounts_file.write_text("".join(f"{email}\n" for email in ACCOUNTS), encoding="utf-8")
        self.groups_file = self.tmp / "rotation-groups.json"
        self.cache_path = self.tmp / "quota.json"
        self.catalog_path = self.tmp / "models.json"
        self.weights_file = self.tmp / "weights.json"
        self.aliases_file = self.tmp / "aliases.json"
        self.put_groups(dict.fromkeys(ACCOUNTS, "Pro"))

    def put_groups(self, groups: Mapping[str, str]) -> None:
        self.groups_file.write_text(json.dumps(groups), encoding="utf-8")

    def put_quota(self, email: str, quota: AccountQuota, at: float | None = None) -> None:
        cache = UsageCache.load(self.cache_path)
        cache.record(email, quota, self.NOW if at is None else at)
        cache.save()

    def put_models(self, email: str, models: Sequence[Model]) -> None:
        catalog = ModelCatalog.load(self.catalog_path)
        catalog.record(email, models, self.NOW)
        catalog.save()

    def roster(self) -> Roster:
        return load_roster(
            self.store,
            self.NOW,
            self.accounts_file,
            self.groups_file,
            self.cache_path,
            self.catalog_path,
            self.weights_file,
            self.aliases_file,
        )
