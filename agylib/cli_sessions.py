"""agy-core's session command: `launch` runs agy itself inside the desktop app's terminal.

It prints nothing in that terminal and reports the session's state through the status file
instead.

[INPUT]
- agylib.account_weights::load_weights (POS: 账号权重)
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.agy_watch::watch_agy (POS: 会话旁的 agy 守望)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.cli_env::Environment, log_error (POS: agy-core 命令的共用底座)
- agylib.exhaustion::QuotaLedger (POS: 额度报错处置)
- agylib.journal::Journal, desktop_notification (POS: 切换日志与提醒)
- agylib.launch::Anchor, LaunchError, auto_group, choose_account (POS: 会话启动)
- agylib.live_quota::for_session (POS: 会话实时额度)
- agylib.rotation_groups::load_rotation_groups (POS: 轮换分组)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.session_status::SessionStatus (POS: 会话状态文件)
- agylib.supervisor::Supervisor (POS: 会话监管器)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
- agylib.usage_accounts::AccountJournal (POS: 用量账号归属)
[OUTPUT]
- launch: 终端会话命令
[POS] agy-core 的会话命令。选好起始账号与工作目录后交给监管器运行（会话默认以全屏渲染启动 agy，
      额度由 App 侧栏显示、不在 HUD 里重复；同时后台检查新的 agy 构建、提醒 agy 新版本），
      并清理过期的启动日志。
"""

from __future__ import annotations

import argparse
import os
import time
from functools import partial
from pathlib import Path

from agylib.account_weights import load_weights
from agylib.accounts import load_accounts
from agylib.agy_watch import watch_agy
from agylib.catalog import ModelCatalog
from agylib.cli_env import Environment, log_error
from agylib.exhaustion import QuotaLedger
from agylib.journal import Journal, desktop_notification
from agylib.launch import Anchor, LaunchError, auto_group, choose_account
from agylib.live_quota import for_session
from agylib.rotation_groups import load_rotation_groups
from agylib.selection import pick_account
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from agylib.usage_accounts import AccountJournal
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
    pinned = auto_group(args.account) is None
    status = SessionStatus(status_file, "pinned" if pinned else "auto", args.model)
    load_groups = partial(load_rotation_groups, env.accounts_file, env.rotation_groups_file)
    accounts = partial(load_accounts, env.accounts_file)
    try:
        email = choose_account(
            args.account,
            args.model,
            accounts(),
            load_groups(),
            UsageCache.load(env.cache_path).last_known(),
            ModelCatalog.load(env.models_cache),
            load_weights(env.account_weights_file),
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
        groups=load_groups,
        pick=pick_account,
        catalog=lambda: ModelCatalog.load(env.models_cache),
        journal=journal,
        events_dir=env.events_dir,
        anchor=Anchor(email, env.launch_log_dir / f"{status_file.stem}.log"),
        pinned=pinned,
        status=status,
        say=_say_nothing,
        app_data_dir=env.cli_data_dir,
        initial_conversation_id=args.resume,
        live=for_session(
            env.cli_data_dir / "settings.json" if env.cli_data_dir else None,
            accounts,
            env.cache_path,
            live_dir=env.live_dir,
            helper=env.statusline_bin,
            hud_bin=env.hud_bin,
            hud_file=env.hud_file,
            # The app draws its tabs itself: a terminal title would go nowhere.
            title_file=None,
            # The app's terminal hands the mouse to agy, which uses it in full screen mode only.
            full_screen=True,
            # The app's sidebar lists the quota of every account: the HUD need not say it again.
            quota_shown=True,
        ),
        compaction_file=env.compaction_file,
        ledger=QuotaLedger(accounts, env.cache_path),
        usage_accounts=AccountJournal(env.stats.accounts_file),
        cache_path=env.cache_path,
    )
    agy_args = ["--model", args.model] if args.model else []
    if args.resume:
        agy_args.append(f"--conversation={args.resume}")
    with watch_agy(journal, env.agy_bin, env.build_record_file, env.update_notice_file):
        return supervisor.run(agy_args)
