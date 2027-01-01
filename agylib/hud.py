"""The HUD below agy's own status line: what a supervised session is doing and has left.

agy runs its status line command with the session's state as JSON on stdin. This program prints
up to three lines from it: the session's activity and the quota left, the context used, the
account in use and where it works. The status-line helper runs it as the command whose output agy
shows, so it takes no part in keeping the payload for the supervisor: whatever goes wrong here
leaves the status line empty and costs nothing else.

With `--title` it words the terminal title instead: agy runs its title command with the same
payload, and puts the first line it prints into the title of the terminal tab.

agy runs it on every status update, about three times a second while the agent works, so it is one
file of the standard library alone, copied to a place of its own (`statusline.install_hud`) and
started by `python -I -S`. It stays clear of the imports that would nearly double its start-up
time (`typing`, `dataclasses`, `subprocess`), and `tests/test_hud.py` keeps it so.

[INPUT] 无项目内依赖
[OUTPUT]
- Activity / Context / Status / parse: 载荷里的会话活动与上下文用量，及渲染所需的字段
- QUOTA_INDICATORS: 别处已显示额度时，指示器参数里的两个名字
- render / tab_title / current_branch / run / main: 三行 HUD（别处已显示的不重复）；终端标题；
  当前分支；整次输出；入口
[POS] 会话 HUD。把 agy 状态栏载荷渲染成活动与额度、上下文用量、账号与所在位置的三行提示，
      或一行终端标题，与载荷留存互不依赖。
"""

from __future__ import annotations

import contextlib
import enum
import json
import math
import os
import re
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path

_DEFAULT_WIDTH = 100
_BAR_CELLS = 8
# The context bar is 16 cells where the line has room for it, 10 where it has less.
_CONTEXT_BAR_CELLS = (16, 10)
_PARTIAL_CELLS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")  # a cell filled by 0 to 7 eighths
# The shares of agy's compaction size from which the context shows yellow, and red.
_CONTEXT_CAUTION = 0.6
_CONTEXT_DANGER = 0.85
_TOKENS_PER_WAN = 10_000
_HINT_GRAIN = _TOKENS_PER_WAN // 20  # a distance that shows as 0.0万 is not worth a hint
_SEPARATOR = " · "
_MIN_TITLE_CELLS = 8
_MAX_TITLE_CELLS = 36
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_SGR = {"dim": "2", "bold": "1", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}
# The limits agy lists for the Gemini models and for the Claude / GPT ones, each as (5 hours, week).
_LIMIT_FAMILIES = (("gemini-5h", "gemini-weekly"), ("3p-5h", "3p-weekly"))
_LIMIT_LABELS = ("5小时", "每周")
# The usage indicators, as agy's `usageIndicators` setting names them. One that is shown elsewhere
# is not repeated: `context` takes the context row away, `quota` and `reset` the quota.
_CONTEXT_INDICATOR = "context"
QUOTA_INDICATORS = frozenset({"quota", "reset"})
_GIT_SEARCH_DEPTH = 24
TAB_FLAG = "--title"
# A tab keeps few cells of its title, and the mark in front of it must stay.
_TAB_CELLS = 26


class Activity(enum.Enum):
    """What a session is doing, as the user would put it. The values are what other tools store."""

    STARTING = "starting"
    IDLE = "idle"
    WORKING = "working"
    CONFIRM = "confirm"  # a command waits for the user's approval
    INPUT = "input"  # the agent waits for the user's answer
    REVIEW = "review"  # the agent waits for the user to review what it wrote
    SUBAGENT = "subagent"  # the agent is idle, a subagent is not
    ERROR = "error"


