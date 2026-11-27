"""The Antigravity app's login: the one thing an automatic switch may carry over, under guards.

The app keeps its login in the OS credential store under `gemini` / `antigravity`. The user
alone decides what is there, by signing in. Nothing in agylib writes that item except
`AppLoginSync`, and it does so only after an automatic switch, when all of these hold:
both accounts are in the rotation, the app is signed in as the account that just ran out of
quota, and nobody changed the login between the check and the write. Any other login in the
app (a manual-only account, another rotation account, signed out) is left exactly as it is.

[INPUT]
- agylib._platform::Keychain (POS: 平台凭据存取)
- agylib.errors::AccountError (POS: 面向用户的错误)
- agylib.token_slot::email_of (POS: 登录载荷解析)
[OUTPUT]
- APP_LOGIN_SERVICE / APP_LOGIN_ACCOUNT: app 登录项在系统凭据库里的位置
- AppLoginSync: 自动切换后让 app 登录跟随的唯一写入口
[POS] app 登录同步。自动换号成功后，仅当 app 登录的正是刚耗尽额度的账号、且新旧账号都在
      自动轮换名单内，才把 app 换到新账号；其余情况一律不碰，并说明原因。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from agylib._platform import Keychain
from agylib.errors import AccountError
from agylib.token_slot import email_of

APP_LOGIN_SERVICE = "gemini"
APP_LOGIN_ACCOUNT = "antigravity"

_NOT_SYNCED = "没有同步 app 登录："

__all__ = ["APP_LOGIN_ACCOUNT", "APP_LOGIN_SERVICE", "AppLoginSync"]


class AppLoginSync:
    """Moves the app's login from one rotation account to the next; changes nothing else."""

    def __init__(self, keychain: Keychain, backup_of: Callable[[str], str | None]) -> None:
        """`backup_of(email)` returns that account's saved login, or None when there is none."""
        self._keychain = keychain
        self._backup_of = backup_of

    def follow(self, previous: str, chosen: str, rotation: Sequence[str]) -> str:
        """Carry an automatic switch from `previous` to `chosen` over to the app.

        Returns the journal line saying what happened. A failure is reported, never raised:
        the switch itself has already succeeded and must not depend on the app.
        """
        try:
            return self._follow(previous, chosen, rotation)
        except AccountError as exc:
            return f"{_NOT_SYNCED}{exc.for_journal()}"

    def _read(self) -> str | None:
        return self._keychain.read(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)

    def _follow(self, previous: str, chosen: str, rotation: Sequence[str]) -> str:
        if previous not in rotation or chosen not in rotation:
            return f"{_NOT_SYNCED}{previous} 或 {chosen} 不在自动轮换名单内"
        seen = self._read()
        if not seen:
            return f"{_NOT_SYNCED}app 当前没有登录"
        current = email_of(seen)
        if current != previous:
            return f"{_NOT_SYNCED}app 登录的是 {current}，不是刚耗尽额度的 {previous}"
        target = self._backup_of(chosen)
        if target is None:
            return f"{_NOT_SYNCED}找不到 {chosen} 保存的登录信息"
        # The credential store has no compare-and-swap. Reading again right before the write
        # shrinks the window in which the user's own sign-in could be overwritten to milliseconds.
        if self._read() != seen:
            return f"{_NOT_SYNCED}app 登录刚刚被改动，已放弃"
        self._keychain.write(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT, target)
        if self._read() != target:
            raise AccountError(
                "app 登录写完后再读出来不一样，已放弃",
                "the app login differs from what was written",
            )
        return f"已把 app 登录从 {previous} 换到 {chosen}"
