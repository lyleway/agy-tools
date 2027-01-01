"""What every agy-core command shares: the injectable environment and the way it answers.

[INPUT]
- agylib._platform::AntigravityApp, DefaultKeychain, Keychain, antigravity_app (POS: 平台分发入口)
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.hooks (POS: agy 钩子配置)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::ACCOUNT_ALIASES_FILE, ACCOUNT_SUBSCRIPTIONS_FILE, ACCOUNT_WEIGHTS_FILE,
  ACCOUNTS_FILE, AGY_BIN, APP_AUTO_FILE, APP_AUTO_LOCK, APP_DAEMON_DIR, BUILD_RECORD_FILE,
  CLI_DATA_DIR, CLI_SKILLS_DIR, COMPACTION_FILE, EVENTS_DIR, HOOK_BIN, HOOKS_FILE, HUD_BIN,
  HUD_FILE, JOURNAL_FILE, LAUNCH_LOG_DIR, LIVE_DIR, MIGRATIONS_DIR, MODELS_CACHE, PROBE_HOMES_DIR,
  PROXY_FILE, QUOTA_CACHE, ROTATION_GROUPS_FILE, STATUSLINE_BIN, TITLE_FILE, UPDATE_NOTICE_FILE,
  WARMUP_FILE (POS: 文件路径常量)
- agylib.proxy::Detector (POS: 代理设置与注入)
- agylib.proxy_detect::detect (POS: 代理探测)
- agylib.stats_refresh::StatsSettings (POS: 用量账本的刷新)
- agylib.terminal_setup::TerminalEnv (POS: 终端命令)
[OUTPUT]
- Environment: 各命令使用的文件与依赖，测试时可替换
- install_hook / keyring_marker: 把 agy-auto 的钩子与会话命令放到 agy 读取的地方；告诉 agy
  不必去问钥匙串的标记文件
- Handler: 命令处理函数的类型
- emit: 向桌面应用输出一行 JSON
- log_error: 把面向用户错误的技术原因记入日志
[POS] agy-core 命令的共用底座。让命令集与会话命令共享同一份环境与输出约定，互不依赖。
"""

from __future__ import annotations

import argparse
import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from agylib import hooks
from agylib._platform import AntigravityApp, DefaultKeychain, Keychain, antigravity_app
from agylib.accounts import AccountStore
from agylib.errors import UserFacingError
from agylib.journal import Journal
from agylib.paths import (
    ACCOUNT_ALIASES_FILE,
    ACCOUNT_SUBSCRIPTIONS_FILE,
    ACCOUNT_WEIGHTS_FILE,
    ACCOUNTS_FILE,
    AGY_BIN,
    APP_AUTO_FILE,
    APP_AUTO_LOCK,
    APP_DAEMON_DIR,
    BUILD_RECORD_FILE,
    CLI_DATA_DIR,
    CLI_SKILLS_DIR,
    COMPACTION_FILE,
    EVENTS_DIR,
    HOOK_BIN,
    HOOKS_FILE,
    HUD_BIN,
    HUD_FILE,
    JOURNAL_FILE,
    LAUNCH_LOG_DIR,
    LIVE_DIR,
    MIGRATIONS_DIR,
    MODELS_CACHE,
    PROBE_HOMES_DIR,
    PROXY_FILE,
    QUOTA_CACHE,
    ROTATION_GROUPS_FILE,
    STATUSLINE_BIN,
    TITLE_FILE,
    UPDATE_NOTICE_FILE,
    WARMUP_FILE,
)
from agylib.proxy import Detector
from agylib.proxy_detect import detect as detect_proxies
from agylib.stats_refresh import StatsSettings
from agylib.terminal_setup import TerminalEnv


