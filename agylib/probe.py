"""Running the official `agy` binary headless in a private gemini dir, and judging how it ends.

Every quota and model-list query is one `agy` process: agy refreshes its own login, talks to
Google itself and prints the answer, so this tool never presents a credential to Google.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.errors::ProbeCancelledError (POS: 面向用户的错误)
- agylib.paths::AGY_BIN, PROBE_BIN_DIR (POS: 文件路径常量)
- agylib.proxy::with_proxy (POS: 代理设置与注入)
- agylib.quota::parse_usage (POS: 额度模型与解析)
[OUTPUT]
- run_agy / query_usage / query_models: 运行 agy 并取回结果
- AgyResult: 一次运行的结果与结束方式
- install_open_stub / OAUTH_MARKER_ENV: 拦截 agy 的浏览器登录
- AGY_BIN: 官方 agy 可执行文件的路径（转出自 paths）
[POS] agy 探测运行。在指定的私有配置目录里运行官方 agy（取额度、模型清单、钩子自检）：
      拦截浏览器登录、输出完整即收，并判定结束方式。
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import IO, Literal, NamedTuple

from agylib import _platform, proxy
from agylib.errors import ProbeCancelledError

# Exported: the agy the probes run is the one the hook self-test judges, and tests redirect it.
from agylib.paths import AGY_BIN as AGY_BIN
from agylib.paths import PROBE_BIN_DIR
from agylib.quota import parse_usage

# agy's start-up (login refresh, language server) dominates a probe and stalls on a slow
# network; a cut-off probe is only a failed attempt, so the limit favours patience.
PROBE_TIMEOUT_SECONDS = 60
MODELS_TIMEOUT_SECONDS = 60
OAUTH_MARKER_ENV = "AGYQ_OAUTH_MARKER"
_POLL_SECONDS = 0.1
_READ_CHUNK_BYTES = 65536
_PUMP_JOIN_SECONDS = 2.0

Outcome = Literal["exited", "oauth_prompt", "timeout"]
OutputComplete = Callable[[str], bool]


class AgyResult(NamedTuple):
    code: int
    stdout: str
    stderr: str
    outcome: Outcome = "exited"


def install_open_stub() -> Path:
    """Directory holding the platform browser stub; rewritten when missing or stale."""
    return _platform.install_browser_stub(PROBE_BIN_DIR, OAUTH_MARKER_ENV)


class _Capture:
    """Both output streams of a child, collected as they arrive: a finished report shows early."""

    def __init__(self, proc: subprocess.Popen[bytes]) -> None:
        self._out: list[bytes] = []
        self._err: list[bytes] = []
        self._pumps = [
            threading.Thread(target=self._pump, args=(stream, sink), daemon=True)
            for stream, sink in ((proc.stdout, self._out), (proc.stderr, self._err))
            if stream is not None
        ]
        for pump in self._pumps:
            pump.start()

    @staticmethod
    def _pump(stream: IO[bytes], sink: list[bytes]) -> None:
        # Unbuffered reads return what is there; a buffered read would hold a report back
        # until the pipe closes.
        for chunk in iter(lambda: stream.read(_READ_CHUNK_BYTES), b""):
            sink.append(chunk)

    @staticmethod
    def _text(chunks: list[bytes]) -> str:
        return b"".join(chunks).decode("utf-8", errors="replace")

    def stdout(self) -> str:
        return self._text(self._out)

    def finish(self) -> tuple[str, str]:
        """Both streams once the child is gone; a grandchild holding a pipe cannot stall this."""
        for pump in self._pumps:
            pump.join(_PUMP_JOIN_SECONDS)
        return self.stdout(), self._text(self._err)


def _wait(
    proc: subprocess.Popen[bytes],
    capture: _Capture,
    marker: Path,
    timeout_sec: float,
    complete: OutputComplete | None,
    cancel: threading.Event | None,
) -> AgyResult:
    """Output of `proc`, cut short when its report is whole, agy asks for a login or time is up.

    Raises ProbeCancelledError as soon as `cancel` is set.
    """
    deadline = time.monotonic() + timeout_sec
    seen = 0
    while True:
        if proc.poll() is not None:
            stdout, stderr = capture.finish()
            return AgyResult(proc.returncode, stdout, stderr)
        stdout = capture.stdout()
        if complete is not None and len(stdout) != seen:
            seen = len(stdout)
            if complete(stdout):
                # agy keeps tearing its helpers down for seconds after printing; the report
                # is already whole, so there is nothing left to wait for.
                return AgyResult(0, stdout, "")
        if cancel is not None and cancel.is_set():
            raise ProbeCancelledError
        if marker.exists():
            return AgyResult(-1, "", "登录刷新失败：网络异常或登录已失效", "oauth_prompt")
        if time.monotonic() >= deadline:
            return AgyResult(-1, "", "查询超时", "timeout")
        time.sleep(_POLL_SECONDS)


def run_agy(
    gemini_dir: Path,
    args: Sequence[str],
    timeout_sec: float,
    *,
    complete: OutputComplete | None = None,
    cancel: threading.Event | None = None,
    extra_env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> AgyResult:
    """Run agy with `args` inside `gemini_dir`, as the account whose login is stored there.

    `complete` says whether the output so far is the whole answer; the run then ends at once.
    `extra_env` adds variables to agy's environment, and `cwd` is the folder it runs in.
    Setting `cancel` kills the run and raises ProbeCancelledError.
    """
    stub_dir = install_open_stub()
    cmd = _platform.command_for(AGY_BIN, ["--gemini_dir", str(gemini_dir), *args])
    with tempfile.TemporaryDirectory(prefix="agyq-") as scratch:
        marker = Path(scratch) / "oauth-prompt"
        env = _platform.agy_spawn_env(
            proxy.with_proxy(
                {
                    **os.environ,
                    **(extra_env or {}),
                    # TERM=dumb keeps agy away from the controlling terminal's settings.
                    "TERM": "dumb",
                    "PATH": os.pathsep.join([str(stub_dir), os.environ.get("PATH", "")]),
                    OAUTH_MARKER_ENV: str(marker),
                }
            )
        )
        popen_kwargs: dict[str, object] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "env": env,
            "cwd": cwd,
            "bufsize": 0,
            **_platform.probe_popen_kwargs(),
        }
        try:
            with subprocess.Popen(cmd, **popen_kwargs) as proc:  # type: ignore[call-overload]
                capture = _Capture(proc)
                try:
                    return _wait(proc, capture, marker, timeout_sec, complete, cancel)
                finally:
                    _platform.kill_process_tree(proc)
        except OSError as exc:
            return AgyResult(-1, "", str(exc))


def _usage_complete(stdout: str) -> bool:
    return parse_usage(stdout) is not None


def query_usage(gemini_dir: Path, cancel: threading.Event | None = None) -> AgyResult:
    """Run `agy usage --json`: the limits of the account logged in inside `gemini_dir`."""
    return run_agy(
        gemini_dir,
        ["usage", "--json"],
        PROBE_TIMEOUT_SECONDS,
        complete=_usage_complete,
        cancel=cancel,
    )


def query_models(gemini_dir: Path, cancel: threading.Event | None = None) -> AgyResult:
    """Run `agy models`: the models the account logged in inside `gemini_dir` may select."""
    return run_agy(gemini_dir, ["models"], MODELS_TIMEOUT_SECONDS, cancel=cancel)
