"""What the supervisor tells the user when an account runs out of quota.

[INPUT]
- agylib.events::reset_hint, StopEvent (POS: Stop 事件解析)
- agylib.selection::Choice (POS: 换号选择)
[OUTPUT]
- short / switched / pinned_exhausted: 三种提示的文案；切换提示说明剩余额度是否当场确认
[POS] 监管提示文案。额度用完时监管器对用户说的话。
"""

from __future__ import annotations

from agylib.events import StopEvent, reset_hint
from agylib.selection import Choice


def short(email: str) -> str:
    """The account's name without the domain, as it is spoken of in messages."""
    return email.split("@")[0] or "未知账号"


def _recovery(event: StopEvent) -> str:
    reset = reset_hint(event.error)
    return f"（约 {reset} 后恢复）" if reset else ""


def switched(exhausted: str, choice: Choice, event: StopEvent) -> str:
    left = (
        f"剩余 {choice.pct}%" if choice.confirmed else f"上次查到剩余 {choice.pct}%，这次没能确认"
    )
    return (
        f"{short(exhausted)} 额度已用尽{_recovery(event)}，切换到 {short(choice.email)}"
        f"（{left}），续接会话 {event.conversation_id[:8]}"
    )


def pinned_exhausted(event: StopEvent) -> str:
    return f"额度已用尽{_recovery(event)}，此会话固定使用该账号，不会自动切换"
