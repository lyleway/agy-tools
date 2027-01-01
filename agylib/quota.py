"""Quota model and the parser for the report `agy usage --json` prints.

[INPUT] 无项目内依赖
[OUTPUT]
- UsageRow / parse_usage / Usage: 报告里的一行窗口数据与解析额度报告
- percent_of: 0..1 比例换算成整数百分比
- AccountQuota / Bucket: 单账号额度与各窗口额度
- BUCKET_KEYS / BUCKET_LABELS: 四个额度窗口的键与显示名
- bucket_key: 某个家族的某个窗口对应的键
- family_of_group: 额度分组名所属的家族（gemini 或 claude）
- reset_epoch: 窗口重置时间文字对应的时刻
- bucket_pct: 按当前时刻读取窗口的剩余比例（重置已过视为回满）
[POS] 额度模型与解析。额度的数据结构，以及 agy usage 报告的解析器。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NamedTuple, cast, get_args

# Gemini/Claude(+GPT) x Weekly/Five-hour, the four buckets `/usage` reports, with the name the
# user reads for each (terminal view, journal).
BUCKET_LABELS = {
    "gw": "Gemini 每周",
    "g5": "Gemini 5小时",
    "cw": "Claude 每周",
    "c5": "Claude 5小时",
}
BUCKET_KEYS = tuple(BUCKET_LABELS)
FAMILIES = ("gemini", "claude")

# agy's names for the two limit windows, and the letter each takes in a bucket key.
_WINDOW_LETTER = {"weekly": "w", "5h": "5"}
# How a group's description introduces the models that share its limits.
_MEMBERS_PREFIX = "Models within this group: "

# `unsupported_region` is Google saying the location it sees is not served (the network's exit as
# much as the account's country); `ineligible` is any other refusal of the account.
Status = Literal[
    "ok",
    "no_keychain",
    "ineligible",
    "unsupported_region",
    "parse_err",
    "auth_failed",
    "timeout",
    "error",
]
Members = Mapping[str, tuple[str, ...]]

_STATUSES: frozenset[str] = frozenset(get_args(Status))
# Outcomes that say nothing about the account itself: the network, agy or its login
# misbehaved. The previous answer stays the best one known, and trying again is worthwhile.
FAILED_STATUSES: frozenset[str] = frozenset({"parse_err", "auth_failed", "timeout", "error"})
# Google's refusal of the account itself, which only the user can lift, so asking again soon only
# gets the same answer. A refused location is not one: it follows the network, and goes away when
# the exit of the user's proxy changes.
REFUSED_STATUSES: frozenset[str] = frozenset({"ineligible"})


def family_of_group(name: str) -> str:
    """Which of the two limit families agy's group belongs to."""
    return "gemini" if "gemini" in name.lower() else "claude"


def bucket_key(family: str, window: str) -> str:
    """The key of one of `family`'s two limits; `window` is agy's name for it ("weekly", "5h")."""
    return ("g" if family == "gemini" else "c") + _WINDOW_LETTER[window]


def reset_epoch(reset: str) -> float | None:
    """The moment (epoch seconds) a bucket's `reset` text names; None for text that names none.

    A window nobody has used has no reset text, and a time without a zone cannot be placed on the
    clock either.
    """
    try:
        moment = datetime.fromisoformat(reset.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo is not None else None


@dataclass(frozen=True)
class Bucket:
    pct: int = -1
    reset: str = ""


def bucket_pct(bucket: Bucket | None, now: float) -> int:
    """Remaining share of `bucket` at `now`, or -1 when it has no figure.

    The report is a snapshot: once its reset time has passed, the window is full again. A
    missing bucket or a negative figure stays unknown, and a reset text that names no readable
    moment leaves the figure as measured.
    """
    if bucket is None or bucket.pct < 0:
        return -1
    moment = reset_epoch(bucket.reset)
    return 100 if moment is not None and moment <= now else bucket.pct


@dataclass(frozen=True)
class AccountQuota:
    status: Status
    buckets: Mapping[str, Bucket] = field(default_factory=dict)
    # Models sharing each family's limits, by family; what the last good answer listed.
    members: Members = field(default_factory=dict)
    message: str = ""
    tier_id: str = ""
    tier_name: str = ""

    @property
    def failed(self) -> bool:
        return self.status in FAILED_STATUSES

    @property
    def refused(self) -> bool:
        return self.status in REFUSED_STATUSES

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            key: {"pct": bucket.pct, "reset": bucket.reset} for key, bucket in self.buckets.items()
        }
        if self.members:
            data["models"] = {family: list(names) for family, names in self.members.items()}
        data["status"] = self.status
        if self.message:
            data["msg"] = self.message
        if self.tier_id:
            data["tier_id"] = self.tier_id
        if self.tier_name:
            data["tier_name"] = self.tier_name
        return data

    @staticmethod
    def from_json(obj: object) -> AccountQuota | None:
        if not isinstance(obj, dict):
            return None
        status = obj.get("status")
        if not isinstance(status, str) or status not in _STATUSES:
            return None
        buckets: dict[str, Bucket] = {}
        for key in BUCKET_KEYS:
            raw = obj.get(key)
            if isinstance(raw, dict) and isinstance(raw.get("pct"), int):
                reset = raw.get("reset")
                buckets[key] = Bucket(raw["pct"], reset if isinstance(reset, str) else "")
        message = obj.get("msg")
        tier_id = obj.get("tier_id")
        tier_name = obj.get("tier_name")
        return AccountQuota(
            cast(Status, status),
            buckets,
            _members_from_json(obj.get("models")),
            message if isinstance(message, str) else "",
            tier_id if isinstance(tier_id, str) else "",
            tier_name if isinstance(tier_name, str) else "",
        )