@dataclass(frozen=True)
class Environment:
    """Everything the commands touch outside their own arguments (injected by tests)."""

    store: AccountStore = field(default_factory=AccountStore)
    # The credential store holding the Antigravity app's login (see `AppLogin`).
    app_keychain: Keychain = field(default_factory=DefaultKeychain)
    # The credential store holding the logins another tool (agy-bar) kept out of its own files.
    agy_bar_keychain: Keychain = field(default_factory=DefaultKeychain)
    # The Antigravity desktop app as the system runs it; None where it cannot be controlled.
    antigravity_app: AntigravityApp | None = field(default_factory=antigravity_app)
    # Where the app's language servers announce how to reach them.
    app_daemon_dir: Path = APP_DAEMON_DIR
    accounts_file: Path = ACCOUNTS_FILE
    rotation_groups_file: Path = ROTATION_GROUPS_FILE
    # How strongly each account is preferred when automatic switching chooses between them.
    account_weights_file: Path = ACCOUNT_WEIGHTS_FILE
    # The short names the user gave the accounts.
    account_aliases_file: Path = ACCOUNT_ALIASES_FILE
    # Each account's subscription and payment details kept on this machine.
    account_subscriptions_file: Path = ACCOUNT_SUBSCRIPTIONS_FILE
    # The rotation group the Antigravity app switches between by itself, and the lock that lets
    # only one manager do the switching.
    app_auto_file: Path = APP_AUTO_FILE
    app_auto_lock: Path = APP_AUTO_LOCK
    cache_path: Path = QUOTA_CACHE
    models_cache: Path = MODELS_CACHE
    warmup_file: Path = WARMUP_FILE
    probe_homes: Path = PROBE_HOMES_DIR
    agy_bin: Path = AGY_BIN
    events_dir: Path = EVENTS_DIR
    launch_log_dir: Path = LAUNCH_LOG_DIR
    journal_file: Path = JOURNAL_FILE
    hooks_file: Path = HOOKS_FILE
    hook_bin: Path = HOOK_BIN
    cli_data_dir: Path | None = CLI_DATA_DIR
    # The skills agy offers in every workspace, where the session commands are registered; None
    # leaves them alone.
    skills_dir: Path | None = CLI_SKILLS_DIR
    # Where sessions leave the status payloads that feed the quota cache; None switches it off.
    live_dir: Path | None = LIVE_DIR
    statusline_bin: Path = STATUSLINE_BIN
    # The HUD program sessions show below agy's status line, and whether the user switched it off.
    hud_bin: Path = HUD_BIN
    hud_file: Path = HUD_FILE
    # Whether sessions set the terminal title, which the same program words.
    title_file: Path = TITLE_FILE
    # Which auto-compaction threshold sessions ask agy to use.
    compaction_file: Path = COMPACTION_FILE
    # The proxy setting, and the search for the proxies this machine runs.
    proxy_file: Path = PROXY_FILE
    find_proxies: Detector = detect_proxies
    # The folder the terminal commands go to and the shell file `agy` is wrapped in.
    terminal: TerminalEnv = field(default_factory=TerminalEnv)
    # One folder per migration from another tool, so that each can be undone.
    migrations_dir: Path = MIGRATIONS_DIR
    # Where agy keeps its conversations, and the usage statistics kept from reading them.
    stats: StatsSettings = field(default_factory=StatsSettings)
    # Where the verdict on the installed agy build is kept; None switches the background check off.
    build_record_file: Path | None = BUILD_RECORD_FILE
    # Where the newest agy version the user heard of is kept; None switches the notice off.
    update_notice_file: Path | None = UPDATE_NOTICE_FILE


Handler = Callable[[argparse.Namespace, Environment], int]

# Refresh workers may announce warmup starts from different threads; one JSON object per line
# must not interleave with another event.
_EMIT_LOCK = threading.Lock()


def emit(data: Mapping[str, object]) -> None:
    line = json.dumps(data, ensure_ascii=False)
    with _EMIT_LOCK:
        print(line, flush=True)


def log_error(env: Environment, error: UserFacingError) -> None:
    """The app shows only the plain message; the journal keeps the technical cause."""
    Journal(env.journal_file).record(error.for_journal())


def keyring_marker(env: Environment) -> Path | None:
    """The file that tells agy there is no keychain to ask; None where agy's data folder is not."""
    if env.cli_data_dir is None:
        return None
    return env.cli_data_dir / "cache" / "antigravity-keyring-unavailable"


def install_hook(env: Environment) -> bool:
    """Put agy-auto's hook and its session commands where agy reads them; True when it changed."""
    return hooks.install(
        env.hooks_file,
        hook_bin=env.hook_bin,
        marker_path=keyring_marker(env),
        skills_dir=env.skills_dir,
    )
