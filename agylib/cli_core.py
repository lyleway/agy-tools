"""agy-core: the command line the desktop app drives everything through.

Short commands print one JSON object when they finish (`{"error": ...}` and exit status 1 on
failure). Long tasks (`refresh`, `add-account`, `acp-session`) print one `{"event": ...}` JSON
object per line; `acp-session` also reads JSON command objects from stdin to drive `agy acp`.

[INPUT]
- agylib.accounts::AccountStore, load_accounts, load_rotation_pool (POS:
  账号与槽位仓库)
- agylib.acp_supervisor::AcpSupervisor (POS: ACP 会话监管器)
- agylib.add_account::AccountAdder, AddAccountCancelledError, AddAccountError (POS:
  添加账号流程)
- agylib.app_login::AppLoginSync (POS: app 登录同步)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.conversation_meta::SummaryReader (POS: 对话元数据只读查询)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.hooks (POS: agy 钩子配置)
- agylib.inventory (POS: 账号清单快照)
- agylib.journal::desktop_notification, Journal (POS: 切换日志与提醒)
- agylib.launch::AUTO, choose_account, LaunchError (POS: 会话起始账号选择)
- agylib.paths::ACCOUNTS_FILE, AGY_BIN, CLI_DATA_DIR, EVENTS_DIR, HOOK_BIN, HOOKS_FILE,
  JOURNAL_FILE, LAUNCH_LOG_DIR, MANUAL_ONLY_FILE, MODELS_CACHE, QUOTA_CACHE
  (POS: 文件路径常量)
- agylib.refresh::Progress, refresh_stale (POS: 额度与清单刷新)
- agylib.roster (POS: 账号名单编辑)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.usage_cache::UsageCache (POS: 额度缓存)
[OUTPUT]
- main: agy-core 命令行入口
- Environment: 各命令使用的文件与依赖，测试时可替换
[POS] agy-core 命令行。桌面应用驱动一切所用的命令行：短命令输出一个 JSON，长任务与 `acp-session`
      使用 NDJSON 双向事件流驱动桌面端。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agylib import guard, hooks, inventory, roster
from agylib._platform import DefaultKeychain, Keychain
from agylib.accounts import (
    AccountStore,
    load_accounts,
    load_rotation_pool,
)
from agylib.acp_supervisor import AcpSupervisor
from agylib.add_account import (
    AccountAdder,
    AddAccountCancelledError,
    AddAccountError,
)
from agylib.app_login import AppLoginSync
from agylib.catalog import ModelCatalog
from agylib.conversation_meta import SummaryReader
from agylib.errors import UserFacingError
from agylib.journal import Journal, desktop_notification
from agylib.launch import AUTO, LaunchError, choose_account
from agylib.paths import (
    ACCOUNTS_FILE,
    AGY_BIN,
    CLI_DATA_DIR,
    EVENTS_DIR,
    HOOK_BIN,
    HOOKS_FILE,
    JOURNAL_FILE,
    LAUNCH_LOG_DIR,
    MANUAL_ONLY_FILE,
    MODELS_CACHE,
    QUOTA_CACHE,
)
from agylib.refresh import Progress, refresh_stale
from agylib.selection import pick_account
from agylib.usage_cache import UsageCache

_EXIT_CANCELLED = 130
_EXIT_NOT_STARTED = 2
_LOG_KEEP_SECONDS = 3 * 24 * 3600
_NOTIFICATION_TITLE = "Agy 管家"


@dataclass(frozen=True)
class Environment:
    """Everything the commands touch outside their own arguments (injected by tests)."""

    store: AccountStore = field(default_factory=AccountStore)
    # The credential store holding the Antigravity app's login (see `AppLoginSync`).
    app_keychain: Keychain = field(default_factory=DefaultKeychain)
    accounts_file: Path = ACCOUNTS_FILE
    manual_only_file: Path = MANUAL_ONLY_FILE
    cache_path: Path = QUOTA_CACHE
    models_cache: Path = MODELS_CACHE
    agy_bin: Path = AGY_BIN
    events_dir: Path = EVENTS_DIR
    launch_log_dir: Path = LAUNCH_LOG_DIR
    journal_file: Path = JOURNAL_FILE
    hooks_file: Path = HOOKS_FILE
    hook_bin: Path = HOOK_BIN
    cli_data_dir: Path | None = CLI_DATA_DIR


Handler = Callable[[argparse.Namespace, Environment], int]


def _emit(data: Mapping[str, object]) -> None:
    print(json.dumps(data, ensure_ascii=False), flush=True)


def _log(env: Environment, error: UserFacingError) -> None:
    """The app shows only the plain message; the journal keeps the technical cause."""
    Journal(env.journal_file).record(error.for_journal())


def _notify(message: str) -> None:
    desktop_notification(message, title=_NOTIFICATION_TITLE)


def _health(_args: argparse.Namespace, env: Environment) -> int:
    _emit(
        {
            "agy_installed": env.agy_bin.is_file(),
            "hook_problem": hooks.problem(env.hooks_file, env.hook_bin),
        }
    )
    return 0


def _install_hook(_args: argparse.Namespace, env: Environment) -> int:
    marker_path = (
        env.cli_data_dir / "cache" / "antigravity-keyring-unavailable"
        if env.cli_data_dir is not None
        else None
    )
    changed = hooks.install(
        env.hooks_file, hook_bin=env.hook_bin, marker_path=marker_path
    )
    _emit({"changed": changed})
    return 0


def _guard(_args: argparse.Namespace, _env: Environment) -> int:
    return guard.run()


def _accounts(_args: argparse.Namespace, env: Environment) -> int:
    _emit(
        inventory.snapshot(
            env.store,
            time.time(),
            env.accounts_file,
            env.manual_only_file,
            env.cache_path,
            env.models_cache,
        )
    )
    return 0


def _conversations(args: argparse.Namespace, env: Environment) -> int:
    items = SummaryReader(env.cli_data_dir).recent(limit=args.limit)
    _emit({"conversations": [item.to_json() for item in items]})
    return 0


def _rotation(args: argparse.Namespace, env: Environment) -> int:
    if args.email not in load_accounts(env.accounts_file):
        _emit({"error": f"账号 {args.email} 不在账号列表中"})
        return 1
    roster.set_rotation(args.email, args.state == "on", env.manual_only_file)
    _emit({"ok": True})
    return 0


def _remove(args: argparse.Namespace, env: Environment) -> int:
    roster.remove_account(args.email, env.accounts_file, env.manual_only_file)
    env.store.delete_backup(args.email)
    _emit({"ok": True})
    return 0


def _refresh(args: argparse.Namespace, env: Environment) -> int:
    all_accounts = load_accounts(env.accounts_file)
    target_email = (getattr(args, "email", "") or "").strip()
    if target_email and target_email not in all_accounts:
        _emit({"error": f"账号 {target_email} 不在账号列表中"})
        return 1
    targets = [target_email] if target_email else all_accounts

    def progress(step: Progress) -> None:
        _emit(
            {
                "event": "progress",
                "position": step.position,
                "total": step.total,
                "email": step.email,
            }
        )

    refresh_stale(
        env.store,
        targets,
        retain_accounts=all_accounts,
        force=args.force,
        background=True,
        on_progress=progress,
        cache_path=env.cache_path,
        catalog_path=env.models_cache,
    )
    _emit({"event": "done"})
    return 0


def _add_account(_args: argparse.Namespace, env: Environment) -> int:
    adder = AccountAdder(
        env.store,
        _emit,
        sys.stdin.fileno(),
        agy_bin=env.agy_bin,
        accounts_file=env.accounts_file,
    )
    try:
        added = adder.run()
    except AddAccountCancelledError:
        _emit({"event": "cancelled"})
        return _EXIT_CANCELLED
    except AddAccountError as exc:
        _log(env, exc)
        _emit({"event": "error", "message": str(exc)})
        return 1
    _emit(
        {
            "event": "added",
            "email": added.email,
            "is_new": added.is_new,
            "auth_method": added.auth_method,
        }
    )
    return 0


def _prune_logs(directory: Path) -> None:
    cutoff = time.time() - _LOG_KEEP_SECONDS
    for log in directory.glob("*.log"):
        try:
            if log.stat().st_mtime < cutoff:
                log.unlink()
        except OSError:
            continue


def _acp_session(args: argparse.Namespace, env: Environment) -> int:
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
        _log(env, exc)
        _emit(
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
        emit=_emit,
        app_login=AppLoginSync(env.app_keychain, env.store.backup_raw),
    )
    return supervisor.run()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agy-core", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("health").set_defaults(run=_health)
    commands.add_parser("install-hook").set_defaults(run=_install_hook)
    commands.add_parser("guard").set_defaults(run=_guard)
    commands.add_parser("accounts").set_defaults(run=_accounts)
    conversations = commands.add_parser("conversations")
    conversations.add_argument("--limit", type=int, default=20)
    conversations.set_defaults(run=_conversations)
    commands.add_parser("add-account").set_defaults(run=_add_account)

    refresh = commands.add_parser("refresh")
    refresh.add_argument("--force", action="store_true")
    refresh.add_argument("--email", default="", help="refresh only this account")
    refresh.set_defaults(run=_refresh)

    rotation = commands.add_parser("rotation")
    rotation.add_argument("email")
    rotation.add_argument("state", choices=("on", "off"))
    rotation.set_defaults(run=_rotation)

    remove = commands.add_parser("remove")
    remove.add_argument("email")
    remove.set_defaults(run=_remove)

    acp = commands.add_parser("acp-session")
    acp.add_argument("--account", required=True, help="an e-mail, or 'auto' to rotate")
    acp.add_argument("--model", default="")
    acp.add_argument("--mode", default="")
    acp.add_argument("--thought-level", default="")
    acp.add_argument("--cwd", default=".")
    acp.add_argument("--resume", default="", help="conversation id to resume without replay")
    acp.add_argument("--load", default="", help="conversation id to load with history replay")
    acp.set_defaults(run=_acp_session)
    return parser


def main(argv: Sequence[str], env: Environment | None = None) -> int:
    args = _parser().parse_args(argv)
    handler: Handler = args.run
    env = env or Environment()
    try:
        return handler(args, env)
    except UserFacingError as exc:
        _log(env, exc)
        _emit({"error": str(exc)})
        return 1
