"""What a migration from agy-bar would do, worked out from what is on disk.

The plan is a function of the files of both tools (and, when asked, of agy-bar's keychain items),
and writes nothing, so it is what the preview shows and what the real migration then carries out.
Nothing the user already has in agy管家 is ever overwritten: an account that is listed stays as
it is, and a setting already made keeps its value.

[INPUT]
- agylib.account_aliases::is_valid, load_aliases (POS: 账号别名)
- agylib.accounts::listed_as, load_accounts (POS: 账号与槽位仓库)
- agylib.agy_bar_files (POS: agy-bar 的文件布局与账号库)
- agylib.agy_bar_logins::Logins (POS: agy-bar 保存的登录)
- agylib.agy_bar_wiring::Footprint, footprint (POS: agy-bar 接入 agy 的位置)
- agylib.cli_env::Environment (POS: agy-core 命令的共用底座)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.hooks::editable (POS: agy 钩子配置)
- agylib.proxy::DEFAULT_BYPASS, LOOPBACK, ProxySetting, normalize_bypass (POS: 代理设置与注入)
- agylib.proxy_address::normalize (POS: 代理地址规则)
- agylib.rotation_groups::DEFAULT_GROUP, clean_name (POS: 轮换分组)
- agylib.terminal_setup::ensure_ready, plan_rc (POS: 终端命令)
[OUTPUT]
- Action / AccountPlan: 每个账号会怎样处理
- Options / Plan / build_plan: 迁移的选项、迁移计划、算出计划
[POS] 迁移计划。根据两个工具现有的文件算出迁移要做的事：导入哪些账号、沿用哪些设置、换掉哪些
      接入；只算不写，预览和正式迁移用的是同一份。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from agylib.account_aliases import is_valid, load_aliases
from agylib.accounts import listed_as, load_accounts
from agylib.agy_bar_files import (
    SHELL_MARKERS,
    Config,
    Layout,
    Slot,
    Slots,
    read_config,
    read_slots,
)
from agylib.agy_bar_logins import Logins
from agylib.agy_bar_wiring import Footprint, footprint
from agylib.cli_env import Environment
from agylib.errors import UserFacingError
from agylib.hooks import editable
from agylib.proxy import DEFAULT_BYPASS, LOOPBACK, ProxySetting, normalize_bypass
from agylib.proxy_address import normalize
from agylib.rotation_groups import DEFAULT_GROUP, clean_name
from agylib.terminal_setup import ensure_ready, plan_rc

_DEFAULT_WEIGHT = 50
_MAX_WEIGHT = 100
_ALREADY_HERE = "已经在 agy管家 里，没有改动"
_MANUAL_ONLY = "只在手动选择时使用（agy-bar 里它的权重是 0）"
_IN_KEYCHAIN = "登录保存在钥匙串里，正式迁移时才读取"
_REFUSED = (
    "没能读取钥匙串里的登录信息，所以没有做任何改动。请在 macOS 询问时选择「允许」，"
    "并先解锁钥匙串，然后再试一次"
)


class Action(str, Enum):
    ADD = "add"
    EXISTS = "exists"
    SKIP = "skip"
    # A login in the keychain, which a preview does not read.
    PENDING = "pending"


@dataclass(frozen=True)
class AccountPlan:
    """What becomes of one account of agy-bar's vault."""

    # How the account is called while its e-mail is not known: its alias, or the masked e-mail.
    name: str
    action: Action
    email: str = ""
    alias: str = ""
    # 0: no weight is set (the account weighs what any account weighs).
    weight: int = 0
    # The rotation group the account joins; empty: none.
    group: str = ""
    # The login as agy管家 keeps it; kept out of every report.
    payload: str = ""
    note: str = ""

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "action": self.action.value,
            "email": self.email,
            "alias": self.alias,
            "weight": self.weight,
            "group": self.group,
            "note": self.note,
        }


@dataclass(frozen=True)
class Options:
    # Only bring the accounts and settings over; agy-bar itself is left installed.
    accounts_only: bool = False
    # The group the accounts that take part in switching join; blank: as agy-bar had it.
    group: str = ""
    # Whether the logins agy-bar kept in the keychain may be read (macOS may ask the user).
    ask_keychain: bool = False


