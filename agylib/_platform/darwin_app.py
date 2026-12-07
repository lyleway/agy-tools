"""The Antigravity desktop app on macOS: find every process of it, quit it, open it again.

The app is a bundle of about ten processes (main, helpers, a language server). Only the main
process is asked to quit: it winds the others down itself and the whole bundle is gone within
a few seconds. Asked together with its helpers, the real app crashed on the way out or hung, so
they are asked only if they outlive it.

[INPUT]
- agylib._platform.darwin_proc::RunCommand (POS: macOS 进程树后端)
[OUTPUT]
- BUNDLE_ID / APP_FOLDERS: Antigravity 桌面应用的 bundle 标识与常规安装位置
- MacAntigravityApp: macOS 上的 Antigravity 桌面应用
[POS] macOS 桌面应用进程控制。按 bundle 标识找出应用的全部进程，只请主进程退出（绝不强杀），由它
      自己收掉其余进程，主进程走后仍残留的才逐个请求退出；需要时用系统的 `open` 重新打开；
      是否装有这个应用，先看常规安装位置，找不到再问系统的应用登记（LaunchServices）。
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
from collections.abc import Callable, Sequence
from pathlib import Path
from xml.parsers.expat import ExpatError

from agylib._platform.darwin_proc import RunCommand

BUNDLE_ID = "com.google.antigravity"
# Where the app is normally installed; anywhere else it is looked up through the system.
APP_FOLDERS = (Path("/Applications"), Path.home() / "Applications")

# Every process of a bundle runs from a path inside its outermost `.app` directory; helpers sit in
# nested `.app`s, so the first `.app/Contents/` ends the bundle itself.
_BUNDLE_OF_COMMAND = re.compile(r"(/.+?\.app)/Contents/")
_APP_NAME = "Antigravity.app"
_PS_TIMEOUT_SECONDS = 15.0
_OPEN_TIMEOUT_SECONDS = 30.0
_LOOKUP_TIMEOUT_SECONDS = 15.0
_POLL_SECONDS = 0.1
# Asks LaunchServices, which knows an app wherever it lives (Spotlight does not list every
# install); the bundle identifier arrives as an argument, never spliced into the script.
_INSTALLED_SCRIPT = (
    'function run(argv) { ObjC.import("AppKit");'
    " var url = $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier(argv[0]);"
    ' return url.isNil() ? "" : ObjC.unwrap(url.path); }'
)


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
        app_folders: Sequence[Path] = APP_FOLDERS,
    ) -> None:
        self._bundle_id = bundle_id
        self._run = run_cmd
        self._send_signal = send_signal
        self._app_folders = app_folders

    def installed(self) -> bool:
        # Looking at the usual place costs a file read; the system lookup starts a process.
        if any(self._is_the_app(str(folder / _APP_NAME)) for folder in self._app_folders):
            return True
        try:
            result = self._run(
                ["osascript", "-l", "JavaScript", "-e", _INSTALLED_SCRIPT, self._bundle_id],
                capture_output=True,
                text=True,
                check=False,
                timeout=_LOOKUP_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise OSError("osascript did not return in time") from exc
        if result.returncode != 0:
            raise OSError(result.stderr.strip() or f"osascript exited with {result.returncode}")
        return bool(result.stdout.strip())

    def running(self) -> bool:
        return bool(self.process_ids())

    def process_ids(self) -> frozenset[int]:
        main, rest = self._processes({})
        return frozenset(main | rest)

    def quit(self, timeout: float) -> bool:
        identified: dict[str, bool] = {}
        asked: set[int] = set()
        deadline = time.monotonic() + timeout
        # Listed afresh each round: what the main process leaves behind is asked once it has gone.
        while True:
            main, rest = self._processes(identified)
            if not main and not rest:
                return True
            # The main process goes first and alone: asked together with its helpers the real app
            # crashed or hung, asked alone it takes them with it.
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
