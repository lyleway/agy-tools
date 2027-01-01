"""agyq: quota overview of every account (cached) or of the current one.

[INPUT]
- agylib.accounts::AccountError, AccountStore, load_accounts (POS: 账号与槽位仓库)
- agylib.account_probe::usage_of (POS: 单账号探测)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.paths::WARMUP_FILE (POS: 文件路径常量)
- agylib.probe::AgyResult (POS: agy 探测运行)
- agylib.probe_home::ProbeHome (POS: 探测专用配置目录)
- agylib.refresh::Progress, refresh_stale, warmup_pending (POS: 额度与清单刷新)
- agylib.render::render_matrix_view, render_single_view (POS: 终端渲染)
- agylib.terminal (POS: 终端复位)
- agylib.usage_cache::needs_probe, UsageCache (POS: 额度缓存)
[OUTPUT]
- main: agyq 命令行入口
[POS] 额度概览命令。agyq：显示所有账号（缓存）或当前账号的额度，必要时先刷新。
"""

from __future__ import annotations

import atexit
import os
import sys
import time
from collections.abc import Sequence

from agylib import terminal
from agylib.account_probe import usage_of
from agylib.accounts import AccountError, AccountStore, load_accounts
from agylib.catalog import ModelCatalog
from agylib.paths import WARMUP_FILE
from agylib.probe import AgyResult
from agylib.probe_home import ProbeHome
from agylib.refresh import Progress, refresh_stale, warmup_pending
from agylib.render import render_matrix_view, render_single_view
from agylib.usage_cache import UsageCache, needs_probe

_CLEAR_LINE = "\r\033[K"


def _current_user(store: AccountStore) -> str:
    try:
        return store.current_email() or ""
    except AccountError:
        return ""


def _show_progress(progress: Progress) -> None:
    position = f"{progress.position}/{progress.total}"
    tag, verb = (f"重试 {position}", "重新查询") if progress.retry else (position, "查询")
    email = progress.email
    sys.stderr.write(f"{_CLEAR_LINE}\033[36m[{tag}]\033[0m 正在{verb} \033[1m{email}\033[0m...")
    sys.stderr.flush()


def _announce_wait() -> None:
    sys.stderr.write(f"{_CLEAR_LINE}正在等待另一个 agy 工具完成账号操作...")
    sys.stderr.flush()


def _query_current(store: AccountStore, email: str) -> AgyResult:
    """agy's own answer to `usage` for the login the CLI slot holds."""
    try:
        raw = store.slot_raw()
    except AccountError as exc:
        return AgyResult(-1, "", exc.for_journal())
    if raw is None:
        return AgyResult(-1, "", "还没有登录 agy，请先运行 agy 登录")
    return usage_of(ProbeHome(email), raw, on_wait=_announce_wait)


def _render_matrix(
    cache: UsageCache, accounts: Sequence[str], current_user: str, is_tty: bool
) -> None:
    now = time.time()
    render_matrix_view(
        cache.views(accounts, now),
        current_user,
        is_tty,
        cache_age_sec=cache.age_seconds(accounts, now),
    )


def main(argv: Sequence[str]) -> int:
    args = list(argv)
    terminal.sane()
    atexit.register(terminal.sane)

    is_tty = sys.stdout.isatty() or os.environ.get("COLORTERM") is not None
    store = AccountStore()
    current_user = _current_user(store)
    accounts = load_accounts()
    force_refresh = "-f" in args or "--refresh" in args
    single_current = "-c" in args or "--current" in args

    if single_current or len(accounts) <= 1:
        result = _query_current(store, current_user)
        # A failed run prints its error as JSON too; its message is on stderr.
        render_single_view(
            result.stdout if result.code == 0 else result.stderr, is_tty, current_user
        )
        return 0

    requested_at = time.time()
    cache = UsageCache.load()
    # Fully fresh data is shown without touching the keychain slot or its lock, unless an
    # unused weekly window still needs its warmup request.
    stale = (
        force_refresh
        or any(
            needs_probe(cache.get(email), requested_at, requested_at, force=False)
            for email in accounts
        )
        or warmup_pending(
            accounts, cache, ModelCatalog.load(), requested_at, warmup_path=WARMUP_FILE
        )
    )
    if stale:
        try:
            cache = refresh_stale(
                store,
                accounts,
                force=force_refresh,
                requested_at=requested_at,
                warmup_path=WARMUP_FILE,
                on_progress=_show_progress,
                on_wait=_announce_wait,
            )
        except AccountError as exc:
            print(exc.for_journal(), file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\n已取消", file=sys.stderr)
            return 130
        finally:
            sys.stderr.write(_CLEAR_LINE)
            sys.stderr.flush()
            terminal.sane()
    _render_matrix(cache, accounts, current_user, is_tty)
    return 0