@dataclass(frozen=True)
class Plan:
    layout: Layout
    footprint: Footprint
    slots: Slots
    accounts: tuple[AccountPlan, ...]
    group: str
    # The proxy setting to save; None leaves the one agy管家 has.
    proxy: ProxySetting | None
    title_off: bool
    # Whether agy管家 takes the place of agy-bar in agy and the shell.
    switch_over: bool
    # The shell files that change.
    shell_files: tuple[Path, ...]
    # The user wrote an `agy` command of their own that does not run agy-auto: it stays, and the
    # terminal's `agy` does not go through agy管家 until they change it.
    custom_agy: bool
    notes: tuple[str, ...]
    # Why nothing may be done now, in plain words; empty when all is well.
    blocked: str = ""

    @property
    def found(self) -> bool:
        return self.footprint.present or bool(self.slots.items) or bool(self.slots.problem)


def _address(raw: str) -> str:
    try:
        return normalize(raw)
    except UserFacingError:
        return ""


def _bypass(entries: tuple[str, ...]) -> tuple[str, ...]:
    """The hosts that skip the proxy besides the machine itself (which agy管家 always adds)."""
    if not entries:
        return DEFAULT_BYPASS
    try:
        return normalize_bypass(item for item in entries if item.lower() not in LOOPBACK)
    except UserFacingError:
        return DEFAULT_BYPASS


def _carried_proxy(config: Config, shell_hook: bool, already_set: bool) -> ProxySetting | None:
    """The proxy setting agy-bar's user had in effect; None when there is nothing to carry.

    A proxy agy-bar was only left at its default for is carried when the user had its shell
    command, which is what put plain `agy` behind the proxy.
    """
    if already_set:
        return None
    bypass = _bypass(config.proxy_bypass)
    if config.proxy_mode == "off":
        return ProxySetting("off", "", bypass)
    if config.proxy_mode == "manual" and (url := _address(config.proxy_url)):
        return ProxySetting("manual", url, bypass)
    return ProxySetting("auto", "", bypass) if shell_hook else None


def _alias_of(wanted: str, taken: set[str]) -> tuple[str, str]:
    """The alias an account keeps, and the remark when it cannot."""
    if not wanted:
        return "", ""
    if not is_valid(wanted):
        return "", f"别名「{wanted}」没有沿用（别名不能只是数字，也不能含特殊符号）"
    if wanted.casefold() in taken:
        return "", f"别名「{wanted}」已经被别的账号用了，没有沿用"
    taken.add(wanted.casefold())
    return wanted, ""


def _settings_of(slot: Slot, group: str, taken: set[str]) -> tuple[str, int, str, str]:
    """The alias, weight and group an imported account gets, and what is said about them."""
    alias, remark = _alias_of(slot.alias, taken)
    weight = slot.weight if 1 <= slot.weight <= _MAX_WEIGHT else 0
    manual_only = slot.weight == 0
    remarks = [remark, _MANUAL_ONLY if manual_only else ""]
    return (
        alias,
        0 if weight == _DEFAULT_WEIGHT else weight,
        "" if manual_only else group,
        "；".join(item for item in remarks if item),
    )


def _accounts(
    slots: Slots,
    logins: Logins,
    listed: list[str],
    aliases: Mapping[str, str],
    group: str,
) -> tuple[tuple[AccountPlan, ...], int]:
    """Each account's plan, and how many logins the keychain refused to give."""
    taken = {alias.casefold() for alias in aliases.values()}
    planned: dict[str, str] = {}
    plans: list[AccountPlan] = []
    refused = 0
    for slot in slots.items:
        name = slot.alias or slot.masked_email or slot.id
        reading = logins.read(slot)
        if reading.later:
            alias, weight, joined, note = _settings_of(slot, group, taken)
            remark = "；".join(item for item in (_IN_KEYCHAIN, note) if item)
            plans.append(AccountPlan(name, Action.PENDING, "", alias, weight, joined, "", remark))
        elif reading.credential is None:
            refused += reading.refused
            plans.append(AccountPlan(name, Action.SKIP, note=f"没有导入：{reading.problem}"))
        elif (existing := listed_as(listed, reading.credential.email)) is not None:
            plans.append(AccountPlan(name, Action.EXISTS, existing, note=_ALREADY_HERE))
        elif (email := reading.credential.email).lower() in planned:
            note = f"和「{planned[email.lower()]}」是同一个账号，只导入一次"
            plans.append(AccountPlan(name, Action.SKIP, email, note=note))
        else:
            planned[email.lower()] = name
            alias, weight, joined, note = _settings_of(slot, group, taken)
            payload = reading.credential.payload
            plans.append(AccountPlan(name, Action.ADD, email, alias, weight, joined, payload, note))
    return tuple(plans), refused


