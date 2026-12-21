"""agy's status line, routed through a helper that hands each payload to the supervisor.

agy runs the status line command with the session's state as JSON on stdin (account, plan,
quota). The helper keeps the newest payload in a file and then runs one more command on the same
input, whose output agy shows: the user's own status line command if there is one, so what the
user set up is never replaced, and otherwise the HUD (`hud.py`), below agy's built-in line.

The same program words the terminal title, which agy takes from a command of its own (`title`);
a title command of the user's is never replaced either.

[INPUT]
- agylib.argv::has_flag (POS: 命令行参数判定)
- agylib.hud (POS: 会话 HUD) 只取它的源文件落盘、标题参数与额度指示器名
- agylib.display_switch::is_enabled (POS: 会话显示开关)
- agylib.paths::HUD_BIN, HUD_FILE, TITLE_FILE (POS: 文件路径常量)
- agylib.settings_flag::lists_settings_flag (POS: agy 能力探测)
- agylib.state_file::read_object (POS: 共享状态文件)
[OUTPUT]
- HELPER_SCRIPT / install_helper: 助手脚本及其落盘
- install_hud: HUD 程序的落盘
- status_line_settings: 监管会话一次 agy 运行的 `--settings` 里状态栏的那一项（调用方自己显示
  额度时，HUD 不再重复）
- title_settings: 同一次运行的 `--settings` 里终端标题的那一项
- display_args: 无人监管的交互会话带上 HUD 与终端标题的启动参数
[POS] 状态栏接管。让 agy 的状态栏命令先经由助手留存载荷，再把载荷交给用户自己的状态栏命令；
      用户没有自己的状态栏时，由 HUD 补在 agy 自带状态栏下方；用户没有自己的标题命令时，由同一个
      程序给终端标签页写上会话在做什么。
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
from agylib.display_switch import is_enabled
from agylib.paths import HUD_BIN, HUD_FILE, TITLE_FILE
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
    own_title: bool  # they have a title command setting, switched on or not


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
    own_title = isinstance(settings.get("title"), dict)
    return _UserSettings(
        usable, switched_off, tuple(i for i in _INDICATORS if i in shown), own_title
    )


def _program_command(script: Path, *args: str) -> str:
    """The command that runs the HUD program with `args`.

    `exec` leaves no shell behind it: the command runs on every status update.
    """
    return shlex.join(["exec", sys.executable or "python3", "-I", "-S", str(script), *args])


def _hud_command(script: Path, indicators: Sequence[str]) -> str:
    """The command that runs the HUD, told which indicators are shown elsewhere."""
    return _program_command(script, *([",".join(indicators)] if indicators else []))


def _shown_elsewhere(user: _UserSettings, quota_shown: bool) -> tuple[str, ...]:
    """The indicators the HUD leaves out: agy's own, and the quota when the caller shows it."""
    return tuple(
        name
        for name in _INDICATORS
        if name in user.indicators or (quota_shown and name in hud.QUOTA_INDICATORS)
    )


def status_line_settings(
    helper: Path,
    live_file: Path,
    user_settings: Path | None,
    hud_script: Path | None = None,
    *,
    quota_shown: bool = False,
) -> dict[str, object]:
    """The `--settings` entry that puts `helper` in front of the user's status line.

    With a status line of the user's, the helper shows its output with the user's own padding and
    stacking. Without one it shows the HUD (`hud_script`, when given) below agy's built-in line,
    or nothing; a user who switched the status line off gets nothing. The HUD leaves the quota
    out when `quota_shown`: the caller shows it itself.
    """
    command = f"{shlex.quote(str(helper))} {shlex.quote(str(live_file))}"
    line: dict[str, object] = {"type": "command", "stack_with_default": True}
    user = _read_user_settings(user_settings)
    if user.line is not None:
        command += f" {shlex.quote(str(user.line['command']))}"
        line = {"type": "command", **{k: user.line[k] for k in _KEPT_OPTIONS if k in user.line}}
    elif hud_script is not None and not user.switched_off:
        hud_command = _hud_command(hud_script, _shown_elsewhere(user, quota_shown))
        command += f" {shlex.quote(hud_command)}"
    line["command"] = command
    return {"statusLine": line}


def _title_entry(script: Path) -> dict[str, object]:
    command = _program_command(script, hud.TAB_FLAG)
    return {"title": {"type": "command", "command": command, "enabled": True}}


def title_settings(user_settings: Path | None, script: Path | None) -> dict[str, object]:
    """The `--settings` entry that makes the terminal title say what the session does.

    Empty without a program (`script`) to word it, and when the user has a title command of their
    own, even a switched-off one: that setting stays in charge.
    """
    if script is None or _read_user_settings(user_settings).own_title:
        return {}
    return _title_entry(script)


def display_args(
    agy_bin: Path,
    args: Sequence[str],
    user_settings: Path | None,
    *,
    hud_bin: Path = HUD_BIN,
    hud_file: Path = HUD_FILE,
    title_file: Path = TITLE_FILE,
) -> list[str]:
    """`args` for a session nobody supervises, with the HUD as its status line and a title command.

    No helper is involved: nothing here keeps payloads. Each part is left out when the user
    switched it off in `hud_file` or `title_file`, or has a setting of their own that it would
    replace: a status line (or switched it off), a title command. The arguments stay as they are
    when the user chose `--settings`, when this agy offers no `--settings`, when the program
    cannot be put in place, and on Windows, where agy runs status lines through `cmd`: the
    session is plain agy then.
    """
    if sys.platform == "win32" or has_flag(args, "settings"):
        return list(args)
    user = _read_user_settings(user_settings)
    settings: dict[str, object] = {}
    if user.line is None and not user.switched_off and is_enabled(hud_file):
        command = _hud_command(hud_bin, user.indicators)
        settings["statusLine"] = {"type": "command", "stack_with_default": True, "command": command}
    if not user.own_title and is_enabled(title_file):
        settings.update(_title_entry(hud_bin))
    if not settings or not lists_settings_flag(agy_bin):
        return list(args)
    try:
        install_hud(hud_bin)
    except OSError:
        return list(args)
    return ["--settings", json.dumps(settings), *args]
