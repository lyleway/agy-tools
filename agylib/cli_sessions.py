"""agy-core's session commands: `launch` runs agy itself, `acp-session` drives `agy acp`.

`launch` becomes the terminal session: it runs inside the desktop app's terminal and prints
nothing there, reporting its state through the status file instead. `acp-session` talks
NDJSON over stdin/stdout instead of owning a terminal.

[INPUT]
- agylib.accounts::load_accounts, load_rotation_pool (POS: 账号与槽位仓库)
- agylib.acp_supervisor::AcpSupervisor (POS: ACP 会话监管器)
- agylib.app_login::AppLoginSync (POS: app 登录同步)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.cli_env::Environment, emit, log_error (POS: 命令共用底座)
- agylib.journal::Journal, desktop_notification (POS: 切换日志与提醒)
- agylib.launch::AUTO, Anchor, LaunchError, choose_account (POS: 会话启动)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.session_status::SessionStatus (POS: 会话状态文件)
- agylib.supervisor::Supervisor (POS: 会话监管器)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- launch: 终端会话命令
- acp_session: ACP 会话命令
[POS] agy-core 的会话命令。选好起始账号与工作目录后交给监管器运行，并清理过期的启动日志。
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from agylib.accounts import load_accounts, load_rotation_pool
from agylib.acp_supervisor import AcpSupervisor
from agylib.app_login import AppLoginSync
from agylib.catalog import ModelCatalog
from agylib.cli_env import Environment, emit, log_error
from agylib.journal import Journal, desktop_notification
from agylib.launch import AUTO, Anchor, LaunchError, choose_account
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
    supervisor = Supervisor(
        agy_bin=env.agy_bin,
        store=env.store,
        pool=lambda: load_rotation_pool(env.accounts_file, env.manual_only_file).accounts,
        pick=pick_account,
        catalog=lambda: ModelCatalog.load(env.models_cache),
        journal=Journal(env.journal_file, _notify),
        events_dir=env.events_dir,
        anchor=Anchor(email, env.launch_log_dir / f"{status_file.stem}.log"),
        pinned=args.account != AUTO,
        status=status,
        say=_say_nothing,
        app_data_dir=env.cli_data_dir,
        initial_conversation_id=args.resume,
        app_login=AppLoginSync(env.app_keychain, env.store.backup_raw),
    )
    agy_args = ["--model", args.model] if args.model else []
    if args.resume:
        agy_args.append(f"--conversation={args.resume}")
    return supervisor.run(agy_args)


def acp_session(args: argparse.Namespace, env: Environment) -> int:
    try:
        email = choose_account(
            args.account,
            args.model,
            load_accounts(env.accounts_file),
            load_rotation_pool(env.accounts_file, env.manual_only_file),
            UsageCache.load(env.cache_path).last_known(),
            ModelCatalog.load(env.models_cache),
        )
        cwd = Path(args.cwd)
        try:
            os.chdir(cwd)
        except OSError as exc:
            raise LaunchError(f"找不到工作目录：{args.cwd}") from exc
    except LaunchError as exc:
        log_error(env, exc)
        emit(
            {
                "event": "status",
                "state": "failed",
                "mode": "auto" if args.account == AUTO else "pinned",
                "account": "",
                "model": args.model,
                "thought_level": args.thought_level,
                "permission_mode": args.mode,
                "session_id": args.load or args.resume,
                "message": str(exc),
                "connection_problem": None,
            }
        )
        return _EXIT_NOT_STARTED

    env.launch_log_dir.mkdir(parents=True, exist_ok=True)
    _prune_logs(env.launch_log_dir)
    log_name = f"acp-{os.getpid()}-{int(time.time())}.log"
    supervisor = AcpSupervisor(
        agy_bin=env.agy_bin,
        store=env.store,
        pool=lambda: load_rotation_pool(env.accounts_file, env.manual_only_file).accounts,
        all_accounts=lambda: load_accounts(env.accounts_file),
        pick=pick_account,
        catalog=lambda: ModelCatalog.load(env.models_cache),
        journal=Journal(env.journal_file, _notify),
        events_dir=env.events_dir,
        log_file=env.launch_log_dir / log_name,
        cwd=cwd.resolve(),
        initial_account=email,
        pinned=args.account != AUTO,
        initial_model=args.model,
        initial_mode=args.mode,
        initial_thought_level=args.thought_level,
        resume_id=args.resume,
        load_id=args.load,
        emit=emit,
        app_login=AppLoginSync(env.app_keychain, env.store.backup_raw),
    )
    return supervisor.run()
