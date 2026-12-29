"""What the supervisor tells the user when an account runs out of quota, or the session moves.

[INPUT]
- agylib.events::Verdict, StopEvent, classify, reset_seconds (POS: 钩子事件解析)
- agylib.selection::Choice (POS: 换号选择)
[OUTPUT]
- short / switching / switched / swapped / expiring_switched / recovered_after_wait /
  waiting_words / pinned_exhausted / third_party_exhausted / stuck_words: 提示的文案：切换提示说明
  剩余额度是否当场确认与跨家族改用的模型；用户要求换号时只说换了什么；周额度临期主动切换说明到期时间
  与继续；全部耗尽后的等待显示倒计时；Claude / GPT 额度用尽时，用它自己的说法，并给出改用 Gemini
  的办法；会话留在原账号时，原因写进日志
[POS] 监管提示文案。额度用完、等待恢复、周额度临期或用户要求换号时，监管器对用户说的话。
"""

from __future__ import annotations

from agylib.events import StopEvent, Verdict, classify, reset_seconds
from agylib.selection import Choice

_THIRD_PARTY_LIMIT = "Claude / GPT 额度"


def short(email: str) -> str:
    """The account's name without the domain, as it is spoken of in messages."""
    return email.split("@")[0] or "未知账号"


def _duration(seconds: int) -> str:
    """The whole minutes in `seconds`, at least one, as a countdown is read: "4 小时 59 分钟"."""
    hours, minutes = divmod(max(1, seconds // 60), 60)
    units = ((hours, "小时"), (minutes, "分钟"))
    return " ".join(f"{count} {unit}" for count, unit in units if count)


def _recovery(event: StopEvent) -> str:
    left = reset_seconds(event.error)
    return f"（约 {_duration(left)}后恢复）" if left is not None else ""


def _limit_name(event: StopEvent) -> str:
    """The limit `event` reports, as the messages name it."""
    return _THIRD_PARTY_LIMIT if classify(event) is Verdict.THIRD_PARTY else "额度"


def switching(event: StopEvent) -> str:
    return f"{_limit_name(event)}已用尽，正在寻找额度充足的账号…"


def _with_model(left: str, model_label: str | None) -> str:
    return f"{left}，改用 {model_label}" if model_label else left


def switched(
    exhausted: str, choice: Choice, event: StopEvent, *, model_label: str | None = None
) -> str:
    left = _with_model(
        f"剩余 {choice.pct}%" if choice.confirmed else f"上次查到剩余 {choice.pct}%，这次没能确认",
        model_label,
    )
    return (
        f"{short(exhausted)} {_limit_name(event)}已用尽{_recovery(event)}，"
        f"切换到 {short(choice.email)}（{left}），续接会话 {event.conversation_id[:8]}"
    )


def swapped(current: str, target: str, conversation_id: str) -> str:
    """What is told when the session moves because the user asked for it."""
    return f"按你的要求从 {short(current)} 换到 {short(target)}，续接会话 {conversation_id[:8]}"


def expiring_switched(
    current: str,
    choice: Choice,
    conversation_id: str,
    left_seconds: int | None,
    *,
    model_label: str | None = None,
) -> str:
    """What is told when an idle session moves to an account whose weekly window resets soon."""
    when = (
        f"周额度约 {_duration(left_seconds)}后重置"
        if left_seconds is not None
        else "周额度即将重置"
    )
    left = _with_model(f"剩余 {choice.pct}%", model_label)
    return (
        f"{short(choice.email)} {when}，从 {short(current)} 主动切换过去"
        f"（{left}），续接会话 {conversation_id[:8]} 并继续"
    )


def waiting_words(message: str, left_seconds: int) -> str:
    """`message` with the countdown until the all-exhausted wait tries again."""
    return f"{message}（约 {_duration(max(0, left_seconds))}后自动重试）"


def recovered_after_wait(
    current: str,
    choice: Choice,
    conversation_id: str,
    *,
    model_label: str | None = None,
) -> str:
    """What is told when a wait for quota recovery reopens and continues the conversation."""
    left = _with_model(
        f"剩余 {choice.pct}%" if choice.confirmed else f"上次查到剩余 {choice.pct}%，这次没能确认",
        model_label,
    )
    if choice.email == current:
        return (
            f"等待的额度窗口已恢复，在 {short(choice.email)}（{left}）"
            f"续接会话 {conversation_id[:8]} 并继续"
        )
    return (
        f"等待的额度窗口已恢复，从 {short(current)} 切换到 {short(choice.email)}"
        f"（{left}），续接会话 {conversation_id[:8]} 并继续"
    )


def pinned_exhausted(event: StopEvent) -> str:
    """What a session pinned to its account is told when that account runs out."""
    if classify(event) is Verdict.THIRD_PARTY:
        return third_party_exhausted(event)
    return f"额度已用尽{_recovery(event)}，此会话固定使用该账号，不会自动切换"


def third_party_exhausted(event: StopEvent) -> str:
    return f"{_THIRD_PARTY_LIMIT}已用尽{_recovery(event)}，可输入 /model 改用 Gemini 继续"


def stuck_words(event: StopEvent, reason: str, detail: str) -> tuple[str, str]:
    """What a session that stays on its account shows, and the detail the journal keeps of why.

    A Claude / GPT limit is shown in its own words, so the reason moves to the detail. The user
    reads our wording; the journal also keeps agy's own text, the technical cause.
    """
    if classify(event) is not Verdict.THIRD_PARTY:
        return reason, detail
    words = third_party_exhausted(event)
    parts = (reason, detail, event.error[:160])
    return words, "; ".join(part for part in parts if part and part != words)
