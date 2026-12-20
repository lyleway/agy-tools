"""Protobuf wire format, read just far enough to find a few numbers in agy's records.

agy keeps each model request's usage as a protobuf message inside its conversation database. A
message is read into its fields by number; a field that comes twice keeps its first value, and
anything the bytes do not say clearly (a cut-off value, a group, a field number of zero) is an
error instead of a guess, so a record this code does not understand is never counted as zeros.

[INPUT]
- (无)
[OUTPUT]
- WireError: 字节不是一条能读懂的 protobuf 消息
- Fields: 一条消息的各字段（字段号 → 数字或字节串）
- decode: 把一条消息解成各字段
- number / message: 取一个数字字段、取一个嵌套的消息
[POS] 用量统计的最底层。只做「字节 → 字段」，不知道任何业务含义。
"""

from __future__ import annotations

Value = int | bytes
Fields = dict[int, Value]

_VARINT, _FIXED64, _BYTES, _FIXED32 = 0, 1, 2, 5
# A 64-bit value takes at most ten groups of seven bits.
_MAX_VARINT_BYTES = 10


class WireError(ValueError):
    """The bytes are not a protobuf message this reader can follow."""


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    for shift in range(0, 7 * _MAX_VARINT_BYTES, 7):
        if pos >= len(data):
            raise WireError("数据在一个数字中间结束")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
    raise WireError("数字太长")


def _take(data: bytes, pos: int, size: int) -> tuple[bytes, int]:
    end = pos + size
    if end > len(data):
        raise WireError("数据比它声明的短")
    return data[pos:end], end


def decode(data: bytes) -> Fields:
    """The fields of one message. Raises WireError when `data` is not one."""
    fields: Fields = {}
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, kind = key >> 3, key & 7
        if number == 0:
            raise WireError("字段号为零")
        value: Value
        if kind == _VARINT:
            value, pos = _varint(data, pos)
        elif kind == _BYTES:
            size, pos = _varint(data, pos)
            value, pos = _take(data, pos, size)
        elif kind == _FIXED64:
            value, pos = _take(data, pos, 8)
        elif kind == _FIXED32:
            value, pos = _take(data, pos, 4)
        else:
            raise WireError(f"不认识的字段类型 {kind}")
        fields.setdefault(number, value)
    return fields


def number(fields: Fields, key: int) -> int:
    """The whole number in field `key`; 0 when it is missing or holds something else."""
    value = fields.get(key)
    return value if isinstance(value, int) else 0


def message(fields: Fields, key: int) -> Fields | None:
    """The message nested in field `key`; None when it is missing or holds a number."""
    value = fields.get(key)
    return decode(value) if isinstance(value, bytes) else None
