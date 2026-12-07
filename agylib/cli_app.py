"""agy-core's commands for the Antigravity app: who it uses, moving it, and moving it by itself.

[INPUT]
- agylib._platform::AntigravityApp (POS: 平台分发入口)
- agylib.accounts::AccountError (POS: 账号与槽位仓库)
- agylib.app_auto::AppAutoSwitch, AutoEvent, AutoSources (POS: 桌面应用自动换号)
- agylib.app_auto_setting::load_group, store_group (POS: 桌面应用自动换号设定)
- agylib.app_engine::AppEngine (POS: app 语言服务)
- agylib.app_login::AppLogin (POS: app 登录)
- agylib.app_switch::AppSwitch, AppSwitchError (POS: app 切号编排)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.cli_env::Environment, emit, log_error (POS: agy-core 命令的共用底座)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.rotation_groups::load_rotation_groups (POS: 轮换分组)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.state_file::try_exclusive, wait_exclusive (POS: 共享状态文件)
- agylib.termination::exit_on_termination (POS: 终止信号处理)
[OUTPUT]
- app_email / app_auto_group: 桌面应用当前用的账号、它自动换号所用的分组
- switch_app / set_app_auto_group / watch_app: `app-switch`、`app-auto-group`、`app-auto` 命令
[POS] agy-core 的桌面应用命令。告诉桌面端 Antigravity 应用在用哪个账号，按用户的要求让它改用
      另一个账号，并在用户选定了分组时持续看着它的额度、用完就换；没装应用或不能控制应用的系统
      上这些都视为不存在。
"""

from __future__ import annotations

import argparse
import os
import threading
import time

from agylib._platform import AntigravityApp
from agylib.accounts import AccountError
from agylib.app_auto import AppAutoSwitch, AutoEvent, AutoSources
from agylib.app_auto_setting import load_group, store_group
from agylib.app_engine import AppEngine
from agylib.app_login import AppLogin
from agylib.app_switch import AppSwitch, AppSwitchError
from agylib.catalog import ModelCatalog
from agylib.cli_env import Environment, emit, log_error
from agylib.errors import UserFacingError
from agylib.journal import Journal
from agylib.rotation_groups import load_rotation_groups
from agylib.selection import pick_account
from agylib.state_file import try_exclusive, wait_exclusive
from agylib.termination import exit_on_termination

# How often the app's account is looked at: the quota changes over minutes, and a look is one
# local request.
_CHECK_SECONDS = 30.0
# A manual switch waits for the check under way, which ends within seconds unless it has to ask
# the other accounts about their quota.
_TURN_WAIT_SECONDS = 60.0


def _supported(env: Environment) -> AntigravityApp:
    if env.antigravity_app is None:
        raise AppSwitchError(
            "这个系统暂时不支持切换 Antigravity 的账号",
            "the app cannot be controlled on this platform",
        )
    return env.antigravity_app


def _login(env: Environment) -> AppLogin:
    return AppLogin(env.app_keychain, env.store.backup_raw)


def _installed(app: AntigravityApp) -> bool:
    try:
        return app.installed()
    except OSError:
        # Not knowing is not a reason to hide what the login says.
        return True


def app_email(env: Environment) -> str | None:
    """The account the app uses; None where it cannot be switched, or is signed out or missing.

    A login left behind by an app that was uninstalled does not make the app usable.
    """
    app = env.antigravity_app
    if app is None:
        return None
    try:
        email = _login(env).email()
    except AccountError:
        return None
    return email if email is not None and _installed(app) else None


def app_auto_group(env: Environment) -> str | None:
    """The rotation group the app is switched within by itself; None when it is not."""
    return load_group(env.app_auto_file)


def switch_app(args: argparse.Namespace, env: Environment) -> int:
    app = _supported(env)
    # A check that moves the app by itself and a switch the user asks for take turns.
    with wait_exclusive(env.app_auto_lock, _TURN_WAIT_SECONDS) as turn:
        if not turn:
            raise AppSwitchError(
                "Antigravity 正在自动换号，请稍后再试",
                "the automatic check kept the lock for too long",
            )
        switch = AppSwitch(_login(env), app, AppEngine(app, env.app_daemon_dir))
        outcome = switch.run(args.email, quit_running=args.quit_running)
    emit({"status": outcome})
    return 0


def set_app_auto_group(args: argparse.Namespace, env: Environment) -> int:
    groups = load_rotation_groups(env.accounts_file, env.rotation_groups_file).members
    emit({"group": store_group(args.name, groups, env.app_auto_file)})
    return 0


def _sources(env: Environment) -> AutoSources:
    def members(group: str) -> tuple[str, ...]:
        groups = load_rotation_groups(env.accounts_file, env.rotation_groups_file)
        return groups.members.get(group, ())

    def covers(candidate: str, current: str) -> bool:
        # An account whose models are not known yet must not block the switch.
        catalog = ModelCatalog.load(env.models_cache)
        needed, offered = catalog.models(current), catalog.models(candidate)
        if needed is None or offered is None:
            return True
        return {model.id for model in needed} <= {model.id for model in offered}

    return AutoSources(lambda: load_group(env.app_auto_file), members, covers)


def _checked(auto: AppAutoSwitch, env: Environment, cancel: threading.Event) -> AutoEvent | None:
    try:
        return auto.check(cancel)
    except UserFacingError as exc:
        # The journal keeps the cause; the next check starts afresh.
        log_error(env, exc)
        return None


def watch_app(_args: argparse.Namespace, env: Environment) -> int:
    """Check the app's account every so often until the manager that started this is gone."""
    app = _supported(env)
    engine = AppEngine(app, env.app_daemon_dir)
    auto = AppAutoSwitch(
        engine=engine,
        switch=AppSwitch(_login(env), app, engine),
        sources=_sources(env),
        store=env.store,
        pick=pick_account,
        journal=Journal(env.journal_file),
    )
    parent = os.getppid()
    cancel = threading.Event()
    # A terminated check must stop the agy processes it asked for quota with.
    with exit_on_termination():
        while os.getppid() == parent:
            # A check never overlaps another manager's, nor a switch the user asks for.
            with try_exclusive(env.app_auto_lock) as turn:
                event = _checked(auto, env, cancel) if turn else None
            if event is not None:
                emit(event.to_json())
            time.sleep(_CHECK_SECONDS)
    return 0
