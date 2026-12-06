"""What the desktop app shows about the accounts: login, rotation membership and quota.

[INPUT]
- agylib.accounts::AccountError, AccountStore, load_accounts, load_rotation_pool, parse_login,
  RotationPool (POS: 账号与槽位仓库)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.paths::ACCOUNTS_FILE, MANUAL_ONLY_FILE, MODELS_CACHE, QUOTA_CACHE (POS: 文件路径常量)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- snapshot: 账号清单 JSON
[POS] 账号清单快照。汇总桌面应用要展示的账号信息：登录、是否参与轮换、额度与可选模型，以及
      Antigravity 应用正在用的账号。
"""

from __future__ import annotations

from pathlib import Path

from agylib.accounts import (
    AccountError,
    AccountStore,
    RotationPool,
    load_accounts,
    load_rotation_pool,
    parse_login,
)
from agylib.catalog import ModelCatalog
from agylib.paths import ACCOUNTS_FILE, MANUAL_ONLY_FILE, MODELS_CACHE, QUOTA_CACHE
from agylib.usage_cache import UsageCache

JsonObject = dict[str, object]


def _auth_method(raw: str) -> str:
    try:
        return parse_login(raw).auth_method
    except AccountError:
        return ""


def _quota(cache: UsageCache, email: str, now: float) -> JsonObject:
    entry = cache.get(email)
    if entry is None:
        return {"state": "unknown"}
    view = cache.views([email], now)[email]
    data: JsonObject = {
        "state": view.quota.status,
        "checked_at": entry.latest.at,
        "buckets": {
            key: {"pct": bucket.pct, "reset": bucket.reset}
            for key, bucket in view.quota.buckets.items()
        },
    }
    if view.quota.members:
        # What this account may use differs from account to account, so it is never pooled.
        data["models"] = {family: list(names) for family, names in view.quota.members.items()}
    if view.quota.status == "ineligible" and view.quota.message.startswith("https://"):
        data["verify_url"] = view.quota.message
    if view.stale_for is not None and view.failure is not None:
        # The newest probe failed; the numbers above are the last good ones.
        data["stale_for"] = view.stale_for
        data["failure"] = view.failure.status
        if view.failures:
            data["failures"] = view.failures
    if entry.legacy:
        # Cached by another version and possibly wrong: the app checks this account again at once.
        data["recheck"] = True
    return data


def _account(
    store: AccountStore,
    cache: UsageCache,
    catalog: ModelCatalog,
    pool: RotationPool,
    email: str,
    now: float,
) -> JsonObject:
    backup = store.backup_raw(email)
    data: JsonObject = {
        "email": email,
        "auth_method": _auth_method(backup) if backup else "",
        "has_login": backup is not None,
        "in_rotation": email not in pool.manual_only,
        "quota": _quota(cache, email, now),
    }
    if cache.get(email) is not None:
        quota = cache.views([email], now)[email].quota
        if quota.tier_id or quota.tier_name:
            data["tier"] = {"id": quota.tier_id, "name": quota.tier_name}
    # Absent while unknown, so the app never mistakes "not read yet" for "offers nothing".
    if (models := catalog.models(email)) is not None:
        data["available_models"] = [model.to_json() for model in models]
    return data


def snapshot(
    store: AccountStore,
    now: float,
    accounts_file: Path = ACCOUNTS_FILE,
    manual_only_file: Path = MANUAL_ONLY_FILE,
    cache_path: Path = QUOTA_CACHE,
    catalog_path: Path = MODELS_CACHE,
    app_email: str | None = None,
) -> JsonObject:
    """Every listed account in list order, and the account the slot holds right now.

    `app_email`, the account the Antigravity app uses, is left out while the app cannot be
    switched (unsupported system, or signed out), so the app never offers what cannot be done.
    """
    pool = load_rotation_pool(accounts_file, manual_only_file)
    cache = UsageCache.load(cache_path)
    catalog = ModelCatalog.load(catalog_path)
    try:
        slot_email = store.current_email()
    except AccountError:
        slot_email = None
    emails = load_accounts(accounts_file)
    data: JsonObject = {
        "slot_email": slot_email,
        "accounts": [_account(store, cache, catalog, pool, email, now) for email in emails],
    }
    if app_email is not None:
        data["app_email"] = app_email
    return data
