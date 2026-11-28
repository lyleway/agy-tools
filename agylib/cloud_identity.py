"""How this tool introduces itself to Google's Cloud Code API.

[INPUT]
- agylib._platform (POS: 平台浏览器拦截、环境变量与进程树清理)
- agylib.paths::AGY_BIN (POS: 文件路径常量)
[OUTPUT]
- user_agent: 已安装 agy 自报的 `User-Agent`，每个 Cloud Code 请求都必须带上它
[POS] 客户端身份。Cloud Code 只服务自报为 Antigravity 命令行的请求：缺少这个 `User-Agent` 时
      `loadCodeAssist` 答 UNSUPPORTED_CLIENT、其余接口一律 403。版本号取自已安装的 `agy`，
      它升级后本工具自动跟随。
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
from functools import cache

from agylib import _platform
from agylib.paths import AGY_BIN

__all__ = ["user_agent"]

# Used only when the installed agy cannot say its own version.
_FALLBACK_VERSION = "1.5.19"
_VERSION = re.compile(r"\d+(?:\.\d+){1,3}")
_VERSION_TIMEOUT_SECONDS = 5.0


def _installed_version() -> str | None:
    """The version `agy --version` prints, or None when agy cannot be asked or answers oddly."""
    try:
        proc = subprocess.run(
            _platform.command_for(AGY_BIN, ["--version"]),
            env=_platform.agy_spawn_env(os.environ),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_VERSION_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = _VERSION.search(proc.stdout) if proc.returncode == 0 else None
    return found.group() if found else None


def _host() -> tuple[str, str]:
    """`os_type` and `arch` spelled the way agy's Go runtime spells them."""
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
    return ("windows" if sys.platform == "win32" else "darwin"), arch


@cache
def user_agent() -> str:
    """The `User-Agent` agy sends, asked once per process because it cannot change meanwhile."""
    os_type, arch = _host()
    version = _installed_version() or _FALLBACK_VERSION
    return (
        f"antigravity/cli/{version} "
        f"(aidev_client; os_type={os_type}; arch={arch}; auth_method=consumer)"
    )
