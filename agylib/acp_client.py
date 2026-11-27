"""Cross-platform stdio JSON-RPC 2.0 client for a single `agy acp` subprocess.

Handles bidirectional JSON-RPC concurrently: outbound client requests (`initialize`,
`session/new`, `session/load`, `session/resume`, `session/prompt`, `session/set_config_option`),
inbound agent notifications (`session/update`), and inbound server-to-client RPC requests
(`session/request_permission`, `elicitation/create`) without blocking the reader loop.

[INPUT]
- agylib._platform (POS: 跨平台启动环境与进程清理)
- agylib.proctree (POS: 后代及 MCP 辅助进程回收)
[OUTPUT]
- AcpClient / AcpRpcError / JsonDict
[POS] ACP 进程客户端。封装单个 `agy acp` 进程的跨平台 stdio 双向 JSON-RPC 通信与进程树清理。
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform, proctree

JsonDict = dict[str, object]
RequestId = int | str
NotificationHandler = Callable[[str, JsonDict], None]
RequestHandler = Callable[[RequestId, str, JsonDict], None]
ExitHandler = Callable[[int | None], None]
StderrHandler = Callable[[str], None]

_SHUTDOWN_GRACE_SECONDS = 2.0
_REAP_GRACE_SECONDS = 1.0


class AcpRpcError(RuntimeError):
    """Error returned by `agy acp` or transport termination before a response arrived."""

    def __init__(self, code: int, message: str, data: object = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


@dataclass
class _PendingCall:
    event: threading.Event
    result: JsonDict | None = None
    error: AcpRpcError | None = None


def _popen_platform_options() -> tuple[bool, int]:
    opts = _platform.probe_popen_kwargs()
    start_new_session = bool(opts.get("start_new_session", False))
    raw_flags = opts.get("creationflags", 0)
    creationflags = raw_flags if isinstance(raw_flags, int) else 0
    return start_new_session, creationflags


class AcpClient:
    """Thread-safe stdio JSON-RPC 2.0 client bound to one `agy acp` process."""

    def __init__(
        self,
        agy_bin: Path,
        cwd: Path,
        env: Mapping[str, str],
        extra_args: Sequence[str] = (),
        *,
        on_notification: NotificationHandler | None = None,
        on_request: RequestHandler | None = None,
        on_exit: ExitHandler | None = None,
        on_stderr: StderrHandler | None = None,
    ) -> None:
        self._cmd = _platform.command_for(agy_bin, ["acp", *extra_args])
        self._cwd = cwd
        self._env = _platform.agy_spawn_env(env)
        self._on_notification = on_notification
        self._on_request = on_request
        self._on_exit = on_exit
        self._on_stderr = on_stderr

        self._proc: subprocess.Popen[bytes] | None = None
        self._write_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[RequestId, _PendingCall] = {}
        self._next_id = 1
        self._closed = False
        self._exit_notified = False
        self._reader_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def returncode(self) -> int | None:
        return self._proc.poll() if self._proc is not None else None

    def start(self) -> None:
        if self._proc is not None:
            raise RuntimeError("AcpClient already started")
        start_new_session, creationflags = _popen_platform_options()
        self._proc = subprocess.Popen(
            self._cmd,
            cwd=str(self._cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self._env,
            bufsize=0,
            start_new_session=start_new_session,
            creationflags=creationflags,
        )
        self._reader_thread = threading.Thread(
            target=self._read_stdout, name=f"acp-stdout-{self._proc.pid}", daemon=True
        )
        self._stderr_thread = threading.Thread(
            target=self._read_stderr, name=f"acp-stderr-{self._proc.pid}", daemon=True
        )
        self._reader_thread.start()
        self._stderr_thread.start()

    def request(
        self,
        method: str,
        params: JsonDict | None = None,
        timeout: float | None = None,
    ) -> JsonDict:
        proc = self._proc
        if proc is None or proc.stdin is None or self._closed:
            raise AcpRpcError(-32000, "ACP 进程尚未启动或已关闭")

        pending = _PendingCall(threading.Event())
        with self._pending_lock:
            req_id = self._next_id
            self._next_id += 1
            self._pending[req_id] = pending

        payload: JsonDict = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params

        try:
            self._send_json(payload)
        except Exception as exc:
            with self._pending_lock:
                self._pending.pop(req_id, None)
            if isinstance(exc, AcpRpcError):
                raise
            raise AcpRpcError(-32000, f"发送 ACP 请求失败: {exc}") from exc

        if not pending.event.wait(timeout=timeout):
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise AcpRpcError(-32001, f"ACP 请求超时: {method}")
        if pending.error is not None:
            raise pending.error
        return pending.result if pending.result is not None else {}

    def notify(self, method: str, params: JsonDict | None = None) -> None:
        payload: JsonDict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._send_json(payload)

    def reply(self, request_id: RequestId, result: JsonDict) -> None:
        self._send_json({"jsonrpc": "2.0", "id": request_id, "result": result})

    def reply_error(self, request_id: RequestId, code: int, message: str) -> None:
        self._send_json(
            {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
        )

    def descendant_pids(self) -> list[int]:
        if self._proc is None:
            return []
        return proctree.descendants(self._proc.pid)

    def stop(
        self,
        grace_seconds: float = _SHUTDOWN_GRACE_SECONDS,
        reap_seconds: float = _REAP_GRACE_SECONDS,
    ) -> int | None:
        """Stop `agy acp` cleanly and reap all child/MCP processes."""
        self._closed = True
        proc = self._proc
        if proc is None:
            return None

        helpers = self.descendant_pids()
        self._close_stdin()

        if proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.terminate()
            deadline = time.monotonic() + grace_seconds
            while proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.04)

        if proc.poll() is None:
            if sys.platform == "win32":
                with contextlib.suppress(OSError):
                    proc.kill()
            else:
                # Signal the isolated process group if SIGTERM didn't finish it cleanly.
                with contextlib.suppress(ProcessLookupError, OSError):
                    import signal

                    os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(subprocess.SubprocessError):
                proc.wait(timeout=1.0)

        self._fail_all_pending(AcpRpcError(-32000, "ACP 会话已关闭"))
        if helpers:
            proctree.reap(helpers, reap_seconds)
        code = proc.poll()
        self._join_threads()
        return code

    def _close_stdin(self) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            return
        with self._write_lock, contextlib.suppress(OSError, ValueError):
            proc.stdin.close()

    def _join_threads(self) -> None:
        current = threading.current_thread()
        for thread in (self._reader_thread, self._stderr_thread):
            if thread is not None and thread is not current and thread.is_alive():
                thread.join(timeout=1.0)

    def _send_json(self, message: JsonDict) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or self._closed:
            raise AcpRpcError(-32000, "ACP 管道不可用")
        encoded = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._write_lock:
            try:
                proc.stdin.write(encoded)
                proc.stdin.flush()
            except OSError as exc:
                raise AcpRpcError(-32000, f"写入 ACP 管道失败: {exc}") from exc

    def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            while True:
                raw = proc.stdout.readline()
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                self._dispatch_line(text)
        except (OSError, ValueError):
            pass
        finally:
            code: int | None = None
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                code = proc.wait(timeout=1.0)
            self._fail_all_pending(AcpRpcError(-32000, "ACP 进程已退出"))
            if not self._exit_notified:
                self._exit_notified = True
                if self._on_exit is not None:
                    self._on_exit(code)

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        with contextlib.suppress(OSError, ValueError):
            while True:
                raw = proc.stderr.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line and self._on_stderr is not None:
                    self._on_stderr(line)

    def _dispatch_line(self, line: str) -> None:
        try:
            parsed: object = json.loads(line)
        except ValueError:
            return
        if not isinstance(parsed, dict):
            return

        method = parsed.get("method")
        has_id = "id" in parsed and isinstance(parsed["id"], int | str)
        if isinstance(method, str):
            raw_params = parsed.get("params")
            params: JsonDict = raw_params if isinstance(raw_params, dict) else {}
            if has_id:
                req_id = parsed["id"]
                assert isinstance(req_id, int | str)
                if self._on_request is not None:
                    self._on_request(req_id, method, params)
                else:
                    self.reply_error(req_id, -32601, f"Unhandled request: {method}")
            elif self._on_notification is not None:
                self._on_notification(method, params)
            return

        if has_id:
            req_id = parsed["id"]
            assert isinstance(req_id, int | str)
            with self._pending_lock:
                pending = self._pending.pop(req_id, None)
            if pending is None:
                return
            err = parsed.get("error")
            if isinstance(err, dict):
                raw_code = err.get("code", -32000)
                code = raw_code if isinstance(raw_code, int) else -32000
                msg = str(err.get("message") or "ACP 请求失败")
                pending.error = AcpRpcError(code, msg, err.get("data"))
            else:
                res = parsed.get("result")
                pending.result = res if isinstance(res, dict) else {}
            pending.event.set()

    def _fail_all_pending(self, error: AcpRpcError) -> None:
        with self._pending_lock:
            waiting = list(self._pending.values())
            self._pending.clear()
        for call in waiting:
            if call.error is None and call.result is None:
                call.error = error
            call.event.set()