# (glyph, label, colour) of each activity.
_LOOKS = {
    Activity.STARTING: ("◌", "启动中", "dim"),
    Activity.IDLE: ("○", "空闲", "dim"),
    Activity.WORKING: ("●", "运行中", "cyan"),
    Activity.CONFIRM: ("⚑", "待确认", "yellow"),
    Activity.INPUT: ("⚑", "待输入", "yellow"),
    Activity.REVIEW: ("⚑", "待评审", "yellow"),
    Activity.SUBAGENT: ("●", "运行中", "cyan"),
    Activity.ERROR: ("✗", "出错", "red"),
}
# The activities that wait for the user, or went wrong: shown bold.
_STANDS_OUT = frozenset({Activity.CONFIRM, Activity.INPUT, Activity.REVIEW, Activity.ERROR})
# The mark in front of the terminal title of each activity (a subagent running has its own).
_TAB_MARKS = {
    Activity.STARTING: "…",
    Activity.IDLE: "✓",
    Activity.WORKING: "●",
    Activity.CONFIRM: "?",
    Activity.INPUT: "?",
    Activity.REVIEW: "?",
    Activity.ERROR: "✗",
}


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _number(value: object) -> float | None:
    """`value` when it is a finite number; JSON booleans, NaN and infinities are not."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _share(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def _tokens(value: object) -> int:
    """`value` as a count of tokens; 0 when the payload gives none."""
    number = _number(value)
    return max(int(number), 0) if number is not None else 0


def _current_tokens(usage: Mapping[str, object]) -> int:
    """The prompt tokens the model reported for its last request; 0 when it reported none.

    `total_input_tokens` is agy's own tokenizer estimate of the whole prompt (system, tools,
    rules and messages), while `current_usage` is what the model reported for its last request.
    Only the reported count measures the context the model actually received; the estimate can
    run higher, so a snapshot with no reported tokens has no reading rather than reading as over.
    """
    current = _mapping(usage.get("current_usage"))
    return (
        _tokens(current.get("input_tokens"))
        + _tokens(current.get("cache_creation_input_tokens"))
        + _tokens(current.get("cache_read_input_tokens"))
    )


def _text(value: object) -> str:
    """One line of printable characters.

    The title and the paths come from outside, and a control character in them must never reach
    the terminal.
    """
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value if ch.isprintable()).strip()


class Window:
    """One quota limit: the share left of it, and the seconds until it resets (0 when unused)."""

    __slots__ = ("remaining", "resets_in")

    def __init__(self, remaining: float, resets_in: int) -> None:
        self.remaining = remaining
        self.resets_in = resets_in


def _window(raw: object) -> Window | None:
    limit = _mapping(raw)
    remaining = _number(limit.get("remaining_fraction"))
    if remaining is None:
        return None
    return Window(_share(remaining), int(_number(limit.get("reset_in_seconds")) or 0))


def _windows(quota: Mapping[str, object], third_party: bool) -> list[tuple[str, Window]]:
    """The limits of the family the model draws on, or of the other when only that is listed."""
    for keys in _LIMIT_FAMILIES[::-1] if third_party else _LIMIT_FAMILIES:
        listed = zip(_LIMIT_LABELS, (_window(quota.get(key)) for key in keys), strict=True)
        found = [(label, window) for label, window in listed if window is not None]
        if found:
            return found
    return []


class Context:
    """The last request's reported prompt tokens, the compaction size, and the window."""

    __slots__ = ("compacts_at", "share", "used", "window")

    def __init__(self, share: float, estimated: int, used: int, window: int) -> None:
        self.used = used
        self.window = window  # of the model; 0 when the payload does not say
        # The payload gives the share of its estimated tokens but not the size itself.
        # A thousand tokens is the grain shown, and it absorbs the float error of the share.
        size = _number(estimated / share) if estimated and share else None
        self.compacts_at = int(round(size, -3)) if size else 0
        self.share = used / self.compacts_at if self.compacts_at else share  # above 1 past the size


class Status:
    """What the HUD needs of one status payload; anything the payload lacks is left empty."""

    __slots__ = (
        "activity",  # None when the payload does not say
        "context",
        "conversation_id",
        "cwd",
        "email",
        "plan",
        "subagents",
        "title",
        "width",
        "windows",
    )

    def __init__(self, payload: Mapping[str, object]) -> None:
        agents = payload.get("subagents")
        self.subagents = sum(
            1
            for agent in (agents if isinstance(agents, list) else ())
            if _mapping(agent).get("status") == "running"
        )
        state = _text(payload.get("agent_state"))
        confirming = payload.get("tool_confirmation_pending") is True
        self.activity = self._activity(state, confirming) if state else None
        self.conversation_id = _text(payload.get("conversation_id"))
        self.email = _text(payload.get("email"))
        self.plan = _text(payload.get("plan_tier"))
        self.title = _text(payload.get("conversation_title"))
        self.cwd = _text(payload.get("cwd"))
        usage = _mapping(payload.get("context_window"))
        share = _number(usage.get("used_percentage"))
        used = _current_tokens(usage)
        if share is None or not used:
            self.context = None
        else:
            estimated = _tokens(usage.get("total_input_tokens"))
            self.context = Context(
                max(share, 0.0) / 100,
                estimated,
                used,
                _tokens(usage.get("context_window_size")),
            )
        model = _mapping(payload.get("model"))
        name = _text(model.get("id")) or _text(model.get("display_name"))
        third_party = bool(name) and not name.lower().startswith("gemini")
        self.windows = _windows(_mapping(payload.get("quota")), third_party)
        width = _number(payload.get("terminal_width"))
        self.width = int(width) if width and width > 0 else _DEFAULT_WIDTH

    def _activity(self, state: str, confirming: bool) -> Activity:
        # On agy 1.6.0 `tool_use` shows only while the agent waits for the user: a command that
        # needs approval (flagged `tool_confirmation_pending`) or a question. A command that runs
        # by itself stays `working`.
        if state == "error":
            return Activity.ERROR
        if confirming:
            return Activity.CONFIRM
        if state == "reviewing":
            return Activity.REVIEW
        if state == "tool_use":
            return Activity.INPUT
        if state in ("authenticating", "initializing"):
            return Activity.STARTING
        if state == "idle":
            return Activity.SUBAGENT if self.subagents else Activity.IDLE
        return Activity.WORKING


