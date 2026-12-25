"""One set of usage numbers: the totals, their sum, and the averages worked out from them.

[INPUT]
- (无)
[OUTPUT]
- Usage: 一组请求数、各项 token、首字等待与输出用时，及其合计、缓存命中率与平均值
[POS] 用量的一组数字。报告、模型、账号、日期与总览都用同一份表示，相加不会丢字段。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Usage:
    requests: int = 0
    input: int = 0
    output: int = 0
    cache_read: int = 0
    # Part of the output: what the model spent thinking.
    thinking: int = 0
    # The requests whose wait for the first text is known, and how long they waited together.
    timed: int = 0
    wait_ms: int = 0
    # The tokens written by the requests whose writing time is known, and how long that took.
    streamed: int = 0
    stream_ms: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.requests + other.requests,
            self.input + other.input,
            self.output + other.output,
            self.cache_read + other.cache_read,
            self.thinking + other.thinking,
            self.timed + other.timed,
            self.wait_ms + other.wait_ms,
            self.streamed + other.streamed,
            self.stream_ms + other.stream_ms,
        )

    @property
    def wait_seconds(self) -> float | None:
        """How long a request waited for its first text on average; None when none was timed."""
        return self.wait_ms / self.timed / 1000 if self.timed else None

    @property
    def speed(self) -> float | None:
        """Tokens written per second while a model was writing; None when none was timed."""
        return self.streamed * 1000 / self.stream_ms if self.stream_ms else None

    @property
    def tokens(self) -> int:
        return self.input + self.output + self.cache_read

    @property
    def cache_hit(self) -> float | None:
        """The share of what was sent that came from the cache; None when nothing was sent."""
        sent = self.input + self.cache_read
        return self.cache_read / sent if sent else None
