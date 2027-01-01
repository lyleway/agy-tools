"""Terminal rendering for the quota views (single account and all-account matrix).

[INPUT]
- agylib.quota::AccountQuota, BUCKET_LABELS, Bucket, parse_usage (POS: 额度模型与解析)
- agylib.usage_cache::AccountView (POS: 额度缓存)
[OUTPUT]
- render_single_view / render_matrix_view: 两种额度视图
- render_bar / format_reset_time / format_age: 额度条与时间文字
- print_line / display_width / pad_to: 按终端显示宽度输出并补齐文字
[POS] 终端渲染。额度视图（单账号与全账号矩阵）的终端渲染。
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone

from agylib.quota import BUCKET_LABELS, AccountQuota, Bucket, parse_usage
from agylib.usage_cache import AccountView

# Quota below this share is shown as "low" (red bar, urgent warning).
LOW_PCT = 20
_CST = timezone(timedelta(hours=8))
_ANSI = re.compile(r"\033\[[0-9;]*m")
_NOTE_DETAIL_WIDTH = 60
_WINDOW_NAMES = {"weekly": "每周 (Weekly)", "5h": "5小时 (5-Hour)"}

# Failed statuses: short reason for the notes, and the message that replaces the bars.
_FAILURES: dict[str, tuple[str, str]] = {
    "auth_failed": ("登录刷新失败", "登录刷新失败，稍后自动重试"),
    "timeout": ("查询超时", "查询超时，稍后自动重试"),
    "parse_err": ("结果无法解析", "无法解析查询结果，稍后自动重试"),
    "error": ("查询出错", "查询失败，稍后自动重试"),
}
# A failed login refresh is a network blip or a revoked login; only repetition tells them apart,
# and even then the network could be the cause, so both are named.
_REPEATED_AUTH_FAILURE = "刷新反复失败，请检查网络或重新登录"


def print_line(text: str = "") -> None:
    # Explicit CRLF resets the cursor to column 0 even if a child left the tty in raw mode.
    sys.stdout.write(text + "\r\n")
    sys.stdout.flush()


def display_width(text: str) -> int:
    return sum(
        2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in _ANSI.sub("", text)
    )


def pad_to(text: str, target_width: int, align: str = "left") -> str:
    pad = max(0, target_width - display_width(text))
    if align == "right":
        return " " * pad + text
    if align == "center":
        left = pad // 2
        return " " * left + text + " " * (pad - left)
    return text + " " * pad


def render_bar(pct: int, is_tty: bool, width: int = 4) -> str:
    filled = round(pct / 100.0 * width)
    bar = "█" * filled + "░" * (width - filled)
    if not is_tty:
        return f"{bar} {pct:>3}%"
    if pct > 50:
        color = "\033[32m"
    elif pct >= LOW_PCT:
        color = "\033[33m"
    else:
        color = "\033[1;31m"
    return f"{color}{bar} {pct:>3}%\033[0m"


def _parse_reset(text: str) -> datetime | None:
    try:
        if text.endswith("Z"):
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        match = re.match(r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)", text)
        if match:
            return datetime.strptime(match.group(1)[:16], "%Y-%m-%d %H:%M").replace(tzinfo=_CST)
    except ValueError:
        pass
    return None


def format_reset_time(t_str: str, is_tty: bool) -> str:
    t_str = t_str.strip()
    parsed = _parse_reset(t_str)
    if parsed is None:
        return t_str
    try:
        reset_at = parsed.astimezone(_CST)
        total_seconds = int((reset_at - datetime.now(_CST)).total_seconds())
        time_display = reset_at.strftime("%Y-%m-%d %H:%M")
    except (ValueError, OverflowError, OSError):
        return t_str
    if total_seconds <= 0:
        rel = "即将重置"
    else:
        days, hours, minutes = (
            total_seconds // 86400,
            total_seconds % 86400 // 3600,
            total_seconds % 3600 // 60,
        )
        if days > 0:
            rel = f"{days}天{hours}时后"
        elif hours > 0:
            rel = f"{hours}时{minutes}分后"
        else:
            rel = f"{minutes}分后"
    return f"{time_display} \033[2m({rel})\033[0m" if is_tty else f"{time_display} ({rel})"


def _reset_passed(reset_text: str) -> bool:
    parsed = _parse_reset(reset_text.strip())
    if parsed is None:
        return False
    try:
        return parsed.astimezone(_CST) <= datetime.now(_CST)
    except (ValueError, OverflowError, OSError):
        return False


def format_age(seconds: float) -> str:
    """How long ago something happened, e.g. "5分钟前"."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "刚刚"
    if minutes < 60:
        return f"{minutes}分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}小时{minutes % 60}分前"
    return f"{hours // 24}天{hours % 24}时前"