def _notes(plan: Plan) -> tuple[str, ...]:
    notes: list[str] = []
    if plan.slots.problem:
        notes.append(plan.slots.problem)
    if plan.slots.unreadable:
        notes.append(
            f"账号库里有 {plan.slots.unreadable} 条记录读不懂，没有导入"
            "（它们仍在 agy-bar 的文件里）"
        )
    if any(item.action is Action.PENDING for item in plan.accounts):
        notes.append("有账号的登录保存在钥匙串里，正式迁移时才会读取，macOS 可能会请求你允许")
    if plan.switch_over:
        if plan.footprint.hook or plan.footprint.skills:
            notes.append(
                "agy管家 也有 /stats 用量统计，直接读 agy 还保存着的对话记录，过去的用量也算得出来"
            )
            notes.append(
                "和 agy-bar 的 /stats 不同的地方：数字会更大"
                "（agy 已清理的请求、为长对话做摘要的请求也算上了），"
                "输出速度把思考用掉的 tokens 也算进去、读数更高，不按对话计数，"
                "费用按内置价目估算、不联网更新"
            )
        if plan.footprint.settings:
            notes.append(
                "状态栏换成 agy管家 的三行信息：有状态、额度、上下文、账号和目录，"
                "没有 agy-bar 的费用、缓存倒计时、首字等待与速度、Git 增删、代理端口"
            )
        if plan.custom_agy:
            notes.append("你自己设置了 agy 命令，没有改动它，所以终端里的 agy 暂时还不经过 agy管家")
        if plan.shell_files:
            notes.append("已经打开的终端窗口请关掉重开，新的 agy 命令才会生效")
        notes.append("agy-bar 的账号库、设置和历史记录都原样保留，没有删除")
    return tuple(notes)


def _unready(env: Environment) -> str:
    """Why agy管家 cannot take agy-bar's place now, found before anything is touched."""
    try:
        editable(env.hooks_file)
        ensure_ready(env.terminal)
    except UserFacingError as exc:
        return str(exc)
    return ""


def build_plan(env: Environment, options: Options) -> Plan:
    """The plan for `env`'s home folder. Raises GroupError for a group name nobody can use."""
    layout = Layout(env.terminal.home)
    config, slots = read_config(layout), read_slots(layout)
    wiring = footprint(layout, env.terminal.environ, darwin=env.terminal.darwin)
    group = clean_name(options.group) or (DEFAULT_GROUP if config.auto_switch else "")
    accounts, refused = _accounts(
        slots,
        Logins(layout, env.agy_bar_keychain, ask_keychain=options.ask_keychain),
        load_accounts(env.accounts_file),
        load_aliases(env.account_aliases_file),
        group,
    )
    switch_over = wiring.present and not options.accounts_only
    rc = plan_rc(env.terminal, [SHELL_MARKERS]) if switch_over else None
    plan = Plan(
        layout=layout,
        footprint=wiring,
        slots=slots,
        accounts=accounts,
        group=group,
        proxy=_carried_proxy(config, bool(wiring.shell_files), env.proxy_file.exists()),
        title_off=not config.tab_title and not env.title_file.exists(),
        switch_over=switch_over,
        shell_files=tuple(dict.fromkeys([*(rc.texts if rc else ()), *wiring.shell_files])),
        custom_agy=bool(rc and rc.custom and not rc.runs_auto),
        notes=(),
        blocked=_REFUSED if refused else (_unready(env) if switch_over else ""),
    )
    return replace(plan, notes=_notes(plan))
