"""Shell start-up files: which file a shell reads, and the marked blocks tools keep in it.

A tool that must change what typing `agy` does keeps one block of lines between two marker
lines in the user's shell start-up file, and touches nothing outside it. Everything here is a
function of text and paths, so what a change would do can be worked out (and shown) before any
file is written.

[INPUT] 无项目内依赖
[OUTPUT]
- Markers / Shell: 块的起止标记、一种 shell 与它的启动文件
- shell_named / current_shell / all_shells: 按名字、按环境变量、列出全部 shell 的启动文件
- has_block / strip_block / put_block: 判断、去掉、写入或替换一个带标记的块
- defines_agy / runs_agy_auto: 块之外是否已有用户自己写的 agy 命令；这条命令是否已经运行 agy-auto
- read_rc / write_rc: 读写启动文件（字节原样保留，经符号链接写到真正的文件）
[POS] shell 启动文件。工具往用户的 shell 配置里放一段带标记的代码时，找到文件、增删这一段，
      不碰其余内容。
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

ShellName = Literal["zsh", "bash", "fish"]

_SHELLS: tuple[ShellName, ...] = ("zsh", "bash", "fish")
# Bytes that are no UTF-8 come back out as they went in.
_ENCODING = "utf-8"
_ERRORS = "surrogateescape"
_SPLIT_DEFINITION = re.compile(r"(?:alias\s+agy=|function\s+agy\b|agy\s*\(\s*\))")
_FISH_DEFINITION = re.compile(r"(?:function\s+agy(?:\s|$)|alias\s+agy(?:=|\s|$)|abbr\s+.*?\bagy\b)")
_POSIX_ALIAS_AGY = re.compile(r"^alias\s+agy=(.+)$")
_FISH_ALIAS_AGY = re.compile(r"^alias\s+(?:-\S+\s+)*agy(?:=|\s+)(.+)$")
_POSIX_FUNCTION_AGY = re.compile(r"^(?:function\s+agy\b|agy\s*\(\s*\))")
_FISH_FUNCTION_AGY = re.compile(r"^function\s+agy(?:\s|$)")
_AGY_AUTO_WORD = re.compile(r"(?<![A-Za-z0-9_-])agy-auto(?![A-Za-z0-9_-])")


@dataclass(frozen=True)
class Markers:
    """The two lines that fence a tool's block."""

    start: str
    end: str


@dataclass(frozen=True)
class Shell:
    name: ShellName
    rc: Path


def _rc_of(name: ShellName, home: Path, env: Mapping[str, str], darwin: bool) -> Path:
    if name == "zsh":
        return Path(env.get("ZDOTDIR") or home) / ".zshrc"
    if name == "fish":
        return home / ".config" / "fish" / "config.fish"
    bashrc, profile = home / ".bashrc", home / ".bash_profile"
    # Terminal windows on macOS start login shells, which read `.bash_profile` only.
    return profile if darwin and not bashrc.exists() and profile.exists() else bashrc


def shell_named(
    name: ShellName, home: Path, env: Mapping[str, str], *, darwin: bool = True
) -> Shell:
    return Shell(name, _rc_of(name, home, env, darwin))


def current_shell(home: Path, env: Mapping[str, str], *, darwin: bool = True) -> Shell:
    """The shell `$SHELL` names (zsh on macOS and bash elsewhere when it names none we know)."""
    login = Path(env.get("SHELL", "").strip()).name.lower()
    known: dict[str, ShellName] = {"zsh": "zsh", "fish": "fish", "bash": "bash", "sh": "bash"}
    fallback: ShellName = "zsh" if darwin else "bash"
    return shell_named(known.get(login, fallback), home, env, darwin=darwin)


def all_shells(home: Path, env: Mapping[str, str], *, darwin: bool = True) -> tuple[Shell, ...]:
    """Every shell file a block could have been put in, each file once.

    Both bash files count whichever one a shell would read now: the block was put in the one
    that was read when it was written.
    """
    found: dict[Path, Shell] = {}
    for name in _SHELLS:
        shell = shell_named(name, home, env, darwin=darwin)
        found.setdefault(shell.rc, shell)
    for profile in (home / ".bashrc", home / ".bash_profile"):
        found.setdefault(profile, Shell("bash", profile))
    return tuple(found.values())


def _span(lines: Sequence[str], markers: Markers) -> tuple[int, int] | None:
    """The first line of the first block and its last line, when both markers are there."""
    for first, line in enumerate(lines):
        if line.strip() != markers.start:
            continue
        for last in range(first + 1, len(lines)):
            if lines[last].strip() == markers.end:
                return first, last
        return None
    return None


def has_block(text: str, markers: Markers) -> bool:
    return _span(text.splitlines(keepends=True), markers) is not None


