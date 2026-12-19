"""agy-core: the command line the desktop app drives everything through.

Short commands print one JSON object when they finish (`{"error": ...}` and exit status 1 on
failure). Long tasks (`refresh`, `add-account`, `app-auto`) print one `{"event": ...}` JSON object
per line. `launch` is different: it becomes the terminal session itself.

[INPUT]
- agylib.account_weights (POS: 账号权重)
- agylib.accounts::load_accounts (POS: 账号与槽位仓库)
- agylib.add_account::AccountAdder, AddAccountCancelledError, AddAccountError (POS:
  添加账号流程)
- agylib.agy_release::auto_update_enabled, installed_version, latest_version (POS: agy 的版本信息)
- agylib.cli_app::app_auto_group, app_email, set_app_auto_group, switch_app, watch_app
  (POS: agy-core 的桌面应用命令)
- agylib.cli_env::Environment, Handler, emit, log_error (POS: agy-core 命令的共用底座)
- agylib.cli_display::set_hud, set_title (POS: agy-core 的显示命令)
- agylib.cli_proxy::ACTIONS, run_proxy (POS: agy-core 的代理命令)
- agylib.cli_sessions::launch (POS: agy-core 的会话命令)
- agylib.conversation_meta::SummaryReader, latest_conversation_model (POS: 对话元数据)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.guard (POS: 未监管会话提示)
- agylib.hooks (POS: agy 钩子配置)
- agylib.inventory (POS: 账号清单快照)
- agylib.probe_home::ProbeHome (POS: 探测专用配置目录)
- agylib.refresh::Progress, refresh_stale (POS: 额度与清单刷新)
- agylib.roster (POS: 账号名单编辑)
- agylib.rotation_groups (POS: 轮换分组)
- agylib.termination::exit_on_termination (POS: 终止信号处理)
[OUTPUT]
- main: agy-core 命令行入口
[POS] agy-core 命令行。桌面应用驱动一切所用的命令行：短命令输出一个 JSON，长任务以 NDJSON
      事件流驱动桌面端，`launch` 直接成为终端会话。
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

from agylib import account_weights, guard, hooks, inventory, roster, rotation_groups
from agylib.accounts import load_accounts
from agylib.add_account import (
    AccountAdder,
    AddAccountCancelledError,
    AddAccountError,
)
from agylib.agy_release import Version, auto_update_enabled, installed_version, latest_version
from agylib.cli_app import (
    app_auto_group,
    app_email,
    set_app_auto_group,
    switch_app,
    watch_app,
)
from agylib.cli_display import set_hud, set_title
from agylib.cli_env import Environment, Handler, emit, log_error
from agylib.cli_proxy import ACTIONS as PROXY_ACTIONS
from agylib.cli_proxy import run_proxy
from agylib.cli_sessions import launch
from agylib.conversation_meta import SummaryReader, latest_conversation_model
from agylib.errors import UserFacingError
from agylib.probe_home import ProbeHome
from agylib.refresh import Progress, refresh_stale
from agylib.termination import exit_on_termination

_EXIT_CANCELLED = 130


def _health(_args: argparse.Namespace, env: Environment) -> int:
    emit(
        {
            "agy_installed": env.agy_bin.is_file(),
            # The app names this path when agy is missing, so a wrong home reads at a glance.
            "agy_path": str(env.agy_bin),
            "hook_problem": hooks.problem(env.hooks_file, env.hook_bin, env.skills_dir),
        }
    )
    return 0


def _agy_version(_args: argparse.Namespace, env: Environment) -> int:
    # Both lookups wait on subprocesses, so they run side by side; either one failing
    # to answer is reported as unknown (null), never as a wrong version.
    present = env.agy_bin.is_file()
    installed_found: Version | None = None
    latest_found: Version | None = None
    if present:
        with ThreadPoolExecutor(max_workers=2) as pool:
            installed_future = pool.submit(installed_version, env.agy_bin)
            latest_future = pool.submit(latest_version)
            # A lookup that blows up is unknown, and must not take the other's answer with it.
            try:
                installed_found = installed_future.result()
            except Exception:
                installed_found = None
            try:
                latest_found = latest_future.result()
            except Exception:
                latest_found = None
    update_available = (
        latest_found > installed_found
        if installed_found is not None and latest_found is not None
        else None
    )
    emit(
        {
            "agy_installed": present,
            "installed_version": str(installed_found) if installed_found is not None else None,
            "latest_version": str(latest_found) if latest_found is not None else None,
            "auto_update_enabled": auto_update_enabled(),
            "update_available": update_available,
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
        env.hooks_file, hook_bin=env.hook_bin, marker_path=marker_path, skills_dir=env.skills_dir
    )
    emit({"changed": changed})
    return 0


def _guard(_args: argparse.Namespace, _env: Environment) -> int:
    return guard.run()


def _accounts(_args: argparse.Namespace, env: Environment) -> int:
    emit(
        inventory.snapshot(
            env.store,
            time.time(),
            env.accounts_file,
            env.rotation_groups_file,
            env.cache_path,
            env.models_cache,
            app_email(env),
            app_auto_group(env),
            env.account_weights_file,
        )
    )
    return 0


def _conversations(args: argparse.Namespace, env: Environment) -> int:
    items = SummaryReader(env.cli_data_dir).recent(limit=args.limit)
    emit({"conversations": [item.to_json() for item in items]})
    return 0


def _conversation_model(args: argparse.Namespace, env: Environment) -> int:
    emit({"model": latest_conversation_model(env.cli_data_dir, args.conversation_id)})
    return 0


def _group(args: argparse.Namespace, env: Environment) -> int:
    if args.email not in load_accounts(env.accounts_file):
        emit({"error": f"账号 {args.email} 不在账号列表中"})
        return 1
    # The name comes back as stored: it may be spelled as an existing group is.
    group = rotation_groups.assign(
        args.email, args.name, env.accounts_file, env.rotation_groups_file
    )
    emit({"group": group})
    return 0


def _weight(args: argparse.Namespace, env: Environment) -> int:
    if args.email not in load_accounts(env.accounts_file):
        emit({"error": f"账号 {args.email} 不在账号列表中"})
        return 1
    if args.weight is not None:
        account_weights.set_weight(args.email, args.weight, env.account_weights_file)
    weights = account_weights.load_weights(env.account_weights_file)
    emit({"weight": weights.get(args.email, account_weights.DEFAULT_WEIGHT)})
    return 0


def _remove(args: argparse.Namespace, env: Environment) -> int:
    # The stored login goes before the lists: if the keychain refuses, the account stays listed
    # (visible and removable again) instead of leaving a login that no list points to.
    env.store.delete_backup(args.email)
    # The private agy dir keeps a copy of the login: it goes with the account.
    ProbeHome(args.email, env.probe_homes).discard()
    roster.remove_account(
        args.email, env.accounts_file, env.rotation_groups_file, env.account_weights_file
    )
    emit({"ok": True})
    return 0


def _refresh(args: argparse.Namespace, env: Environment) -> int:
    all_accounts = load_accounts(env.accounts_file)
    target_email = (getattr(args, "email", "") or "").strip()
    if target_email and target_email not in all_accounts:
        emit({"error": f"账号 {target_email} 不在账号列表中"})
        return 1
    targets = [target_email] if target_email else all_accounts

    def progress(step: Progress) -> None:
        emit(
            {
                "event": "progress",
                "position": step.position,
                "total": step.total,
                "email": step.email,
            }
        )

    # A terminated refresh must stop its agy processes instead of leaving them to run on.
    with exit_on_termination():
        refresh_stale(
            env.store,
            targets,
            retain_accounts=all_accounts,
            force=args.force,
            on_progress=progress,
            cache_path=env.cache_path,
            catalog_path=env.models_cache,
            home_root=env.probe_homes,
        )
    emit({"event": "done"})
    return 0


def _add_account(_args: argparse.Namespace, env: Environment) -> int:
    adder = AccountAdder(
        env.store,
        emit,
        sys.stdin.fileno(),
        agy_bin=env.agy_bin,
        accounts_file=env.accounts_file,
    )
    try:
        added = adder.run()
    except AddAccountCancelledError:
        emit({"event": "cancelled"})
        return _EXIT_CANCELLED
    except AddAccountError as exc:
        log_error(env, exc)
        emit({"event": "error", "message": str(exc)})
        return 1
    emit(
        {
            "event": "added",
            "email": added.email,
            "is_new": added.is_new,
            "auth_method": added.auth_method,
        }
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agy-core", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("health").set_defaults(run=_health)
    version_parser = commands.add_parser(
        "agy-version", help="the installed agy version and the newest one"
    )
    version_parser.set_defaults(run=_agy_version)
    commands.add_parser("install-hook").set_defaults(run=_install_hook)
    commands.add_parser("guard").set_defaults(run=_guard)
    commands.add_parser("accounts").set_defaults(run=_accounts)
    conversations = commands.add_parser("conversations")
    conversations.add_argument("--limit", type=int, default=20)
    conversations.set_defaults(run=_conversations)
    conversation_model = commands.add_parser("conversation-model")
    conversation_model.add_argument("conversation_id")
    conversation_model.set_defaults(run=_conversation_model)
    commands.add_parser("add-account").set_defaults(run=_add_account)

    refresh = commands.add_parser("refresh")
    refresh.add_argument("--force", action="store_true")
    refresh.add_argument("--email", default="", help="refresh only this account")
    refresh.set_defaults(run=_refresh)

    group = commands.add_parser("group", help="put an account in a rotation group")
    group.add_argument("email")
    # `--name=<group>` keeps a name that starts with a dash from being read as an option.
    group.add_argument(
        "--name", default="", help="the group; none takes the account out of rotation"
    )
    group.set_defaults(run=_group)

    weight = commands.add_parser(
        "weight", help="show or set how strongly automatic switching prefers an account"
    )
    weight.add_argument("email")
    weight.add_argument(
        "weight",
        nargs="?",
        type=int,
        help=f"{account_weights.MIN_WEIGHT} to {account_weights.MAX_WEIGHT}, "
        f"{account_weights.DEFAULT_WEIGHT} by default; omitted: only report",
    )
    weight.set_defaults(run=_weight)

    remove = commands.add_parser("remove")
    remove.add_argument("email")
    remove.set_defaults(run=_remove)

    switch = commands.add_parser("app-switch")
    switch.add_argument("email")
    switch.add_argument(
        "--quit-running",
        action="store_true",
        help="the user agreed to quit and reopen the Antigravity app if it is running",
    )
    switch.set_defaults(run=switch_app)

    app_auto = commands.add_parser(
        "app-auto-group", help="choose the rotation group the Antigravity app switches within"
    )
    # `--name=<group>` keeps a name that starts with a dash from being read as an option.
    app_auto.add_argument("--name", default="", help="the group; none turns the switching off")
    app_auto.set_defaults(run=set_app_auto_group)

    commands.add_parser(
        "app-auto", help="switch the Antigravity app by itself while it runs, until stopped"
    ).set_defaults(run=watch_app)

    hud = commands.add_parser("hud", help="show or change the HUD below agy's status line")
    hud.add_argument("mode", nargs="?", choices=("on", "off"), help="omitted: only report")
    hud.set_defaults(run=set_hud)

    title = commands.add_parser("title", help="show or change the terminal title of sessions")
    title.add_argument("mode", nargs="?", choices=("on", "off"), help="omitted: only report")
    title.set_defaults(run=set_title)

    proxy_parser = commands.add_parser(
        "proxy", help="show or change the proxy agy goes through (no TUN mode needed)"
    )
    proxy_parser.add_argument("action", nargs="?", choices=PROXY_ACTIONS, default="status")
    proxy_parser.add_argument(
        "values",
        nargs="*",
        help="manual: the proxy address; bypass: the hosts that skip the proxy ('' for none)",
    )
    proxy_parser.set_defaults(run=run_proxy)

    launch_parser = commands.add_parser("launch")
    launch_parser.add_argument(
        "--account", required=True, help="an e-mail, or 'auto:<group>' to rotate within a group"
    )
    launch_parser.add_argument("--status-file", required=True)
    launch_parser.add_argument("--model", default="")
    launch_parser.add_argument("--cwd", default=".")
    launch_parser.add_argument("--resume", default="", help="conversation id to reopen")
    launch_parser.set_defaults(run=launch)
    return parser


def main(argv: Sequence[str], env: Environment | None = None) -> int:
    args = _parser().parse_args(argv)
    handler: Handler = args.run
    env = env or Environment()
    try:
        return handler(args, env)
    except UserFacingError as exc:
        log_error(env, exc)
        emit({"error": str(exc)})
        return 1
