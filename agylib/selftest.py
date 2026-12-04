"""agy-auto --selftest: prove the hook contract still holds for the installed agy.

Runs the real agy against a canned Cloud Code server that reports an exhausted quota,
inside a throwaway gemini dir, and checks that the Stop hook delivers what the
supervisor relies on (the event, the quota error, the conversation id, the model)
and that the conversation can be reopened by id. It spends no quota and leaves the
live login and the user's agy data untouched. The server is canned, so whether Google
has switched hooks on for the account is not part of what it proves.

[INPUT]
- agylib.accounts::AccountStore (POS: 钥匙串槽位与账号仓库)
- agylib.events::classify, parse_event, reset_hint, StopEvent, Verdict (POS: Stop 事件解析)
- agylib.fakecloud (POS: Cloud Code 假服务)
- agylib.hooks (POS: agy 钩子配置)
- agylib.paths::AGY_BIN, HOOK_BIN, REAL_GEMINI_DIR, STATE_DIR, VERIFIED_FILE (POS: 文件路径常量)
[OUTPUT]
- run: agy-auto --selftest
- unverified_hint: 尚未验证过当前 agy 版本时的提示
- agy_fingerprint: agy 可执行文件的大小与修改时间，用来识别验证过的构建
[POS] 钩子契约自检。用真实 agy 对假 Cloud Code 服务验证钩子契约是否仍然成立。
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform, fakecloud, hooks
from agylib.accounts import AccountStore
from agylib.events import StopEvent, Verdict, classify, parse_event, reset_hint
from agylib.paths import AGY_BIN, HOOK_BIN, REAL_GEMINI_DIR, STATE_DIR, VERIFIED_FILE

_RUN_TIMEOUT_SECONDS = 90
_PRINT_TIMEOUT = "45s"
# Onboarding state agy expects to find; copied so the sandbox tracks the installed agy.
_STATE_FILES = (
    "cache/onboarding.json",
    "cache/nux_state.json",
    "jetski_state.pbtxt",
    "antigravity-oauth-token",
)


@dataclass(frozen=True)
class Sandbox:
    gemini_dir: Path
    work_dir: Path
    log_file: Path


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""


def prepare_sandbox(root: Path) -> Sandbox:
    """A gemini dir with the hook installed and one trusted working directory."""
    gemini_dir, work_dir = root / "gemini", root / "work"
    state = gemini_dir / "antigravity-cli"
    (state / "cache").mkdir(parents=True)
    work_dir.mkdir()
    for name in _STATE_FILES:
        source = REAL_GEMINI_DIR / "antigravity-cli" / name
        if source.is_file():
            dest = state / name
            shutil.copyfile(source, dest)
            if name == "antigravity-oauth-token":
                with contextlib.suppress(OSError):
                    dest.chmod(0o600)
    trusted = {"trustedWorkspaces": [str(work_dir.resolve())]}
    (state / "settings.json").write_text(json.dumps(trusted), encoding="utf-8")
    hooks.install(
        gemini_dir / "config/hooks.json",
        marker_path=state / "cache" / "antigravity-keyring-unavailable",
    )
    return Sandbox(gemini_dir, work_dir, root / "agy.log")


def run_print(
    sandbox: Sandbox, cloud_url: str, events_file: Path, prompt: str, *extra: str
) -> subprocess.CompletedProcess[str]:
    """One non-interactive agy run against the fake server, hook events to `events_file`."""
    env = _platform.agy_spawn_env(
        {**os.environ, "CLOUD_CODE_URL": cloud_url, hooks.EVENTS_ENV: str(events_file)}
    )
    cmd = [
        str(AGY_BIN),
        "--gemini_dir",
        str(sandbox.gemini_dir),
        "--log-file",
        str(sandbox.log_file),
        *extra,
        "-p",
        prompt,
        "--print-timeout",
        _PRINT_TIMEOUT,
    ]
    return subprocess.run(
        cmd,
        cwd=sandbox.work_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
        check=False,
    )


def read_events(events_file: Path) -> list[StopEvent]:
    if not events_file.exists():
        return []
    lines = events_file.read_text(encoding="utf-8").splitlines()
    return [event for event in map(parse_event, lines) if event is not None]


def _preconditions() -> list[Check]:
    return [
        Check("agy 可执行文件存在", AGY_BIN.is_file(), str(AGY_BIN)),
        Check("钩子脚本已安装", HOOK_BIN.is_file(), str(HOOK_BIN)),
        Check("已登录 agy", AccountStore().slot_raw() is not None),
    ]


def _quota_checks(events: list[StopEvent]) -> tuple[list[Check], str]:
    """Checks on the first run; returns them with the conversation id (may be empty)."""
    if not events:
        return [Check("钩子送达 Stop 事件", False, "没有收到任何事件")], ""
    event = events[-1]
    verdict = classify(event)
    return [
        Check("钩子送达 Stop 事件", True),
        Check(
            "额度耗尽被识别为 QUOTA",
            verdict is Verdict.QUOTA,
            f"{verdict.name}: {event.error[:120]}",
        ),
        Check("事件带会话 ID", bool(event.conversation_id)),
        Check("事件带模型名", bool(event.model_name), event.model_name),
        Check("错误文本含恢复时间", reset_hint(event.error) is not None),
    ], event.conversation_id


def _resume_check(events: list[StopEvent], conversation_id: str) -> Check:
    resumed = bool(events) and all(e.conversation_id == conversation_id for e in events)
    return Check("--conversation=<id> 续接同一会话", resumed, f"{len(events)} 个事件")


def _evaluate(sandbox: Sandbox, tmp: Path) -> list[Check]:
    with fakecloud.serve() as cloud:
        first_events = tmp / "first.jsonl"
        first = run_print(sandbox, cloud.url, first_events, "ping")
        checks, conversation_id = _quota_checks(read_events(first_events))
        if first.returncode != 0 and not checks[0].ok:
            checks.append(Check("agy 运行", False, (first.stderr or first.stdout).strip()[-300:]))
        if conversation_id:
            second_events = tmp / "second.jsonl"
            run_print(
                sandbox, cloud.url, second_events, "继续", f"--conversation={conversation_id}"
            )
            checks.append(_resume_check(read_events(second_events), conversation_id))
    return checks


def run() -> int:
    """Print the check list; exit status 0 only if everything holds."""
    checks = _preconditions()
    if all(check.ok for check in checks):
        with tempfile.TemporaryDirectory(prefix="agy-selftest-") as tmp:
            root = Path(tmp)
            sandbox = prepare_sandbox(root)
            checks += _evaluate(sandbox, root)
            failed = not all(check.ok for check in checks)
            if failed and sandbox.log_file.exists():
                tail = sandbox.log_file.read_text(errors="replace").splitlines()[-8:]
                checks.append(Check("agy 日志末尾", False, " | ".join(tail)[-600:]))
    for check in checks:
        print(
            f"{'通过' if check.ok else '失败'}  {check.name}"
            + (f"  [{check.detail}]" if check.detail else "")
        )
    if all(check.ok for check in checks):
        _record_verified()
        print("自检通过：自动切换所依赖的 agy 行为与预期一致。")
        return 0
    print("自检失败：agy 的行为与预期不一致，自动切换可能失效。")
    return 1


def agy_fingerprint() -> list[int]:
    """Size and mtime identify the agy build that was last verified."""
    stat = AGY_BIN.stat()
    return [stat.st_size, stat.st_mtime_ns]


def _record_verified() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    VERIFIED_FILE.write_text(json.dumps({"agy": agy_fingerprint()}), encoding="utf-8")


def unverified_hint() -> str | None:
    """A one-line nudge when this agy build has not passed the self-test."""
    try:
        recorded: object = json.loads(VERIFIED_FILE.read_text(encoding="utf-8")).get("agy")
        current = agy_fingerprint()
    except (OSError, ValueError, AttributeError):
        recorded, current = None, None
    if current is not None and recorded == current:
        return None
    return "当前 agy 版本尚未通过自检，建议运行 agy-auto --selftest"
