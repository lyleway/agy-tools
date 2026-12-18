"""Which agy is the newest, which one is installed, and whether agy looks for updates itself.

agy's own updater reads a small manifest for the platform it runs on and installs what that
manifest names. The newest version is read from the same manifest, so what is announced is
exactly what agy would install. Whatever goes wrong (no network, no curl, a manifest that
changed shape) comes back as "unknown", never as a wrong answer.

[INPUT]
- agylib._platform::agy_spawn_env, command_for, curl_binary (POS: 平台分发入口)
- agylib.proxy::with_proxy (POS: 代理设置与注入)
[OUTPUT]
- Version / parse_version: agy 的版本号及其解析
- NO_AUTO_UPDATE_ENV / auto_update_enabled: agy 是否自己检查更新
- installed_version / latest_version: 本机安装的版本；更新器清单里的最新版本
[POS] agy 的版本信息。读取本机 agy 的版本和 agy 更新器清单里的最新版本，判断 agy 会不会自己更新；
      任何一步失败都视为未知。
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from agylib import _platform, proxy

# agy looks for a newer build as it starts, unless this is switched on.
NO_AUTO_UPDATE_ENV = "AGY_CLI_DISABLE_AUTO_UPDATE"

# The manifest agy's updater reads, one per platform. The address comes from the agy binary
# itself; there is no published one.
_MANIFEST_URL = (
    "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/{name}.json"
)
_OS_NAMES = {"darwin": "darwin", "win32": "windows", "linux": "linux"}
_ARCH_NAMES = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}
_UPDATING_STAYS_ON = frozenset({"", "0", "f", "false"})
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
_FETCH_SECONDS = 10
_MANIFEST_MAX_BYTES = 65536
_VERSION_SECONDS = 10


class Version(NamedTuple):
    """A release number; tuples compare field by field, so 1.5.100 is newer than 1.5.25."""

    major: int
    minor: int
    patch: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def parse_version(text: str) -> Version | None:
    """The version `text` is, nothing more and nothing less; anything else is not a version."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return Version(major, minor, patch)


def auto_update_enabled() -> bool:
    """Whether agy, as these tools start it, looks for new builds by itself.

    Only an explicit "off" counts as enabled: saying agy will update itself when it will not
    would leave the user waiting for nothing.
    """
    value = _platform.agy_spawn_env(os.environ).get(NO_AUTO_UPDATE_ENV, "")
    return value.strip().lower() in _UPDATING_STAYS_ON


def installed_version(agy_bin: Path) -> Version | None:
    """The version of the agy at `agy_bin`; None when it cannot say."""
    # Asking for the version must not start the update agy runs as it starts.
    env = _platform.agy_spawn_env({**os.environ, NO_AUTO_UPDATE_ENV: "true"})
    try:
        done = subprocess.run(
            _platform.command_for(agy_bin, ["--version"]),
            capture_output=True,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=_VERSION_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return parse_version(done.stdout.decode("utf-8", errors="replace"))


def _manifest_name() -> str | None:
    """Which manifest suits this machine; None for a platform agy does not ship for."""
    system = _OS_NAMES.get(sys.platform)
    machine = _ARCH_NAMES.get(platform.machine().lower())
    return f"{system}_{machine}" if system and machine else None


def _fetch(url: str) -> str | None:
    """The text at `url`, or None. curl follows the proxy the sessions use, socks ones too."""
    command = [
        _platform.curl_binary(),
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--proto-redir",
        "=https",
        "--max-time",
        str(_FETCH_SECONDS),
        "--max-filesize",
        str(_MANIFEST_MAX_BYTES),
        url,
    ]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            env=proxy.with_proxy(os.environ),
            timeout=_FETCH_SECONDS + 5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


def latest_version() -> Version | None:
    """The newest agy for this machine according to agy's updater manifest; None if unknown."""
    name = _manifest_name()
    body = _fetch(_MANIFEST_URL.format(name=name)) if name else None
    if body is None:
        return None
    try:
        manifest: object = json.loads(body)
    except ValueError:
        return None
    version = manifest.get("version") if isinstance(manifest, dict) else None
    return parse_version(version) if isinstance(version, str) else None
