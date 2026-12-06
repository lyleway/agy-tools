"""agy-auto --selftest: prove the hook contract still holds for the installed agy.

Runs the real agy against a canned Cloud Code server that reports an exhausted quota,
inside a throwaway gemini dir, and checks that the Stop hook delivers what the
supervisor relies on (the event, the quota error, the conversation id, the model)
and that the conversation can be reopened by id. It spends no quota and leaves the
live login and the user's agy data untouched. The server is canned, so whether Google
has switched hooks on for the account is not part of what it proves.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.agy_release::NO_AUTO_UPDATE_ENV (POS: agy 的版本信息)
- agylib.build_record::Build, BuildRecord, identify (POS: agy 构建的自检记录)
- agylib.errors::ProbeCancelledError (POS: 面向用户的错误)
- agylib.events::classify, parse_event, reset_hint, StopEvent, Verdict (POS: Stop 事件解析)
- agylib.fakecloud (POS: Cloud Code 假服务)
- agylib.hooks (POS: agy 钩子配置)
- agylib.paths::HOOK_BIN, REAL_GEMINI_DIR (POS: 文件路径常量)
- agylib.probe::AGY_BIN, AgyResult, run_agy (POS: agy 探测运行)
[OUTPUT]
- run: agy-auto --selftest
- check_build / installed_build: 自检当前安装的 agy；当前安装的构建
- Report / Check / Sandbox: 自检报告、单项检查与沙箱
- prepare_sandbox: 备好带钩子的一次性 gemini 目录
[POS] 钩子契约自检。用真实 agy 对假 Cloud Code 服务验证钩子契约是否仍然成立。
"""

from __future__ import annotations

import contextlib
import json
import shutil
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from agylib import fakecloud, hooks, probe
from agylib.accounts import AccountStore
from agylib.agy_release import NO_AUTO_UPDATE_ENV
from agylib.build_record import Build, BuildRecord, identify
from agylib.errors import ProbeCancelledError
from agylib.events import StopEvent, Verdict, classify, parse_event, reset_hint
from agylib.paths import HOOK_BIN, REAL_GEMINI_DIR
from agylib.probe import AgyResult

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


@dataclass(frozen=True)
class Report:
    """What one self-test run found.

    `build` is the agy build the checks are about. It is None when they say nothing about any
    build: something the test needs is missing, agy could not be run as far as the model call,
    or the build changed under the test.
    """

    checks: list[Check]
    build: Build | None = None

    @property
    def passed(self) -> bool:
        return all(check.ok for check in self.checks)

    def problems(self) -> str:
        """The failed checks on one line, for the journal: what agy printed is not kept in lines."""
        return "；".join(
            check.name + (f"（{' '.join(check.detail.split())}）" if check.detail else "")
            for check in self.checks
            if not check.ok
        )


class _UndecidedError(Exception):
    """agy could not be run to a verdict, so nothing can be concluded about the build."""

    def __init__(self, check: Check) -> None:
        super().__init__(check.name)
        self.check = check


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


def _exchange(
    sandbox: Sandbox,
    cloud: fakecloud.Server,
    events_file: Path,
    prompt: str,
    *extra: str,
    cancel: threading.Event | None,
) -> tuple[AgyResult, list[StopEvent]]:
    """One non-interactive agy run against the fake server, and the hook events it left.

    Raises ProbeCancelledError once `cancel` is set. Raises _UndecidedError when the run says
    nothing about the build: agy asked to sign in, or it neither made the model call nor reported
    anything. Stopping short of the model call is what a lost network or a login that no longer
    works does, and a hook can only be judged by what happens after that call.
    """
    calls_before = cloud.model_calls
    result = probe.run_agy(
        sandbox.gemini_dir,
        [
            "--log-file",
            str(sandbox.log_file),
            *extra,
            "-p",
            prompt,
            "--print-timeout",
            _PRINT_TIMEOUT,
        ],
        _RUN_TIMEOUT_SECONDS,
        cancel=cancel,
        extra_env={
            "CLOUD_CODE_URL": cloud.url,
            hooks.EVENTS_ENV: str(events_file),
            # A build swapped in mid-run would be neither the one the checks were asked about
            # nor the one they judged.
            NO_AUTO_UPDATE_ENV: "true",
        },
        cwd=sandbox.work_dir,
    )
    if result.outcome == "oauth_prompt":
        raise _UndecidedError(Check("agy 登录有效", False, "沙箱里的登录需要重新授权"))
    events = read_events(events_file)
    if cloud.model_calls == calls_before and not events:
        raise _UndecidedError(Check("agy 走到了模型调用", False, _why_it_failed(result)))
    return result, events


