"""agy-core's commands for the Antigravity app: who it uses, and moving it to another account.

[INPUT]
- agylib.accounts::AccountError (POS: 账号与槽位仓库)
- agylib.app_login::AppLogin (POS: app 登录)
- agylib.app_switch::AppSwitch, AppSwitchError (POS: app 切号编排)
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
[OUTPUT]
- app_email: 桌面应用当前用的账号
- switch_app: `app-switch` 命令
[POS] agy-core 的桌面应用命令。告诉桌面端 Antigravity 应用在用哪个账号，并按用户的要求让它改用
      另一个账号；不能控制应用的系统上两者都视为不存在。
"""

from __future__ import annotations

import argparse

from agylib.accounts import AccountError
from agylib.app_login import AppLogin
from agylib.app_switch import AppSwitch, AppSwitchError
from agylib.cli_env import Environment, emit


def _login(env: Environment) -> AppLogin:
    return AppLogin(env.app_keychain, env.store.backup_raw)


def app_email(env: Environment) -> str | None:
    """The account the app uses; None where the app cannot be switched, or is signed out."""
    if env.antigravity_app is None:
        return None
    try:
        return _login(env).email()
    except AccountError:
        return None


def switch_app(args: argparse.Namespace, env: Environment) -> int:
    if env.antigravity_app is None:
        raise AppSwitchError(
            "这个系统暂时不支持切换 Antigravity 的账号",
            "the app cannot be controlled on this platform",
        )
    outcome = AppSwitch(_login(env), env.antigravity_app).run(
        args.email, quit_running=args.quit_running
    )
    emit({"status": outcome})
    return 0
