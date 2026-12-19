"""End-to-end check of agy-auto against the real agy TUI. Run by hand: python -m tests.e2e_tui

The installed agy runs on a pseudo-terminal under the supervisor, while a fake Cloud Code
server answers every model call with the quota error. The run verifies the whole chain:
quota error, Stop hook, supervisor, old agy stopped, new agy started with
`--conversation=<id> -i 继续` (which must then send its message by itself), and that no
agy or MCP server is left behind. Two MCP servers are configured: one that never finishes
starting (agy orphans those when it exits) and one that connects and ignores EOF (agy has
to stop it explicitly). Every model call fails, so the resumed agy fails too and the
supervisor may switch again; that is expected and only the first switch is judged. No quota
is spent; accounts are simulated.
"""

from __future__ import annotations

import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agylib import fakecloud, selftest
from agylib.paths import AGY_BIN
from agylib.selftest import Check, Sandbox

REPO = Path(__file__).resolve().parent.parent
SESSION_SECONDS = 150
EXIT_SECONDS = 30
SETTLE_SECONDS = 2
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-B]")


def processes_matching(marker: str) -> list[str]:
    """`ps` lines (pid first) of the processes whose command line contains `marker`."""
    table = subprocess.run(
        ["ps", "-axo", "pid=,command="], capture_output=True, text=True, check=False
    ).stdout
    return [line.strip() for line in table.splitlines() if marker in line]


def pids_matching(marker: str) -> set[str]:
    return {line.split()[0] for line in processes_matching(marker)}


def write_wrapper(scratch: Path) -> Path:
    """The supervisor's agy: logs each launch's arguments, then becomes the real agy."""
    wrapper = scratch / "agy-logged"
    log = scratch / "argv.log"
    skip = '[ "$1" = "--help" ] || '  # the supervisor's check of the flags agy offers is no launch
    wrapper.write_text(
        f'#!/bin/sh\n{skip}printf \'%s\\n\' "$*" >> "{log}"\nexec "{AGY_BIN}" "$@"\n'
    )
    wrapper.chmod(0o755)
    return wrapper


def mcp_server(*args: str) -> dict[str, object]:
    return {"command": sys.executable, "args": list(args), "timeoutSeconds": 5}


def configure_mcp(sandbox: Sandbox, marker: str) -> None:
    """Both servers carry `marker` in their command line so this run's processes can be found."""
    stub = Path(__file__).with_name("mcp_stub.py")
    servers = {
        "starting": mcp_server("-c", "import time; time.sleep(1000)", f"{marker}-starting"),
        "connected": mcp_server(str(stub), "--ignore-eof", f"{marker}-connected"),
    }
    config = sandbox.gemini_dir / "config" / "mcp_config.json"
    config.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


@dataclass
class Observations:
    transcript: str = ""
    launches: list[str] = field(default_factory=list)
    calls_at_relaunch: int | None = None
    calls_at_end: int = 0
    starting_pids: set[str] = field(default_factory=set)
    connected_pids: set[str] = field(default_factory=set)
    max_starting: int = 0
    max_connected: int = 0
    exit_seconds: float = 0.0
    exit_code: int | None = None


