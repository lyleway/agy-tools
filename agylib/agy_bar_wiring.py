"""What agy-bar put into agy's settings, hooks, skills and the shell, and how to take it out.

agy-bar is wired into `agy` in five places: the status line and the title of agy's settings, a
hook in agy's hooks file, three skills, a command in `~/.local/bin`, and a block in the shell's
start-up file (plus its own runtime folder). Each place is only ever touched where a mark proves
it is agy-bar's; whatever the user put beside it stays. Every edit here is a function of text,
so the result can be shown before any file is written.

[INPUT]
- agylib.agy_bar_files::HOOK_NAME, RUNTIME_MARK, SHELL_MARKERS, SHIM_MARKER, SKILL_MARKER,
  SKILL_NAMES, Layout, parse_object, read_object_file (POS: agy-bar 的文件布局与账号库)
- agylib.shell_rc::all_shells, has_block, read_rc (POS: shell 启动文件)
[OUTPUT]
- Footprint / footprint: agy-bar 现在接在 agy 的哪些地方
- settings_without_bar / hooks_without_bar: agy 的设置文件、钩子文件去掉 agy-bar 之后的内容
- bar_skills / has_bar_shim / shell_files: agy-bar 的技能文件、命令、写过块的启动文件
[POS] agy-bar 接入 agy 的位置。认出 agy-bar 装在哪里，并算出去掉它之后各文件的样子，不碰用户
      自己的内容。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib.agy_bar_files import (
    HOOK_NAME,
    RUNTIME_MARK,
    SHELL_MARKERS,
    SHIM_MARKER,
    SKILL_MARKER,
    SKILL_NAMES,
    Layout,
    parse_object,
    read_object_file,
)
from agylib.shell_rc import all_shells, has_block, read_rc

# agy's status line and title: the entry, the command agy-bar recorded for it when it took the
# entry over, and whether the user had an entry of their own before.
_SETTINGS_ENTRIES = (
    ("statusLine", "installedCommand", "hadStatusLine"),
    ("title", "installedTitleCommand", "hadTitle"),
)


@dataclass(frozen=True)
class Footprint:
    """Where agy-bar is wired in right now."""

    settings: bool
    hook: bool
    skills: tuple[Path, ...]
    shim: bool
    runtime: bool
    shell_files: tuple[Path, ...]

    @property
    def present(self) -> bool:
        return any((self.settings, self.hook, self.skills, self.shim, self.runtime)) or bool(
            self.shell_files
        )


def _json_text(data: Mapping[str, object]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def settings_without_bar(text: str, previous: Mapping[str, object] | None) -> str:
    """agy's settings without agy-bar's status line and title, the user's own put back.

    `previous` is what agy-bar kept of the user's entries when it replaced them. An entry is
    agy-bar's when it runs a script of its runtime (or the very command it recorded); anything
    else stays. `text` comes back unchanged when there is nothing to take out or it is no JSON.
    """
    settings = parse_object(text)
    if settings is None:
        return text
    kept = previous or {}
    changed = False
    for key, installed_key, had_key in _SETTINGS_ENTRIES:
        entry = settings.get(key)
        command = entry.get("command") if isinstance(entry, dict) else None
        if not isinstance(command, str):
            continue
        if RUNTIME_MARK not in command and command != kept.get(installed_key):
            continue
        original = kept.get(key)
        if kept.get(had_key) is True and isinstance(original, dict):
            settings[key] = original
        else:
            del settings[key]
        changed = True
    return _json_text(settings) if changed else text


def _runs_bar(entry: object) -> bool:
    handlers = entry.get("PreInvocation") if isinstance(entry, dict) else None
    commands = (
        handler.get("command")
        for handler in (handlers if isinstance(handlers, list) else ())
        if isinstance(handler, dict)
    )
    return any(
        isinstance(command, str) and ("agy-bar" in command or "tui-hook.mjs" in command)
        for command in commands
    )


def hooks_without_bar(text: str) -> str | None:
    """agy's hooks file without agy-bar's hook; None when nothing else is left in it.

    `text` comes back unchanged when agy-bar has no hook in it or it is no JSON.
    """
    hooks = parse_object(text)
    if hooks is None or not _runs_bar(hooks.get(HOOK_NAME)):
        return text
    del hooks[HOOK_NAME]
    return _json_text(hooks) if hooks else None


def bar_skills(layout: Layout) -> tuple[Path, ...]:
    """The skill files agy-bar wrote (a skill of the user's under the same name is not one)."""
    return tuple(
        path
        for path in map(layout.skill_file, SKILL_NAMES)
        if path.is_file() and SKILL_MARKER in read_rc(path)
    )


def has_bar_shim(layout: Layout) -> bool:
    return layout.shim.is_file() and SHIM_MARKER in read_rc(layout.shim)


def shell_files(layout: Layout, environ: Mapping[str, str], *, darwin: bool) -> tuple[Path, ...]:
    """The shell start-up files that hold agy-bar's block.

    The zsh file of the home folder counts even where `ZDOTDIR` now points elsewhere: agy-bar
    may have written it before that was set.
    """
    candidates = [shell.rc for shell in all_shells(layout.home, environ, darwin=darwin)]
    candidates.append(layout.home / ".zshrc")
    return tuple(
        path for path in dict.fromkeys(candidates) if has_block(read_rc(path), SHELL_MARKERS)
    )


def footprint(layout: Layout, environ: Mapping[str, str], *, darwin: bool) -> Footprint:
    settings = read_rc(layout.settings_file)
    hooks = read_rc(layout.hooks_file)
    previous = read_object_file(layout.previous_settings_file)
    return Footprint(
        settings=(
            settings_without_bar(settings, previous) != settings
            or layout.previous_settings_file.exists()
        ),
        hook=hooks_without_bar(hooks) != hooks,
        skills=bar_skills(layout),
        shim=has_bar_shim(layout),
        runtime=layout.app_dir.is_dir(),
        shell_files=shell_files(layout, environ, darwin=darwin),
    )
