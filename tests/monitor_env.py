"""What the monitor's test suites share: a screen, a process table, a folder of live sessions."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import unicodedata
import unittest
from contextlib import AbstractContextManager
from unittest import mock

from agylib import hud
from agylib.hud import Status
from tests.support import recorded_status
from tests.tmpdir import TempDirTestCase

ESCAPES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SUPERVISOR = "/usr/bin/python3 /Users/me/.local/bin/agy-auto"
POSIX_ONLY = unittest.skipIf(sys.platform == "win32", "the monitor reads POSIX process tables")


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in ESCAPES.sub("", text))


def status_of(name: str, **changes: object) -> Status:
    status = hud.parse(json.dumps(recorded_status(name, **changes)))
    assert status is not None
    return status


def ps_rows(*rows: str) -> AbstractContextManager[mock.MagicMock | mock.AsyncMock]:
    """`subprocess.run` answering as `ps` with the rows `pid ppid tty command`."""
    done = subprocess.CompletedProcess([], 0, stdout="".join(f"{row}\n" for row in rows))
    return mock.patch("agylib.monitor.subprocess.run", return_value=done)


def all_running() -> AbstractContextManager[mock.MagicMock | mock.AsyncMock]:
    """Every pid names a running process, whatever the system has under that number."""
    return mock.patch("agylib.monitor._running", return_value=True)


class LiveFolderTestCase(TempDirTestCase):
    def live(self, pid: int, name: str = "idle", **changes: object) -> None:
        text = json.dumps(recorded_status(name, **changes))
        (self.tmp / f"{pid}.json").write_text(text, encoding="utf-8")
