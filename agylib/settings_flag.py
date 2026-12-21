"""Whether an agy offers `--settings`: one that does not refuses to start with it.

[INPUT]
- agylib._platform::command_for (POS: 平台分发入口)
[OUTPUT]
- lists_settings_flag: agy 的帮助里是否列出了 `--settings`
[POS] agy 能力探测。向 agy 问一次 `--help`，看它认不认 `--settings`，认才可以给它带这个参数。
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from agylib import _platform

_HELP_TIMEOUT_SECONDS = 10.0
# A line of `agy --help` that lists the flag: `  --settings   Settings for this session only`.
_SETTINGS_FLAG_LINE = re.compile(r"^\s*(?:-\w,\s*)?--settings\b")


def lists_settings_flag(agy_bin: Path) -> bool:
    """Whether this agy's help lists `--settings`; False too when it cannot be asked."""
    try:
        done = subprocess.run(
            _platform.command_for(agy_bin, ["--help"]),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_HELP_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    lines = (done.stdout + done.stderr).splitlines()
    return any(_SETTINGS_FLAG_LINE.match(line) for line in lines)
