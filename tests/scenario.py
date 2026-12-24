"""Scaffolding for supervisor tests: a scripted fake agy plus a scripted account picker."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import mock

from agylib.accounts import AccountStore
from agylib.catalog import ModelCatalog
from agylib.errors import ProbeCancelledError
from agylib.exhaustion import QuotaLedger
from agylib.launch import Anchor
from agylib.live_quota import LiveQuota
from agylib.rotation_groups import RotationGroups
from agylib.selection import Choice, Family, Shortfall
from agylib.session_status import SessionStatus
from agylib.supervisor_settings import Settings
from agylib.usage_accounts import AccountJournal
from tests.support import (
    ACCOUNTS,
    FAKE_AGY,
    FIXTURES,
    ONE_GROUP,
    TEST_SETTINGS,
    make_supervisor,
    write_plan,
)

CONVERSATION = "conv-0001-aaaa"
QUOTA = (
    "generating and executing: RESOURCE_EXHAUSTED (code 429): Individual quota reached. "
    "Please upgrade your subscription to increase your limits. Resets in 33m32s."
)
# The limit the Claude and GPT models share, as agy words it (the error of a captured event).
THIRD_PARTY = (
    "generating and executing: transport error (ResourceExhausted, HTTP 429): Third-party quota "
    "reached. Please switch to Gemini models or upgrade your subscription to increase your "
    "limits. Resets in 4h59m45s.: RESOURCE_EXHAUSTED (code 429): Third-party quota reached. "
    "Please switch to Gemini models or upgrade your subscription to increase your limits. "
    "Resets in 4h59m45s."
)
# agy 1.6 words the 5-hour third-party limit as a "usage limit reached" error.
THIRD_PARTY_USAGE_LIMIT = (
    "generating and executing: transport error (ResourceExhausted, HTTP 429): 5-hour "
    "third-party usage limit reached. Switch to Gemini models or wait for your limit to "
    "reset. Resets in 4h59m45s.: RESOURCE_EXHAUSTED (code 429): 5-hour third-party usage "
    "limit reached. Switch to Gemini models or wait for your limit to reset. Resets in "
    "4h59m45s."
)
RESUME = [f"--conversation={CONVERSATION}", "-i", "继续"]
REOPEN = [f"--conversation={CONVERSATION}"]  # a session moved at the user's request: no message
WATCHDOG_SECONDS = 30.0
_STATUS_PAYLOAD: dict[str, object] = json.loads(
    (FIXTURES / "status_payload.json").read_text(encoding="utf-8")
)

# What the picker does on a call: offer an account, report that none has quota, or fail.
Pick = Choice | Shortfall | Exception


def quota_event(after: float = 0.1, **extra: object) -> dict[str, object]:
    return {"after": after, "reason": "ERROR", "error": QUOTA, **extra}


def swap_event(to: str = "", after: float = 0.1, **extra: object) -> dict[str, object]:
    """A `/swap` typed in the session, for `to` (empty: whichever account suits best)."""
    return {"after": after, "swap_to": to, **extra}


def third_party_event(after: float = 0.1, **extra: object) -> dict[str, object]:
    return {
        "after": after,
        "reason": "ERROR",
        "error": THIRD_PARTY,
        "model_name": "claude-opus-5-5-high",
        **extra,
    }


def status_payload(
    email: str = "a@x.com", gemini_5h_left: float | None = None
) -> dict[str, object]:
    """What agy hands its status line, as captured: Gemini's windows in use, Claude / GPT's not."""
    payload = copy.deepcopy(_STATUS_PAYLOAD)
    limits = payload["quota"]
    assert isinstance(limits, dict)
    if gemini_5h_left is not None:
        limits["gemini-5h"]["remaining_fraction"] = gemini_5h_left
    return {**payload, "email": email}


class Scenario:
    """One supervisor run: shared keychain, scripted fake agy, scripted picker."""

    def __init__(
        self,
        test: unittest.TestCase,
        launches: list[dict[str, object]],
        picks: Sequence[Pick] = (),
        pick_delay: float = 0.0,
        settings: Settings = TEST_SETTINGS,
        agy_wrapper: bool = False,
        groups: Callable[[], RotationGroups] = lambda: ONE_GROUP,
        anchor: str | None = None,
        pinned: bool = False,
        say: Callable[[str], None] | None = None,
        catalog: Callable[[], ModelCatalog] = ModelCatalog,
        live: bool = False,
        ledger: bool = False,
    ) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-sup-"))
        test.addCleanup(shutil.rmtree, self.tmp, True)
        plan = write_plan(self.tmp, launches)
        env = mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)})
        env.start()
        test.addCleanup(env.stop)
        self.alerts: list[str] = []
        self.picks = list(picks)
        self.pick_delay = pick_delay
        self.pick_calls: list[tuple[str, Family | None]] = []
        self.pick_pools: list[list[str]] = []
        self.status_file = self.tmp / "status.json"
        self.log_file = self.tmp / "agy.log"
        self.wrapper = self.tmp / ("agy.py" if sys.platform == "win32" else "agy")
        self.cache_path = self.tmp / "quota.json"
        self.usage_accounts = AccountJournal(self.tmp / "usage-accounts.jsonl")
        self.user_settings = self.tmp / "settings.json"
        self.live_file = self.tmp / "live" / "1.json"
        if agy_wrapper:
            self._write_wrapper()
        self.supervisor, self.store, self.keychain = make_supervisor(
            self.tmp,
            self._pick,
            settings,
            self.alerts.append,
            self.wrapper if agy_wrapper else FAKE_AGY,
            groups,
            Anchor(anchor, self.log_file) if anchor else None,
            pinned,
            SessionStatus(self.status_file, "pinned" if pinned else "auto", "m")
            if anchor
            else None,
            say,
            catalog,
            LiveQuota(
                helper=self.tmp / "statusline",
                live_file=self.live_file,
                user_settings=self.user_settings,
                cache_path=self.cache_path,
                accounts=lambda: ACCOUNTS,
            )
            if live
            else None,
            QuotaLedger(lambda: ACCOUNTS, self.cache_path) if ledger else None,
            self.usage_accounts,
        )

    def _write_wrapper(self) -> None:
        """A deletable `agy` executable, to simulate the binary vanishing mid-session."""
        if sys.platform == "win32":
            script = (
                "import subprocess, sys\n"
                f"sys.exit(subprocess.run([{sys.executable!r}, {str(FAKE_AGY)!r}, "
                "*sys.argv[1:]], check=False).returncode)\n"
            )
            self.wrapper.write_text(script, encoding="utf-8")
        else:
            script = f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_AGY}" "$@"\n'
            self.wrapper.write_text(script, encoding="utf-8")
            self.wrapper.chmod(0o755)

    def _pick(
        self,
        _store: AccountStore,
        accounts: Sequence[str],
        current: str,
        family: Family | None,
        cancel: threading.Event,
    ) -> Choice | Shortfall:
        self.pick_calls.append((current, family))
        self.pick_pools.append(list(accounts))
        # Like the real picker, it looks up now and then so that a stop request ends the wait.
        deadline = time.monotonic() + self.pick_delay
        while time.monotonic() < deadline:
            if cancel.wait(0.05):
                raise ProbeCancelledError
        pick = self.picks.pop(0) if self.picks else Shortfall()
        if isinstance(pick, Exception):
            raise pick
        return pick

    def run(self, args: Sequence[str] = ()) -> tuple[int, str]:
        # A regression must fail the assertions, not hang the suite on a fake agy that never
        # exits; the supervisor turns this SIGTERM into an orderly stop.
        watchdog = threading.Timer(WATCHDOG_SECONDS, os.kill, (os.getpid(), signal.SIGTERM))
        watchdog.start()
        errors = io.StringIO()
        try:
            with contextlib.redirect_stderr(errors):
                code = self.supervisor.run(args)
        finally:
            watchdog.cancel()
        return code, errors.getvalue()

    def launches(self) -> list[dict[str, object]]:
        record = self.tmp / "record.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]

    def status_lines(self) -> list[dict[str, object]]:
        """What the status line command answered each fake agy that ran one."""
        record = self.tmp / "record.status"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]

    def helper_pids(self, index: int) -> list[int]:
        pids = self.launches()[index]["helper_pids"]
        assert isinstance(pids, list)
        return [int(str(pid)) for pid in pids]

    def status(self) -> dict[str, object]:
        status: dict[str, object] = json.loads(self.status_file.read_text(encoding="utf-8"))
        return status

    def journal(self) -> str:
        path = self.tmp / "journal.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def slot_email(self) -> str | None:
        return self.store.current_email()

    def slot_raw(self) -> str | None:
        return self.store.slot_raw()
