"""agy's status line, routed through a helper that hands each payload to the supervisor.

agy runs the status line command with the session's state as JSON on stdin (account, plan,
quota). The helper keeps the newest payload in a file and then runs the user's own status line
command, if any, on the same input, so what the user sees is unchanged.

[INPUT] 无项目内依赖
[OUTPUT]
- HELPER_SCRIPT / install_helper: 助手脚本及其落盘
- status_line_settings: 一次 agy 运行的 `--settings` 里状态栏的那一项
[POS] 状态栏接管。让 agy 的状态栏命令先经由助手留存载荷，再原样交给用户自己的状态栏命令。
"""

from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

# $1: the file that keeps the newest payload; $2: the user's own command, if any. The payload
# names the account and the working directory, so only its owner may read it. It is published
# by rename, so a reader never sees half of it. The user's command gets exactly the
# bytes agy sent, and its output and exit status are the helper's own, even when it never reads
# its input.
HELPER_SCRIPT = """#!/bin/sh
umask 077
payload=$(cat)
tmp="$1.$$"
if printf '%s' "$payload" > "$tmp" 2>/dev/null; then
  mv -f "$tmp" "$1" 2>/dev/null || rm -f "$tmp"
else
  rm -f "$tmp"
fi
if [ -n "${2:-}" ]; then
  printf '%s' "$payload" 2>/dev/null | sh -c "$2"
fi
"""

_KEPT_OPTIONS = ("padding", "stack_with_default")


def install_helper(path: Path) -> None:
    """Write the helper unless it is already current."""
    try:
        if path.read_text(encoding="utf-8") == HELPER_SCRIPT:
            return
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    staged.write_text(HELPER_SCRIPT, encoding="utf-8")
    staged.chmod(0o755)
    staged.replace(path)


def _user_statusline(settings_file: Path | None) -> dict[str, object] | None:
    """The status line `settings_file` shows, when it is a command that is switched on."""
    if settings_file is None:
        return None
    try:
        settings: object = json.loads(settings_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    line = settings.get("statusLine") if isinstance(settings, dict) else None
    if not isinstance(line, dict) or line.get("enabled") is False:
        return None
    command = line.get("command")
    if line.get("type", "command") != "command" or not isinstance(command, str):
        return None
    return line if command.strip() else None


def status_line_settings(
    helper: Path, live_file: Path, user_settings: Path | None
) -> dict[str, object]:
    """The `--settings` entry that puts `helper` in front of the user's status line.

    Without a status line of the user's the helper shows nothing, below agy's built-in one.
    With one, the helper shows its output with the user's own padding and stacking.
    """
    command = f"{shlex.quote(str(helper))} {shlex.quote(str(live_file))}"
    line: dict[str, object] = {"type": "command", "stack_with_default": True}
    user = _user_statusline(user_settings)
    if user is not None:
        command += f" {shlex.quote(str(user['command']))}"
        line = {"type": "command", **{k: user[k] for k in _KEPT_OPTIONS if k in user}}
    line["command"] = command
    return {"statusLine": line}
