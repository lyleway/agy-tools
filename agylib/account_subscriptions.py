"""Each account's subscription and payment details, kept on this machine for the user to edit.

agy reports a plan name and quota windows but nothing about billing: no price, billing period,
next payment date or payment card. Those facts come from the user (from Google's subscription
page), so they live in a local file of their own and are never fetched or sent anywhere. The
payment card is only a label or the last digits; a full card number or security code is refused.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::ACCOUNT_SUBSCRIPTIONS_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, update_object (POS: 共享状态文件)
[OUTPUT]
- MAX_PLAN / MAX_PRICE / MAX_CARD / MAX_CARD_DIGITS: 套餐、金额与支付卡的长度限制
- Period / Subscription: 付款周期与一个账号的订阅档案
- load_subscriptions: 读取各账号保存的订阅档案
- set_subscription / forget: 保存或清空一个账号的订阅档案、账号移除时一并清掉
- SubscriptionError: 订阅档案不合要求或没能保存
[POS] 账号订阅档案。每个账号的套餐、金额与付款周期、下次付款日期和支付卡标签，由用户在本机填写。
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from agylib.errors import UserFacingError
from agylib.paths import ACCOUNT_SUBSCRIPTIONS_FILE
from agylib.state_file import read_object, update_object

Period = Literal["", "month", "year"]
PERIODS: tuple[Period, ...] = ("", "month", "year")

MAX_PLAN = 80
MAX_PRICE = 32
MAX_CARD = 60
# A label or the last digits only; more digits would mean a full card number.
MAX_CARD_DIGITS = 4

_EDIT_WAIT_SECONDS = 5.0
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NOT_SAVED = "没能保存账号订阅信息，请确认磁盘可以写入后再试"
_BUSY = "账号订阅信息正在被另一处修改，请稍后再试"


class SubscriptionError(UserFacingError):
    """Subscription details are invalid, or could not be saved."""


@dataclass(frozen=True)
class Subscription:
    """One account's local subscription and payment details; empty fields are not set."""

    plan: str = ""
    price: str = ""
    period: Period = ""
    next_payment: str = ""
    payment_card: str = ""

    @property
    def empty(self) -> bool:
        return not (
            self.plan or self.price or self.period or self.next_payment or self.payment_card
        )

    def to_json(self) -> dict[str, str]:
        return {
            "plan": self.plan,
            "price": self.price,
            "period": self.period,
            "next_payment": self.next_payment,
            "payment_card": self.payment_card,
        }


def _text(value: str, label: str, limit: int) -> str:
    cleaned = value.strip()
    if len(cleaned) > limit:
        raise SubscriptionError(f"{label}最多 {limit} 个字，且不能包含换行等控制字符")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise SubscriptionError(f"{label}不能包含换行等控制字符")
    return cleaned


def _period(value: str) -> Period:
    if value not in PERIODS:
        raise SubscriptionError("付款周期只能选按月或按年")
    return value


def _payment_date(value: str) -> str:
    text = value.strip()
    if text == "":
        return ""
    if _ISO_DATE.fullmatch(text) is None:
        raise SubscriptionError("下次付款日期要写成 YYYY-MM-DD，例如 2027-01-08")
    try:
        date.fromisoformat(text)
    except ValueError:
        raise SubscriptionError("下次付款日期不是有效的日期") from None
    return text


def _payment_card(value: str) -> str:
    cleaned = _text(value, "支付卡", MAX_CARD)
    if sum(char.isdigit() for char in cleaned) > MAX_CARD_DIGITS:
        raise SubscriptionError(
            "支付卡只写名称或尾号（如「招商银行 Visa 尾号 1234」），不要填完整卡号或安全码"
        )
    return cleaned


def _cleaned(
    plan: str,
    price: str,
    period: str,
    next_payment: str,
    payment_card: str,
) -> Subscription:
    return Subscription(
        _text(plan, "订阅套餐", MAX_PLAN),
        _text(price, "订阅金额", MAX_PRICE),
        _period(period),
        _payment_date(next_payment),
        _payment_card(payment_card),
    )


def _from_json(raw: object) -> Subscription | None:
    if not isinstance(raw, Mapping):
        return None
    values: dict[str, str] = {}
    for key in ("plan", "price", "period", "next_payment", "payment_card"):
        value = raw.get(key, "")
        if not isinstance(value, str):
            return None
        values[key] = value
    try:
        cleaned = _cleaned(
            values["plan"],
            values["price"],
            values["period"],
            values["next_payment"],
            values["payment_card"],
        )
    except SubscriptionError:
        return None
    return None if cleaned.empty else cleaned


def load_subscriptions(path: Path | None = None) -> dict[str, Subscription]:
    """Every account with saved subscription details; invalid or empty entries are ignored."""
    stored = read_object(path or ACCOUNT_SUBSCRIPTIONS_FILE) or {}
    loaded: dict[str, Subscription] = {}
    for email, raw in stored.items():
        subscription = _from_json(raw)
        if subscription is not None:
            loaded[email] = subscription
    return loaded


def set_subscription(
    email: str,
    *,
    plan: str = "",
    price: str = "",
    period: str = "",
    next_payment: str = "",
    payment_card: str = "",
    path: Path | None = None,
) -> Subscription:
    """Store `email`'s subscription, or remove the entry when every field is empty."""
    target = path or ACCOUNT_SUBSCRIPTIONS_FILE
    cleaned = _cleaned(plan, price, period, next_payment, payment_card)

    def change(stored: dict[str, object]) -> dict[str, Subscription]:
        kept = {
            other: details
            for other, raw in stored.items()
            if (details := _from_json(raw)) is not None and other != email
        }
        return kept if cleaned.empty else {**kept, email: cleaned}

    try:
        saved = update_object(
            target,
            lambda stored: {key: value.to_json() for key, value in change(stored).items()},
            _EDIT_WAIT_SECONDS,
        )
    except OSError as exc:
        raise SubscriptionError(_NOT_SAVED, str(exc)) from exc
    if not saved:
        raise SubscriptionError(_BUSY)
    _protect(target)
    return cleaned


def forget(email: str, path: Path | None = None) -> None:
    """Drop the subscription details of `email`, as when the account is removed."""
    target = path or ACCOUNT_SUBSCRIPTIONS_FILE
    if email in load_subscriptions(target):
        set_subscription(email, path=target)


def _protect(path: Path) -> None:
    """Keep the local file readable only by the user where the filesystem allows it."""
    with contextlib.suppress(OSError):
        path.chmod(0o600)
