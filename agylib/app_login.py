"""The Antigravity app's login: who the app is signed in as, and the one guarded way to change it.

The app keeps its login in the OS credential store under `gemini` / `antigravity`. Nothing in
agylib writes that item except `AppLogin.hand_over`, and only when the user asks to move the app
to another account. It never creates the item, never deletes it, and never replaces a login other
than the one the user was shown.

[INPUT]
- agylib._platform::Keychain (POS: 平台分发入口)
- agylib.errors::AccountError (POS: 面向用户的错误)
- agylib.token_slot::email_of (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- APP_LOGIN_SERVICE / APP_LOGIN_ACCOUNT: app 登录项在系统凭据库里的位置
- AppLogin: 读出 app 登录的账号与原样内容，以及写入 app 登录的唯一入口
[POS] app 登录。读出 Antigravity app 当前登录的账号；按用户的要求把 app 换成另一个账号时，写前
      确认 app 登录仍是用户看到的那个，写后读回核对，写失败不重试，其余情况一律不碰。
"""

from __future__ import annotations

from collections.abc import Callable

from agylib._platform import Keychain
from agylib.errors import AccountError
from agylib.token_slot import email_of

APP_LOGIN_SERVICE = "gemini"
APP_LOGIN_ACCOUNT = "antigravity"

_DAMAGED = "Antigravity 的登录信息损坏了，请先在 Antigravity 里重新登录"
_CHANGED = "Antigravity 的登录刚刚发生了变化，已放弃，请再试一次"
_NOT_SWITCHED = "没能让 Antigravity 改用新账号，已放弃，请再试一次"

__all__ = ["APP_LOGIN_ACCOUNT", "APP_LOGIN_SERVICE", "AppLogin"]


class AppLogin:
    """Reads the app's login and hands it over to another account; changes nothing else."""

    def __init__(self, keychain: Keychain, backup_of: Callable[[str], str | None]) -> None:
        """`backup_of(email)` returns that account's saved login, or None when there is none."""
        self._keychain = keychain
        self._backup_of = backup_of

    def _read(self) -> str | None:
        return self._keychain.read(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)

    def email(self) -> str | None:
        """The account the app is signed in as; None when it is signed out."""
        raw = self._read()
        if not raw:
            return None
        try:
            return email_of(raw)
        except AccountError as exc:
            raise AccountError(_DAMAGED, exc.detail) from exc

    def held(self) -> str | None:
        """The login exactly as the app stores it, so that `hand_over` can put it back."""
        return self._read() or None

    def saved(self, email: str) -> str:
        """`email`'s saved login, the one `hand_over` writes."""
        login = self._backup_of(email)
        if login is None:
            raise AccountError(
                f"找不到 {email} 保存的登录信息，请在「账号管理」里重新登录这个账号",
                f"no backup login for {email}",
            )
        return login

    def hand_over(self, login: str, *, replacing: str) -> None:
        """Make `login` the app's, provided the app is still signed in as `replacing`.

        The write is never repeated: a second one could land on top of a login the user has
        just made.
        """
        # The credential store has no compare-and-swap. Reading again right before the write
        # shrinks the window in which a login made meanwhile could be overwritten to milliseconds.
        if self.email() != replacing:
            raise AccountError(_CHANGED, "the app login changed between the check and the write")
        self._keychain.write(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT, login)
        if self._read() != login:
            raise AccountError(_NOT_SWITCHED, "the app login differs from what was written")
