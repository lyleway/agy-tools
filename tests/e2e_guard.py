"""End-to-end check of the guard against the real agy. Run by hand: python -m tests.e2e_guard

The installed agy runs on a pseudo-terminal in a sandbox gemini dir against a fake Cloud Code
server that answers every model call with the quota error, with the real
`~/.local/bin/agy-auto-guard` wired in as the PreInvocation hook. It verifies that a plain
session shows the warning once while the model call still goes ahead, that supervised and
deliberately unsupervised sessions show nothing, and that print mode, even on a terminal,
ends exactly as it does without the hook. The guard's markers and journal go to a temp HOME;
no quota is spent.
"""

from __future__ import annotations

import contextlib
import os
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

if sys.platform != "win32":
    pass

from agylib import fakecloud, hooks, selftest
from agylib.paths import AGY_BIN, GUARD_BIN
from agylib.selftest import Check, Sandbox
from tests.e2e_tui import ANSI, generate_calls

WARNING = "未受监管"
QUOTA_ERROR = "Individual quota reached"
SESSION_SECONDS = 90
STOP_SECONDS = 25
SETTLE_SECONDS = 3
GUARD_STATE = ".cache/agy-tools"


class Run(NamedTuple):
    transcript: str
    model_calls: int
    exit_code: int


def sandbox_with_guard(root: Path, state_home: Path) -> Sandbox:
    """A sandbox whose guard keeps its markers and journal under `state_home`."""
    sandbox = selftest.prepare_sandbox(root)
    config = sandbox.gemini_dir / "config" / "hooks.json"
    text = config.read_text(encoding="utf-8")
    wired = text.replace(
        "&& ~/.local/bin/agy-auto-guard ||", f"&& HOME={state_home} ~/.local/bin/agy-auto-guard ||"
    )
    if wired == text:
        raise RuntimeError("the guard command in hooks.json has an unexpected shape")
    config.write_text(wired, encoding="utf-8")
    return sandbox


def _take_controlling_terminal() -> None:
    """Child, between fork and exec: make the pty on fd 0 its controlling terminal.

    A terminal tab gives agy one. Without it `ps` shows no tty, which the guard rightly
    reads as a headless run. (The harness is single-threaded apart from the fake server.)
    """
    if sys.platform == "win32":
        return
    import fcntl
    import termios

    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def run_on_terminal(
    sandbox: Sandbox,
    cloud: fakecloud._Server,
    env: dict[str, str],
    args: list[str],
    second_message: bool = False,
) -> Run:
    """Run agy on a pty until it ends or has shown the quota error (and been given time)."""
    if sys.platform == "win32":
        raise RuntimeError("e2e_guard requires POSIX pty")
    import fcntl
    import termios

    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
    command = [str(AGY_BIN), "--gemini_dir", str(sandbox.gemini_dir)]
    command += ["--log-file", str(sandbox.log_file), *args]
    proc = subprocess.Popen(
        command,
        cwd=sandbox.work_dir,
        env={**os.environ, **env, "CLOUD_CODE_URL": cloud.url, "TERM": "xterm-256color"},
        stdin=slave,
        stdout=slave,
        stderr=slave,
        preexec_fn=_take_controlling_terminal,
    )
    os.close(slave)
    transcript, sent_second = "", False
    settled_at: float | None = None
    stopping_at: float | None = None
    deadline = time.monotonic() + SESSION_SECONDS
    try:
        # The pty is read until agy is gone: its exit writes terminal resets, and a pty
        # nobody reads fills up and blocks that very write.
        while proc.poll() is None and time.monotonic() < deadline:
            transcript += _drain(master, 0.5)
            now = time.monotonic()
            if stopping_at is not None:
                if now - stopping_at > STOP_SECONDS:
                    break
                continue
            if QUOTA_ERROR not in transcript:
                continue
            if second_message and not sent_second:
                os.write(master, b"again\r")
                sent_second = True
            if not second_message or generate_calls(cloud) >= 2:
                settled_at = settled_at or now
                if now - settled_at > SETTLE_SECONDS:
                    if sys.platform != "win32":
                        with contextlib.suppress(ProcessLookupError, PermissionError):
                            os.killpg(proc.pid, signal.SIGTERM)
                    stopping_at = now
        if proc.poll() is None:
            proc.kill()
        exit_code = proc.wait()
        transcript += _drain(master, 0.2)
    finally:
        # Anything agy left in its group (it has no helpers in the sandbox, but be sure).
        if sys.platform != "win32":
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
        os.close(master)
    return Run(transcript, generate_calls(cloud), exit_code)


