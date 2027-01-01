"""Filesystem locations shared by every agy tool.

[INPUT]
- agylib._platform::app_paths (POS: 平台分发入口)
[OUTPUT]
- SPARKLE_DIR / ACCOUNTS_FILE / ROTATION_GROUPS_FILE / ACCOUNT_WEIGHTS_FILE /
  ACCOUNT_ALIASES_FILE / ACCOUNT_SUBSCRIPTIONS_FILE / APP_AUTO_FILE / HUD_FILE / TITLE_FILE /
  COMPACTION_FILE / PROXY_FILE / STATS_RATES_FILE / PROBE_HOMES_DIR: 账号名册、轮换分组、账号权重、
  账号别名、账号订阅档案、桌面应用的自动换号分组、会话 HUD 与终端标题的开关、上下文压缩阈值设置、
  代理设置、用户自定的模型价格与各账号私有探测目录的位置
- AGY_BIN / AGY_AUTO_BIN / AGY_CORE_BIN / HOOK_BIN / GUARD_BIN / REAL_GEMINI_DIR /
  CLI_DATA_DIR / COMMAND_DIR / CLI_SKILLS_DIR / CLI_OAUTH_TOKEN_FILE / INSTALLATION_ID_FILE /
  KEYRING_UNAVAILABLE_MARKER / CLI_CONVERSATIONS_DIR / APP_CONVERSATIONS_DIR /
  HOOKS_FILE / APP_DAEMON_DIR: agy 本体、agy-auto 与 agy-core 启动脚本、钩子与守卫程序、agy
  自身数据与全局技能、两处对话库、桌面应用语言服务登记目录的位置
- STATE_DIR / CLI_MIGRATED_FLAG / PROBE_BIN_DIR / LOCK_FILE / APP_AUTO_LOCK / QUOTA_CACHE /
  EVENTS_DIR / LAUNCH_LOG_DIR / MODELS_CACHE / WARMUP_FILE / GUARD_DIR / LIVE_DIR / STATUSLINE_BIN /
  HUD_BIN / JOURNAL_FILE / BUILD_RECORD_FILE / UPDATE_NOTICE_FILE / MIGRATIONS_DIR /
  STATS_LEDGER_FILE / USAGE_ACCOUNTS_FILE / STATS_LOCK_FILE / QUOTA_OBSERVATIONS_FILE:
  运行状态、缓存、日志、迁移记录、用量账本、账号归属记录与额度观察记录的位置
[POS] 文件路径常量。所有 agy 工具共用的文件与目录位置。
"""

from __future__ import annotations

from pathlib import Path

from agylib._platform import app_paths

_PATHS = app_paths()

SPARKLE_DIR = _PATHS.sparkle_dir
ACCOUNTS_FILE = SPARKLE_DIR / "agy-accounts.txt"
# Which rotation group each account is in (`{e-mail: group}`); an account in none is only ever
# used when chosen by hand.
ROTATION_GROUPS_FILE = SPARKLE_DIR / "agy-rotation-groups.json"
# The one rotation group the Antigravity app switches between by itself (`{"group": name}`); kept
# apart from the CLI's own switching, and no group means the app is never switched on its own.
APP_AUTO_FILE = SPARKLE_DIR / "agy-app-auto.json"
# Whether sessions show the HUD below agy's status line (`{"enabled": false}` when switched off).
HUD_FILE = SPARKLE_DIR / "agy-hud.json"
# Whether sessions set the terminal title to what they are doing (`{"enabled": false}` when off).
TITLE_FILE = SPARKLE_DIR / "agy-title.json"
# Which auto-compaction threshold sessions use (`{"mode": "recommended" | "default"}`).
COMPACTION_FILE = SPARKLE_DIR / "agy-compaction.json"
# The proxy agy goes through (`{"mode": "auto" | "manual" | "off", "url": ..., "bypass": [...]}`).
PROXY_FILE = SPARKLE_DIR / "agy-proxy.json"
# The price per million tokens the user gave a model, which wins over the built-in price.
STATS_RATES_FILE = SPARKLE_DIR / "agy-usage-rates.json"
# How strongly each account is preferred by automatic switching (`{e-mail: weight}`); an account
# without an entry has the default weight.
ACCOUNT_WEIGHTS_FILE = SPARKLE_DIR / "agy-account-weights.json"
# The name the user gave an account, to type in place of its e-mail (`{e-mail: alias}`).
ACCOUNT_ALIASES_FILE = SPARKLE_DIR / "agy-account-aliases.json"
# Each account's subscription and payment details the user filled in locally.
ACCOUNT_SUBSCRIPTIONS_FILE = SPARKLE_DIR / "agy-account-subscriptions.json"
# One private gemini dir per account: `agy usage` runs there so no session slot is touched.
PROBE_HOMES_DIR = SPARKLE_DIR / "agy-probe"