def parse(raw: str | bytes) -> Status | None:
    """The status in one payload; None unless it is a JSON object."""
    try:
        payload: object = json.loads(raw)
    except ValueError:
        return None
    return Status(payload) if isinstance(payload, dict) else None


def _cells(text: str) -> int:
    """How many terminal cells `text` takes: CJK characters take two, accents none."""
    total = 0
    for ch in _ANSI.sub("", text):
        if not unicodedata.combining(ch):
            total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def _clip(text: str, cells: int) -> str:
    if _cells(text) <= cells:
        return text
    kept: list[str] = []
    used = 1  # one cell stays free for the ellipsis
    for ch in text:
        used += _cells(ch)
        if used > cells:
            break
        kept.append(ch)
    return "".join(kept) + "…"


def _paint(text: str, *styles: str, color: bool) -> str:
    if not color or not text:
        return text
    return f"\x1b[{';'.join(_SGR[style] for style in styles)}m{text}\x1b[0m"


def _bar(share: float, hue: str, color: bool) -> str:
    filled = round(share * _BAR_CELLS)
    return _paint("█" * filled, hue, color=color) + _paint(
        "░" * (_BAR_CELLS - filled), "dim", color=color
    )


def _countdown(seconds: int) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    if days:
        return f"{days}天{hours}时"
    if hours:
        return f"{hours}时{rest // 60:02d}分"
    return f"{max(rest // 60, 1)}分"


def _badge(status: Status, color: bool) -> str:
    if status.activity is None:
        return ""
    glyph, label, hue = _LOOKS[status.activity]
    if status.activity is Activity.SUBAGENT:
        label = f"子代理×{status.subagents} {label}"
    elif status.subagents:
        label = f"{label} 子代理×{status.subagents}"
    styles = (hue, "bold") if status.activity in _STANDS_OUT else (hue,)
    return _paint(f"{glyph} {label}", *styles, color=color)


def _wan(tokens: int) -> str:
    return f"{tokens / _TOKENS_PER_WAN:.1f}万"


def _gauge(share: float, hue: str, color: bool, cells: int) -> str:
    """A bar filled in eighths of a cell: the context grows too slowly for whole cells to show."""
    full, part = divmod(round(_share(share) * cells * 8), 8)
    filled = "█" * full + _PARTIAL_CELLS[part]
    empty = _paint("░" * (cells - len(filled)), "dim", color=color)
    return _paint(filled, hue, color=color) + empty


def _context_details(context: Context) -> tuple[str, str]:
    """The tokens against the size agy compacts at, and, once that is near, how far it is."""
    if not context.compacts_at:
        return "", ""
    figures = f"{_wan(context.used)} / {_wan(context.compacts_at)}"
    gap = context.compacts_at - context.used
    if gap <= -_HINT_GRAIN:
        return figures, f"已超自动压缩线 {_wan(-gap)}"
    if gap >= _HINT_GRAIN and context.share >= _CONTEXT_CAUTION:
        return figures, f"离自动压缩还差 {_wan(gap)}"
    return figures, ""


def _context_row(context: Context, width: int, color: bool) -> str:
    """The prompt tokens line fitted to `width` cells: the hint first, then the bar."""
    share = context.share
    hue = "green" if share < _CONTEXT_CAUTION else "yellow" if share < _CONTEXT_DANGER else "red"
    styles = (hue, "bold") if hue == "red" else (hue,)
    figures, hint = _context_details(context)
    percent = _paint(f"{share * 100:.0f}%", *styles, color=color)

    def row(bar_cells: int, *details: str) -> str:
        bar = _gauge(share, hue, color, bar_cells) if bar_cells else ""
        head = " ".join(part for part in ("上下文", bar, percent) if part)
        return _SEPARATOR.join([head, *(part for part in details if part)])

    wide, narrow = _CONTEXT_BAR_CELLS
    hint = _paint(hint, *styles, color=color)
    rows = (row(wide, figures, hint), row(narrow, figures), row(0, figures), row(0))
    return next((line for line in rows if _cells(line) <= width), "")


def _limit(label: str, window: Window, color: bool) -> str:
    left = window.remaining
    hue = "green" if left >= 0.5 else "yellow" if left >= 0.2 else "red"
    text = f"{label} {_bar(left, hue, color)} 剩{left * 100:.0f}%"
    return f"{text} ↻{_countdown(window.resets_in)}" if window.resets_in > 0 else text


