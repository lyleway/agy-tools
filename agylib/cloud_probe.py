"""Direct HTTPS client probing OAuth tokens, Cloud Code quotas, and per-account models.

[INPUT]
- agylib.catalog::Model (POS: 每账号模型清单)
- agylib.cloud_parse (POS: Cloud Code 响应纯解析器)
- agylib.cloud_relay::parse_user_info (POS: Cloud Code 元数据解析)
- agylib.cloud_transport (POS: HTTP 传输与运行时 OAuth 客户端发现)
- agylib.quota::AccountQuota (POS: 额度模型与解析)
- agylib.token_slot::AccountError, decode_login_payload (POS: 登录载荷编解码)
[OUTPUT]
- CloudProbeResult / probe_account / default_http_post / HttpPost / HttpResponse
[POS] 直连云端额度探测。通过各账号备份中的 refresh_token 并发直连 Cloud Code API，
      零 `agy` 进程启动、零活跃槽位读写与锁竞争，并回传刷新的访问令牌。
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import sys
import urllib.parse
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from agylib.catalog import Model
from agylib.cloud_parse import (
    error_quota_from_http,
    extract_project,
    fallback_quota_from_models,
    parse_available_models_response,
    parse_ineligible,
    parse_load_code_assist,
    parse_quota_summary,
)
from agylib.cloud_relay import parse_user_info
from agylib.cloud_transport import (
    DEFAULT_TIMEOUT_SECONDS,
    HttpPost,
    HttpResponse,
    _find_curl,
    default_http_post,
    remember_working_oauth_client,
    resolve_oauth_clients,
)
from agylib.quota import AccountQuota
from agylib.token_slot import AccountError, decode_login_payload

__all__ = [
    "DEFAULT_CLOUD_CODE_URL",
    "OAUTH_TOKEN_URL",
    "PROBE_TIMEOUT_SECONDS",
    "CloudProbeResult",
    "HttpPost",
    "HttpResponse",
    "_find_curl",
    "default_http_post",
    "probe_account",
]

OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_CLOUD_CODE_URL = "https://daily-cloudcode-pa.googleapis.com"
PROBE_TIMEOUT_SECONDS = DEFAULT_TIMEOUT_SECONDS
_TOKEN_REFRESH_MARGIN_SECONDS = 120


@dataclass(frozen=True)
class CloudProbeResult:
    """Quota, model list, default model, and optional refreshed login payload."""

    quota: AccountQuota
    models: tuple[Model, ...] | None = None
    default_model: str = ""
    updated_login_raw: str | None = None
    models_fetched: bool = False


class _AuthFailedError(RuntimeError):
    """Access or refresh token was rejected by Google OAuth / Cloud Code."""


class _HttpStatusError(RuntimeError):
    def __init__(self, status: int, body: bytes) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


def _client_platform() -> str:
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "amd64"
    os_name = "windows" if sys.platform == "win32" else "darwin"
    return f"{os_name}_{arch}"


def _token_fresh(token: Mapping[str, object], now_ts: float) -> str | None:
    access, expiry = token.get("access_token"), token.get("expiry")
    if not isinstance(access, str) or not access.strip():
        return None
    if not isinstance(expiry, str) or not expiry.strip():
        return None
    try:
        exp_dt = datetime.fromisoformat(expiry.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    return access.strip() if exp_dt.timestamp() - now_ts > _TOKEN_REFRESH_MARGIN_SECONDS else None


def _refresh_access_token(
    payload: dict[str, object],
    post: HttpPost,
    timeout: float,
    oauth_url: str = OAUTH_TOKEN_URL,
    oauth_clients: Sequence[tuple[str, str]] | None = None,
) -> tuple[str, str]:
    token_obj = payload.get("token")
    token_dict = {str(k): v for k, v in token_obj.items()} if isinstance(token_obj, dict) else {}
    refresh_token = str(token_dict.get("refresh_token") or "").strip()
    if not refresh_token:
        raise _AuthFailedError("missing refresh_token")

    clients = tuple(oauth_clients) if oauth_clients is not None else resolve_oauth_clients()
    if not clients:
        raise _AuthFailedError(
            "missing OAuth client credentials (install agy or set AGY_OAUTH_CLIENT_ID)"
        )

    last_error = "oauth refresh failed"
    bad_secrets: set[str] = set()
    for idx, (client_id, client_secret) in enumerate(clients):
        if client_secret in bad_secrets:
            continue
        form = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        resp = post(
            oauth_url, {"Content-Type": "application/x-www-form-urlencoded"}, form, timeout
        )
        data: object = None
        with contextlib.suppress(ValueError):
            data = json.loads(resp.body)
        if resp.status == 200 and isinstance(data, dict):
            new_access = data.get("access_token")
            if isinstance(new_access, str) and new_access.strip():
                if oauth_clients is None:
                    remember_working_oauth_client(client_id, client_secret)
                expires_raw = data.get("expires_in", 3600)
                expires_sec = int(expires_raw) if isinstance(expires_raw, int | float) else 3600
                expiry_iso = (
                    datetime.now(timezone.utc) + timedelta(seconds=max(60, expires_sec))
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
                updated_token = {
                    **token_dict,
                    "access_token": new_access.strip(),
                    "expiry": expiry_iso,
                }
                updated_token.setdefault("token_type", "Bearer")
                rotated_rt = data.get("refresh_token")
                if isinstance(rotated_rt, str) and rotated_rt.strip():
                    updated_token["refresh_token"] = rotated_rt.strip()
                updated_raw = json.dumps(
                    {**payload, "token": updated_token}, separators=(",", ":"), ensure_ascii=False
                )
                return new_access.strip(), updated_raw
        err_code = str(data.get("error") or "") if isinstance(data, dict) else ""
        err_desc = str(data.get("error_description") or "") if isinstance(data, dict) else ""
        last_error = f"{err_code}: {err_desc}".strip(": ") or f"HTTP {resp.status}"
        if err_code == "invalid_client":
            # A secret valid for nothing fails across every client id in Cartesian extraction.
            if err_desc and "secret" in err_desc.lower():
                bad_secrets.add(client_secret)
            continue
        if err_code == "unauthorized_client":
            continue
        if err_code == "invalid_grant":
            remaining_cids = {cid for cid, _ in clients[idx + 1 :] if cid != client_id}
            if remaining_cids:
                continue
            raise _AuthFailedError(last_error)
        if resp.status in (400, 401):
            raise _AuthFailedError(last_error)
        raise _HttpStatusError(resp.status, resp.body)
    raise _AuthFailedError(last_error)


def _post_json(
    url: str, access_token: str, payload: Mapping[str, object], post: HttpPost, timeout: float
) -> dict[str, object]:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    resp = post(url, headers, raw, timeout)
    if resp.status == 401:
        raise _AuthFailedError("unauthorized (401)")
    if resp.status >= 400:
        raise _HttpStatusError(resp.status, resp.body)
    try:
        parsed: object = json.loads(resp.body)
    except ValueError as exc:
        raise ValueError(f"invalid JSON from {url}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"non-object JSON from {url}")
    return {str(k): v for k, v in parsed.items()}


def _query_load_code_assist(
    base: str, access_token: str, http_post: HttpPost, timeout: float
) -> dict[str, object]:
    body: dict[str, object] = {
        "metadata": {
            "ideType": "ANTIGRAVITY",
            "platform": _client_platform(),
            "pluginType": "GEMINI",
        },
        "mode": "FULL_ELIGIBILITY_CHECK",
    }
    return _post_json(f"{base}/v1internal:loadCodeAssist", access_token, body, http_post, timeout)


def _classify_probe_error(exc: Exception, updated_raw: str | None) -> CloudProbeResult:
    if isinstance(exc, TimeoutError):
        quota = AccountQuota("timeout", message=str(exc))
    elif isinstance(exc, _AuthFailedError):
        quota = AccountQuota("auth_failed", message=str(exc))
    elif isinstance(exc, _HttpStatusError):
        quota = error_quota_from_http(exc.status, exc.body)
    elif isinstance(exc, ValueError):
        quota = AccountQuota("parse_err", message=str(exc))
    else:
        quota = AccountQuota("error", message=str(exc))
    return CloudProbeResult(quota, updated_login_raw=updated_raw)


def probe_account(
    raw_login: str,
    *,
    need_models: bool = True,
    endpoint: str | None = None,
    oauth_url: str = OAUTH_TOKEN_URL,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    http_post: HttpPost = default_http_post,
    now: float | None = None,
    oauth_clients: Sequence[tuple[str, str]] | None = None,
) -> CloudProbeResult:
    """Query quota, tier/region metadata, and optionally models directly via Cloud Code HTTP."""
    try:
        payload = decode_login_payload(raw_login)
    except AccountError as exc:
        return CloudProbeResult(quota=AccountQuota("auth_failed", message=exc.for_journal()))
    token_obj = payload.get("token")
    if not isinstance(token_obj, dict):
        return CloudProbeResult(quota=AccountQuota("auth_failed", message="missing OAuth token"))

    base = (endpoint or os.environ.get("CLOUD_CODE_URL") or DEFAULT_CLOUD_CODE_URL).rstrip("/")
    now_ts = datetime.now(timezone.utc).timestamp() if now is None else now
    access_token = ""
    updated_raw: str | None = None
    refreshed_already = False

    def ensure_token(*, force_refresh: bool = False) -> str:
        nonlocal access_token, updated_raw, refreshed_already
        if not force_refresh:
            cached_token = _token_fresh(token_obj, now_ts)
            if cached_token is not None:
                return cached_token
        if refreshed_already:
            raise _AuthFailedError("unauthorized after token refresh")
        access_token, updated_raw = _refresh_access_token(
            payload, http_post, timeout, oauth_url, oauth_clients
        )
        refreshed_already = True
        return access_token

    try:
        access_token = ensure_token()
        try:
            load_res = _query_load_code_assist(base, access_token, http_post, timeout)
        except _AuthFailedError:
            access_token = ensure_token(force_refresh=True)
            load_res = _query_load_code_assist(base, access_token, http_post, timeout)

        tier_id, tier_name = parse_load_code_assist(load_res)
        if not (tier_id or tier_name) and (refused := parse_ineligible(load_res)) is not None:
            return CloudProbeResult(refused, updated_login_raw=updated_raw)

        project = extract_project(load_res)
        project_body: dict[str, object] = {"project": project} if project else {}
        try:
            return _fetch_quota_and_models(
                base,
                access_token,
                project_body,
                tier_id,
                tier_name,
                need_models,
                updated_raw,
                http_post,
                timeout,
            )
        except _AuthFailedError:
            access_token = ensure_token(force_refresh=True)
            return _fetch_quota_and_models(
                base,
                access_token,
                project_body,
                tier_id,
                tier_name,
                need_models,
                updated_raw,
                http_post,
                timeout,
            )
    except (TimeoutError, _AuthFailedError, _HttpStatusError, ValueError, OSError) as exc:
        return _classify_probe_error(exc, updated_raw)


def _fetch_quota_and_models(
    base: str,
    access_token: str,
    project_body: Mapping[str, object],
    tier_id: str,
    tier_name: str,
    need_models: bool,
    updated_raw: str | None,
    http_post: HttpPost,
    timeout: float,
) -> CloudProbeResult:
    def rpc(method: str) -> dict[str, object]:
        url = f"{base}/v1internal:{method}"
        return _post_json(url, access_token, project_body, http_post, timeout)

    with ThreadPoolExecutor(max_workers=3) as pool:
        quota_fut = pool.submit(rpc, "retrieveUserQuotaSummary")
        info_fut = pool.submit(rpc, "fetchUserInfo")
        models_fut = pool.submit(rpc, "fetchAvailableModels") if need_models else None
        quota_res = quota_fut.result()
        region_code = ""
        try:
            region_code = parse_user_info(info_fut.result())
        except (TimeoutError, _HttpStatusError, ValueError, OSError):
            region_code = ""
        models_res = models_fut.result() if models_fut is not None else None

    models, default_model = (
        parse_available_models_response(models_res) if models_res is not None else (None, "")
    )
    quota = parse_quota_summary(
        quota_res, tier_id=tier_id, tier_name=tier_name, region_code=region_code
    )
    if quota is None and models_res is not None:
        quota = fallback_quota_from_models(
            models_res, tier_id=tier_id, tier_name=tier_name, region_code=region_code
        )
    return CloudProbeResult(
        quota=quota or AccountQuota("parse_err", message="empty quota response"),
        models=models,
        default_model=default_model,
        updated_login_raw=updated_raw,
        models_fetched=need_models,
    )
