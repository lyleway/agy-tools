"""One model request as agy recorded it: when it was, which model ran and how many tokens it took.

Only numbers and model names are read; the text of a conversation is never looked at. The field
numbers are those of agy 1.6's own records. A record that has no usage is no request (None); one
that has usage this code cannot place in time or that holds a count no request can reach is an
error, never a guess, so it is counted as unreadable instead of as a request.

[INPUT]
- agylib.stats_wire::Fields, WireError, decode, message, number (POS: protobuf 字段读取)
[OUTPUT]
- Call: 一次模型请求的时间、模型编号、各项 token 数，以及首字等待与输出用时
- ModelName: 一个模型的显示名与计价用的标识
- read_call: 从一条步骤记录里读出一次请求；没有用量则是 None
- read_model_name: 从一条生成记录里读出「模型编号 → 名字」
- unknown_model: 记录里查不到名字的模型
- plain_model_id: 去掉思考强度后的模型 id
[POS] 用量记录的含义。把 agy 自己保存的字节翻译成一次请求的几个数字。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agylib.stats_wire import Fields, WireError, decode, message, number

# A step's metadata: when the request began, when its first text came, when its text ended, when
# it was done, its usage.
_CREATED, _FIRST_TEXT, _FINISHED_GENERATING, _COMPLETED, _USAGE = 1, 6, 7, 8, 9
# The usage: the model's number, tokens read fresh, tokens written, tokens read from the cache,
# and, within the written ones, those spent thinking.
_MODEL, _INPUT, _OUTPUT, _CACHE_READ, _THINKING = 1, 2, 3, 5, 10
_SECONDS, _NANOS = 1, 2
# A generation record: its one inner message holds the model's number, usage, id and display name.
_GENERATION_BODY = 1
_BODY_MODEL, _BODY_USAGE, _BODY_ID, _BODY_LABEL = 3, 4, 19, 21

# 2020-01-01 and 2100-01-01 (UTC): a time outside them is a damaged field, not a request.
_MIN_TIME_MS = 1_577_836_800_000
_MAX_TIME_MS = 4_102_444_800_000
# No single request takes a billion tokens; a count beyond that is a damaged field.
_MAX_TOKENS = 1_000_000_000
# A wait or a stream of more than ten minutes is a damaged clock, not a slow model.
_MAX_SPAN_MS = 600_000
# Text that came in less than this was not streamed, so says nothing of how fast a model writes.
_MIN_STREAM_MS = 400
# No model writes faster than this (tokens per second); a "speed" beyond it is text that arrived
# all at once, or a clock that is wrong.
_MAX_SPEED = 600
_MAX_NAME_LENGTH = 160

_EFFORT_LABEL = re.compile(r"\s*\((?:low|medium|high|xhigh|max|latest)\)\s*$", re.IGNORECASE)
_EFFORT_ID = re.compile(r"-(?:tiered-)?(?:low|medium|high|xhigh|max)$")
_PLACEHOLDER = re.compile(r"^(?:MODEL_PLACEHOLDER_|unknown$|Model #\d+$)", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class Call:
    time_ms: int
    model: int
    input: int
    output: int
    cache_read: int
    thinking: int
    # Milliseconds from the request until its first text came, and how long the text then took to
    # come; 0 when the record gives no time that can be believed.
    wait_ms: int = 0
    stream_ms: int = 0


@dataclass(frozen=True, slots=True)
class ModelName:
    label: str
    # The model's id without its effort level ("claude-sonnet-5-5"), "" when the record has none.
    key: str


def unknown_model(model: int) -> ModelName:
    return ModelName(f"未知模型 #{model}", "")


def _stamp_ms(step: Fields, field: int) -> int:
    """The time in field `field` as milliseconds since 1970; 0 when it is missing."""
    stamp = message(step, field)
    if stamp is None:
        return 0
    return number(stamp, _SECONDS) * 1000 + number(stamp, _NANOS) // 1_000_000


def _time_ms(step: Fields) -> int:
    for field in (_COMPLETED, _FINISHED_GENERATING, _CREATED):
        if (ms := _stamp_ms(step, field)) > 0:
            return ms
    return 0


def _timing(step: Fields, output: int) -> tuple[int, int]:
    """The wait for the first text and the time the `output` tokens took, each 0 if unbelievable."""
    created, first = _stamp_ms(step, _CREATED), _stamp_ms(step, _FIRST_TEXT)
    if not first or first < created:
        return 0, 0
    wait = first - created if created and first - created <= _MAX_SPAN_MS else 0
    stream = (_stamp_ms(step, _FINISHED_GENERATING) or _stamp_ms(step, _COMPLETED)) - first
    # `output * 1000 / stream` is tokens per second, compared without dividing.
    streamed = (
        output > 0
        and _MIN_STREAM_MS <= stream <= _MAX_SPAN_MS
        and output * 1000 < _MAX_SPEED * stream
    )
    return wait, stream if streamed else 0


def read_call(metadata: bytes) -> Call | None:
    """The request a step's metadata records; None when it records none. Raises WireError."""
    step = decode(metadata)
    usage = message(step, _USAGE)
    if usage is None:
        return None
    tokens = (number(usage, _INPUT), number(usage, _OUTPUT), number(usage, _CACHE_READ))
    if not any(tokens):
        return None
    if max(tokens) > _MAX_TOKENS:
        raise WireError("token 数大得不可能")
    time_ms = _time_ms(step)
    if not _MIN_TIME_MS <= time_ms <= _MAX_TIME_MS:
        raise WireError("没有可信的时间")
    thinking = min(number(usage, _THINKING), tokens[1])
    wait_ms, stream_ms = _timing(step, tokens[1])
    return Call(time_ms, number(usage, _MODEL), *tokens, thinking, wait_ms, stream_ms)


def _text(fields: Fields, key: int) -> str:
    value = fields.get(key)
    if not isinstance(value, bytes) or not 0 < len(value) <= _MAX_NAME_LENGTH:
        return ""
    text = value.decode("utf-8", errors="replace").strip()
    return "" if _CONTROL.search(text) or _PLACEHOLDER.match(text) else text


def plain_model_id(model_id: str) -> str:
    """The id in lower case without an effort level, which is no other model: `x-high` is `x`."""
    key = model_id.lower()
    while (stripped := _EFFORT_ID.sub("", key)) != key:
        key = stripped
    return key


def read_model_name(generation: bytes) -> tuple[int, ModelName] | None:
    """The model number a generation record ran on and its name; None when it gives neither."""
    try:
        body = message(decode(generation), _GENERATION_BODY)
        if body is None:
            return None
        model = number(body, _BODY_MODEL)
        if not model and (usage := message(body, _BODY_USAGE)) is not None:
            model = number(usage, _MODEL)
    except WireError:
        return None
    key = plain_model_id(_text(body, _BODY_ID))
    label = _EFFORT_LABEL.sub("", _text(body, _BODY_LABEL)).strip() or key
    return (model, ModelName(label, key)) if model and label else None
