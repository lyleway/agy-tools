"""Which agy invocations the supervisor may take over, and how to resume one.

[INPUT] 无项目内依赖
[OUTPUT]
- should_supervise: 本次调用是否由监管器接管
- has_flag: 命令行是否设置了某个选项
- resume_args: 续接会话的参数，可显式指定模型，也可不带第一条消息
[POS] 命令行参数判定。判断哪些 agy 调用可由监管器接管，并生成续接会话所需的参数。
"""

from __future__ import annotations

from collections.abc import Sequence

# From `agy --help`: print mode, help/version output, and the subcommands. None of
# these is a long-lived interactive session.
_PASSTHROUGH_FLAGS = frozenset({"p", "print", "prompt", "h", "help", "version"})
_SUBCOMMANDS = frozenset(
    {
        "acp",
        "agent",
        "agents",
        "changelog",
        "help",
        "install",
        "mcp",
        "mic-serve",
        "models",
        "plugin",
        "plugins",
        "remote-control",
        "update",
    }
)
# Flags that pick which conversation to open or what to send first. A resumed
# session names its conversation and first message itself (`--new-project` would
# create a second project for the same conversation).
_SESSION_FLAGS = frozenset(
    {"c", "continue", "conversation", "i", "prompt-interactive", "new-project"}
)
_SESSION_FLAGS_WITH_VALUE = frozenset({"conversation", "i", "prompt-interactive"})
_MODEL_FLAG = "model"


def _flag_name(token: str) -> str | None:
    """Go-style flag name for `-x`, `--x`, `-x=v`, `--x=v`; None for other tokens."""
    if not token.startswith("-") or token in ("-", "--"):
        return None
    return token.lstrip("-").split("=", 1)[0]


def has_flag(args: Sequence[str], name: str) -> bool:
    """Whether `args` set the flag `name` (`--name`, `-name`, with or without `=value`)."""
    return any(_flag_name(token) == name for token in args)


def should_supervise(args: Sequence[str], interactive: bool) -> bool:
    """True for a long-lived interactive session on a terminal.

    Ambiguity resolves to False: an unsupervised agy behaves exactly as before.
    """
    if not interactive:
        return False
    for token in args:
        name = _flag_name(token)
        if name in _PASSTHROUGH_FLAGS or (name is None and token in _SUBCOMMANDS):
            return False
    return True


def resume_args(
    args: Sequence[str], conversation_id: str, prompt: str | None, *, model: str | None = None
) -> list[str]:
    """Arguments that reopen `conversation_id` and send `prompt` (none: just reopen it).

    Other options are kept. A given `model` replaces the one in `args`: the account the session
    moves to may default to another model, so the session's own is passed explicitly rather than
    left to agy.
    """
    dropped, valued = _SESSION_FLAGS, _SESSION_FLAGS_WITH_VALUE
    pinned: list[str] = []
    if model is not None:
        dropped, valued = dropped | {_MODEL_FLAG}, valued | {_MODEL_FLAG}
        pinned = [f"--{_MODEL_FLAG}", model]
    kept: list[str] = []
    skip_value = False
    for token in args:
        if skip_value:
            skip_value = False
            continue
        name = _flag_name(token)
        if name in dropped:
            skip_value = name in valued and "=" not in token
            continue
        kept.append(token)
    first_message = ["-i", prompt] if prompt is not None else []
    return [*kept, *pinned, f"--conversation={conversation_id}", *first_message]
