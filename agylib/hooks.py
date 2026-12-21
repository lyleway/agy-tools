"""The agy lifecycle hooks agy-auto installs: Stop events for the supervisor, a guard warning.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.paths::HOOK_BIN, HOOKS_FILE (POS: 文件路径常量)
- agylib.skills (POS: 会话命令的技能登记)
- agylib.token_slot::ensure_keyring_bypass_marker, remove_keyring_bypass_marker
  (POS: 独立 CLI 文件槽位存储)
[OUTPUT]
- install / uninstall: 写入和移除钩子配置，以及会话命令的技能
- editable: 钩子文件能安全修改（不存在，或是 JSON 对象）时什么也不做，否则抛出 HookConfigError
- problem: 钩子或会话命令目前无法生效时给出原因，已就位则返回 None
- hook_entry / HookConfigError: 钩子在 hooks.json 里的内容；设置文件读不了或不符合要求时的
  面向用户错误
- HOOK_NAME / EVENTS_ENV / ACCOUNT_ENV / AUTO_BIN_ENV / PASSTHROUGH_ENV: 钩子名与环境变量约定
[POS] agy 钩子配置。安装、移除并检查 agy-auto 使用的 Stop 钩子与 guard 钩子。
"""

from __future__ import annotations

import json
from pathlib import Path

from agylib import _platform, skills
from agylib.errors import UserFacingError
from agylib.paths import HOOK_BIN, HOOKS_FILE
from agylib.token_slot import ensure_keyring_bypass_marker, remove_keyring_bypass_marker

HOOK_NAME = "agy-auto"
# Set by a supervising agy-auto: its agy reports quota errors through this file.
EVENTS_ENV = "AGY_AUTO_EVENTS"
# The account the supervised agy signed in as, so a command typed in the session knows it.
ACCOUNT_ENV = "AGY_AUTO_ACCOUNT"
# Where the agy-auto that started the agy is, for the hook scripts to run from any location.
AUTO_BIN_ENV = "AGY_AUTO_BIN"
# Set by agy-auto for an agy it deliberately leaves alone (print mode, an account with nobody
# to switch to, too few accounts to rotate): that session needs no warning.
PASSTHROUGH_ENV = "AGY_AUTO_PASSTHROUGH"
HOOK_TIMEOUT_SECONDS = 10


class HookConfigError(UserFacingError):
    """hooks.json exists but cannot be safely edited."""


def hook_entry() -> dict[str, object]:
    commands = _platform.hook_commands()

    def handler(command: str) -> list[dict[str, object]]:
        return [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT_SECONDS}]

    return {"Stop": handler(commands.stop), "PreInvocation": handler(commands.guard)}


def _read(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        content: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HookConfigError(
            "agy 的设置文件读取不了，为了安全没有做任何改动", f"{path} is not readable JSON: {exc}"
        ) from exc
    if not isinstance(content, dict):
        raise HookConfigError(
            "agy 的设置文件内容不符合要求，为了安全没有做任何改动",
            f"{path} does not hold a JSON object",
        )
    return content


def editable(path: Path) -> None:
    """Raise HookConfigError unless `path` can be edited safely: it is absent or a JSON object."""
    _read(path)


def _write(path: Path, data: dict[str, object]) -> None:
    """Atomic replace so agy never reads a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _session_skills(skills_dir: Path | None) -> Path | None:
    """`skills_dir` where the guard hook answers session commands, so their skills are wanted."""
    return skills_dir if _platform.hook_commands().answers_commands else None


def install(
    path: Path = HOOKS_FILE,
    hook_bin: Path = HOOK_BIN,
    *,
    marker_path: Path | None = None,
    skills_dir: Path | None = None,
) -> bool:
    """Add (or refresh) the agy-auto hook, and the skills of its session commands in `skills_dir`.

    Other hooks and skills stay. True if anything changed.
    """
    _platform.ensure_hook_installed(hook_bin)
    if marker_path is not None:
        ensure_keyring_bypass_marker(marker_path)
    data = _read(path)
    changed = data.get(HOOK_NAME) != hook_entry()
    if changed:
        data[HOOK_NAME] = hook_entry()
        _write(path, data)
    if (wanted := _session_skills(skills_dir)) is not None:
        changed = skills.install(wanted) or changed
    return changed


def uninstall(
    path: Path = HOOKS_FILE,
    *,
    marker_path: Path | None = None,
    skills_dir: Path | None = None,
) -> bool:
    """Remove only what agy-auto installed: its hook and its skills. True if anything changed."""
    if marker_path is not None:
        remove_keyring_bypass_marker(marker_path)
    data = _read(path)
    changed = skills_dir is not None and skills.uninstall(skills_dir)
    if HOOK_NAME in data:
        del data[HOOK_NAME]
        if data:
            _write(path, data)
        else:
            path.unlink()
        changed = True
    return changed


def problem(
    path: Path = HOOKS_FILE, hook_bin: Path = HOOK_BIN, skills_dir: Path | None = None
) -> str | None:
    """Why automatic switching or the session commands cannot work now; None when all is fine."""
    try:
        installed = _read(path).get(HOOK_NAME)
    except HookConfigError as exc:
        return exc.for_journal()
    if installed is None:
        return "未安装 agy 钩子，自动切换不会生效（运行 agy-auto --install-hook）"
    if installed != hook_entry():
        return "agy 钩子已过期，自动切换或未监管提示可能失效（运行 agy-auto --install-hook）"
    if not hook_bin.is_file():
        return f"钩子脚本 {hook_bin} 不存在，自动切换不会生效"
    if not _platform.hook_scripts_current(hook_bin):
        return "agy 钩子脚本已过期，会话命令或未监管提示可能失效（运行 agy-auto --install-hook）"
    if (wanted := _session_skills(skills_dir)) is not None:
        return skills.problem(wanted)
    return None
