"""The commands agy管家 gives a terminal, and `agy` itself going through agy-auto.

Two things make the terminal work like the desktop app does. The commands (`agy-auto`, `agy-core`)
are linked into the folder the hook scripts live in, so a session started by hand finds the
`agy-auto` beside them. And `agy` becomes a small function in the user's shell start-up file that
runs `agy-auto`, and falls back to the real `agy` while the link is missing. The user's own `agy`
alias or function is never replaced.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::AGY_AUTO_BIN, COMMAND_DIR (POS: 文件路径常量)
- agylib.shell_rc::Markers, Shell, all_shells, current_shell, defines_agy, has_block, put_block,
  read_rc, strip_block, write_rc (POS: shell 启动文件)
[OUTPUT]
- COMMANDS / MARKERS: 链接的命令、启动文件里本工具的块标记
- TerminalEnv: 家目录、环境变量、命令的来源与目标文件夹（测试时可替换）
- LinkState / AgyState / TerminalStatus: 命令链接与 agy 函数的状态
- status / install / uninstall: 查看、装上（可顺带取代别的工具留下的块）、移除
- ensure_ready: 装不了（系统不支持、命令文件不在）时抛出 TerminalError，什么也不写
- with_wrapper / plan_rc / RcPlan: 在启动文件文本里放上 agy 函数（用户自己写过 agy 时不放）；
  算出装上之后各启动文件的内容，写入之前就能看到
- TerminalError: 命令装不上、启动文件写不进去等面向用户的错误
[POS] 终端命令。让终端里的 agy 与桌面应用一样经过 agy-auto，并把 agy-auto、agy-core 放到命令行里。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from agylib.errors import UserFacingError
from agylib.paths import AGY_AUTO_BIN, COMMAND_DIR
from agylib.shell_rc import (
    Markers,
    Shell,
    all_shells,
    current_shell,
    defines_agy,
    has_block,
    put_block,
    read_rc,
    runs_agy_auto,
    strip_block,
    write_rc,
)

_UNSUPPORTED = "Windows 上暂不支持这个功能"
COMMANDS = ("agy-auto", "agy-core")
MARKERS = Markers("# >>> agy-tools >>>", "# <<< agy-tools <<<")
# What cannot sit inside the double quotes the function puts the path in.
_UNQUOTABLE = '"$`\\\n'


class TerminalError(UserFacingError):
    """The terminal commands cannot be set up."""


class LinkState(str, Enum):
    LINKED = "linked"
    MISSING = "missing"
    # A link to another copy of the command, such as the one from before the app moved.
    STALE = "stale"
    # Something else is in the way: never replaced.
    BLOCKED = "blocked"


class AgyState(str, Enum):
    # `agy` runs agy-auto through the function this tool wrote.
    WRAPPED = "wrapped"
    PLAIN = "plain"
    # The user's own `agy` alias or function is there, and stays; it does not run agy-auto.
    CUSTOM = "custom"
    # The user's own `agy` alias or function already runs agy-auto; it stays as it is.
    CUSTOM_AUTO = "custom-auto"


@dataclass(frozen=True)
class TerminalEnv:
    home: Path = field(default_factory=Path.home)
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    # Where the commands are (the folder of this installation's `agy-auto`) and where they go.
    source_dir: Path = AGY_AUTO_BIN.parent
    command_dir: Path = COMMAND_DIR
    darwin: bool = sys.platform == "darwin"
    # Links and shell files are for macOS and Linux; Windows has no such thing to set up.
    supported: bool = sys.platform != "win32"


@dataclass(frozen=True)
class TerminalStatus:
    commands: Mapping[str, LinkState]
    agy: AgyState
    shell: Shell
    command_dir: Path
    # Whether the shell finds the commands by name (`agy` itself needs no search path).
    on_path: bool

    def to_json(self) -> dict[str, object]:
        return {
            "commands": {name: state.value for name, state in self.commands.items()},
            "agy": self.agy.value,
            "shell": self.shell.name,
            "rc_file": str(self.shell.rc),
            "command_dir": str(self.command_dir),
            "on_path": self.on_path,
        }


def _spelled(path: Path, home: Path) -> str:
    """`path` as a shell reads it: under the home folder it follows the home folder."""
    prefix, rest = (
        ("$HOME/", path.relative_to(home).as_posix())
        if path.is_relative_to(home)
        else ("", str(path))
    )
    if any(char in rest for char in _UNQUOTABLE):
        raise TerminalError("命令所在的文件夹名字里有特殊符号，没法写进终端配置，请换个位置再试")
    return prefix + rest


def _function(shell: Shell, agy_auto: str) -> tuple[str, ...]:
    if shell.name == "fish":
        return (
            "function agy --wraps agy",
            f'  if test -x "{agy_auto}"',
            f'    "{agy_auto}" $argv',
            "  else",
            "    command agy $argv",
            "  end",
            "end",
        )
    return (
        "agy() {",
        f'  if [ -x "{agy_auto}" ]; then',
        f'    "{agy_auto}" "$@"',
        "  else",
        '    command agy "$@"',
        "  fi",
        "}",
    )


def with_wrapper(text: str, shell: Shell, env: TerminalEnv) -> str | None:
    """`text` with the `agy` function in it; None when the user's own `agy` is defined there."""
    if defines_agy(text, shell.name, ignoring=[MARKERS]):
        return None
    where = _spelled(env.command_dir / "agy-auto", env.home)
    block = "\n".join((MARKERS.start, *_function(shell, where), MARKERS.end))
    return put_block(text, MARKERS, block)


