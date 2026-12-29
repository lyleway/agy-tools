"""How strongly an account is preferred when automatic switching has several to choose from.

The weight is the user's preference between accounts that may take over; outside the six-hour
weekly-reset window a higher weight is tried first, while an earlier weekly reset inside that
window takes precedence (see `ranking.rank`). Every account weighs the same until the user says
otherwise, so nothing changes unless a weight is set. Whether an account takes part in automatic
switching at all is decided by the rotation groups alone: an account in no group is used only when
chosen by hand.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNT_WEIGHTS_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, update_object (POS: 共享状态文件)
[OUTPUT]
- DEFAULT_WEIGHT / MIN_WEIGHT / MAX_WEIGHT: 权重的默认值与范围
- load_weights: 读取各账号设置过的权重（没设置过的不在其中）
- set_weight / forget: 设置一个账号的权重、账号移除时一并清掉
- WeightError: 权重不合要求或没能保存
[POS] 账号权重。自动换号中账号的权重偏好：6 小时周重置窗口外权重高者先试，窗口内更早的
      周重置压过权重。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from agylib.errors import UserFacingError
from agylib.paths import ACCOUNT_WEIGHTS_FILE
from agylib.state_file import read_object, update_object

DEFAULT_WEIGHT = 50
MIN_WEIGHT = 1
MAX_WEIGHT = 100
# An edit is one read and one write of a small file, so another one waits only a moment.
_EDIT_WAIT_SECONDS = 5.0
_NOT_SAVED = "没能保存账号权重，请确认磁盘可以写入后再试"
_BUSY = "账号权重正在被另一处修改，请稍后再试"


class WeightError(UserFacingError):
    """A weight is not usable, or the weights could not be saved."""


def _valid(stored: Mapping[str, object]) -> dict[str, int]:
    return {
        email: weight
        for email, weight in stored.items()
        if isinstance(weight, int)
        and not isinstance(weight, bool)
        and MIN_WEIGHT <= weight <= MAX_WEIGHT
    }


def load_weights(path: Path | None = None) -> dict[str, int]:
    """The weight of every account that has one set; an entry that is no valid weight is ignored."""
    return _valid(read_object(path or ACCOUNT_WEIGHTS_FILE) or {})


def set_weight(email: str, weight: int, path: Path | None = None) -> int:
    """Give `email` this weight; the default weight is kept as no entry at all."""
    if not MIN_WEIGHT <= weight <= MAX_WEIGHT:
        raise WeightError(
            f"权重要在 {MIN_WEIGHT} 到 {MAX_WEIGHT} 之间；不想让账号参与自动换号，"
            "请把它移出轮换分组"
        )
    _edit(path or ACCOUNT_WEIGHTS_FILE, email, None if weight == DEFAULT_WEIGHT else weight)
    return weight


def forget(email: str, path: Path | None = None) -> None:
    """Drop the weight of `email`, as when the account is removed."""
    path = path or ACCOUNT_WEIGHTS_FILE
    if email in load_weights(path):
        _edit(path, email, None)


def _edit(path: Path, email: str, weight: int | None) -> None:
    """Replace the weight of `email` (None: remove it); edits take turns so none is lost."""

    def change(stored: dict[str, object]) -> dict[str, int]:
        kept = {other: value for other, value in _valid(stored).items() if other != email}
        return kept if weight is None else {**kept, email: weight}

    try:
        saved = update_object(path, change, _EDIT_WAIT_SECONDS)
    except OSError as exc:
        raise WeightError(_NOT_SAVED, str(exc)) from exc
    if not saved:
        raise WeightError(_BUSY)