def _drain(master: int, timeout: float) -> str:
    """What the terminal received within `timeout`, without escape sequences."""
    if not select.select([master], [], [], timeout)[0]:
        return ""
    try:
        return ANSI.sub("", os.read(master, 65536).decode("utf-8", "replace"))
    except OSError:
        return ""


def journal_lines(state_home: Path) -> list[str]:
    journal = state_home / GUARD_STATE / "events.log"
    return journal.read_text(encoding="utf-8").splitlines() if journal.exists() else []


def markers(state_home: Path) -> list[str]:
    directory = state_home / GUARD_STATE / "guard"
    return sorted(path.name for path in directory.iterdir()) if directory.exists() else []


def evaluate(root: Path) -> list[Check]:
    state_home = root / "state-home"
    state_home.mkdir()
    sandbox = sandbox_with_guard(root, state_home)
    tui, print_mode = ["-i", "ping"], ["-p", "ping", "--print-timeout", "45s"]
    left_alone = {
        "supervised": {hooks.EVENTS_ENV: str(root / "events.jsonl")},
        "passthrough": {hooks.PASSTHROUGH_ENV: "1"},
    }
    with fakecloud.serve() as cloud:
        plain = run_on_terminal(sandbox, cloud, {}, tui, second_message=True)
        warned, kept = journal_lines(state_home), markers(state_home)
        quiet = {n: run_on_terminal(sandbox, cloud, e, tui) for n, e in left_alone.items()}
        printed = run_on_terminal(sandbox, cloud, {}, print_mode)
        printed_marked = run_on_terminal(sandbox, cloud, left_alone["passthrough"], print_mode)
    checks = [
        Check("裸会话显示未监管提示", WARNING in plain.transcript),
        Check("提示附带续接命令", "agy --conversation=" in plain.transcript),
        Check("提示之后模型调用照常发出", QUOTA_ERROR in plain.transcript),
        Check("第二条消息的模型调用也发出", plain.model_calls >= 2, f"{plain.model_calls} 次"),
        Check(
            "同一会话只提示一次",
            len(warned) == 1 and len(kept) == 1,
            f"日志 {len(warned)} 条, 标记 {len(kept)} 个",
        ),
    ]
    checks += [Check(f"{n} 会话没有提示", WARNING not in r.transcript) for n, r in quiet.items()]
    checks += [
        Check(
            "终端上的 -p 模式退出码与不带钩子时一致",
            printed.exit_code == printed_marked.exit_code,
            f"{printed.exit_code} / {printed_marked.exit_code}",
        ),
        Check(
            "终端上的 -p 模式没有提示、也没有新增记录",
            WARNING not in printed.transcript and journal_lines(state_home) == warned,
        ),
    ]
    return checks


def main() -> int:
    if not GUARD_BIN.is_file():
        print(f"失败  {GUARD_BIN} 不存在: 先把 bin/agy-auto-guard 链接到那里", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="agy-guard-e2e-") as tmp:
        checks = evaluate(Path(tmp))
    for check in checks:
        detail = f"  [{check.detail}]" if check.detail else ""
        print(f"{'通过' if check.ok else '失败'}  {check.name}{detail}")
    return 0 if all(check.ok for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