def _tail(text: str, max_width: int) -> str:
    """The end of `text` that fits `max_width` columns: an error chain names its cause last."""
    if display_width(text) <= max_width:
        return text
    kept: list[str] = []
    width = 1  # one column is reserved for the ellipsis
    for ch in reversed(text):
        width += display_width(ch)
        if width > max_width:
            break
        kept.append(ch)
    fragment = "".join(reversed(kept))
    # Start at a word boundary so the fragment reads as a phrase.
    if not text[len(text) - len(kept) - 1].isspace():
        fragment = fragment.partition(" ")[2] or fragment
    return "…" + fragment


def _login_keeps_failing(failure: AccountQuota, failures: int) -> bool:
    return failure.status == "auth_failed" and failures >= 2


def _failure_message(quota: AccountQuota, failures: int) -> str:
    if _login_keeps_failing(quota, failures):
        return _REPEATED_AUTH_FAILURE
    return _FAILURES[quota.status][1]


def _failure_reason(failure: AccountQuota, failures: int) -> str:
    if _login_keeps_failing(failure, failures):
        return _REPEATED_AUTH_FAILURE
    reason = _FAILURES[failure.status][0]
    if failure.message:
        reason += f"：{_tail(failure.message, _NOTE_DETAIL_WIDTH)}"
    return reason


def _bucket_cell(bucket: Bucket | None, is_tty: bool, stale: bool, dim: str, reset: str) -> str:
    if bucket is None or bucket.pct < 0:
        return pad_to(f"{dim}未获取{reset}", 11, "center")
    if not stale:
        return render_bar(bucket.pct, is_tty, 4)
    # Old data is not colour-coded: a red or green bar would claim a state that may have ended.
    if _reset_passed(bucket.reset):
        return pad_to(f"{dim}已重置{reset}", 11, "center")
    return f"{dim}{render_bar(bucket.pct, False, 4)}{reset}"


def _borders(widths: list[int]) -> tuple[str, str, str]:
    cells = ["─" * (w + 2) for w in widths]
    return "┌" + "┬".join(cells) + "┐", "├" + "┼".join(cells) + "┤", "└" + "┴".join(cells) + "┘"


def _row(cells: list[str], widths: list[int]) -> str:
    return "│" + "".join(f" {pad_to(c, w)} │" for c, w in zip(cells, widths, strict=True))


def render_single_view(raw_text: str, is_tty: bool, user: str) -> None:
    usage = parse_usage(raw_text)
    if usage is None:
        print_line(raw_text)
        return

    bold, cyan, reset = ("\033[1m", "\033[36m", "\033[0m") if is_tty else ("", "", "")
    print_line()
    print_line(
        f"{bold}⚡ Antigravity 配额状态{reset}" + (f"  {cyan}[{user}]{reset}" if user else "")
    )
    print_line()

    headers = ["模型 (Model)", "周期 (Window)", "剩余配额 (Quota)", "重置时间 (Reset Time)"]
    widths = [24, 16, 18, 30]
    top, mid, bottom = _borders(widths)
    print_line(top)
    print_line(_row(headers, widths))
    print_line(mid)

    for row in usage.rows:
        cells = [
            row.group,
            _WINDOW_NAMES[row.window],
            render_bar(row.pct, is_tty, 8),
            format_reset_time(row.reset, is_tty),
        ]
        print_line(_row(cells, widths))

    print_line(bottom)
    print_line()


