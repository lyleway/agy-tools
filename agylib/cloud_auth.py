"""Exchanging a saved login's refresh token for an access token, and the errors a probe can end in.

Google only honours a refresh token for the OAuth client that issued it, and a saved login does not
say which that was. `agy` embeds the client ids and the secrets as two unpaired lists, so every
(id, secret) combination is a candidate and most are wrong by construction. A rejected candidate
therefore says nothing about the login: the candidate is the unit that gets ruled out, and only
`invalid_grant` — a client Google accepted refusing the token — speaks for the login itself.

[INPUT]
- agylib.cloud_transport (POS: HTTP 传输与运行时 OAuth 客户端发现)
[OUTPUT]
- refresh_access_token: 逐个候选 OAuth 客户端刷新访问令牌
- AuthFailedError / ClientUnavailableError / HttpStatusError: 云端探测的失败类型
[POS] 云端鉴权。用保存的 refresh_token 换取访问令牌，并区分「登录失效」（重新登录才能解决）
      与「没有客户端能验证该登录」（重新登录无济于事，按普通错误稍后重试）。
"""

from __future__ import annotations

import contextlib
import json
import urllib.parse
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from agylib.cloud_transport import HttpPost, remember_working_oauth_client, resolve_oauth_clients

__all__ = [
    "AuthFailedError",
    "ClientUnavailableError",
    "HttpStatusError",
    "refresh_access_token",
]

_FORM_HEADERS = {"Content-Type": "application/x-www-form-urlencoded"}
_DEFAULT_LIFETIME_SECONDS = 3600
_MIN_LIFETIME_SECONDS = 60


class AuthFailedError(RuntimeError):
    """Google rejected the login's token, so only signing in again can fix it."""


class ClientUnavailableError(RuntimeError):
    """No known OAuth client could vouch for or against the login, so nothing is known about it."""


class HttpStatusError(RuntimeError):
    def __init__(self, status: int, body: bytes) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


def _json_object(body: bytes) -> dict[str, object]:
    with contextlib.suppress(ValueError):
        parsed: object = json.loads(body)
        if isinstance(parsed, dict):
            return {str(key): value for key, value in parsed.items()}
    return {}


def _renewed_login(
    payload: dict[str, object], token: dict[str, object], grant: dict[str, object]
) -> tuple[str, str] | None:
    """The access token a successful grant carries and the login payload updated with it."""
    access = grant.get("access_token")
    if not isinstance(access, str) or not access.strip():
        return None
    lifetime = grant.get("expires_in", _DEFAULT_LIFETIME_SECONDS)
    seconds = int(lifetime) if isinstance(lifetime, int | float) else _DEFAULT_LIFETIME_SECONDS
    expiry = (
        datetime.now(timezone.utc) + timedelta(seconds=max(_MIN_LIFETIME_SECONDS, seconds))
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    renewed = {**token, "access_token": access.strip(), "expiry": expiry}
    renewed.setdefault("token_type", "Bearer")
    if isinstance(rotated := grant.get("refresh_token"), str) and rotated.strip():
        renewed["refresh_token"] = rotated.strip()
    raw = json.dumps({**payload, "token": renewed}, separators=(",", ":"), ensure_ascii=False)
    return access.strip(), raw


def refresh_access_token(
    payload: dict[str, object],
    post: HttpPost,
    timeout: float,
    oauth_url: str,
    oauth_clients: Sequence[tuple[str, str]] | None = None,
) -> tuple[str, str]:
    """Trade the login's refresh token for a fresh access token.

    Returns the token and the login payload carrying it (with the rotated refresh token, if
    Google sent one). `oauth_clients=None` means the clients found in the `agy` binary; the pair
    that works is then remembered so the next refresh asks it first.
    """
    token_obj = payload.get("token")
    token = {str(k): v for k, v in token_obj.items()} if isinstance(token_obj, dict) else {}
    refresh_token = str(token.get("refresh_token") or "").strip()
    if not refresh_token:
        raise AuthFailedError("missing refresh_token")

    clients = tuple(oauth_clients) if oauth_clients is not None else resolve_oauth_clients()
    if not clients:
        raise ClientUnavailableError(
            "missing OAuth client credentials (install agy or set AGY_OAUTH_CLIENT_ID)"
        )

    revoked = ""
    last_error = ""
    for client_id, client_secret in clients:
        form = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        resp = post(oauth_url, _FORM_HEADERS, form, timeout)
        grant = _json_object(resp.body)
        if resp.status == 200 and (renewed := _renewed_login(payload, token, grant)) is not None:
            if oauth_clients is None:
                remember_working_oauth_client(client_id, client_secret)
            return renewed
        code = str(grant.get("error") or "")
        description = str(grant.get("error_description") or "")
        last_error = f"{code}: {description}".strip(": ") or f"HTTP {resp.status}"
        if resp.status not in (400, 401):
            raise HttpStatusError(resp.status, resp.body)
        # Any other refusal (wrong secret, a client that did not issue the login, a deleted or
        # disabled client) is about this candidate, so the search goes on.
        if code == "invalid_grant":
            revoked = revoked or last_error

    if revoked:
        raise AuthFailedError(revoked)
    raise ClientUnavailableError(
        f"no OAuth client accepted the login ({len(clients)} tried, last answer: {last_error})"
    )
