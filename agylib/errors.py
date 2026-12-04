"""Failures that are worded for the person using the app.

[INPUT] 无项目内依赖
[OUTPUT]
- UserFacingError / AccountError: 文案给用户，detail 给日志
- ProbeCancelledError: 探测被调用方中止
- with_detail: 把技术原因附在文案之后
[POS] 面向用户的错误。带用户可读文案与技术细节的异常基类与账号凭据错误。
"""

from __future__ import annotations


def with_detail(message: str, detail: str) -> str:
    """The message followed by its technical cause, for the journal and the terminal tools."""
    return f"{message}（{detail}）" if detail else message


class UserFacingError(RuntimeError):
    """`str(error)` says what happened and what to do, in plain words.

    `detail` keeps the technical cause for the journal; the app never shows it.
    """

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail

    def for_journal(self) -> str:
        return with_detail(str(self), self.detail)


class AccountError(UserFacingError):
    """Reading, writing, verifying, or locking an account store entry failed."""


class ProbeCancelledError(Exception):
    """The refresh that asked for a probe was abandoned: its answer is no longer wanted."""
