"""Pure parsers mapping Google Cloud Code `v1internal` JSON payloads to quota and models.

[INPUT]
- agylib.catalog::Model (POS: 每账号模型清单)
- agylib.cloud_relay::parse_load_code_assist (POS: Cloud Code 元数据解析)
- agylib.quota::AccountQuota, Bucket, Members, Usage, UsageRow, family_of_group
  (POS: 额度模型与解析)
[OUTPUT]
- parse_ineligible / extract_project / parse_quota_summary / parse_available_models_response
- fallback_quota_from_models / error_quota_from_http / percent_of_fraction
[POS] Cloud Code 响应纯解析器。把 loadCodeAssist、retrieveUserQuotaSummary 与
      fetchAvailableModels 响应转换为统一的额度与模型数据结构；账号被要求验证时，
      Google 随 403 一起给出的验证链接也在这里取出。
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from agylib.catalog import Model
from agylib.cloud_relay import parse_load_code_assist
from agylib.quota import AccountQuota, Bucket, Members, Usage, UsageRow, family_of_group

_MEMBERS_PREFIX = "Models within this group: "
_LOCATION_REASON_CODES = frozenset(
    {"UNSUPPORTED_LOCATION", "UNKNOWN_LOCATION", "RESTRICTED_NETWORK"}
)
# Google refusing the caller's client identity rather than the account.
_CLIENT_REASON_CODE = "UNSUPPORTED_CLIENT"
_AUXILIARY_LIST_KEYS = (
    "tabModelIds",
    "commandModelIds",
    "imageGenerationModelIds",
    "mqueryModelIds",
    "webSearchModelIds",
    "commitMessageModelIds",
    "audioTranscriptionModelIds",
)

# Re-export for convenient caller imports.
__all__ = [
    "error_quota_from_http",
    "extract_project",
    "fallback_quota_from_models",
    "parse_available_models_response",
    "parse_ineligible",
    "parse_load_code_assist",
    "parse_quota_summary",
    "percent_of_fraction",
]


def percent_of_fraction(fraction: float) -> int:
    return int(max(0.0, min(1.0, fraction)) * 100 + 0.5)


def parse_ineligible(payload: Mapping[str, object]) -> AccountQuota | None:
    """Return `unsupported_region` or `ineligible` (with verify URL) from `loadCodeAssist`.

    A refused client is an `error` instead: Google never judged the account, so showing it as
    refused would blame the account for what the caller did.
    """
    ineligible = payload.get("ineligibleTiers")
    if not isinstance(ineligible, list) or not ineligible:
        return None
    items = [item for item in ineligible if isinstance(item, dict)]
    for item in items:
        if str(item.get("reasonCode") or "").strip() == _CLIENT_REASON_CODE:
            reason = str(item.get("reasonMessage") or "").strip()
            detail = f"{_CLIENT_REASON_CODE}: {reason}" if reason else _CLIENT_REASON_CODE
            return AccountQuota("error", message=detail)
    for item in items:
        code = str(item.get("reasonCode") or "").strip()
        reason_msg = str(item.get("reasonMessage") or "").strip()
        validation_msg = str(item.get("validationErrorMessage") or "").strip()
        combined = f"{reason_msg} {validation_msg}".lower()
        if code in _LOCATION_REASON_CODES or "location" in combined:
            return AccountQuota("unsupported_region")
        url = str(item.get("validationUrl") or item.get("validationLearnMoreUrl") or "").strip()
        return AccountQuota("ineligible", message=url)
    return AccountQuota("ineligible")


def extract_project(payload: Mapping[str, object]) -> str:
    """Extract `cloudaicompanionProject` string id from `loadCodeAssist`."""
    project = payload.get("cloudaicompanionProject")
    if isinstance(project, str):
        return project.strip()
    if isinstance(project, dict):
        pid = project.get("id")
        if isinstance(pid, str):
            return pid.strip()
    return ""


def _normalize_window(raw_window: object, *hints: object) -> str | None:
    if isinstance(raw_window, str):
        low = raw_window.strip().lower()
        if low in ("weekly", "w", "week"):
            return "weekly"
        if low in ("5h", "5_hour", "5_hours", "five_hour", "five_hours"):
            return "5h"
    combined = " ".join(str(h) for h in hints if isinstance(h, str)).lower()
    if "5h" in combined or "5-hour" in combined or "five hour" in combined:
        return "5h"
    if "weekly" in combined:
        return "weekly"
    return None


def _members_of_desc(desc: object) -> tuple[str, ...]:
    if not isinstance(desc, str) or not desc.startswith(_MEMBERS_PREFIX):
        return ()
    return tuple(p.strip() for p in desc.removeprefix(_MEMBERS_PREFIX).split(",") if p.strip())


def parse_quota_summary(
    payload: Mapping[str, object],
    *,
    tier_id: str = "",
    tier_name: str = "",
    region_code: str = "",
) -> AccountQuota | None:
    """Parse `v1internal:retrieveUserQuotaSummary` response into `AccountQuota`."""
    groups = payload.get("groups")
    if not isinstance(groups, list) or not groups:
        return None
    rows: list[UsageRow] = []
    members: dict[str, tuple[str, ...]] = {}
    lists_models: dict[str, bool] = {}

    for group in groups:
        if not isinstance(group, dict):
            continue
        name = group.get("displayName") or group.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        group_models = _members_of_desc(group.get("description"))
        lists_models[name] = lists_models.get(name, False) or bool(group_models)
        if group_models:
            fam = family_of_group(name)
            members[fam] = (*members.get(fam, ()), *group_models)

        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            window = _normalize_window(
                bucket.get("window"), bucket.get("bucketId"), bucket.get("displayName")
            )
            if window is None:
                continue
            reset = bucket.get("resetTime") or bucket.get("reset_time") or ""
            reset_str = reset if isinstance(reset, str) else ""
            raw_frac = bucket.get("remainingFraction")
            if raw_frac is None:
                raw_frac = bucket.get("remaining_fraction")
            if isinstance(raw_frac, int | float) and not isinstance(raw_frac, bool):
                pct = percent_of_fraction(float(raw_frac))
            elif bucket.get("disabled") or reset_str:
                pct = 0
            else:
                continue
            rows.append(UsageRow(name, window, pct, reset_str))

    if not rows:
        return None
    sharing = {family_of_group(name) for name, listed in lists_models.items() if listed}
    separate = frozenset(
        name
        for name, listed in lists_models.items()
        if not listed and family_of_group(name) in sharing
    )
    usage = Usage(tuple(rows), members, separate)
    return AccountQuota(
        "ok",
        usage.buckets(),
        members,
        tier_id=tier_id,
        tier_name=tier_name,
        region_code=region_code,
    )


def parse_available_models_response(
    payload: Mapping[str, object],
) -> tuple[tuple[Model, ...] | None, str]:
    """Extract ordered visible `Model` tuples and `default_model` from `fetchAvailableModels`."""
    raw_models = payload.get("models")
    if not isinstance(raw_models, dict):
        return (None, "")
    default_raw = payload.get("defaultAgentModelId")
    default_model = default_raw.strip() if isinstance(default_raw, str) else ""

    deprecated_raw = payload.get("deprecatedModelIds")
    deprecated = set(deprecated_raw.keys()) if isinstance(deprecated_raw, dict) else set()
    auxiliary: set[str] = set()
    for key in _AUXILIARY_LIST_KEYS:
        vals = payload.get(key)
        if isinstance(vals, list):
            auxiliary.update(v for v in vals if isinstance(v, str))

    ordered_ids: list[str] = []
    sorts = payload.get("agentModelSorts")
    if isinstance(sorts, list):
        for sort_entry in sorts:
            groups = sort_entry.get("groups") if isinstance(sort_entry, dict) else None
            for grp in groups if isinstance(groups, list) else []:
                mids = grp.get("modelIds") if isinstance(grp, dict) else None
                for mid in mids if isinstance(mids, list) else []:
                    if isinstance(mid, str) and mid not in ordered_ids:
                        ordered_ids.append(mid)
    if not ordered_ids:
        ordered_ids = [str(mid) for mid in raw_models if mid not in auxiliary]

    parsed: list[Model] = []
    for mid in ordered_ids:
        if mid in deprecated:
            continue
        details = raw_models.get(mid)
        if not isinstance(details, dict) or details.get("disabled") or details.get("isInternal"):
            continue
        label, tag = details.get("displayName"), details.get("tagTitle")
        name = label.strip() if isinstance(label, str) and label.strip() else mid
        tag_str = tag.strip() if isinstance(tag, str) else ""
        parsed.append(Model(mid, name, tag_str))
    return (tuple(parsed) if parsed else None, default_model)


def fallback_quota_from_models(
    models_payload: Mapping[str, object],
    *,
    tier_id: str,
    tier_name: str,
    region_code: str,
) -> AccountQuota | None:
    """Fallback deriving family quota floors from per-model `quotaInfo` when needed."""
    raw_models = models_payload.get("models")
    if not isinstance(raw_models, dict):
        return None
    buckets: dict[str, Bucket] = {}
    members: dict[str, list[str]] = {"gemini": [], "claude": []}
    for mid, details in raw_models.items():
        if not isinstance(mid, str) or not isinstance(details, dict):
            continue
        if details.get("disabled") or details.get("isInternal"):
            continue
        qinfo = details.get("quotaInfo")
        if not isinstance(qinfo, dict):
            continue
        lower_id = mid.lower()
        if "gemini" in lower_id:
            fam = "gemini"
        elif "claude" in lower_id or "gpt" in lower_id:
            fam = "claude"
        else:
            continue
        label = details.get("displayName")
        if isinstance(label, str) and label.strip() and label.strip() not in members[fam]:
            members[fam].append(label.strip())
        frac, reset = qinfo.get("remainingFraction"), qinfo.get("resetTime")
        reset_str = reset if isinstance(reset, str) else ""
        if isinstance(frac, int | float) and not isinstance(frac, bool):
            pct = percent_of_fraction(float(frac))
            for key in ("gw", "g5") if fam == "gemini" else ("cw", "c5"):
                existing = buckets.get(key)
                if existing is None or pct < existing.pct:
                    buckets[key] = Bucket(pct, reset_str)
    if not buckets:
        return None
    frozen: Members = {k: tuple(v) for k, v in members.items() if v}
    return AccountQuota(
        "ok", buckets, frozen, tier_id=tier_id, tier_name=tier_name, region_code=region_code
    )


def _error_text(body: bytes) -> str:
    try:
        parsed: object = json.loads(body)
    except ValueError:
        return body.decode("utf-8", errors="replace").strip()
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return str(err["message"]).strip()
        if isinstance(parsed.get("message"), str):
            return str(parsed["message"]).strip()
    return body.decode("utf-8", errors="replace").strip()


def _validation_url(body: bytes) -> str:
    """Google's account-verification link in a 403 body, or '' when the body carries none."""
    try:
        parsed: object = json.loads(body)
    except ValueError:
        return ""
    error = parsed.get("error") if isinstance(parsed, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    for detail in details if isinstance(details, list) else []:
        metadata = detail.get("metadata") if isinstance(detail, dict) else None
        url = metadata.get("validation_url") if isinstance(metadata, dict) else None
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return ""


def error_quota_from_http(status: int, body: bytes) -> AccountQuota:
    """Classify an HTTP 4xx/5xx failure into `AccountQuota` status + optional journal detail."""
    text = _error_text(body)
    low = text.lower()
    if status in (401, 403):
        if "location" in low or "region" in low:
            return AccountQuota("unsupported_region")
        if "eligible" in low or "verify" in low or "tos" in low:
            return AccountQuota("ineligible", message=_validation_url(body))
        if status == 401:
            return AccountQuota("auth_failed", message=text)
    return AccountQuota("error", message=text or f"HTTP {status}")
