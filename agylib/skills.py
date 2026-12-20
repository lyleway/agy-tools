"""The skills that make agy-auto's session commands typeable.

agy turns away a command it has no name for ("Unknown command") before any hook sees it, so a bare
`/swap` reaches the PreInvocation hook only once a skill of that name exists. These skills are the
commands' entries in agy's menu and nothing more: the hook answers the command itself, and the
model reads a skill's text only when the hook did not run. A skill's command is the `name` of its
front matter, whatever its folder is called, so the folders carry our name and a skill of the
user's with the same command never sits on our file (agy shows one entry for both). The hook
answers that command all the same: the user's skill does not run while ours is installed.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- SKILLS: 登记的技能
- install / uninstall: 装上或移除 agy-auto 登记的技能，不碰不属于 agy-auto 的文件
- problem: 会话命令暂时用不了的原因，一切就绪则返回 None
- SkillsError: 技能目录写不进去、删不掉时的面向用户错误
[POS] 会话命令的技能登记。让 /swap 这类不带参数的命令能在 agy 里输入出来，并随钩子一同装卸、检查。
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from agylib.errors import UserFacingError

_FILE = "SKILL.md"
# Tells a skill agy-auto wrote from one the user wrote under the same name.
_MARKER = "<!-- agy-auto: managed skill -->"
# What the model reads when the hook did not answer. agy sends every skill's description with
# each request, so descriptions stay short.
_FALLBACK = (
    "这是 agy管家 的会话命令，钩子会直接回答，不需要模型。\n"
    "你读到这段话，说明钩子这次没有运行。只对用户说一句：“agy管家 的会话命令没有生效，"
    "请在终端运行 agy-auto --install-hook 后再试。”不要调用任何工具，也不要编造账号信息。\n"
)


@dataclass(frozen=True)
class Skill:
    # The command typed in agy.
    name: str
    folder: str
    description: str


SKILLS = (
    Skill("swap", "agy-auto-swap", "agy管家：查看账号额度，换号续聊"),
    Skill("doctor", "agy-auto-doctor", "agy管家：检查换号是否正常"),
    Skill("stats", "agy-auto-stats", "agy管家：用量统计"),
    Skill("agy-auto", "agy-auto", "agy管家：命令一览"),
)


class SkillsError(UserFacingError):
    """agy's skills folder cannot be changed."""


class _State(Enum):
    CURRENT = auto()
    # Ours, but written by another version.
    STALE = auto()
    MISSING = auto()
    # Not ours, or not readable at all: never overwritten.
    TAKEN = auto()


def _path(skills_dir: Path, skill: Skill) -> Path:
    return skills_dir / skill.folder / _FILE


def _render(skill: Skill) -> str:
    description = json.dumps(skill.description, ensure_ascii=False)
    return f"---\nname: {skill.name}\ndescription: {description}\n---\n{_MARKER}\n\n{_FALLBACK}"


def _state(path: Path, skill: Skill) -> _State:
    try:
        text = path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return _State.MISSING
    except (OSError, UnicodeDecodeError):
        return _State.TAKEN
    if _MARKER not in text:
        return _State.TAKEN
    return _State.CURRENT if text == _render(skill) else _State.STALE


def _is_ours(path: Path) -> bool:
    try:
        return _MARKER in path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def _managed(skills_dir: Path) -> list[Path]:
    """Every skill file of ours in the folder, whatever its name."""
    if not skills_dir.is_dir():
        return []
    return [path for path in sorted(skills_dir.glob(f"*/{_FILE}")) if _is_ours(path)]


def _write(path: Path, text: str) -> None:
    """Atomic replace, so agy never reads half a skill."""
    staged = path.with_name(f"{_FILE}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(text, encoding="utf-8")
        staged.replace(path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            staged.unlink()
        raise SkillsError(
            "写不进 agy 的技能目录，会话里的 /swap 等命令暂时用不了", f"{path}: {exc}"
        ) from exc


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except OSError as exc:
        raise SkillsError(
            "agy 的技能目录里有文件删不掉，请手动删除后再试", f"{path}: {exc}"
        ) from exc
    # Stays when the user keeps something else beside the skill.
    with contextlib.suppress(OSError):
        path.parent.rmdir()


def install(skills_dir: Path) -> bool:
    """Write the skills, replacing what an older version wrote; True if anything changed."""
    changed = False
    for skill in SKILLS:
        path = _path(skills_dir, skill)
        if _state(path, skill) in (_State.MISSING, _State.STALE):
            _write(path, _render(skill))
            changed = True
    current = {_path(skills_dir, skill) for skill in SKILLS}
    for path in _managed(skills_dir):
        if path not in current:
            _remove(path)
            changed = True
    return changed


def uninstall(skills_dir: Path) -> bool:
    """Remove every skill agy-auto wrote and none of the user's; True if anything was removed."""
    paths = _managed(skills_dir)
    for path in paths:
        _remove(path)
    with contextlib.suppress(OSError):
        skills_dir.rmdir()
    return bool(paths)


def problem(skills_dir: Path) -> str | None:
    """Why the session commands cannot be typed right now; None when every skill is in place."""
    states = {skill: _state(_path(skills_dir, skill), skill) for skill in SKILLS}
    taken = [skill.folder for skill, state in states.items() if state is _State.TAKEN]
    if taken:
        return (
            f"agy 技能目录里的 {'、'.join(taken)} 被别的文件占着，会话里的 /swap 等命令装不上；"
            "把它删掉后运行 agy-auto --install-hook"
        )
    if any(state is not _State.CURRENT for state in states.values()):
        return "会话里的 /swap 等命令还没装好（运行 agy-auto --install-hook）"
    return None