def strip_block(text: str, markers: Markers) -> str:
    """`text` without any block between `markers`, and without the blank line it leaves behind."""
    lines = text.splitlines(keepends=True)
    while (span := _span(lines, markers)) is not None:
        first, last = span
        del lines[first : last + 1]
        if first < len(lines):
            if first > 0 and not lines[first - 1].strip() and not lines[first].strip():
                del lines[first]
        else:
            # The block ended the file: the blank lines that set it apart go with it.
            while lines and not lines[-1].strip():
                lines.pop()
    return "".join(lines)


def put_block(text: str, markers: Markers, block: str) -> str:
    """`text` with `block` (marker lines included) in place of the one it holds, else at the end."""
    lines = text.splitlines(keepends=True)
    if (span := _span(lines, markers)) is not None:
        first, last = span
        return "".join([*lines[:first], f"{block}\n", *lines[last + 1 :]])
    kept = text.rstrip("\r\n")
    return f"{kept}\n\n{block}\n" if kept else f"{block}\n"


def defines_agy(text: str, shell: ShellName, ignoring: Iterable[Markers] = ()) -> bool:
    """Whether the user wrote an `agy` command of their own: an alias, function or abbreviation.

    The blocks of `ignoring` (the ones a tool is about to replace) are not the user's.
    """
    for markers in ignoring:
        text = strip_block(text, markers)
    pattern = _FISH_DEFINITION if shell == "fish" else _SPLIT_DEFINITION
    return any(
        pattern.match(line)
        for line in (raw.strip() for raw in text.splitlines())
        if line and not line.startswith("#")
    )


def _command_runs_agy_auto(command: str) -> bool:
    """Whether `command` starts with an executable named `agy-auto` (bare name or path)."""
    try:
        words = shlex.split(command, comments=False)
    except ValueError:
        return False
    if not words:
        return False
    if PurePosixPath(words[0]).name == "agy-auto":
        return True
    if len(words) == 1:
        # An alias often quotes the whole command: `alias agy='agy-auto --flag'`.
        try:
            inner = shlex.split(words[0], comments=False)
        except ValueError:
            return False
        return bool(inner) and PurePosixPath(inner[0]).name == "agy-auto"
    return False


def _function_block(lines: Sequence[str], start: int, shell: ShellName) -> list[str]:
    """The definition of `agy` beginning at `start`, including its body."""
    body = [lines[start]]
    if shell == "fish":
        index = start + 1
        while index < len(lines) and lines[index] != "end":
            body.append(lines[index])
            index += 1
        return body
    opened = "{" in lines[start]
    depth = lines[start].count("{") - lines[start].count("}")
    index = start + 1
    if not opened:
        while index < len(lines):
            line = lines[index]
            body.append(line)
            index += 1
            if "{" in line:
                opened = True
                depth += line.count("{") - line.count("}")
                break
    while opened and depth > 0 and index < len(lines):
        line = lines[index]
        body.append(line)
        depth += line.count("{") - line.count("}")
        index += 1
    return body


def runs_agy_auto(text: str, shell: ShellName) -> bool:
    """Whether the `agy` command the user wrote already runs `agy-auto`.

    This recognizes an alias whose command names `agy-auto` (bare or by path) and an `agy`
    function whose body names it. It only looks at `agy`'s own definition, not other commands.
    """
    lines = [raw.strip() for raw in text.splitlines()]
    alias_pattern = _FISH_ALIAS_AGY if shell == "fish" else _POSIX_ALIAS_AGY
    function_pattern = _FISH_FUNCTION_AGY if shell == "fish" else _POSIX_FUNCTION_AGY
    for index, line in enumerate(lines):
        if not line or line.startswith("#"):
            continue
        if (alias := alias_pattern.match(line)) is not None and _command_runs_agy_auto(
            alias.group(1)
        ):
            return True
        if function_pattern.match(line) and _AGY_AUTO_WORD.search(
            "\n".join(_function_block(lines, index, shell))
        ):
            return True
    return False


def read_rc(path: Path) -> str:
    """The text of `path`, "" when there is no such file."""
    try:
        return path.read_text(encoding=_ENCODING, errors=_ERRORS)
    except FileNotFoundError:
        return ""


def write_rc(path: Path, text: str) -> None:
    """Make `path` hold `text`: in one step, with the file's permissions, through a symlink.

    A start-up file is often a link into the user's dotfiles; the link stays and the file it
    points to changes. Raises OSError when it cannot be written.
    """
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        staged.write_text(text, encoding=_ENCODING, errors=_ERRORS)
        if target.exists():
            shutil.copymode(target, staged)
        staged.replace(target)
    except OSError:
        staged.unlink(missing_ok=True)
        raise