def _git_dir(folder: Path) -> Path | None:
    """The git directory of the repository holding `folder`: a linked worktree has a file here."""
    for candidate in (folder, *folder.parents)[:_GIT_SEARCH_DEPTH]:
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return dot_git
        if dot_git.is_file():
            target = dot_git.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
            return candidate / target  # an absolute target replaces the folder
    return None


def current_branch(directory: str) -> str:
    """The branch checked out in the repository holding `directory`; "" outside one.

    Reads `.git/HEAD` itself: asking `git` would start a process on every status update.
    """
    if not directory:
        return ""
    try:
        git_dir = _git_dir(Path(directory))
        head = git_dir.joinpath("HEAD").read_text(encoding="utf-8").strip() if git_dir else ""
    except OSError:
        return ""
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref:") else head[:7]


def _fit(segments: Sequence[str], title: str, width: int, color: bool) -> str:
    """The segments that fit in `width` cells, dropping from the end; then as much of `title`."""
    line, used = "", 0
    for segment in segments:
        extra = _cells(segment) + (len(_SEPARATOR) if line else 0)
        if used + extra > width:
            return line
        line += (_SEPARATOR if line else "") + segment
        used += extra
    room = width - used - len(_SEPARATOR)
    if title and line and room >= _MIN_TITLE_CELLS:
        shown = _clip(title, min(room, _MAX_TITLE_CELLS))
        line += _SEPARATOR + _paint(shown, "dim", color=color)
    return line


def _where(status: Status, branch: str) -> str:
    folder = Path(status.cwd).name or status.cwd
    return f"{folder} ({branch})" if folder and branch else folder


def tab_title(status: Status, branch: str) -> str:
    """The terminal title: a mark for what the session does, then the conversation or the folder.

    Empty when the payload does not say what the session does.
    """
    body = _clip(status.title or _where(status, branch), _TAB_CELLS)
    if status.activity is None or not body:
        return ""
    if status.activity is Activity.SUBAGENT:
        return f"● [{status.subagents}] {body}"
    return f"{_TAB_MARKS[status.activity]} {body}"


def render(
    status: Status, *, branch: str, elsewhere: frozenset[str], color: bool, width: int | None = None
) -> list[str]:
    """The HUD lines, without the usage indicators shown `elsewhere`: by agy itself or the caller.

    They fit the terminal `width` cells wide that shows them, by default the one the payload names.
    """
    width = max((width or status.width) - 1, 0)  # a line as wide as the terminal may wrap
    quota = [] if elsewhere & QUOTA_INDICATORS else [_limit(w, v, color) for w, v in status.windows]
    context = ""
    if status.context is not None and _CONTEXT_INDICATOR not in elsewhere:
        context = _context_row(status.context, width, color)
    where = _where(status, branch)
    account = f"{status.email} ({status.plan})" if status.email and status.plan else status.email
    identity = [_paint(part, "dim", color=color) for part in (account, where) if part]
    first = [part for part in (_badge(status, color), *quota) if part]
    if len(first) <= 1:  # too little for a line of its own, so it joins the identity line
        lines = [_fit(first + identity, status.title, width, color), context]
    else:
        lines = [_fit(first, "", width, color), context, _fit(identity, status.title, width, color)]
    return [line for line in lines if line]


def run(argv: Sequence[str], payload: bytes, environ: Mapping[str, str]) -> str:
    """The text for one status update; empty when there is nothing to show.

    `argv[1]` is `--title` to word the terminal title; otherwise, when given, it lists the usage
    indicators shown elsewhere, comma-separated: those the user switched on in agy's
    `usageIndicators`, and the quota when the program that started the session shows it.
    """
    status = parse(payload)
    if status is None:
        return ""
    if len(argv) > 1 and argv[1] == TAB_FLAG:
        # The branch is read only when the folder names the tab, which is when no conversation does.
        title = tab_title(status, "" if status.title else current_branch(status.cwd))
        return f"{title}\n" if title else ""
    elsewhere = frozenset(argv[1].split(",")) if len(argv) > 1 else frozenset()
    color = not environ.get("NO_COLOR")
    lines = render(status, branch=current_branch(status.cwd), elsewhere=elsewhere, color=color)
    return "".join(f"{line}\n" for line in lines)


def main() -> None:
    try:
        text = run(sys.argv, sys.stdin.buffer.read(), os.environ)
    except Exception:  # a HUD that fails shows nothing, never an error line in the status bar
        text = ""
    # agy stopped reading when this fails: there is no one left to show the text to.
    with contextlib.suppress(OSError):
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
