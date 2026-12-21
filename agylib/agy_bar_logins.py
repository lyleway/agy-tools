"""The logins agy-bar saved, read back so they can be saved again as agy管家's own.

agy-bar keeps each login either in a file of its own or in the keychain. The keychain is only
asked when a migration is done for real: macOS may ask the user to allow it, and a preview has no
business making it do that.

[INPUT]
- agylib._platform::Keychain (POS: 平台分发入口)
- agylib.agy_bar_files::KEYCHAIN_SERVICE, Layout, Slot, read_object_file (POS: agy-bar 的文件布局
  与账号库)
- agylib.token_slot::AccountError, decode_login_payload (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- Credential: 一个账号的邮箱，与可以存入 agy管家 的登录文本
- Reading: 读一个账号的登录得到的结果
- Logins: 按账号读出 agy-bar 保存的登录
- credential_of: 把一段登录文本认成 Credential
[POS] agy-bar 保存的登录。读出每个账号的登录并认出它属于哪个邮箱，供迁移存成 agy管家 的账号。
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass

from agylib._platform import Keychain
from agylib.agy_bar_files import KEYCHAIN_SERVICE, Layout, Slot, read_object_file
from agylib.token_slot import AccountError, decode_login_payload

# `security -w` prints a password holding a line break or a non-ASCII byte as hexadecimal.
_HEX = re.compile(r"(?:[0-9a-fA-F]{2})+")
_DAMAGED = "登录信息损坏了，读不出来"
_NO_EMAIL = "登录信息里没有邮箱，认不出是哪个账号"
_NOT_IN_VAULT = "agy-bar 里没有找到这个账号保存的登录信息"
_NOT_IN_KEYCHAIN = "钥匙串里没有找到这个账号保存的登录信息"
_KEYCHAIN_REFUSED = "没能从钥匙串读出这个账号的登录信息（钥匙串锁着，或没有允许访问）"


@dataclass(frozen=True)
class Credential:
    email: str
    # The login as agy管家 keeps it: one JSON object that names the e-mail the way agy does.
    payload: str


@dataclass(frozen=True)
class Reading:
    credential: Credential | None = None
    # Why there is no credential, in plain words.
    problem: str = ""
    # A login in the keychain is read when the migration is done for real, not in a preview.
    later: bool = False
    # The keychain would not give the login out (it is locked, or the user did not allow it).
    refused: bool = False


def _claim_email(token: object) -> str:
    """The e-mail claim of a JWT; "" when `token` is none or says none."""
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) < 2:
        return ""
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims: object = json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, binascii.Error):
        return ""
    email = claims.get("email") if isinstance(claims, dict) else None
    return email.strip() if isinstance(email, str) else ""


def _email(payload: Mapping[str, object]) -> str:
    """The e-mail a login belongs to: as agy writes it, else as its ID token or agy-bar says."""
    token = payload.get("token")
    inner = token.get("id_token") if isinstance(token, dict) else None
    candidates = (
        payload.get("id_token_email"),
        _claim_email(payload.get("id_token")),
        _claim_email(inner),
        payload.get("email"),
    )
    return next((item.strip() for item in candidates if isinstance(item, str) and "@" in item), "")


def credential_of(raw: str) -> Reading:
    """The credential in a stored login, or why there is none."""
    try:
        payload = decode_login_payload(raw)
    except AccountError:
        return Reading(problem=_DAMAGED)
    email = _email(payload)
    if not email:
        return Reading(problem=_NO_EMAIL)
    named = payload.get("id_token_email")
    if not isinstance(named, str) or not named.strip():
        payload = {**payload, "id_token_email": email}
    compact = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return Reading(Credential(email, compact))


def _unhex(text: str) -> str:
    """`text` as the keychain tool meant it: hexadecimal that spells a JSON object is decoded."""
    if not _HEX.fullmatch(text):
        return text
    try:
        decoded = bytes.fromhex(text).decode("utf-8")
    except ValueError:
        return text
    return decoded if decoded.lstrip().startswith("{") else text


class Logins:
    """The saved login of each account of the vault."""

    def __init__(self, layout: Layout, keychain: Keychain, *, ask_keychain: bool) -> None:
        self._keychain = keychain
        self._ask_keychain = ask_keychain
        stored = (read_object_file(layout.vault_file) or {}).get("secrets")
        self._in_file = (
            {key: value for key, value in stored.items() if isinstance(value, str)}
            if isinstance(stored, dict)
            else {}
        )

    def read(self, slot: Slot) -> Reading:
        if slot.storage == "file":
            raw = self._in_file.get(slot.id)
            return credential_of(raw) if raw else Reading(problem=_NOT_IN_VAULT)
        if not self._ask_keychain:
            return Reading(later=True)
        try:
            raw = self._keychain.read(KEYCHAIN_SERVICE, slot.id)
        except AccountError:
            return Reading(problem=_KEYCHAIN_REFUSED, refused=True)
        return credential_of(_unhex(raw.strip())) if raw else Reading(problem=_NOT_IN_KEYCHAIN)
