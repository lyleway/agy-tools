"""The Antigravity desktop app on macOS: find every process of it, quit it, open it again.

The app is a bundle of about ten processes (main, helpers, a language server). Only the main
process is asked to quit: it winds the others down in order and the whole bundle is gone within
a few seconds. Ending its helpers underneath it makes it crash on the way out, so they are asked
only if they outlive it.

[INPUT]
- agylib._platform.darwin_proc::RunCommand (POS: macOS 进程树查询与清理)
[OUTPUT]
- BUNDLE_ID: Antigravity 桌面应用的 bundle 标识
- MacAntigravityApp: macOS 上的 Antigravity 桌面应用
[POS] macOS 桌面应用进程控制。按 bundle 标识找出应用的全部进程，只请主进程退出（绝不强杀），由它
      有序收掉其余进程，主进程走后仍残留的才逐个请求退出；需要时用系统的 `open` 重新打开。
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
        main, rest = self._processes({})
        return bool(main or rest)

    def quit(self, timeout: float) -> bool:
        identified: dict[str, bool] = {}
        asked: set[int] = set()
        deadline = time.monotonic() + timeout
        # Listed afresh each round: what the main process leaves behind is asked once it has gone.
        while True:
            main, rest = self._processes(identified)
            if not main and not rest:
                return True
            # The main process goes first and alone. Helpers that vanish underneath it make it
            # crash (a crash report each time), and it takes them with it when left to itself.
            pids = (main or rest) - asked
            for pid in pids:
                with contextlib.suppress(ProcessLookupError):
                    self._send_signal(pid, signal.SIGTERM)
            asked |= pids
            if time.monotonic() >= deadline:
                return False
            time.sleep(_POLL_SECONDS)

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

    def _processes(self, identified: dict[str, bool]) -> tuple[set[int], set[int]]:
        """The user's processes that run from the app's bundle, as (main, the rest).

        The main process is the bundle's own executable; helpers and the language server run from
        deeper inside. `identified` caches which bundles are the app.
        """
        main: set[int] = set()
        rest: set[int] = set()
        for line in self._listing().splitlines():
            pid, _, command = line.strip().partition(" ")
            command = command.lstrip()
            found = _BUNDLE_OF_COMMAND.match(command) if pid.isdigit() else None
            if found is None:
                continue
            bundle = found.group(1)
            if bundle not in identified:
                identified[bundle] = self._is_the_app(bundle)
            if identified[bundle]:
                is_main = command.startswith(f"{bundle}/Contents/MacOS/")
                (main if is_main else rest).add(int(pid))
        return main, rest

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
