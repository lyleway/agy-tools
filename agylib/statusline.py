"""agy's status line, routed through a helper that hands each payload to the supervisor.

agy runs the status line command with the session's state as JSON on stdin (account, plan,
quota). The helper keeps the newest payload in a file and then runs one more command on the same
input, whose output agy shows: the user's own status line command if there is one, so what the
user set up is never replaced, and otherwise the HUD (`hud.py`), below agy's built-in line.

[INPUT]
- agylib.argv::has_flag (POS: 命令行参数判定)
- agylib.hud (POS: 会话 HUD) 只取它的源文件落盘
- agylib.hud_setting::is_enabled (POS: HUD 开关)
- agylib.paths::HUD_BIN, HUD_FILE (POS: 文件路径常量)
- agylib.settings_flag::lists_settings_flag (POS: agy 能力探测)
- agylib.state_file::read_object (POS: 共享状态文件)
[OUTPUT]
- HELPER_SCRIPT / install_helper: 助手脚本及其落盘
- install_hud: HUD 程序的落盘
- status_line_settings: 监管会话一次 agy 运行的 `--settings` 里状态栏的那一项
- hud_args: 无人监管的交互会话带上 HUD 的启动参数
[POS] 状态栏接管。让 agy 的状态栏命令先经由助手留存载荷，再把载荷交给用户自己的状态栏命令；
      用户没有自己的状态栏时，由 HUD 补在 agy 自带状态栏下方。
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib import hud
from agylib.argv import has_flag
from agylib.hud_setting import is_enabled
from agylib.paths import HUD_BIN, HUD_FILE
from agylib.settings_flag import lists_settings_flag
from agylib.state_file import read_object

# $1: the file that keeps the newest payload; $2: the command that is to show something, if any.
# The payload names the account and the working directory, so only its owner may read it. It is
# published by rename, so a reader never sees half of it. The command gets exactly the bytes agy
# sent, and its output and exit status are the helper's own, even when it never reads its input.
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
# What agy's own `usageIndicators` setting can switch on.
_INDICATORS = ("context", "quota", "reset")


def _install(path: Path, content: str, mode: int) -> None:
    """Write `path` unless it already holds `content`; a reader never sees half of it."""
    try:
        if path.read_text(encoding="utf-8") == content:
            return
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    staged.write_text(content, encoding="utf-8")
    staged.chmod(mode)
    staged.replace(path)


def install_helper(path: Path) -> None:
    """Write the helper unless it is already current."""
    _install(path, HELPER_SCRIPT, 0o755)


def install_hud(path: Path) -> None:
    """Copy the HUD program to `path` unless it is already current.

    It is copied, not run in place: running sessions keep calling it, and the repository (or the
    app that holds it) may move or be replaced while they do.
    """
    _install(path, Path(hud.__file__).read_text(encoding="utf-8"), 0o644)


@dataclass(frozen=True)
class _UserSettings:
    """What the user's agy `settings.json` says about the status line."""

    line: dict[str, object] | None  # their status line, when it is a command that is switched on
    switched_off: bool  # they switched the status line off on purpose
    indicators: tuple[str, ...]  # the usage indicators agy shows by itself


def _read_user_settings(settings_file: Path | None) -> _UserSettings:
    settings = (read_object(settings_file) if settings_file is not None else None) or {}
    raw = settings.get("statusLine")
    line = raw if isinstance(raw, dict) else None
    switched_off = line is not None and line.get("enabled") is False
    command = line.get("command") if line is not None else None
    usable = (
        line
        if line is not None
        and not switched_off
        and line.get("type", "command") == "command"
        and isinstance(command, str)
        and command.strip()
        else None
    )
    listed = settings.get("usageIndicators")
    shown = listed if isinstance(listed, list) else []
    return _UserSettings(usable, switched_off, tuple(i for i in _INDICATORS if i in shown))


def _hud_command(script: Path, indicators: Sequence[str]) -> str:
    """The command that runs the HUD, told which indicators agy shows itself.

    `exec` leaves no shell behind it: the command runs on every status update.
    """
    argv = ["exec", sys.executable or "python3", "-I", "-S", str(script)]
    if indicators:
        argv.append(",".join(indicators))
    return shlex.join(argv)


def status_line_settings(
    helper: Path, live_file: Path, user_settings: Path | None, hud_script: Path | None = None
) -> dict[str, object]:
    """The `--settings` entry that puts `helper` in front of the user's status line.

    With a status line of the user's, the helper shows its output with the user's own padding and
    stacking. Without one it shows the HUD (`hud_script`, when given) below agy's built-in line,
    or nothing; a user who switched the status line off gets nothing.
    """
    command = f"{shlex.quote(str(helper))} {shlex.quote(str(live_file))}"
    line: dict[str, object] = {"type": "command", "stack_with_default": True}
    user = _read_user_settings(user_settings)
    if user.line is not None:
        command += f" {shlex.quote(str(user.line['command']))}"
        line = {"type": "command", **{k: user.line[k] for k in _KEPT_OPTIONS if k in user.line}}
    elif hud_script is not None and not user.switched_off:
        command += f" {shlex.quote(_hud_command(hud_script, user.indicators))}"
    line["command"] = command
    return {"statusLine": line}


def hud_args(
    agy_bin: Path,
    args: Sequence[str],
    user_settings: Path | None,
    *,
    hud_bin: Path = HUD_BIN,
    hud_file: Path = HUD_FILE,
) -> list[str]:
    """`args` for a session nobody supervises, with the HUD as its status line.

    No helper is involved: nothing here keeps payloads. The arguments stay as they are when the
    user switched the HUD off in `hud_file`, chose `--settings` or has a status line of their own
    (or switched it off), when this agy offers no `--settings`, when the HUD cannot be put in
    place, and on Windows, where agy runs status lines through `cmd`: the session is plain agy then.
    """
    user = _read_user_settings(user_settings)
    if (
        sys.platform == "win32"
        or has_flag(args, "settings")
        or user.line is not None
        or user.switched_off
        or not is_enabled(hud_file)
        or not lists_settings_flag(agy_bin)
    ):
        return list(args)
    try:
        install_hud(hud_bin)
    except OSError:
        return list(args)
    command = _hud_command(hud_bin, user.indicators)
    line = {"type": "command", "stack_with_default": True, "command": command}
    return ["--settings", json.dumps({"statusLine": line}), *args]
