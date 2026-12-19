"""What the in-session commands say: wording and layout of every reply.

The reply is shown in the agy session as one message, so it is a few short lines with colour.

[INPUT]
- agylib.inline_accounts::AccountRow, Ambiguous, Roster (POS: 会话内看到的账号)
- agylib.quota::bucket_key (POS: 额度模型与解析)
- agylib.render::display_width, pad_to, render_bar (POS: 终端渲染)
- agylib.selection::Family (POS: 换号选择)
[OUTPUT]
- accounts: 账号一览（额度、权重、分组、别名）
- swap_started / weight_set / refusal / ambiguous / unsupervised / resume_hint: 各种命令的
  答复，以及怎样用监管重开一个会话
- help_text / not_provided / misused: 命令清单、没有对应功能的命令、写法不对的命令
- paint: 给文字上色
[POS] 会话内命令的文案与排版。
"""

from __future__ import annotations

from agylib.inline_accounts import AccountRow, Ambiguous, Roster
from agylib.quota import bucket_key
from agylib.render import display_width, pad_to, render_bar
from agylib.selection import Family

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"

_FAMILY_NAMES: dict[Family, str] = {"gemini": "Gemini", "claude": "Claude / GPT"}
# What one row shows of an account: the two windows of the session's family.
_WINDOWS = (("5h", "5h"), ("weekly", "周"))
_EMAIL_WIDTH = 26
# Two windows of `5h ████  82%` (12 columns each) and the two spaces between them.
_QUOTA_WIDTH = 26
_BAR_WIDTH = 4
_FRESH_SECONDS = 90
_COMMANDS = (
    ("/swap", "列出账号和各自剩余的额度"),
    ("/swap <序号、别名或邮箱片段>", "换到那个账号，接着这个对话"),
    ("/swap auto", "自动换到额度最合适的账号"),
    ("/weight <序号、别名或邮箱片段> <1-100>", "调整自动换号时对这个账号的偏好"),
    ("/doctor", "检查 agy管家 在这个会话里是否正常"),
)


def paint(text: str, *codes: str) -> str:
    return f"{''.join(codes)}{text}{RESET}"


def _dim(text: str) -> str:
    return paint(text, DIM)


def _quota_cells(row: AccountRow, family: Family) -> str:
    if not row.has_login:
        return _dim("没有保存登录")
    if row.view is None:
        return _dim("还没有查过额度")
    quota = row.view.quota
    if quota.status == "unsupported_region":
        return paint("所在地区暂不支持", YELLOW)
    if quota.status == "ineligible":
        return paint("暂无使用资格", YELLOW)
    if quota.failed:
        return _dim("额度没查到")
    cells = []
    for window, name in _WINDOWS:
        bucket = quota.buckets.get(bucket_key(family, window))
        if bucket is None or bucket.pct < 0:
            figure = _dim("—")
        elif row.view.stale_for is not None:
            # Old data is not colour-coded: a colour would claim a state that may have ended.
            figure = _dim(render_bar(bucket.pct, False, _BAR_WIDTH))
        else:
            figure = render_bar(bucket.pct, True, _BAR_WIDTH)
        cells.append(f"{_dim(name)} {figure}")
    return "  ".join(cells)


def _row_line(position: int, row: AccountRow, current: str, family: Family) -> str:
    marker = paint("●", GREEN) if row.email == current else " "
    group = row.group if row.group is not None else "未分组"
    alias = f"  {_dim('别名')} {row.alias}" if row.alias else ""
    return (
        f"{position:>3}  {marker} {pad_to(row.email, _EMAIL_WIDTH)} "
        f"{pad_to(_quota_cells(row, family), _QUOTA_WIDTH)} "
        f"{_dim('权重')} {row.weight:<3} {_dim(group)}{alias}"
    )


def _age(seconds: int) -> str:
    if seconds < _FRESH_SECONDS:
        return "不到 2 分钟"
    if seconds < 2 * 3600:
        return f"{seconds // 60} 分钟"
    return f"{seconds // 3600} 小时"


def accounts(roster: Roster, current: str, family: Family | None) -> str:
    """Every account with what is left of its quota, for the family the session draws on."""
    shown: Family = family or "gemini"
    heading = f"{paint('agy管家 · 账号', BOLD)}  {_dim(f'额度按 {_FAMILY_NAMES[shown]} 显示')}"
    if not roster.rows:
        return f"{heading}\n  还没有添加账号：在 agy管家 里添加后，这里会列出来"
    lines = [heading, *(_row_line(n, r, current, shown) for n, r in enumerate(roster.rows, 1))]
    if roster.age_seconds is not None:
        lines.append(_dim(f"  额度数据取自 {_age(roster.age_seconds)}前"))
    return "\n".join(lines)


def swap_started(target: str | None, warning: str = "") -> str:
    where = f"换到 {paint(target, BOLD)}" if target else "换到额度最合适的账号"
    lines = [f"{paint('✓', GREEN)} 正在{where}，几秒后会在这个终端里接着这个对话"]
    if warning:
        lines.append(f"{paint('!', YELLOW)} {warning}")
    return "\n".join(lines)


def weight_set(email: str, weight: int, default: int) -> str:
    suffix = "（默认值）" if weight == default else ""
    return (
        f"{paint('✓', GREEN)} 已把 {paint(email, BOLD)} 的权重设为 {weight}{suffix}\n"
        f"{_dim('自动换号时，权重高的账号优先；额度已经用完的除外')}"
    )


def refusal(text: str) -> str:
    return f"{paint('✗', RED)} {text}"


def ambiguous(found: Ambiguous) -> str:
    names = "、".join(row.email for row in found.matches)
    return refusal(f"有几个账号都对得上：{names}。再多写几个字，或者用 /swap 看到的序号")


def resume_hint(conversation_id: str) -> str:
    resume = f"`agy --conversation={conversation_id}`" if conversation_id else "`agy`"
    return f"请退出后在新开的终端标签页里用 {resume} 接着这个对话"


def unsupervised(conversation_id: str, *, one_shot: bool) -> str:
    if one_shot:
        return refusal("这个会话是一次性运行的，没有交给 agy管家 管理，不能换号")
    return refusal(f"这个会话没有受 agy管家 监管，不能换号。{resume_hint(conversation_id)}")


def help_text() -> str:
    width = max(display_width(name) for name, _ in _COMMANDS)
    lines = [f"  {pad_to(name, width)}  {_dim(text)}" for name, text in _COMMANDS]
    return "\n".join([paint("agy管家 · 会话内命令", BOLD), *lines])


def not_provided(name: str) -> str:
    return refusal(
        f"agy管家 没有 /{name}。各账号的额度用 /swap 看，当前账号的用量用 agy 自带的 /usage"
    )


def misused(usage: str) -> str:
    return refusal(f"写法不对，应该是：{usage}")
