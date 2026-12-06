"""Move the Antigravity app to another account: ask first, quit, switch, open it again.

The app reads its login once, when it starts. A running app therefore never notices a new login,
so a switch of a running app is quit, switch, reopen, and quitting interrupts what the app is
doing: it happens only when the caller says the user agreed to it.

[INPUT]
- agylib._platform::AntigravityApp (POS: 桌面应用进程控制)
- agylib.app_login::AppLogin (POS: app 登录)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- AppSwitch: 让 app 改用另一个账号的完整流程
- AppSwitchError: 切换没有发生或没有完成
- SwitchOutcome: 流程的结果
[POS] app 切号编排。先确认能写（目标账号有保存的登录、app 有登录），app 在运行时只有得到同意才
      退出；退干净了才写登录，写失败也把 app 按原样重新打开；成功后重新打开 app。
"""

from __future__ import annotations

import contextlib
from typing import Literal

from agylib._platform import AntigravityApp
from agylib.app_login import AppLogin
from agylib.errors import UserFacingError

# What a run ended in: the app is running and the user has not agreed to quit it, the login was
# changed and the app was not running, the login was changed and the app opened again, or the
# app already used the account.
SwitchOutcome = Literal["needs_quit", "switched", "reopened", "unchanged"]

# The app has been seen leaving in under seven seconds (it gives its language server five); the
# rest is room for a loaded machine.
_QUIT_TIMEOUT_SECONDS = 30.0

__all__ = ["AppSwitch", "AppSwitchError", "SwitchOutcome"]


class AppSwitchError(UserFacingError):
    """Moving the app to another account did not happen, or did not finish."""


class AppSwitch:
    def __init__(self, login: AppLogin, app: AntigravityApp) -> None:
        self._login = login
        self._app = app

    def run(self, email: str, *, quit_running: bool) -> SwitchOutcome:
        """Make the app use `email`; a running app is quit and reopened only if `quit_running`.

        Everything that can refuse is checked before anything is touched. Once the app has been
        quit, it is reopened whether or not the switch worked, so a failure never leaves it closed.
        """
        replacing = self._login.email()
        if replacing is None:
            raise AppSwitchError(
                "Antigravity 还没有登录账号，请先在 Antigravity 里登录一次",
                "the app has no login to replace",
            )
        if replacing == email:
            return "unchanged"
        login = self._login.saved(email)
        running = self._running()
        if running and not quit_running:
            return "needs_quit"
        if running:
            self._quit()
        try:
            self._login.hand_over(login, replacing=replacing)
        except BaseException:
            # Whatever went wrong, the app we quit comes back as the user had it.
            if running:
                with contextlib.suppress(OSError):
                    self._app.open()
            raise
        if not running:
            return "switched"
        self._reopen()
        return "reopened"

    def _running(self) -> bool:
        try:
            return self._app.running()
        except OSError as exc:
            raise AppSwitchError(
                "没能确认 Antigravity 是否在运行，账号没有改动",
                f"listing the app's processes failed: {exc}",
            ) from exc

    def _quit(self) -> None:
        try:
            gone = self._app.quit(_QUIT_TIMEOUT_SECONDS)
        except OSError as exc:
            raise AppSwitchError(
                "没能让 Antigravity 退出，账号没有改动，请自己退出 Antigravity 后再试",
                f"asking the app to quit failed: {exc}",
            ) from exc
        if not gone:
            raise AppSwitchError(
                "Antigravity 没有退出，账号没有改动，请自己退出 Antigravity 后再试",
                "the app was still running after being asked to quit",
            )

    def _reopen(self) -> None:
        try:
            self._app.open()
        except OSError as exc:
            raise AppSwitchError(
                "账号已经切换，但 Antigravity 没能自动打开，请自己打开它",
                f"opening the app failed: {exc}",
            ) from exc
