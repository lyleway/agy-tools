"""The Antigravity desktop app on macOS: find every process of it, end them, open it again.

The app is a bundle of about ten processes (main, helpers, a language server). Ending only the
main one leaves the language server running on the old login, so the whole set is ended.

[INPUT]
- agylib._platform.darwin_proc::RunCommand (POS: macOS 进程树查询与清理)
[OUTPUT]
- BUNDLE_ID: Antigravity 桌面应用的 bundle 标识
- MacAntigravityApp: macOS 上的 Antigravity 桌面应用
[POS] macOS 桌面应用进程控制。按 bundle 标识找出应用的全部进程，逐个请求退出（绝不强杀）并等它们
      走完，需要时用系统的 `open` 重新打开。
"""

from __future__ import annotations

import contextlib
import os
import plistlib
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from xml.parsers.expat import ExpatError

from agylib._platform.darwin_proc import RunCommand

BUNDLE_ID = "com.google.antigravity"

# Every process of a bundle runs from a path inside its outermost `.app` directory; helpers sit in
# nested `.app`s, so the first `.app/Contents/` ends the bundle itself.
_BUNDLE_OF_COMMAND = re.compile(r"(/.+?\.app)/Contents/")
_PS_TIMEOUT_SECONDS = 15.0
_OPEN_TIMEOUT_SECONDS = 30.0
_POLL_SECONDS = 0.1


def _own_uid() -> str:
    if sys.platform == "win32":
        raise RuntimeError("macOS only")
    return str(os.getuid())


class MacAntigravityApp:
    """Finds the app by its bundle identifier, wherever it is installed or renamed."""

    def __init__(
        self,
        bundle_id: str = BUNDLE_ID,
        *,
        run_cmd: RunCommand = subprocess.run,
        send_signal: Callable[[int, int], None] = os.kill,
    ) -> None:
        self._bundle_id = bundle_id
        self._run = run_cmd
        self._send_signal = send_signal

    def running(self) -> bool:
        return bool(self._pids({}))

    def quit(self, timeout: float) -> bool:
        identified: dict[str, bool] = {}
        asked: set[int] = set()
        deadline = time.monotonic() + timeout
        # Listed afresh each round: a helper restarted by a dying main process must be asked too.
        while pids := self._pids(identified):
            for pid in pids - asked:
                with contextlib.suppress(ProcessLookupError):
                    self._send_signal(pid, signal.SIGTERM)
            asked |= pids
            if time.monotonic() >= deadline:
                return False
            time.sleep(_POLL_SECONDS)
        return True

    def open(self) -> None:
        try:
            result = self._run(
                ["open", "-b", self._bundle_id],
                capture_output=True,
                text=True,
                check=False,
                timeout=_OPEN_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise OSError("open did not return in time") from exc
        if result.returncode != 0:
            raise OSError(result.stderr.strip() or f"open exited with {result.returncode}")

    def _pids(self, identified: dict[str, bool]) -> set[int]:
        """The user's processes that run from the app's bundle; `identified` caches bundles."""
        pids: set[int] = set()
        for line in self._listing().splitlines():
            pid, _, command = line.strip().partition(" ")
            found = _BUNDLE_OF_COMMAND.match(command.lstrip()) if pid.isdigit() else None
            if found is None:
                continue
            bundle = found.group(1)
            if bundle not in identified:
                identified[bundle] = self._is_the_app(bundle)
            if identified[bundle]:
                pids.add(int(pid))
        return pids

    def _listing(self) -> str:
        """Every process of the current user; a listing that fails is never read as 'none'."""
        try:
            result = self._run(
                ["ps", "-x", "-U", _own_uid(), "-o", "pid=,command="],
                capture_output=True,
                text=True,
                check=False,
                timeout=_PS_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise OSError("ps did not return in time") from exc
        if result.returncode != 0:
            raise OSError(f"ps exited with {result.returncode}: {result.stderr.strip()}")
        return result.stdout

    def _is_the_app(self, bundle: str) -> bool:
        try:
            with (Path(bundle) / "Contents" / "Info.plist").open("rb") as handle:
                identifier = plistlib.load(handle).get("CFBundleIdentifier")
        except (OSError, ValueError, ExpatError):
            return False
        return isinstance(identifier, str) and identifier == self._bundle_id
