"""What the desktop app shows about the accounts: login, group, weight, alias, subscription, quota.

[INPUT]
- agylib.account_aliases::load_aliases (POS: 账号别名)
- agylib.account_subscriptions::Subscription, load_subscriptions (POS: 账号订阅档案)
- agylib.account_weights::DEFAULT_WEIGHT, load_weights (POS: 账号权重)
- agylib.accounts::AccountError, AccountStore, load_accounts, parse_login (POS: 账号与槽位仓库)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.paths::ACCOUNTS_FILE, MODELS_CACHE, QUOTA_CACHE, ROTATION_GROUPS_FILE (POS: 文件路径常量)
- agylib.quota_estimate::QuotaEstimate, quota_json (POS: 额度估算)
- agylib.rotation_groups::RotationGroups, load_rotation_groups (POS: 轮换分组)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
- agylib.warmup::Attempt, WarmupState, load_attempts, statuses (POS: 额度预热)
[OUTPUT]
- snapshot: 账号清单 JSON
[POS] 账号清单快照。汇总桌面应用要展示的账号信息：登录、所在的轮换分组、权重、别名、订阅档案、
      额度与可选模型、每周额度预热状态，以及 Antigravity 应用正在用的账号和它自动换号所用的分组。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from agylib import warmup
from agylib.account_aliases import load_aliases
from agylib.account_subscriptions import Subscription, load_subscriptions
from agylib.account_weights import DEFAULT_WEIGHT, load_weights
from agylib.accounts import AccountError, AccountStore, load_accounts, parse_login
from agylib.catalog import ModelCatalog
from agylib.paths import ACCOUNTS_FILE, MODELS_CACHE, QUOTA_CACHE, ROTATION_GROUPS_FILE, WARMUP_FILE
from agylib.quota_estimate import QuotaEstimate, quota_json
from agylib.ranking import Family
from agylib.rotation_groups import RotationGroups, load_rotation_groups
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
    groups: RotationGroups,
    weights: Mapping[str, int],
    aliases: Mapping[str, str],
    subscriptions: Mapping[str, Subscription],
    email: str,
    warmup_attempts: Mapping[Family, warmup.Attempt],
    now: float,
) -> JsonObject:
    backup = store.backup_raw(email)
    data: JsonObject = {
        "email": email,
        "auth_method": _auth_method(backup) if backup else "",
        "has_login": backup is not None,
        "rotation_group": groups.group_of(email),
        "weight": weights.get(email, DEFAULT_WEIGHT),
        "alias": aliases.get(email, ""),
        "quota": _quota(cache, email, now),
    }
    if (subscription := subscriptions.get(email)) is not None:
        data["subscription"] = subscription.to_json()
    catalog_models = catalog.models(email)
    if cache.get(email) is not None:
        quota = cache.views([email], now)[email].quota
        if quota.tier_id or quota.tier_name:
            data["tier"] = {"id": quota.tier_id, "name": quota.tier_name}
        states = warmup.statuses(quota, catalog_models, warmup_attempts, now)
        if states:
            data["warmup"] = {family: state.to_json() for family, state in states.items()}
    # Absent while unknown, so the app never mistakes "not read yet" for "offers nothing".
    if catalog_models is not None:
        data["available_models"] = [model.to_json() for model in catalog_models]
    return data


def snapshot(
    store: AccountStore,
    now: float,
    accounts_file: Path = ACCOUNTS_FILE,
    groups_file: Path = ROTATION_GROUPS_FILE,
    cache_path: Path = QUOTA_CACHE,
    catalog_path: Path = MODELS_CACHE,
    app_email: str | None = None,
    app_auto_group: str | None = None,
    weights_file: Path | None = None,
    aliases_file: Path | None = None,
    subscriptions_file: Path | None = None,
    quota_estimates: QuotaEstimate | None = None,
    warmup_path: Path = WARMUP_FILE,
) -> JsonObject:
    """Every listed account in list order, and the account the slot holds right now.

    `rotation_group` is the group the account is in, or null when it is in none. `weight` is how
    strongly automatic switching prefers the account (the default one when none was set), and
    `alias` is the short name the user gave it (empty when none), and `subscription` is the
    local subscription and payment details the user filled in (absent when none).
    `app_email`, the account the Antigravity app uses, is left out while the app cannot be
    switched (unsupported system, not installed, or signed out), so the app never offers what
    cannot be done. `app_auto_group`, the group the Antigravity app switches within by itself, goes
    with it and is left out when it names no group that exists.
    """
    groups = load_rotation_groups(accounts_file, groups_file)
    weights = load_weights(weights_file)
    aliases = load_aliases(aliases_file)
    subscriptions = load_subscriptions(subscriptions_file)
    cache = UsageCache.load(cache_path)
    catalog = ModelCatalog.load(catalog_path)
    warmup_attempts = warmup.load_attempts(warmup_path)
    try:
        slot_email = store.current_email()
    except AccountError:
        slot_email = None
    emails = load_accounts(accounts_file)
    data: JsonObject = {
        "slot_email": slot_email,
        "accounts": [
            _account(
                store,
                cache,
                catalog,
                groups,
                weights,
                aliases,
                subscriptions,
                email,
                warmup_attempts.get(email, {}),
                now,
            )
            for email in emails
        ],
    }
    if quota_estimates is not None:
        data["quota_estimates"] = quota_json(quota_estimates)
    if app_email is not None:
        data["app_email"] = app_email
        if app_auto_group is not None and app_auto_group in groups.members:
            data["app_auto_group"] = app_auto_group
    return data
