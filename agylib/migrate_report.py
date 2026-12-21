"""How a migration is told to the person running it: as words in a terminal, or as JSON.

[INPUT]
- agylib.migrate_journal::Undone (POS: 迁移记录)
- agylib.migrate_plan::Action, AccountPlan, Plan (POS: 迁移计划)
- agylib.proxy::ProxySetting (POS: 代理设置与注入)
- agylib.proxy_address::mask (POS: 代理地址规则)
[OUTPUT]
- plan_json / undone_json: 给桌面应用的 JSON
- render / render_undone: 给终端里的人看的文字
[POS] 迁移报告。把迁移计划与撤销结果说成人话（或 JSON）；任何地方都不出现登录凭据，代理地址里的
      账号密码也会去掉。
"""

from __future__ import annotations

from pathlib import Path

from agylib.migrate_journal import Undone
from agylib.migrate_plan import AccountPlan, Action, Plan
from agylib.proxy import ProxySetting
from agylib.proxy_address import mask

_LABELS = {
    Action.ADD: "导入",
    Action.EXISTS: "已有",
    Action.SKIP: "跳过",
    Action.PENDING: "待读",
}


_CUSTOM_AGY_HOW = "想让它经过 agy管家：把你那条命令里的 agy 换成 agy-auto"


def _tilde(path: Path, home: Path) -> str:
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _proxy_words(setting: ProxySetting) -> str:
    if setting.mode == "manual":
        return f"手动，{mask(setting.url)}"
    return "自动识别本机的代理" if setting.mode == "auto" else "不使用"


def _proxy_json(setting: ProxySetting | None) -> dict[str, object] | None:
    if setting is None:
        return None
    return {
        "mode": setting.mode,
        "url": mask(setting.url),
        "bypass": list(setting.bypass),
    }


def plan_json(plan: Plan, *, applied: bool, record: str, undoable: str) -> dict[str, object]:
    footprint = plan.footprint
    return {
        "found": plan.found,
        "applied": applied,
        "record": record,
        # The migration that can be undone now, whenever it was made.
        "undoable": undoable,
        "accounts": [item.to_json() for item in plan.accounts],
        "group": plan.group,
        "proxy": _proxy_json(plan.proxy),
        "title_off": plan.title_off,
        "switch_over": plan.switch_over,
        "custom_agy": plan.custom_agy,
        "agy_bar": {
            "status_bar": footprint.settings,
            "session_commands": footprint.hook or bool(footprint.skills),
            "command": footprint.shim,
            "program": footprint.runtime,
            "terminal": bool(footprint.shell_files),
        },
        "notes": list(plan.notes),
        "blocked": plan.blocked,
    }


def _account_line(item: AccountPlan) -> str:
    who = f"{item.name}  {item.email}" if item.email else item.name
    details = [
        f"别名 {item.alias}" if item.alias else "",
        f"权重 {item.weight}" if item.weight else "",
        f"分组 {item.group}" if item.group else "",
        item.note,
    ]
    return (
        f"  [{_LABELS[item.action]}] {who}  {'，'.join(part for part in details if part)}".rstrip()
    )


def _settings_lines(plan: Plan) -> list[str]:
    lines = []
    if plan.proxy is not None:
        lines.append(f"代理：{_proxy_words(plan.proxy)}")
    if plan.title_off:
        lines.append("终端标题：关闭")
    if plan.group:
        lines.append(f"轮换分组：{plan.group}（额度用完时在这个分组里自动换号）")
    return lines


def _takeover_lines(plan: Plan) -> list[str]:
    if not plan.switch_over:
        return []
    home = plan.layout.home
    files = "、".join(_tilde(path, home) for path in plan.shell_files)
    return [
        "终端里的 agy 命令改为经过 agy管家" + (f"（改动 {files}）" if files else ""),
        "会话里的 /swap、/doctor、/stats 命令，以及状态栏、终端标题，由 agy管家 提供",
    ]


def _removal_lines(plan: Plan) -> list[str]:
    if not plan.switch_over:
        return []
    found = plan.footprint
    lines = []
    if found.settings:
        lines.append("状态栏与标题设置（还原成你原来的）")
    if found.hook or found.skills:
        lines.append("会话命令 /swap、/stats 及它们的技能")
    if found.shim:
        lines.append("agy-bar 命令")
    if found.shell_files:
        home = plan.layout.home
        lines.append(
            "终端配置里的 agy 函数（" + "、".join(_tilde(p, home) for p in found.shell_files) + "）"
        )
    if found.runtime:
        lines.append("agy-bar 的程序文件")
    return lines


def _section(title: str, lines: list[str]) -> list[str]:
    return ["", f"{title}：", *(f"  · {line}" for line in lines)] if lines else []


def render(plan: Plan, *, applied: bool, record: str) -> str:
    """The plan as a person reads it: a preview before the migration, a summary after it."""
    if not plan.found:
        return "没有找到 agy-bar：这台电脑上没有它留下的账号或设置，不需要迁移。"
    lines = ["迁移完成：" if applied else "找到了 agy-bar。这只是预览，什么都还没有改动："]
    if plan.accounts:
        lines += ["", f"账号（{len(plan.accounts)} 个）：", *map(_account_line, plan.accounts)]
    lines += _section("沿用的设置", _settings_lines(plan))
    lines += _section("agy管家 接手", _takeover_lines(plan))
    lines += _section("拿掉 agy-bar 的接入", _removal_lines(plan))
    how = [_CUSTOM_AGY_HOW] if plan.custom_agy else []
    lines += _section("请注意", [*plan.notes, *how])
    lines.append("")
    if applied:
        if record:
            lines.append("想撤销这次迁移：agy-core migrate --rollback")
    elif plan.blocked:
        lines.append(plan.blocked)
    else:
        lines.append("确认无误后运行：agy-core migrate --apply")
        if plan.switch_over:
            lines.append(
                "只想先把账号搬过来、让 agy-bar 照常用：agy-core migrate --apply --accounts-only"
            )
    return "\n".join(lines)


def undone_json(undone: Undone) -> dict[str, object]:
    return {
        "restored": undone.restored,
        "kept": list(undone.kept),
        "logins_removed": undone.logins_removed,
        "logins_kept": undone.logins_kept,
    }


def render_undone(undone: Undone) -> str:
    lines = [
        f"已撤销：还原了 {undone.restored} 个文件，移除了 {undone.logins_removed} 个导入的账号。"
    ]
    if undone.logins_kept:
        lines.append(f"有 {undone.logins_kept} 个账号的登录在迁移之后更新过，仍保留在 agy管家 里。")
    if undone.kept:
        lines.append("这些文件在迁移之后又被改过，没有动：")
        lines += [f"  · {path}" for path in undone.kept]
    return "\n".join(lines)