def render_matrix_view(
    data: Mapping[str, AccountView],
    current_user: str,
    is_tty: bool,
    cache_age_sec: int | None = None,
) -> None:
    bold, cyan, green, yellow, dim, reset = (
        ("\033[1m", "\033[36m", "\033[32m", "\033[33m", "\033[2m", "\033[0m")
        if is_tty
        else ("",) * 6
    )

    title = f"{bold}⚡ Antigravity 多账号配额总览 ({len(data)} 个账号){reset}"
    print_line()
    print_line(f"{title}  {cyan}[当前: {current_user}]{reset}")
    print_line()

    # Total width 76 columns, fits a standard 80-column terminal.
    headers = ["账号", "Gemini周", "Gemini 5h", "Claude周", "Claude 5h"]
    widths = [16, 11, 11, 11, 11]
    span_width = sum(widths[1:]) + 3 * (len(widths) - 2)
    top, mid, bottom = _borders(widths)

    print_line(top)
    print_line(_row(headers, widths))
    print_line(mid)

    urgent_warnings: list[str] = []
    special_notes: list[str] = []

    for acc, view in data.items():
        quota = view.quota
        stale = view.stale_for is not None
        is_active = acc == current_user
        short_name = acc.split("@")[0]
        acc_label = f"● {short_name}" if is_active else f"  {short_name}"
        if is_active:
            acc_label = f"{green}{bold}{acc_label}{reset}"

        span_text = ""
        if quota.status == "unsupported_region":
            span_text = f"{yellow}[ 地区受限 ]{reset}"
            special_notes.append(f"{acc}: Google 判定该账号所在地区暂不支持 Antigravity。")
        elif quota.status == "ineligible":
            span_text = f"{yellow}[ 当前无可用资格 ]{reset}"
            special_notes.append(f"{acc}: 该账号暂无 Antigravity 使用资格。")
        elif quota.status == "no_keychain":
            span_text = f"{dim}[ 未在钥匙串配置备份凭据 ]{reset}"
        elif quota.failed:
            span_text = f"{dim}[ {_failure_message(quota, view.failures)} ]{reset}"
            if quota.message:
                special_notes.append(f"{acc}: {_failure_reason(quota, view.failures)}")
        if span_text:
            print_line(f"│ {pad_to(acc_label, 16)} │ {pad_to(span_text, span_width, 'center')} │")
            continue
        if view.stale_for is not None and view.failure is not None:
            special_notes.append(
                f"{acc}: 最新一次查询失败（{_failure_reason(view.failure, view.failures)}），"
                f"显示的是{format_age(view.stale_for)}的数据。"
            )

        cells = [acc_label]
        for key, name in BUCKET_LABELS.items():
            bucket = quota.buckets.get(key)
            cells.append(_bucket_cell(bucket, is_tty, stale, dim, reset))
            # Warnings are for live data: old data cannot say how much is left now.
            if bucket and not stale and 0 <= bucket.pct < LOW_PCT and bucket.reset:
                reset_text = format_reset_time(bucket.reset, is_tty)
                urgent_warnings.append(
                    f"{acc} 的 {name} 仅剩 {bucket.pct}%，将于 {reset_text} 重置"
                )
        print_line(_row(cells, widths))

    print_line(bottom)

    if urgent_warnings:
        print_line()
        for warning in urgent_warnings:
            print_line(f"⚠️  {warning}")

    if special_notes:
        print_line()
        for note in special_notes:
            print_line(f"ℹ️  {note}")

    cache_hint = f"数据缓存于 {cache_age_sec // 60} 分钟前；" if cache_age_sec is not None else ""
    hint = f"提示: {cache_hint}使用 `agy-use` 可快速切换至充足账号；使用 `agyq -f` 强制刷新。"
    print_line()
    print_line(f"{dim}💡 {hint}{reset}")
    print_line()