AGY_BIN = _PATHS.agy_bin
# The agy-auto of the installation this code belongs to (the repo, or `core/` in the app). The hook
# scripts are copies in ~/.local/bin, where no agy-auto need sit beside them.
AGY_AUTO_BIN = Path(__file__).resolve().parent.parent / "bin" / "agy-auto"
# The agy-core beside it: what a session starts to go on with work that outlasts the session.
AGY_CORE_BIN = AGY_AUTO_BIN.with_name("agy-core")
HOOK_BIN = _PATHS.hook_bin
# Where the terminal commands are linked: beside the hook scripts, so a session started by hand
# finds the agy-auto they look for next to themselves.
COMMAND_DIR = HOOK_BIN.parent
GUARD_BIN = _PATHS.guard_bin
REAL_GEMINI_DIR = _PATHS.real_gemini_dir
CLI_DATA_DIR = REAL_GEMINI_DIR / "antigravity-cli"
# The skills agy offers in every workspace (and as slash commands).
CLI_SKILLS_DIR = CLI_DATA_DIR / "skills"
# Where agy keeps its conversations, one database file each: the terminal agy's and the app's.
CLI_CONVERSATIONS_DIR = CLI_DATA_DIR / "conversations"
APP_CONVERSATIONS_DIR = REAL_GEMINI_DIR / "antigravity/conversations"
CLI_OAUTH_TOKEN_FILE = CLI_DATA_DIR / "antigravity-oauth-token"
INSTALLATION_ID_FILE = CLI_DATA_DIR / "installation_id"
KEYRING_UNAVAILABLE_MARKER = CLI_DATA_DIR / "cache" / "antigravity-keyring-unavailable"
HOOKS_FILE = REAL_GEMINI_DIR / "config/hooks.json"
# Each Antigravity language server leaves a `hub_<port>.json` here that says how to reach it.
APP_DAEMON_DIR = REAL_GEMINI_DIR / "antigravity/daemon"

STATE_DIR = _PATHS.state_dir
CLI_MIGRATED_FLAG = STATE_DIR / "cli-slot-migrated"
PROBE_BIN_DIR = STATE_DIR / "probe-bin"
LOCK_FILE = STATE_DIR / "slot.lock"
# Held while the Antigravity app is being checked for a switch, so two managers never both do it.
APP_AUTO_LOCK = STATE_DIR / "app-auto.lock"
QUOTA_CACHE = STATE_DIR / "quota_cache.json"
EVENTS_DIR = STATE_DIR / "events"
LAUNCH_LOG_DIR = STATE_DIR / "launch-logs"
MODELS_CACHE = STATE_DIR / "models.json"
# Tracks when each account/family last received a warmup request.
WARMUP_FILE = STATE_DIR / "warmup.json"
GUARD_DIR = STATE_DIR / "guard"
# Each supervised session leaves the newest status payload agy gave it here.
LIVE_DIR = STATE_DIR / "live"
STATUSLINE_BIN = STATE_DIR / "bin" / "agy-auto-statusline"
# The program agy runs as the status line command of a session without one of the user's own
# (the HUD), and as its title command (`--title`).
HUD_BIN = STATE_DIR / "bin" / "agy-hud.py"
JOURNAL_FILE = STATE_DIR / "events.log"
# Which agy build the hook self-test judged last, and what it found.
BUILD_RECORD_FILE = STATE_DIR / "build-record.json"
# The newest agy version the user was told about, so each version is announced once.
UPDATE_NOTICE_FILE = STATE_DIR / "update-notice.json"
# One folder per migration from another tool: what it changed, kept so it can be undone.
MIGRATIONS_DIR = STATE_DIR / "migrations"
# What each conversation database said when the usage statistics last read it, and the lock held
# by whoever is reading them.
STATS_LEDGER_FILE = STATE_DIR / "usage-stats.json"
STATS_LOCK_FILE = STATE_DIR / "usage-stats.lock"
# One line per conversation and account period: which account a supervised session ran as.
USAGE_ACCOUNTS_FILE = STATE_DIR / "usage-accounts.jsonl"
# Quota readings over time, paired with attributed usage to calibrate the local estimate.
QUOTA_OBSERVATIONS_FILE = STATE_DIR / "quota-observations.jsonl"