@dataclass(frozen=True)
class RcPlan:
    """What installing makes of the shell files."""

    # The files that change, each with the text it is to hold.
    texts: Mapping[Path, str]
    # The user's own `agy` is in the current shell's file, so no function goes in.
    custom: bool
    # That own command already runs agy-auto; no wrapper is needed for it to work.
    runs_auto: bool = False


def plan_rc(env: TerminalEnv, replacing: Iterable[Markers] = ()) -> RcPlan:
    """The shell files as installing would leave them, worked out without writing any.

    The blocks of `replacing` (another tool's, about to be taken over) come out of every shell
    file they may be in; the function goes into the current shell's file alone.
    """
    blocks = tuple(replacing)
    shell = current_shell(env.home, env.environ, darwin=env.darwin)
    files = [shell.rc]
    if blocks:
        files += [other.rc for other in all_shells(env.home, env.environ, darwin=env.darwin)]
    texts: dict[Path, str] = {}
    custom = runs_auto = False
    for rc in dict.fromkeys(files):
        text = wanted = read_rc(rc)
        # What is left once the other tool's blocks are gone is what the user wrote.
        for markers in blocks:
            wanted = strip_block(wanted, markers)
        if rc == shell.rc:
            wrapped = with_wrapper(wanted, shell, env)
            custom = wrapped is None
            runs_auto = custom and runs_agy_auto(wanted, shell.name)
            wanted = wanted if wrapped is None else wrapped
        if wanted != text:
            texts[rc] = wanted
    return RcPlan(texts, custom, runs_auto)


def _link_state(source: Path, link: Path) -> LinkState:
    if link.is_symlink():
        if link.exists() and link.resolve() == source.resolve():
            return LinkState.LINKED
        return LinkState.STALE if link.readlink().name == link.name else LinkState.BLOCKED
    return LinkState.BLOCKED if link.exists() else LinkState.MISSING


def _link_states(env: TerminalEnv) -> dict[str, LinkState]:
    return {name: _link_state(env.source_dir / name, env.command_dir / name) for name in COMMANDS}


def status(env: TerminalEnv | None = None) -> TerminalStatus:
    env = env or TerminalEnv()
    shell = current_shell(env.home, env.environ, darwin=env.darwin)
    text = read_rc(shell.rc)
    if has_block(text, MARKERS):
        agy = AgyState.WRAPPED
    elif defines_agy(text, shell.name):
        agy = AgyState.CUSTOM_AUTO if runs_agy_auto(text, shell.name) else AgyState.CUSTOM
    else:
        agy = AgyState.PLAIN
    searched = (Path(entry) for entry in env.environ.get("PATH", "").split(os.pathsep) if entry)
    return TerminalStatus(
        _link_states(env), agy, shell, env.command_dir, env.command_dir in set(searched)
    )


def _link(source: Path, link: Path) -> None:
    # The new link is made beside the old one and moved over it, so the name is never missing.
    staged = link.with_name(f".{link.name}.{os.getpid()}.tmp")
    staged.unlink(missing_ok=True)
    try:
        staged.symlink_to(source)
        staged.replace(link)
    finally:
        staged.unlink(missing_ok=True)


def ensure_ready(env: TerminalEnv) -> None:
    """Raise TerminalError when the setup cannot be done here; nothing is written either way."""
    if not env.supported:
        raise TerminalError(_UNSUPPORTED)
    if not all((env.source_dir / name).is_file() for name in COMMANDS):
        raise TerminalError("找不到 agy管家 的命令文件，请重新安装 agy管家 后再试")


def install(env: TerminalEnv | None = None, replacing: Iterable[Markers] = ()) -> TerminalStatus:
    """Link the commands and make `agy` run agy-auto. Raises TerminalError when it cannot.

    The blocks of `replacing` are taken out of the shell files in the same step.
    """
    env = env or TerminalEnv()
    ensure_ready(env)
    # Worked out before anything is written: a path that cannot be spelled stops the whole setup.
    rc = plan_rc(env, replacing)
    try:
        env.command_dir.mkdir(parents=True, exist_ok=True)
        for name, state in _link_states(env).items():
            if state in (LinkState.MISSING, LinkState.STALE):
                _link(env.source_dir / name, env.command_dir / name)
        for path, text in rc.texts.items():
            write_rc(path, text)
    except OSError as exc:
        raise TerminalError("没能写入终端命令，请确认磁盘与目录可以写入后再试", str(exc)) from exc
    return status(env)


def uninstall(env: TerminalEnv | None = None) -> TerminalStatus:
    """Take the function out of every shell file and remove the links that are ours."""
    env = env or TerminalEnv()
    if not env.supported:
        raise TerminalError(_UNSUPPORTED)
    try:
        for shell in all_shells(env.home, env.environ, darwin=env.darwin):
            text = read_rc(shell.rc)
            if has_block(text, MARKERS):
                write_rc(shell.rc, strip_block(text, MARKERS))
        for name, state in _link_states(env).items():
            if state in (LinkState.LINKED, LinkState.STALE):
                (env.command_dir / name).unlink()
    except OSError as exc:
        raise TerminalError("没能移除终端命令，请确认文件可以写入后再试", str(exc)) from exc
    return status(env)
