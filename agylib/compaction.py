"""Which auto-compaction threshold sessions started by this tool ask agy to use.

The tool recommends 70% of the model's window: on a 1M model that is about 734K tokens, below the
range where agy's compaction currently loses the prompt cache (issue #2565: compactions above
773,958 tokens hit 0% cache while <=740,493 stayed cached; issue #2028: overrides above 75% are
clamped to 786,432), and late enough to keep long sessions from losing their working context
early. Anyone who prefers agy's own default can switch back. The choice is passed to agy as
`AGY_CLI_AUTO_COMPACT_OVERRIDE` when agy starts; an override the user set in the environment
already always wins.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::COMPACTION_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- CompactionMode / RECOMMENDED_LIMIT / OVERRIDE_ENV: 压缩阈值模式、推荐值与环境变量名
- load_mode / save_mode: 读取或保存当前选择
- with_compaction_env: 为一次 agy 启动构造带默认压缩阈值的环境（已有环境变量优先）
[POS] 上下文压缩设置。记录会话采用推荐 70% 还是跟随 agy 默认；启动 agy 时读取并注入环境变量，
      因此新会话立即生效，已运行会话在下一次 agy 启动（含换号）时生效。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from agylib.errors import UserFacingError
from agylib.paths import COMPACTION_FILE
from agylib.state_file import read_object, replace_object

CompactionMode = Literal["recommended", "default"]
RECOMMENDED_LIMIT = "70%"
OVERRIDE_ENV = "AGY_CLI_AUTO_COMPACT_OVERRIDE"
_KEY = "mode"
_NOT_SAVED = "没能保存设置，请确认磁盘可以写入后再试"


def load_mode(path: Path | None = None) -> CompactionMode:
    """The chosen mode; a missing, unreadable or unknown value means the recommendation."""
    file = COMPACTION_FILE if path is None else path
    return "default" if (read_object(file) or {}).get(_KEY) == "default" else "recommended"


def save_mode(path: Path, mode: CompactionMode) -> None:
    """Remember the user's choice."""
    try:
        replace_object(path, {_KEY: mode})
    except OSError as exc:
        raise UserFacingError(_NOT_SAVED, str(exc)) from exc


def with_compaction_env(
    base: Mapping[str, str],
    path: Path | None = None,
) -> dict[str, str]:
    """`base` plus the recommended override when chosen, leaving any existing override alone."""
    env = dict(base)
    if load_mode(path) == "recommended":
        env.setdefault(OVERRIDE_ENV, RECOMMENDED_LIMIT)
    return env
