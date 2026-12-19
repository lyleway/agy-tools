"""agy-core's `proxy` command: the proxy agy goes through, shown and changed.

[INPUT]
- agylib.cli_env::Environment, emit (POS: agy-core 命令的共用底座)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.proxy (POS: 代理设置与注入)
- agylib.proxy_address::mask, normalize (POS: 代理地址规则)
- agylib.proxy_detect::is_reachable (POS: 代理探测)
[OUTPUT]
- ACTIONS: `proxy` 命令的子动作
- run_proxy: `proxy [status|detect|env|auto|manual [URL]|off|bypass [HOSTS...]]` 命令
[POS] agy-core 的代理命令。查看现状、探测本机的代理、切换自动 / 手动 / 关闭，并维护直连名单；
      每个动作都回报修改后的现状，其中 `warning` 是需要告诉用户的提醒。`env` 把此刻该加进环境的
      代理变量交给其他程序（桌面应用自己联网时用），变量的取舍仍只由这里决定。
"""

from __future__ import annotations

import argparse
import os
from dataclasses import replace

from agylib.cli_env import Environment, emit
from agylib.errors import UserFacingError
from agylib.proxy import (
    ProxySetting,
    Resolution,
    environment_proxy,
    load,
    normalize_bypass,
    resolve,
    save,
    with_proxy,
)
from agylib.proxy_address import mask, normalize
from agylib.proxy_detect import is_reachable

ACTIONS = ("status", "detect", "env", "auto", "manual", "off", "bypass")


def run_proxy(args: argparse.Namespace, env: Environment) -> int:
    action: str = args.action
    values: list[str] = args.values
    if action == "detect":
        _expect_no_values(values)
        emit(
            {
                "candidates": [
                    {"url": found.url, "source": found.source} for found in env.find_proxies()
                ]
            }
        )
        return 0
    if action == "env":
        _expect_no_values(values)
        emit({"env": _additions(env)})
        return 0
    current = load(env.proxy_file)
    setting = _changed(action, values, current)
    if setting != current:
        save(env.proxy_file, setting)
    emit(_status(setting, env))
    return 0


def _additions(env: Environment) -> dict[str, str]:
    """The variables a program that goes online must add to its own environment; none when the
    environment already names a proxy or the setting is off."""
    base = dict(os.environ)
    prepared = with_proxy(base, path=env.proxy_file, detect=env.find_proxies)
    return {key: value for key, value in prepared.items() if base.get(key) != value}


def _changed(action: str, values: list[str], setting: ProxySetting) -> ProxySetting:
    """`setting` after `action`, which is `setting` itself for the actions that only report."""
    if action == "manual":
        return replace(setting, mode="manual", url=_manual_url(setting, values))
    if action == "bypass":
        hosts = [host for value in values for host in value.split(",")]
        return replace(setting, bypass=normalize_bypass(hosts)) if values else setting
    _expect_no_values(values)
    if action == "auto":
        return replace(setting, mode="auto")
    if action == "off":
        return replace(setting, mode="off")
    return setting


def _expect_no_values(values: list[str]) -> None:
    if values:
        raise UserFacingError("这个操作不需要附带内容")


def _manual_url(setting: ProxySetting, values: list[str]) -> str:
    """The address typed after `manual`, or the one saved earlier when none is typed."""
    if len(values) > 1:
        raise UserFacingError("代理地址只能填写一个")
    url = normalize(values[0]) if values else setting.url
    if not url:
        raise UserFacingError("请填写代理地址，例如 http://127.0.0.1:7890")
    return url


def _status(setting: ProxySetting, env: Environment) -> dict[str, object]:
    resolution = resolve(setting, os.environ, env.find_proxies)
    reachable = bool(resolution.url) and is_reachable(resolution.url)
    effective: dict[str, object] | None = None
    if resolution.url:
        effective = {
            "url": mask(resolution.url),
            "source": resolution.source,
            "reachable": reachable,
        }
    status: dict[str, object] = {
        "mode": setting.mode,
        "url": setting.url,
        "bypass": list(setting.bypass),
        "effective": effective,
    }
    warning = _warning(setting, resolution, reachable=reachable)
    if warning:
        status["warning"] = warning
    return status


def _warning(setting: ProxySetting, resolution: Resolution, *, reachable: bool) -> str:
    if setting.mode != "off" and resolution.source == "environment":
        return (
            f"环境变量已指定代理 {mask(environment_proxy(os.environ))}，"
            "它会优先于这里的设置"
        )
    if setting.mode == "manual" and not setting.url:
        return "还没有填写代理地址"
    if setting.mode == "auto" and not resolution.url:
        return "没有找到可用的代理，请确认代理软件已经开启，或改用手动设置"
    if resolution.url and not reachable:
        return "代理没有响应，请确认代理软件已经开启"
    return ""
