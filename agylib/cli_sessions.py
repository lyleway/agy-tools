"""agy-core's session command: `launch` runs agy itself inside the desktop app's terminal.

It prints nothing in that terminal and reports the session's state through the status file
instead.

[INPUT]
- agylib.accounts::load_accounts, load_rotation_pool (POS: 账号与槽位仓库)
- agylib.agy_watch::watch_agy (POS: 会话旁的 agy 守望)
- agylib.app_login::AppLoginSync (POS: app 登录同步)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.cli_env::Environment, log_error (POS: 命令共用底座)
- agylib.journal::Journal, desktop_notification (POS: 切换日志与提醒)
- agylib.launch::AUTO, Anchor, LaunchError, choose_account (POS: 会话启动)
- agylib.live_quota::for_session (POS: 会话实时额度)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.session_status::SessionStatus (POS: 会话状态文件)
- agylib.supervisor::Supervisor (POS: 会话监管器)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- launch: 终端会话命令
[POS] agy-core 的会话命令。选好起始账号与工作目录后交给监管器运行（同时后台检查新的 agy 构建、
      提醒 agy 新版本），并清理过期的启动日志。
"""

from __future__ import annotations

import argparse
import os
import time
from functools import partial
from pathlib import Path

from agylib.accounts import load_accounts, load_rotation_pool
from agylib.agy_watch import watch_agy
from agylib.app_login import AppLoginSync
from agylib.catalog import ModelCatalog
from agylib.cli_env import Environment, log_error
from agylib.journal import Journal, desktop_notification
from agylib.launch import AUTO, Anchor, LaunchError, choose_account
from agylib.live_quota import for_session
from agylib.selection import pick_account
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from agylib.usage_cache import UsageCache

_EXIT_NOT_STARTED = 2
_LOG_KEEP_SECONDS = 3 * 24 * 3600
_NOTIFICATION_TITLE = "Agy 管家"


def _notify(message: str) -> None:
    desktop_notification(message, title=_NOTIFICATION_TITLE)


def _say_nothing(_line: str) -> None:
    """The app's banner says what the supervisor would otherwise print into the terminal."""


def _prune_logs(directory: Path) -> None:
    cutoff = time.time() - _LOG_KEEP_SECONDS
    for log in directory.glob("*.log"):
        try:
            if log.stat().st_mtime < cutoff:
                log.unlink()
        except OSError:
            continue


def launch(args: argparse.Namespace, env: Environment) -> int:
    status_file = Path(args.status_file)
    status = SessionStatus(status_file, "auto" if args.account == AUTO else "pinned", args.model)
    try:
        email = choose_account(
            args.account,
            args.model,
            load_accounts(env.accounts_file),
            load_rotation_pool(env.accounts_file, env.manual_only_file),
            UsageCache.load(env.cache_path).last_known(),
            ModelCatalog.load(env.models_cache),
        )
        try:
            os.chdir(args.cwd)
        except OSError as exc:
            raise LaunchError(f"找不到工作目录：{args.cwd}") from exc
    except LaunchError as exc:
        log_error(env, exc)
        status.set("failed", str(exc))
        return _EXIT_NOT_STARTED
    env.launch_log_dir.mkdir(parents=True, exist_ok=True)
    _prune_logs(env.launch_log_dir)
    journal = Journal(env.journal_file, _notify)
    supervisor = Supervisor(
        agy_bin=env.agy_bin,
        store=env.store,
        pool=lambda: load_rotation_pool(env.accounts_file, env.manual_only_file).accounts,
        pick=pick_account,
        catalog=lambda: ModelCatalog.load(env.models_cache),
        journal=journal,
        events_dir=env.events_dir,
        anchor=Anchor(email, env.launch_log_dir / f"{status_file.stem}.log"),
        pinned=args.account != AUTO,
        status=status,
        say=_say_nothing,
        app_data_dir=env.cli_data_dir,
        initial_conversation_id=args.resume,
        app_login=AppLoginSync(env.app_keychain, env.store.backup_raw),
        live=for_session(
            env.cli_data_dir / "settings.json" if env.cli_data_dir else None,
            partial(load_accounts, env.accounts_file),
            env.cache_path,
            live_dir=env.live_dir,
            helper=env.statusline_bin,
        ),
    )
    agy_args = ["--model", args.model] if args.model else []
    if args.resume:
        agy_args.append(f"--conversation={args.resume}")
    with watch_agy(journal, env.agy_bin, env.build_record_file, env.update_notice_file):
        return supervisor.run(agy_args)
