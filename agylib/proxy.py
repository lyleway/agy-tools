"""The proxy agy goes through, so that the user needs no TUN mode.

Three modes: `auto` looks for the proxy the user already runs each time agy starts, `manual` uses
the address the user typed, and `off` leaves the network settings of the process alone. Whichever
mode is set, a proxy the environment already names wins: whoever started the process (a shell
profile, the app's session dialog) knows more about it than a setting meant for every session.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::PROXY_FILE (POS: 文件路径常量)
- agylib.proxy_address::normalize (POS: 代理地址规则)
- agylib.proxy_detect::Candidate, detect (POS: 代理探测)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- ProxySetting / Resolution / Mode / Source: 代理设置与此刻的取舍结果
- load / save: 读取、保存代理设置
- normalize_bypass: 校验直连名单
- resolve: 此刻该用哪个代理，以及它从哪里来
- inject / with_proxy: 把代理写进要启动的进程的环境
- environment_proxy: 环境中已经设置的代理地址
[POS] 代理设置与注入。所有会联网的 agy 进程在启动前都经此取得代理环境变量，终端与桌面应用共用
      同一份设置。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agylib import proxy_detect
from agylib.errors import UserFacingError
from agylib.paths import PROXY_FILE
from agylib.proxy_address import normalize
from agylib.proxy_detect import Candidate
from agylib.state_file import read_object, replace_object

Mode = Literal["auto", "manual", "off"]
MODES: tuple[Mode, ...] = ("auto", "manual", "off")
Source = Literal["environment", "saved", "system", "local"]
Detector = Callable[[], Sequence[Candidate]]

# The machine itself never goes through the proxy, whatever the user lists.
LOOPBACK = ("127.0.0.1", "localhost", "::1")
# Local-network names a proxy cannot resolve; the user may replace the list.
DEFAULT_BYPASS = (".local",)

# The order agy's HTTPS traffic would look them up in.
_ENV_KEYS = ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy")
_NO_PROXY_KEYS = ("NO_PROXY", "no_proxy")
# A domain (leading dot or `*.` for its subdomains), an IP, `host:port`, or a network `ip/bits`.
_BYPASS_ENTRY = re.compile(r"[A-Za-z0-9*._:\[\]-]{1,253}(?:/\d{1,3})?")
_MAX_BYPASS = 64
_NOT_SAVED = "没能保存代理设置，请确认磁盘可以写入后再试"


@dataclass(frozen=True, slots=True)
class ProxySetting:
    mode: Mode = "off"
    # Used by the manual mode only.
    url: str = ""
    # Hosts that skip the proxy besides the machine itself.
    bypass: tuple[str, ...] = DEFAULT_BYPASS


@dataclass(frozen=True, slots=True)
class Resolution:
    """The proxy a process would use; `url` is empty when it goes without one."""

    url: str = ""
    source: Source | None = None


def normalize_bypass(entries: Iterable[str]) -> tuple[str, ...]:
    """`entries` checked and without repeats, or UserFacingError naming the one that is wrong."""
    kept: dict[str, str] = {}
    for raw in entries:
        entry = raw.strip()
        if not entry:
            continue
        if not _BYPASS_ENTRY.fullmatch(entry):
            raise UserFacingError(
                f"直连名单里的“{entry}”写法不对，请填写域名（如 .corp.com）、"
                "IP 或网段（如 10.0.0.0/8），多个用逗号隔开"
            )
        kept.setdefault(entry.lower(), entry)
    if len(kept) > _MAX_BYPASS:
        raise UserFacingError(f"直连名单最多 {_MAX_BYPASS} 项")
    return tuple(kept.values())


def load(path: Path) -> ProxySetting:
    """The saved setting; whatever is missing or unreadable in it takes its default."""
    raw = read_object(path) or {}
    return ProxySetting(
        mode=_saved_mode(raw.get("mode")),
        url=_saved_url(raw.get("url")),
        bypass=_saved_bypass(raw.get("bypass")),
    )


def save(path: Path, setting: ProxySetting) -> None:
    try:
        replace_object(
            path,
            {"mode": setting.mode, "url": setting.url, "bypass": list(setting.bypass)},
        )
    except OSError as exc:
        raise UserFacingError(_NOT_SAVED, str(exc)) from exc


def _saved_mode(value: object) -> Mode:
    for mode in MODES:
        if value == mode:
            return mode
    return "off"


def _saved_url(value: object) -> str:
    try:
        return normalize(value) if isinstance(value, str) else ""
    except UserFacingError:
        return ""


def _saved_bypass(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return DEFAULT_BYPASS
    try:
        return normalize_bypass(item for item in value if isinstance(item, str))
    except UserFacingError:
        return DEFAULT_BYPASS


def environment_proxy(environ: Mapping[str, str]) -> str:
    """The proxy `environ` already names, as agy would pick it; empty when there is none."""
    for key in _ENV_KEYS:
        value = environ.get(key, "").strip()
        if value:
            return value
    return ""


def resolve(
    setting: ProxySetting,
    environ: Mapping[str, str],
    detect: Detector = proxy_detect.detect,
) -> Resolution:
    """Which proxy a process started with `environ` goes through under `setting`."""
    named = environment_proxy(environ)
    if named:
        return Resolution(named, "environment")
    if setting.mode == "manual" and setting.url:
        return Resolution(setting.url, "saved")
    if setting.mode == "auto":
        found = detect()
        if found:
            return Resolution(found[0].url, found[0].source)
    return Resolution()


def inject(
    environ: Mapping[str, str], resolution: Resolution, bypass: Sequence[str]
) -> dict[str, str]:
    """`environ` with the proxy variables set for `resolution`; a copy, never the original."""
    env = dict(environ)
    if not resolution.url or resolution.source == "environment":
        return env
    for key in _ENV_KEYS:
        env[key] = resolution.url
    no_proxy = _merged_no_proxy(env, bypass)
    for key in _NO_PROXY_KEYS:
        env[key] = no_proxy
    return env


def with_proxy(
    environ: Mapping[str, str],
    *,
    path: Path | None = None,
    detect: Detector = proxy_detect.detect,
) -> dict[str, str]:
    """`environ` ready for a process that talks to the internet."""
    setting = load(path or PROXY_FILE)
    if setting.mode == "off":
        return dict(environ)
    return inject(environ, resolve(setting, environ, detect), setting.bypass)


def _merged_no_proxy(env: Mapping[str, str], bypass: Sequence[str]) -> str:
    """What the environment already excludes, then the machine itself, then the user's hosts."""
    merged: dict[str, str] = {}
    inherited = (part for key in _NO_PROXY_KEYS for part in env.get(key, "").split(","))
    for host in (*inherited, *LOOPBACK, *bypass):
        host = host.strip()
        if host:
            merged.setdefault(host.lower(), host)
    return ",".join(merged.values())
