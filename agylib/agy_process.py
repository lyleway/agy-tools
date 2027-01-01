"""The agy child of a supervised session: start it, stop it, and clean up after it.

Each agy run reports the hook's events through a file of its own. agy also leaves processes
behind: MCP servers that were still starting, and everything under an agy that had to be
killed. Their pids are noted while agy runs, since once agy exits they cannot be traced.

[INPUT]
- agylib._platform (POS: 平台分发入口)
- agylib.compaction::with_compaction_env (POS: 上下文压缩设置)
- agylib.events::EventTail (POS: 钩子事件解析)
- agylib.hooks::ACCOUNT_ENV, AUTO_BIN_ENV, EVENTS_ENV (POS: agy 钩子配置)
- agylib.live_quota::LiveQuota (POS: 会话实时额度)
- agylib.paths::AGY_AUTO_BIN (POS: 文件路径常量)
- agylib.proctree (POS: 进程树工具)
- agylib.proxy::with_proxy (POS: 代理设置与注入)
- agylib.supervisor_settings::Settings (POS: 监管时间参数)
- agylib.terminal (POS: 终端复位)
[OUTPUT]
- AgyProcess: 启动、停止、转发信号与回收 agy 子进程
- Launch: 一次运行的进程与它的事件文件
[POS] agy 子进程。启动 agy 并为它备好事件文件、代理环境与上下文压缩阈值，请它退出，并回收它留下
      的辅助进程。
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib import _platform, proctree, proxy, terminal
from agylib.compaction import with_compaction_env
from agylib.events import EventTail
from agylib.hooks import ACCOUNT_ENV, AUTO_BIN_ENV, EVENTS_ENV
from agylib.live_quota import LiveQuota
from agylib.paths import AGY_AUTO_BIN
from agylib.supervisor_settings import Settings


@dataclass
class Launch:
    """One agy run: the process and the event file it reports through."""

    child: subprocess.Popen[bytes]
    tail: EventTail
    events_path: Path


class AgyProcess:
    def __init__(
        self,
        agy_bin: Path,
        events_dir: Path,
        settings: Settings,
        live: LiveQuota | None = None,
        compaction_file: Path | None = None,
    ) -> None:
        self._agy_bin = agy_bin
        self._live = live
        self._events_dir = events_dir
        self._settings = settings
        self._compaction_file = compaction_file
        self._launch: Launch | None = None
        self._launches = 0
        self._helpers: set[int] = set()
        self._stop_signal: int | None = None

    @property
    def started(self) -> bool:
        return self._launch is not None

    def current(self) -> Launch:
        if self._launch is None:
            raise RuntimeError("no agy process has been started")
        return self._launch

    def running(self) -> bool:
        return self.current().child.poll() is None

    def spawn(self, args: Sequence[str], account: str = "") -> None:
        """Start agy on `account` (the one its login names; empty when that is not known)."""
        self.discard_events()
        self._launches += 1
        self._events_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        events_path = self._events_dir / f"{os.getpid()}-{self._launches}.jsonl"
        events_path.touch(mode=0o600)
        reported = {
            EVENTS_ENV: str(events_path),
            AUTO_BIN_ENV: str(AGY_AUTO_BIN),
            **({ACCOUNT_ENV: account} if account else {}),
        }
        base_env = with_compaction_env(
            proxy.with_proxy({**os.environ, **reported}), self._compaction_file
        )
        env = _platform.agy_spawn_env(base_env)
        argv = self._live.wrap(self._agy_bin, args) if self._live is not None else args
        child = subprocess.Popen(_platform.command_for(self._agy_bin, argv), env=env)
        self._launch = Launch(child, EventTail(events_path), events_path)
        if self._stop_signal is not None:
            # A stop asked for while this agy was being started still applies to it.
            self.forward(self._stop_signal)

    def stop(self) -> None:
        """Ask agy to quit; it restores the terminal itself on SIGTERM."""
        child = self.current().child
        if child.poll() is not None:
            return
        self._note_helpers(child)
        child.terminate()
        self._wait_for_exit(child)

    def exit_code(self) -> int:
        code = self._wait_for_exit(self.current().child)
        if sys.platform == "win32" and self._stop_signal is not None and code == 1:
            return 0
        return 128 - code if code < 0 else code

    def forward(self, signum: int) -> None:
        """Pass a termination signal on to agy, now or as soon as one is started."""
        self._stop_signal = signum
        if self._launch is not None and self._launch.child.poll() is None:
            self._note_helpers(self._launch.child)
            if sys.platform == "win32":
                self._launch.child.terminate()
            else:
                self._launch.child.send_signal(signum)

    def discard_events(self) -> None:
        if self._launch is not None:
            self._launch.events_path.unlink(missing_ok=True)

    def _note_helpers(self, child: subprocess.Popen[bytes]) -> None:
        """Remember agy's descendants: once agy exits they are reparented and untraceable."""
        self._helpers.update(proctree.descendants(child.pid))

    def _wait_for_exit(self, child: subprocess.Popen[bytes]) -> int:
        """agy's exit status; an agy still running after the timeout is killed."""
        try:
            code = child.wait(timeout=self._settings.terminate_timeout_seconds)
        except subprocess.TimeoutExpired:
            child.kill()
            code = child.wait()
            terminal.sane()
        proctree.reap(self._helpers, self._settings.helper_grace_seconds)
        # Their pids may belong to unrelated processes by the next switch.
        self._helpers.clear()
        return code