def read_events(events_file: Path) -> list[StopEvent]:
    if not events_file.exists():
        return []
    lines = events_file.read_text(encoding="utf-8").splitlines()
    return [event for event in map(parse_event, lines) if event is not None]


def installed_build() -> Build | None:
    """The agy build the self-test would run; None when there is none."""
    return identify(probe.AGY_BIN)


def _preconditions(build: Build | None) -> list[Check]:
    return [
        Check("agy 可执行文件存在", build is not None, str(probe.AGY_BIN)),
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


def _why_it_failed(result: AgyResult) -> str:
    if result.outcome == "timeout":
        return "运行超时"
    return (result.stderr or result.stdout).strip()[-300:]


def _evaluate(sandbox: Sandbox, tmp: Path, cancel: threading.Event | None) -> list[Check]:
    with fakecloud.serve() as cloud:
        first, events = _exchange(sandbox, cloud, tmp / "first.jsonl", "ping", cancel=cancel)
        checks, conversation_id = _quota_checks(events)
        if first.code != 0 and not checks[0].ok:
            checks.append(Check("agy 运行", False, _why_it_failed(first)))
        if conversation_id:
            _, resumed = _exchange(
                sandbox,
                cloud,
                tmp / "second.jsonl",
                "继续",
                f"--conversation={conversation_id}",
                cancel=cancel,
            )
            checks.append(_resume_check(resumed, conversation_id))
    return checks


def _exercise(cancel: threading.Event | None) -> list[Check]:
    """The contract checks, run in a sandbox that is gone again when they are done."""
    with tempfile.TemporaryDirectory(prefix="agy-selftest-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        sandbox = prepare_sandbox(root)
        checks = _evaluate(sandbox, root, cancel)
        if not all(check.ok for check in checks) and sandbox.log_file.exists():
            log = sandbox.log_file.read_text(encoding="utf-8", errors="replace")
            checks.append(Check("agy 日志末尾", False, " | ".join(log.splitlines()[-8:])[-600:]))
    return checks


def check_build(cancel: threading.Event | None = None) -> Report:
    """Run the contract checks against the installed agy; setting `cancel` abandons the run."""
    build = installed_build()
    checks = _preconditions(build)
    if build is None or not all(check.ok for check in checks):
        return Report(checks)
    try:
        checks += _exercise(cancel)
    except _UndecidedError as stop:
        return Report([*checks, stop.check])
    except ProbeCancelledError:
        return Report([*checks, Check("自检被取消", False)])
    except OSError as exc:
        return Report([*checks, Check("准备自检环境", False, str(exc))])
    if installed_build() != build:
        # The checks are about a build that is no longer the one on disk.
        return Report([*checks, Check("agy 在自检期间保持不变", False, "自检期间 agy 被更新")])
    return Report(checks, build)


def run() -> int:
    """Print the check list and remember the verdict; exit status 0 only if everything holds."""
    report = check_build()
    for check in report.checks:
        print(
            f"{'通过' if check.ok else '失败'}  {check.name}"
            + (f"  [{check.detail}]" if check.detail else "")
        )
    if report.build is not None:
        try:
            BuildRecord().save(report.build, "passed" if report.passed else "failed")
        except OSError as exc:
            print(f"没能保存自检结果: {exc}", file=sys.stderr)
    if report.passed:
        print("自检通过：自动切换所依赖的 agy 行为与预期一致。")
        return 0
    if report.build is None:
        print("自检没有得出结论：上面列出的条件没有满足，处理后请重试。")
    else:
        print("自检失败：agy 的行为与预期不一致，自动切换可能失效。")
    return 1
