"""Move the Antigravity app to another account: in place when it can be, otherwise quit and reopen.

A running app does not notice a new login by itself, but its language server takes it in as soon
as it is asked to read the login again (`AppEngine`): the app then serves the new account at once
and nothing it is doing is interrupted. Only when that is not possible, because the server cannot
be reached or does not follow, is the app quit and opened again, which does interrupt it, so that
happens only when the caller says the user agreed to it.

[INPUT]
- agylib._platform::AntigravityApp (POS: 平台分发入口)
- agylib.app_engine::AppEngine, AppEngineError, AppLink (POS: app 语言服务)
- agylib.app_login::AppLogin (POS: app 登录)
- agylib.errors::AccountError, UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- AppSwitch: 让 app 改用另一个账号的完整流程
- AppSwitchError: 切换没有发生或没有完成
- SwitchOutcome: 流程的结果
[POS] app 切号编排。先确认能写（目标账号有保存的登录、app 有登录）；app 在运行时优先让它的语言服务
      原地改用新账号，核对到它确实改用了才算成功，否则把登录原样放回；原地换不了且得到同意才退出
      app，退干净了才写登录，写失败也把 app 按原样重新打开；成功后重新打开 app。
"""

from __future__ import annotations

import contextlib
import time
from typing import Literal

from agylib._platform import AntigravityApp
from agylib.app_engine import AppEngine, AppEngineError, AppLink
from agylib.app_login import AppLogin
from agylib.errors import AccountError, UserFacingError

# What a run ended in: the app is running and could not be moved without the user's agreement to
# quit it, the login was changed and the app was not running, the login was changed and the app
# opened again, the running app now serves the account in place, or it already did.
SwitchOutcome = Literal["needs_quit", "switched", "reopened", "live", "unchanged"]

# The app has been seen leaving in under seven seconds (it gives its language server five); the
# rest is room for a loaded machine.
_QUIT_TIMEOUT_SECONDS = 30.0
# The server answers once it has taken a new login in, which was seen to last about four seconds
# on a busy machine.
_FOLLOW_SECONDS = 20.0
_POLL_SECONDS = 0.25

_NOT_FOLLOWED = "Antigravity 没有改用新账号"

__all__ = ["AppSwitch", "AppSwitchError", "SwitchOutcome"]


class AppSwitchError(UserFacingError):
    """Moving the app to another account did not happen, or did not finish."""


class AppSwitch:
    def __init__(
        self,
        login: AppLogin,
        app: AntigravityApp,
        engine: AppEngine,
        *,
        follow_seconds: float = _FOLLOW_SECONDS,
    ) -> None:
        self._login = login
        self._app = app
        self._engine = engine
        self._follow_seconds = follow_seconds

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
        if running and self._switch_in_place(login, replacing, email):
            return "live"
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

    def _switch_in_place(self, login: str, replacing: str, email: str) -> bool:
        """Whether the running app now serves `email`; if it does not, `replacing` is back."""
        link = self._engine.connect()
        if link is None:
            return False
        previous = self._login.held()
        self._login.hand_over(login, replacing=replacing)
        try:
            link.reread_login()
            self._wait_until_serving(link, email)
        except AppEngineError:
            self._put_back(link, previous, email)
            return False
        except BaseException:
            self._put_back(link, previous, email)
            raise
        return True

    def _wait_until_serving(self, link: AppLink, email: str) -> None:
        deadline = time.monotonic() + self._follow_seconds
        problem = "no answer yet"
        while True:
            try:
                served = link.status().email
            except AppEngineError as exc:
                problem = exc.for_journal()
            else:
                if served == email:
                    return
                problem = f"the app still serves {served}"
            if time.monotonic() >= deadline:
                raise AppEngineError(_NOT_FOLLOWED, problem)
            time.sleep(_POLL_SECONDS)

    def _put_back(self, link: AppLink, previous: str | None, email: str) -> None:
        """Give the app its former login again, in the store and in the server's memory.

        Best effort: a login someone else has set meanwhile is left alone, as everywhere.
        """
        if previous is None:
            return
        with contextlib.suppress(AccountError, AppEngineError):
            self._login.hand_over(previous, replacing=email)
            link.reread_login()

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
