"""`/doctor`: is agy-auto working for the session the user is typing in?

[INPUT]
- agylib.hooks::problem (POS: agy 钩子配置)
- agylib.display_switch::is_enabled (POS: 会话显示开关)
- agylib.inline_actions::Session (POS: 会话内账号命令的执行)
- agylib.inline_accounts::Roster (POS: 会话内看到的账号)
- agylib.inline_view::paint and the colours (POS: 会话内命令的文案与排版)
- agylib.agy_bar_wiring::hooks_without_bar (POS: agy-bar 接入 agy 的位置；只在 /doctor 时才加载)
- agylib.paths::CLI_SKILLS_DIR, HOOK_BIN, HOOKS_FILE, HUD_FILE, TITLE_FILE (POS: 文件路径常量)
- agylib.proxy::environment_proxy (POS: 代理设置)
- agylib.proxy_address::mask (POS: 代理地址)
[OUTPUT]
- Health / collect_health: 本机上与会话无关的几项状态
- report: 检查结果，逐项标出正常、需要留意或有问题
[POS] 会话内的自检。只读本机已有的文件与环境，不联网，几项结果一眼看完。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agylib import display_switch, hooks
from agylib.inline_accounts import Roster
from agylib.inline_actions import Session
from agylib.inline_view import BOLD, DIM, GREEN, RED, YELLOW, paint, resume_hint
from agylib.paths import CLI_SKILLS_DIR, HOOK_BIN, HOOKS_FILE, HUD_FILE, TITLE_FILE
from agylib.proxy import environment_proxy
from agylib.proxy_address import mask

_OK, _NOTE, _WARN, _BAD = (
    paint("✓", GREEN),
    paint("·", DIM),
    paint("!", YELLOW),
    paint("✗", RED),
)


_AGY_BAR = (
    f"{_WARN} agy-bar 还接在 agy 里：它和 agy管家 会同时响应 /swap，状态栏也会重复。"
    "运行 agy-core migrate 可以迁移过来"
)


@dataclass(frozen=True)
class Health:
    # Why automatic switching or the session commands cannot work right now; None when nothing
    # is wrong.
    hook_problem: str | None
    hud_on: bool
    title_on: bool
    # The proxy the session goes through, with the password hidden; empty without one.
    proxy: str
    # agy-bar's hook is still in agy's hooks file: it answers `/swap` too.
    agy_bar: bool = False


def _agy_bar_hook(hooks_file: Path) -> bool:
    # Loaded here: only `/doctor` needs it, and every module a command typed in a session loads
    # costs time (about 3 ms for this one, measured).
    from agylib.agy_bar_wiring import hooks_without_bar

    try:
        text = hooks_file.read_text(encoding="utf-8")
    except OSError:
        return False
    return hooks_without_bar(text) != text


def collect_health(
    environ: Mapping[str, str],
    hud_file: Path = HUD_FILE,
    title_file: Path = TITLE_FILE,
    hooks_file: Path = HOOKS_FILE,
    hook_bin: Path = HOOK_BIN,
    skills_dir: Path | None = CLI_SKILLS_DIR,
) -> Health:
    in_use = environment_proxy(environ)
    return Health(
        hooks.problem(hooks_file, hook_bin, skills_dir),
        display_switch.is_enabled(hud_file),
        display_switch.is_enabled(title_file),
        mask(in_use) if in_use else "",
        _agy_bar_hook(hooks_file),
    )


def _supervision(session: Session, roster: Roster) -> str:
    if session.events_file is None:
        if session.one_shot:
            return f"{_NOTE} 这个会话是一次性运行的，不会换号"
        return (
            f"{_BAD} 这个会话没有受 agy管家 监管：额度用尽时不会自动换号，/swap 也用不了。"
            f"{resume_hint(session.conversation_id)}"
        )
    row = roster.row_of(session.account)
    if row is None or row.group is None:
        return (
            f"{_WARN} 这个会话受 agy管家 监管，但当前账号没有加入轮换分组：额度用尽时不会自动换号"
        )
    return f"{_OK} 这个会话受 agy管家 监管：账号 {session.account}，分组「{row.group}」"


def _accounts(roster: Roster) -> str:
    if not roster.rows:
        return f"{_WARN} 还没有添加账号"
    without = [row.email for row in roster.rows if not row.has_login]
    if without:
        return f"{_WARN} {len(roster.rows)} 个账号，其中没有保存登录的：{'、'.join(without)}"
    return f"{_OK} {len(roster.rows)} 个账号，登录都在"


def _rotation(roster: Roster) -> str:
    if roster.groups.rotates():
        return f"{_OK} 有可以互相换号的分组"
    return f"{_WARN} 没有哪个分组里有两个以上账号，自动换号没有可换的目标"


def _switch(on: bool) -> str:
    return "已开启" if on else "已关闭"


def report(session: Session, roster: Roster, health: Health) -> str:
    """One line for each thing worth checking."""
    hook = health.hook_problem
    lines = [
        paint("agy管家 · 检查", BOLD),
        _supervision(session, roster),
        f"{_BAD} {hook}" if hook else f"{_OK} agy 钩子和会话命令都已装好",
        *([_AGY_BAR] if health.agy_bar else []),
        _accounts(roster),
        _rotation(roster),
        f"{_NOTE} 这个会话走代理 {health.proxy}" if health.proxy else f"{_NOTE} 这个会话没有走代理",
        f"{_NOTE} 状态栏 HUD {_switch(health.hud_on)}，标签页标题 {_switch(health.title_on)}",
    ]
    return "\n".join(lines)