class Session:
    """The supervisor, and the real agy under it, on a pseudo-terminal.

    agy starts with `agy_args` (by default a first message of its own) in an environment that
    has `env` added.
    """

    proc: subprocess.Popen[bytes]

    def __init__(
        self,
        scratch: Path,
        sandbox: Sandbox,
        cloud: fakecloud.Server,
        agy_args: Sequence[str] = ("-i", "ping"),
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.master = -1
        self.transcript = ""
        if sys.platform == "win32":
            raise RuntimeError("e2e_tui requires POSIX pty")
        import fcntl
        import termios

        self.master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        command = [
            sys.executable,
            "-m",
            "tests.tui_harness",
            str(scratch),
            str(write_wrapper(scratch)),
            "--gemini_dir",
            str(sandbox.gemini_dir),
            "--log-file",
            str(sandbox.log_file),
            *agy_args,
        ]
        base = {**os.environ, "CLOUD_CODE_URL": cloud.url, "PYTHONPATH": str(REPO)}
        self.proc = subprocess.Popen(
            command,
            cwd=sandbox.work_dir,
            env={**base, **(env or {}), "TERM": "xterm-256color"},
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        os.close(slave)

    def pump(self, seconds: float) -> None:
        if sys.platform == "win32":
            return
        ready, _, _ = select.select([self.master], [], [], seconds)
        if ready:
            self.transcript += ANSI.sub("", os.read(self.master, 65536).decode("utf-8", "replace"))

    def type_line(self, text: str, *, key_seconds: float = 0.12) -> None:
        """Type `text` and press Enter, key by key: agy's command menu reads them one at a time."""
        for key in text:
            os.write(self.master, key.encode())
            self.pump(key_seconds)
        self.pump(1.0)
        os.write(self.master, b"\r")

    def stop(self) -> tuple[float, int | None]:
        """SIGTERM the supervisor (as a closing terminal would); seconds taken and exit code."""
        if sys.platform == "win32":
            return 0.0, None
        started = time.monotonic()
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
        try:
            self.proc.wait(EXIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.pump(0.2)
        os.close(self.master)
        return time.monotonic() - started, self.proc.returncode


def read_launches(scratch: Path) -> list[str]:
    log = scratch / "argv.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def observe(scratch: Path, sandbox: Sandbox, cloud: fakecloud.Server) -> Observations:
    """Drive the session until the resumed agy has sent its message (or time runs out)."""
    if sys.platform == "win32":
        raise RuntimeError("e2e_tui requires POSIX pty")
    session = Session(scratch, sandbox, cloud)
    seen = Observations()
    deadline = time.monotonic() + SESSION_SECONDS
    settled_at: float | None = None
    while time.monotonic() < deadline and session.proc.poll() is None:
        session.pump(0.5)
        starting = pids_matching(f"{scratch.name}-starting")
        connected = pids_matching(f"{scratch.name}-connected")
        seen.starting_pids |= starting
        seen.connected_pids |= connected
        seen.max_starting = max(seen.max_starting, len(starting))
        seen.max_connected = max(seen.max_connected, len(connected))
        seen.launches = read_launches(scratch)
        if len(seen.launches) >= 2 and seen.calls_at_relaunch is None:
            seen.calls_at_relaunch = cloud.model_calls
        resumed_sent = (
            seen.calls_at_relaunch is not None and cloud.model_calls > seen.calls_at_relaunch
        )
        if resumed_sent:
            settled_at = settled_at or time.monotonic()
            if time.monotonic() - settled_at > SETTLE_SECONDS:
                break
    seen.calls_at_end = cloud.model_calls
    seen.exit_seconds, seen.exit_code = session.stop()
    seen.transcript = session.transcript
    return seen


def evaluate(seen: Observations, scratch: Path) -> list[Check]:
    first, second = [*seen.launches, "", ""][:2]
    journal_file = scratch / "journal.log"
    journal = journal_file.read_text(encoding="utf-8") if journal_file.exists() else ""
    time.sleep(1)  # let reparented helpers finish dying
    leftovers = processes_matching(scratch.name)
    resumed_sent = seen.calls_at_relaunch is not None and seen.calls_at_end > seen.calls_at_relaunch
    resume_ok = "--conversation=" in second and second.endswith("-i 继续")
    return [
        Check("切换后 agy 被重新启动", len(seen.launches) >= 2, f"共启动 {len(seen.launches)} 次"),
        Check("首次启动不带 --conversation", bool(first) and "--conversation" not in first),
        Check(
            "重启带 --conversation=<id> -i 继续, 不再带 -i ping", resume_ok and "ping" not in second
        ),
        Check(
            "续接后的 agy 自己发出了消息",
            resumed_sent,
            f"重启时 {seen.calls_at_relaunch} 次, 结束时 {seen.calls_at_end} 次模型调用",
        ),
        Check("日志记录了切换", "切换到" in journal),
        Check(
            "启动中的 MCP 服务: 每次启动各一个, 旧的先被清理",
            len(seen.starting_pids) >= 2 and seen.max_starting <= 1,
            f"共 {len(seen.starting_pids)} 个, 同一时刻最多 {seen.max_starting} 个",
        ),
        Check(
            "已连接的 MCP 服务: 每次启动各一个, 随旧 agy 退出",
            len(seen.connected_pids) >= 2 and seen.max_connected <= 1,
            f"共 {len(seen.connected_pids)} 个, 同一时刻最多 {seen.max_connected} 个",
        ),
        Check(
            "SIGTERM 后 supervisor 在时限内退出",
            seen.exit_seconds < EXIT_SECONDS,
            f"{seen.exit_seconds:.1f}s, 退出码 {seen.exit_code}",
        ),
        Check("没有遗留进程(agy / MCP 服务)", not leftovers, "; ".join(leftovers)[:200]),
    ]


def report(checks: list[Check]) -> None:
    for check in checks:
        detail = f"  [{check.detail}]" if check.detail else ""
        print(f"{'通过' if check.ok else '失败'}  {check.name}{detail}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="agy-e2e-") as tmp, fakecloud.serve() as cloud:
        scratch = Path(tmp)
        sandbox = selftest.prepare_sandbox(scratch)
        configure_mcp(sandbox, scratch.name)
        seen = observe(scratch, sandbox, cloud)
        checks = evaluate(seen, scratch)
        report(checks)
        if all(check.ok for check in checks):
            return 0
        print("\n--- 终端输出末尾 ---")
        print("\n".join(line for line in seen.transcript.splitlines() if line.strip())[-1500:])
        if sandbox.log_file.exists():
            print("--- agy 日志末尾 ---")
            print("\n".join(sandbox.log_file.read_text(errors="replace").splitlines()[-12:]))
        return 1


if __name__ == "__main__":
    sys.exit(main())