def _members_from_json(raw: object) -> Members:
    members: dict[str, tuple[str, ...]] = {}
    if isinstance(raw, dict):
        for family in FAMILIES:
            names = raw.get(family)
            if isinstance(names, list) and names and all(isinstance(name, str) for name in names):
                members[family] = tuple(names)
    return members


class UsageRow(NamedTuple):
    """One limit of one group: `window` is agy's own name for it ("weekly" or "5h")."""

    group: str
    window: str
    pct: int
    reset: str


@dataclass(frozen=True)
class Usage:
    """What `/usage` reported: every limit, and which models share each family's limits."""

    rows: tuple[UsageRow, ...]
    members: Members
    # Groups whose limit stands apart from the one their family's models share (a model with
    # a quota of its own). They are reported row by row but never stand in for the family.
    separate: frozenset[str] = frozenset()

    def buckets(self) -> dict[str, Bucket]:
        buckets = {key: Bucket() for key in BUCKET_KEYS}
        for row in self.rows:
            if row.group in self.separate:
                continue
            buckets[bucket_key(family_of_group(row.group), row.window)] = Bucket(row.pct, row.reset)
        return buckets


def percent_of(fraction: float) -> int:
    """Whole percent of a 0..1 fraction, rounded half up."""
    return int(fraction * 100 + 0.5)


def _models_of(description: object) -> tuple[str, ...]:
    if not isinstance(description, str) or not description.startswith(_MEMBERS_PREFIX):
        return ()
    names = description.removeprefix(_MEMBERS_PREFIX).split(",")
    return tuple(name.strip() for name in names if name.strip())


def _rows_of(group: str, buckets: object) -> list[UsageRow]:
    rows: list[UsageRow] = []
    for bucket in buckets if isinstance(buckets, list) else []:
        if not isinstance(bucket, dict):
            continue
        window, fraction, reset = (
            bucket.get(key) for key in ("window", "remaining_fraction", "reset_time")
        )
        if (
            window in _WINDOW_LETTER
            and isinstance(fraction, int | float)
            and not isinstance(fraction, bool)
        ):
            rows.append(
                UsageRow(
                    group,
                    str(window),
                    percent_of(fraction),
                    reset if isinstance(reset, str) else "",
                )
            )
    return rows


def parse_usage(raw_text: str) -> Usage | None:
    """The report in agy's JSON output; None when the text is anything else."""
    try:
        report: object = json.loads(raw_text)
    except ValueError:
        return None
    command = report.get("command") if isinstance(report, dict) else None
    data = command.get("data") if isinstance(command, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    rows: list[UsageRow] = []
    members: dict[str, tuple[str, ...]] = {}
    lists_models: dict[str, bool] = {}
    for group in groups if isinstance(groups, list) else []:
        name = group.get("name") if isinstance(group, dict) else None
        if not isinstance(group, dict) or not isinstance(name, str):
            continue
        rows += _rows_of(name, group.get("buckets"))
        models = _models_of(group.get("description"))
        lists_models[name] = lists_models.get(name, False) or bool(models)
        if models:
            family = family_of_group(name)
            members[family] = (*members.get(family, ()), *models)
    # A group that lists its models is the one they share; once a family has such a group,
    # its other groups are quotas of their own.
    sharing = {family_of_group(name) for name, listed in lists_models.items() if listed}
    separate = frozenset(
        name
        for name, listed in lists_models.items()
        if not listed and family_of_group(name) in sharing
    )
    return Usage(tuple(rows), members, separate) if rows else None
