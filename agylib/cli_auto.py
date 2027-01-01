"""agy-auto: run agy and keep the session going when an account runs out of quota.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.accounts::AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.agy_watch::watch_agy (POS: 会话旁的 agy 守望)
- agylib.argv::should_supervise (POS: 命令行参数判定)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.compaction::with_compaction_env (POS: 上下文压缩设置)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.exhaustion::QuotaLedger (POS: 额度报错处置)
- agylib.guard (POS: 未监管会话提示)
- agylib.hooks (POS: agy 钩子配置)
- agylib.inline_hook (POS: 会话内命令的钩子入口)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.live_quota::for_session (POS: 会话实时额度)
- agylib.monitor (POS: 会话监控面板)
- agylib.paths::AGY_AUTO_BIN, AGY_BIN, CLI_DATA_DIR, CLI_SKILLS_DIR, EVENTS_DIR, GUARD_BIN,
  HOOK_BIN, HOOKS_FILE, KEYRING_UNAVAILABLE_MARKER (POS: 文件路径常量)
- agylib.proxy (POS: 代理设置与注入)
- agylib.rotation_groups::Peers, load_rotation_groups (POS: 轮换分组)
- agylib.selection::pick_account (POS: 换号选择)
- agylib.selftest (POS: 钩子契约自检)
- agylib.status (POS: 监管状态查看)
- agylib.statusline::display_args (POS: 状态栏接管)
- agylib.supervisor::Supervisor (POS: 会话监管器)
- agylib.usage_accounts::AccountJournal (POS: 用量账号归属)
[OUTPUT]
- main: agy-auto 命令行入口
[POS] agy-auto 入口。决定是否监管 agy 会话（监管时后台检查新的 agy 构建、提醒 agy 新版本；
      不监管的交互会话也带上 HUD），不监管的会话同样带上代理环境，并处理钩子安装、手动自检与
      状态查看、会话监控等子命令（含钩子调用的 --guard、--inline）。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from typing import NoReturn

from agylib import _platform, guard, hooks, inline_hook, monitor, proxy, selftest, status
from agylib.accounts import AccountStore, load_accounts
from agylib.agy_watch import watch_agy
from agylib.argv import should_supervise
from agylib.catalog import ModelCatalog
from agylib.compaction import with_compaction_env
from agylib.errors import UserFacingError
from agylib.exhaustion import QuotaLedger
from agylib.journal import Journal
from agylib.live_quota import for_session
from agylib.paths import (
    AGY_AUTO_BIN,
    AGY_BIN,
    CLI_DATA_DIR,
    CLI_SKILLS_DIR,
    EVENTS_DIR,
    GUARD_BIN,
    HOOK_BIN,
    HOOKS_FILE,
    KEYRING_UNAVAILABLE_MARKER,
)
from agylib.rotation_groups import Peers, load_rotation_groups
from agylib.selection import pick_account
from agylib.statusline import display_args
from agylib.supervisor import Supervisor
from agylib.usage_accounts import AccountJournal

# Shell convention for a process ended by Ctrl-C (128 + SIGINT).
_EXIT_INTERRUPTED = 130


def _exec_agy(args: Sequence[str], *, interactive: bool = False) -> NoReturn:
    """Become agy itself: used whenever supervision would add nothing.

    The environment says so, so the guard hook does not warn about a session left alone
    on purpose. An `interactive` session still gets the HUD under agy's status line and the title.
    """
    marks = {hooks.PASSTHROUGH_ENV: "1", hooks.AUTO_BIN_ENV: str(AGY_AUTO_BIN)}
    base_env = with_compaction_env(proxy.with_proxy({**os.environ, **marks}))
    env = _platform.agy_spawn_env(base_env)
    argv = display_args(AGY_BIN, args, CLI_DATA_DIR / "settings.json") if interactive else args
    try:
        _platform.exec_or_run(AGY_BIN, argv, env)
    except OSError as exc:
        print(f"agy-auto: 无法启动 {AGY_BIN}: {exc}", file=sys.stderr)
        sys.exit(127)


def _install_hook() -> int:
    try:
        changed = hooks.install(marker_path=KEYRING_UNAVAILABLE_MARKER, skills_dir=CLI_SKILLS_DIR)
    except UserFacingError as exc:
        print(exc.for_journal(), file=sys.stderr)
        return 1
    print(f"已安装 agy 钩子: {HOOKS_FILE}" if changed else f"agy 钩子已是最新: {HOOKS_FILE}")
    for script, effect in ((HOOK_BIN, "自动切换"), (GUARD_BIN, "未监管会话的提示")):
        if not script.is_file():
            print(f"注意: 钩子脚本 {script} 不存在，{effect}暂不会生效", file=sys.stderr)
    return 0


def _uninstall_hook() -> int:
    try:
        changed = hooks.uninstall(marker_path=KEYRING_UNAVAILABLE_MARKER, skills_dir=CLI_SKILLS_DIR)
    except UserFacingError as exc:
        print(exc.for_journal(), file=sys.stderr)
        return 1
    print(f"已移除 agy 钩子: {HOOKS_FILE}" if changed else "没有需要移除的 agy 钩子")
    return 0


def _unsupervised_reason(current: str, peers: Peers) -> str:
    if peers.group is None:
        return f"{current} 没有加入轮换分组，不参与自动轮换，本次不监管"
    return f"{current} 所在的分组「{peers.group}」里没有其它账号，本次不监管"


def _launch(args: Sequence[str]) -> int:
    interactive = should_supervise(args, sys.stdin.isatty() and sys.stdout.isatty())
    if not interactive or not load_rotation_groups().rotates():
        _exec_agy(args, interactive=interactive)
    store = AccountStore()
    journal = Journal()
    supervisor = Supervisor(
        agy_bin=AGY_BIN,
        store=store,
        groups=load_rotation_groups,
        pick=pick_account,
        catalog=ModelCatalog.load,
        journal=journal,
        events_dir=EVENTS_DIR,
        live=for_session(CLI_DATA_DIR / "settings.json", load_accounts),
        ledger=QuotaLedger(load_accounts),
        usage_accounts=AccountJournal(),
    )
    # An account outside every group, or alone in its group, is neither rotated to nor away from:
    # the user chose it, so a session on it is plain agy. The slot is read once other tools have
    # finished switching accounts, as it is for the agy about to start; a transient login must
    # not decide this. An unreadable slot is left to the supervisor.
    try:
        current = supervisor.settled_account()
    except KeyboardInterrupt:
        # Cancelled while waiting for another tool; agy was never started.
        return _EXIT_INTERRUPTED
    peers = load_rotation_groups().peers(current)
    if current and not peers.others:
        print(f"[agy-auto] {_unsupervised_reason(current, peers)}", file=sys.stderr)
        _exec_agy(args, interactive=True)
    if warning := hooks.problem(skills_dir=CLI_SKILLS_DIR):
        print(f"[agy-auto] {warning}", file=sys.stderr)
    with watch_agy(journal, AGY_BIN):
        return supervisor.run(args)


def main(argv: Sequence[str]) -> int:
    command = argv[0] if argv else ""
    if command == "--install-hook":
        return _install_hook()
    if command == "--uninstall-hook":
        return _uninstall_hook()
    if command == "--selftest":
        return selftest.run()
    if command == "--status":
        return status.run()
    if command == "--monitor":
        return monitor.run(argv[1:])
    if command == "--guard":
        return guard.run()
    if command == "--inline":
        return inline_hook.run()
    return _launch(argv)
