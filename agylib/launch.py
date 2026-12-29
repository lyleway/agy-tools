"""Starting agy on a chosen account, and proving which account it really signed in as.

agy reads the keychain slot once, at startup, so a session is pinned to an account by
putting that login into the slot, starting agy, and waiting until agy's own log says it
signed in as the expected e-mail. Only then is the slot given back: other tools (and other
sessions starting at the same time) see the slot exactly as they left it.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.catalog::ModelCatalog (POS: 每账号模型清单)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.quota::AccountQuota (POS: 额度模型与解析)
- agylib.rotation_groups::RotationGroups (POS: 轮换分组)
- agylib.selection::need_of, rank (POS: 换号选择)
[OUTPUT]
- choose_account: 选定起始账号，自动轮换时只在所选分组里按 ranking.rank 排序（6 小时内
  最早周重置优先，否则权重优先，并列按合格额度与紧迫度），只考虑提供所选模型的账号
- auto_group: 解析 `auto:<分组>`，得到会话轮换所在的分组
- Anchor / wait_authenticated: 起始账号与登录确认
- put_back: 归还槽位
- LaunchError: 启动失败
[POS] 会话启动。按所选账号（或所选分组内自动选择）启动 agy，以 agy 自己的日志确认登录的账号，
      确认后才归还槽位。
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib.accounts import AccountStore
from agylib.catalog import ModelCatalog
from agylib.errors import UserFacingError
from agylib.quota import AccountQuota
from agylib.rotation_groups import RotationGroups
from agylib.selection import need_of, rank

# A session that rotates inside one group is asked for as `auto:<group>`; any other spec is an
# e-mail.
_AUTO_PREFIX = "auto:"

_SIGNED_IN = re.compile(r"OAuth: authenticated successfully as (\S+)")
_LOG_POLL_SECONDS = 0.02


class LaunchError(UserFacingError):
    """The session could not be started on the requested account."""


@dataclass(frozen=True)
class Anchor:
    """The account a session starts on, and the agy log that confirms it."""

    email: str
    log_file: Path

    def discard_stale_log(self) -> None:
        """Forget a log from an earlier run: its sign-in line would answer for this start."""
        self.log_file.unlink(missing_ok=True)


def auto_group(spec: str) -> str | None:
    """The rotation group an automatic session (`auto:<group>`) moves in; None for an account."""
    return spec.removeprefix(_AUTO_PREFIX) if spec.startswith(_AUTO_PREFIX) else None


def choose_account(
    spec: str,
    model: str,
    accounts: Sequence[str],
    groups: RotationGroups,
    known: Mapping[str, AccountQuota],
    catalog: ModelCatalog,
    weights: Mapping[str, int],
) -> str:
    """The account to start on: `spec` itself, or for `auto:<group>` the group's first in `rank`.

    An automatic start only considers accounts that offer `model`: agy refuses to start on one
    that does not.
    """
    need = need_of(model, catalog, accounts)
    if (group := auto_group(spec)) is None:
        if spec not in accounts:
            raise LaunchError(f"账号 {spec} 不在账号列表中")
        if catalog.models(spec) is not None and not need.capable([spec], catalog):
            raise LaunchError(f"账号 {spec} 不支持 {need.label}，请换一个模型或账号")
        return spec
    members = groups.members.get(group, ())
    if len(members) < 2:
        raise LaunchError(f"分组「{group}」里不足 2 个账号，无法自动轮换，请先在账号管理中设置")
    candidates = need.capable(members, catalog)
    if not candidates:
        raise LaunchError(f"分组「{group}」里的账号都不支持 {need.label}，请换一个模型或分组")
    return rank(candidates, "", known, need.family, weights, now=time.time())[0]


def _signed_in_as(log_file: Path) -> str | None:
    """Return the newest authenticated email recorded in `log_file`, if any."""
    try:
        text = log_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    matches = _SIGNED_IN.findall(text)
    return matches[-1] if matches else None


def wait_authenticated(
    child: subprocess.Popen[bytes],
    anchor: Anchor,
    *,
    timeout: float,
    stop: Callable[[], bool],
) -> None:
    """Block until agy reports the account it signed in as; it must be the anchor's.

    Returns early, without a verdict, when `stop()` says the session is being closed.
    """
    deadline = time.monotonic() + timeout
    while (signed_in := _signed_in_as(anchor.log_file)) is None:
        if stop():
            return
        if child.poll() is not None:
            raise LaunchError("agy 启动后立即退出，请重试")
        if time.monotonic() >= deadline:
            raise LaunchError("等待账号登录超时，请检查网络后重试")
        time.sleep(_LOG_POLL_SECONDS)
    if signed_in.lower() != anchor.email.lower():
        raise LaunchError(f"登录的账号（{signed_in}）与所选账号不一致，已取消启动")


def put_back(store: AccountStore, original: str | None, settle: float) -> None:
    """Return the slot to `original` once agy's own start-up write-back has landed.

    agy stores the token it refreshed at startup into the slot; that write must not
    arrive after the slot was handed back. The caller holds the slot lock.
    """
    time.sleep(settle)
    if original is not None and store.slot_raw() != original:
        store.write_slot(original)
