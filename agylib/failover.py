"""Unified target decisions for quota failover, wait recovery and proactive expiry moves.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.catalog::Model, ModelCatalog (POS: 每账号模型清单)
- agylib.quota::AccountQuota (POS: 额度模型与解析)
- agylib.ranking (POS: 额度排序规则)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::Choice, Need, Picker, need_of (POS: 换号选择)
- agylib.supervisor_messages::short (POS: 监管提示文案)
[OUTPUT]
- Target / Failure: 选中的账号、模型与切换理由；失败时说明原因及是否已确认额度耗尽
- select_failover: 额度耗尽或等待恢复后的选号：先同家族，无可用额度再跨家族（映射目标模型）
- select_swap: 用户要求换号时的目标账号校验与自动选择（保持当前模型）
- select_expiring: 空闲会话的周额度临期选号：双家族、合格优先再 <20% 尾额度，同家族优先
[POS] 换号目标决策。把额度故障切换、等待恢复和临期主动切换的候选与模型选择集中在一处，
      供 Switcher 调用而不改变 Picker / Choice 的公开签名。
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog
from agylib.quota import AccountQuota
from agylib.ranking import (
    MIN_GOOD_PCT,
    MIN_TAIL_PCT,
    Family,
    cross_family_models,
    expiring_weekly_plan,
    other_family,
    weekly_reset_at,
)
from agylib.rotation_groups import RotationGroups
from agylib.selection import Choice, Need, Picker, need_of
from agylib.supervisor_messages import short


@dataclass(frozen=True)
class Target:
    """The account and model a session should reopen on."""

    email: str
    choice: Choice
    model: Model | None = None
    family: Family | None = None
    cross_family: bool = False

    @property
    def model_id(self) -> str | None:
        return self.model.id if self.model is not None else None

    @property
    def model_label(self) -> str | None:
        return self.model.name if self.model is not None else None


@dataclass(frozen=True)
class Failure:
    """No usable target; `quota_exhausted` marks a confirmed lack of quota for wait recovery."""

    reason: str
    detail: str = ""
    quota_exhausted: bool = False


def _detail(*parts: str) -> str:
    return "; ".join(part for part in parts if part)


def _quota_shortage(peers_group: str, peers_have_others: bool) -> str:
    if not peers_have_others:
        return f"分组「{peers_group}」里没有其它账号，保持当前会话"
    return f"分组「{peers_group}」里其余账号额度均不足，保持当前会话"


def _cross_failure(
    same: Failure,
    same_candidates: Sequence[str],
    group: str | None,
    peers_have_others: bool,
    extra_detail: str = "",
    *,
    quota_exhausted: bool = True,
) -> Failure:
    if same.quota_exhausted or not same_candidates:
        reason = (
            same.reason if same.quota_exhausted else _quota_shortage(group or "", peers_have_others)
        )
    else:
        reason = same.reason
    return Failure(reason, _detail(same.detail, extra_detail), quota_exhausted)


def select_failover(
    *,
    store: AccountStore,
    pick: Picker,
    cancel: threading.Event,
    groups: RotationGroups,
    catalog: ModelCatalog,
    exhausted: str,
    model_name: str,
    family: Family | None,
    include_current: bool = False,
) -> Target | Failure:
    """Choose a takeover account for an exhausted session, falling back to the other family.

    Same-family candidates are the accounts that list the session's model (and, for a retry
    after waiting, the current account too). When they offer no usable quota, the other family is
    tried on the whole group including the current account, each account only when its catalog
    lists a target model (preferred default or a same-family fallback), and only with at least
    `MIN_GOOD_PCT` confirmed-or-last-known quota: switching model and reopening the conversation
    costs its prompt cache, which a tiny remainder would not repay. A picker exception
    (`AccountError`, `ProbeCancelledError`) is raised to the caller; a `Shortfall` is returned as
    a `Failure` with `quota_exhausted=True` so the supervisor can arm wait recovery.
    """
    need: Need = need_of(model_name, catalog, [exhausted])
    peers = groups.peers(exhausted)
    pool = [exhausted, *peers.others] if include_current else list(peers.others)
    same_candidates = need.capable(pool, catalog)
    if same_candidates:
        same_choice = pick(
            store, same_candidates, "" if include_current else exhausted, family, cancel
        )
        if isinstance(same_choice, Choice):
            return Target(same_choice.email, same_choice, need.model, need.family, False)
        same = Failure(need.shortage(same_candidates, peers), same_choice.detail, True)
    else:
        same = Failure(need.shortage([], peers), "", False)

    target_family: Family | None
    if family in ("gemini", "claude"):
        target_family = other_family(family)
    elif need.family in ("gemini", "claude"):
        target_family = other_family(need.family)
    else:
        target_family = None
    if target_family is None or peers.group is None or not peers.others:
        return same

    cross_pool = [exhausted, *peers.others]
    cross_models = cross_family_models(cross_pool, target_family, catalog)
    if not cross_models:
        return same
    cross_choice = pick(store, list(cross_models), "", target_family, cancel)
    if isinstance(cross_choice, Choice):
        if cross_choice.email not in cross_models:
            return _cross_failure(
                same,
                same_candidates,
                peers.group,
                bool(peers.others),
                f"{cross_choice.email}: 不支持目标模型",
            )
        if cross_choice.pct < MIN_GOOD_PCT:
            return _cross_failure(
                same,
                same_candidates,
                peers.group,
                bool(peers.others),
                f"{cross_choice.email}: {cross_choice.pct}%",
            )
        return Target(
            cross_choice.email,
            cross_choice,
            cross_models[cross_choice.email],
            target_family,
            True,
        )
    return _cross_failure(
        same,
        same_candidates,
        peers.group,
        bool(peers.others),
        cross_choice.detail,
    )


def select_swap(
    *,
    store: AccountStore,
    pick: Picker,
    cancel: threading.Event,
    groups: RotationGroups,
    catalog: ModelCatalog,
    current: str,
    model_name: str,
    requested: str,
) -> Target | Failure:
    """Resolve a user-requested swap target: the named account, or the best group-mate.

    The session keeps its model; an explicitly named account must list it. A picker `Shortfall`
    or an account unable to run the model is returned as a `Failure` for the caller to report.
    """
    need = need_of(model_name, catalog, [current])
    if requested:
        if not need.capable([requested], catalog):
            return Failure(f"{short(requested)} 用不了当前会话的模型，没有换号")
        return Target(requested, Choice(requested, 0), need.model, need.family, False)
    peers = groups.peers(current)
    candidates = need.capable(peers.others, catalog)
    if not candidates:
        return Failure(need.shortage(candidates, peers))
    choice = pick(store, candidates, current, need.family, cancel)
    if not isinstance(choice, Choice):
        return Failure(need.shortage(candidates, peers), choice.detail)
    return Target(choice.email, choice, need.model, need.family, False)


def _earliest_target(
    targets: Sequence[str],
    cached: Mapping[str, AccountQuota],
    family: Family,
    now: float,
) -> float:
    moments = [
        moment
        for email in targets
        if (moment := weekly_reset_at(cached.get(email), family, now)) is not None
    ]
    return min(moments) if moments else float("inf")


def _try_expiring_plan(
    *,
    store: AccountStore,
    pick: Picker,
    cancel: threading.Event,
    targets: Sequence[str],
    current: str,
    family: Family,
    need: Need,
    cross_models: Mapping[str, Model] | None,
    min_pct: int,
) -> Target | None:
    if not targets:
        return None
    choice = pick(store, list(targets), current, family, cancel)
    if not isinstance(choice, Choice) or not choice.confirmed or choice.pct < min_pct:
        return None
    if choice.email not in targets:
        return None
    if cross_models is not None:
        model = cross_models.get(choice.email)
        if model is None:
            return None
        return Target(choice.email, choice, model, family, True)
    return Target(choice.email, choice, need.model, need.family, False)


def select_expiring(
    *,
    store: AccountStore,
    pick: Picker,
    cancel: threading.Event,
    groups: RotationGroups,
    catalog: ModelCatalog,
    account: str,
    model_name: str,
    known: Mapping[str, AccountQuota],
    now: float,
) -> Target | None:
    """Pick a group-mate whose weekly window is about to reset, draining both families.

    Stage 1 considers >=`MIN_GOOD_PCT` targets of the current model's family (same model) and of
    the other family (the other family's mapped model), in earliest-reset order with the same
    family first on a tie. Stage 2 sweeps a <20% tail of the same family (down to `MIN_TAIL_PCT`)
    only when no qualified target moved the session; a cross-family tail is never taken because
    switching model for a tiny remainder costs more than it saves. Every pick except the tail is
    required to be freshly confirmed by the picker; a `ProbeCancelledError` / `AccountError`
    propagates quietly to the caller.
    """
    if not account or not model_name:
        return None
    need = need_of(model_name, catalog, [account])
    family: Family | None = need.family
    if family is None:
        return None
    peers = groups.peers(account)
    if not peers.others:
        return None
    other: Family = other_family(family)
    same_accounts = need.capable(peers.others, catalog)
    same_plan = expiring_weekly_plan(same_accounts, account, known, family, now)
    cross_models = cross_family_models(peers.others, other, catalog)
    cross_plan = expiring_weekly_plan(list(cross_models), account, known, other, now)
    stage1: list[tuple[float, int, Family, tuple[str, ...], Mapping[str, Model] | None]] = []
    if same_plan.good:
        stage1.append(
            (_earliest_target(same_plan.good, known, family, now), 0, family, same_plan.good, None)
        )
    if cross_plan.good:
        stage1.append(
            (
                _earliest_target(cross_plan.good, known, other, now),
                1,
                other,
                cross_plan.good,
                cross_models,
            )
        )
    stage1.sort(key=lambda item: (item[0], item[1]))
    for _, _, plan_family, targets, models in stage1:
        target = _try_expiring_plan(
            store=store,
            pick=pick,
            cancel=cancel,
            targets=targets,
            current=account,
            family=plan_family,
            need=need,
            cross_models=models,
            min_pct=MIN_GOOD_PCT,
        )
        if target is not None:
            return target
    return _try_expiring_plan(
        store=store,
        pick=pick,
        cancel=cancel,
        targets=same_plan.tail,
        current=account,
        family=family,
        need=need,
        cross_models=None,
        min_pct=MIN_TAIL_PCT,
    )
