"""Where agy-bar keeps its files, and what it left in them.

agy-bar is another tool for the same `agy`: it installs itself under the user's home folder and
keeps its accounts there. This module only reads, and knows the layout of agy-bar 1.5, so that a
migration can show what it would do before any file is touched.

[INPUT]
- agylib.shell_rc::Markers (POS: shell 启动文件)
[OUTPUT]
- Layout: agy-bar 的文件在家目录下的位置
- Config / read_config: agy-bar 的设置里迁移用得到的几项
- Slot / Slots / read_slots: 它的账号库里的账号记录
- parse_object / read_object_file: 读取 JSON 对象（文件开头的 BOM 照常处理）
- HOOK_NAME / KEYCHAIN_SERVICE / RUNTIME_MARK / SHELL_MARKERS / SHIM_MARKER / SKILL_MARKER /
  SKILL_NAMES: agy-bar 留在各处的标记
[POS] agy-bar 的文件布局与账号库。迁移时认出它装了什么、存了哪些账号，只读不写。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agylib.shell_rc import Markers

# The name of the hook agy-bar registers in agy's hooks file, and the skills it puts in agy's
# global skills folder (each file carries SKILL_MARKER, so the user's own skills are told apart).
HOOK_NAME = "agy-bar-tui"
SKILL_NAMES = ("agy-bar", "stats", "swap")
SKILL_MARKER = "<!-- agy-bar: managed skill -->"
SHIM_MARKER = "agy-bar: managed shim"
SHELL_MARKERS = Markers("# >>> agy-bar proxy >>>", "# <<< agy-bar proxy <<<")
# Every command agy-bar registers in agy's settings or hooks runs a script of its own runtime.
RUNTIME_MARK = "/.gemini/config/agy-bar/app/"
# Logins agy-bar did not keep in its own file are items of this keychain service, one per account.
KEYCHAIN_SERVICE = "agy-bar-account"

_INDEX_VERSION = 1
_DEFAULT_WEIGHT = 50
_MAX_WEIGHT = 100
_PROXY_MODES = ("auto", "manual", "off")
_UNREADABLE_INDEX = "agy-bar 的账号库打不开，或不是认得的格式，所以没有导入账号（它的文件原样保留）"


@dataclass(frozen=True)
class Layout:
    """Where agy-bar and agy keep their files, as agy-bar lays them out under one home folder."""

    home: Path

    @property
    def settings_file(self) -> Path:
        return self.home / ".gemini" / "antigravity-cli" / "settings.json"

    @property
    def hooks_file(self) -> Path:
        return self.home / ".gemini" / "config" / "hooks.json"

    @property
    def skills_dir(self) -> Path:
        return self.home / ".gemini" / "skills"

    @property
    def config_dir(self) -> Path:
        return self.home / ".gemini" / "config" / "agy-bar"

    @property
    def app_dir(self) -> Path:
        return self.config_dir / "app"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.json"

    @property
    def previous_settings_file(self) -> Path:
        """What the user's own status line and title were before agy-bar replaced them."""
        return self.config_dir / "previous-statusline.json"

    @property
    def index_file(self) -> Path:
        return self.config_dir / "accounts" / "index.json"

    @property
    def vault_file(self) -> Path:
        return self.config_dir / "accounts" / "vault.json"

    @property
    def shim(self) -> Path:
        return self.home / ".local" / "bin" / "agy-bar"

    def skill_file(self, name: str) -> Path:
        return self.skills_dir / name / "SKILL.md"


@dataclass(frozen=True)
class Config:
    """The settings of agy-bar a migration carries over (the rest is its own look)."""

    proxy_mode: str = "auto"
    proxy_url: str = ""
    # Empty when agy-bar kept its default list.
    proxy_bypass: tuple[str, ...] = ()
    tab_title: bool = True
    # Whether the user let it switch accounts by itself when a quota ran out.
    auto_switch: bool = False


@dataclass(frozen=True)
class Slot:
    """One account in agy-bar's vault."""

    id: str
    alias: str
    masked_email: str
    # What agy-bar prefers the account by, 0 for one that is only ever chosen by hand.
    weight: int
    # Where the login is: its own vault file, or the keychain.
    storage: str


@dataclass(frozen=True)
class Slots:
    items: tuple[Slot, ...] = ()
    # Records that could not be read, and why the whole vault could not be.
    unreadable: int = 0
    problem: str = ""


def parse_object(text: str) -> dict[str, object] | None:
    """The JSON object `text` holds; None when it is something else."""
    try:
        raw: object = json.loads(text.removeprefix("\ufeff"))
    except ValueError:
        return None
    return raw if isinstance(raw, dict) else None


def read_object_file(path: Path) -> dict[str, object] | None:
    try:
        return parse_object(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_config(layout: Layout) -> Config:
    """The settings; every missing or unusable one is agy-bar's own default."""
    raw = read_object_file(layout.config_file) or {}
    proxy = raw.get("proxy")
    proxy = proxy if isinstance(proxy, dict) else {}
    mode, url, bypass = proxy.get("mode"), proxy.get("url"), proxy.get("bypass")
    return Config(
        proxy_mode=mode if isinstance(mode, str) and mode in _PROXY_MODES else "auto",
        proxy_url=url if isinstance(url, str) else "",
        proxy_bypass=(
            tuple(item for item in bypass if isinstance(item, str))
            if isinstance(bypass, list)
            else ()
        ),
        tab_title=raw.get("tabTitle") is not False,
        auto_switch=raw.get("autoSwitchOnLimit") is True or raw.get("autoHandoff") is True,
    )


def _weight(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAX_WEIGHT:
        return value
    return _DEFAULT_WEIGHT


def _slot(item: object) -> Slot | None:
    if not isinstance(item, dict):
        return None
    ident, alias, masked = item.get("id"), item.get("alias"), item.get("maskedEmail")
    if not isinstance(ident, str) or not ident or not isinstance(alias, str):
        return None
    return Slot(
        ident,
        alias,
        masked if isinstance(masked, str) else "",
        _weight(item.get("weight")),
        str(item.get("storageBackend") or "file"),
    )


def read_slots(layout: Layout) -> Slots:
    """The accounts in the vault; none when agy-bar never saved one."""
    if not layout.index_file.exists():
        return Slots()
    index = read_object_file(layout.index_file)
    accounts = index.get("accounts") if index else None
    if index is None or index.get("version") != _INDEX_VERSION or not isinstance(accounts, list):
        return Slots(problem=_UNREADABLE_INDEX)
    found = tuple(slot for item in accounts if (slot := _slot(item)) is not None)
    return Slots(found, len(accounts) - len(found))
