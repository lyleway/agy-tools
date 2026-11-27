"""Harness for `AcpSupervisor` end-to-end tests: a scripted fake agy driven over a stdin pipe."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from collections.abc import Callable
from unittest import mock

from agylib.accounts import AccountStore
from agylib.acp_supervisor import AcpSupervisor
from agylib.acp_turn import Picker
from agylib.app_login import AppLoginSync
from agylib.catalog import ModelCatalog
from agylib.journal import Journal
from agylib.selection import pick_account
from tests.support import (
    ACCOUNTS,
    FAKE_AGY,
    TEST_SETTINGS,
    FileKeychain,
    sign_in_app,
    write_plan,
)
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS
SendFn = Callable[[dict[str, object]], None]
WaitDoneFn = Callable[[int], None]
DriveFn = Callable[[SendFn, list[dict[str, object]], WaitDoneFn, threading.Condition], None]


class AcpSessionTestCase(TempDirTestCase):
    """Runs one `AcpSupervisor` session against the fake agy and records what it emits."""

    def setUp(self) -> None:
        super().setUp()
        self.workdir = self.tmp / "project"
        self.workdir.mkdir()
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed(ACCOUNTS, live=A)
        self.store = AccountStore(self.keychain, self.tmp / "slot.lock")
        self.journal = Journal(self.tmp / "journal.log", lambda _m: None)
        self.events_dir = self.tmp / "events"
        self.log_file = self.tmp / "acp.log"

    def run_session(
        self,
        steps: list[dict[str, object]],
        *,
        initial_account: str = A,
        pinned: bool = False,
        initial_model: str = "",
        initial_mode: str = "",
        load_id: str = "",
        grace_seconds: float = 0.05,
        pool: list[str] | None = None,
        catalog: ModelCatalog | None = None,
        pick_fn: Picker | None = None,
        app_account: str = "",
        drive: DriveFn | None = None,
    ) -> tuple[int, list[dict[str, object]]]:
        """Run the session until `drive` finishes; a non-empty `app_account` signs the app in."""
        plan = write_plan(self.tmp, steps)
        events: list[dict[str, object]] = []
        ready_seen = threading.Event()
        turn_done_count = 0
        cond = threading.Condition()

        read_fd, write_fd = os.pipe()
        self.addCleanup(self._safe_close, read_fd)
        self.addCleanup(self._safe_close, write_fd)
        stdin_stream = os.fdopen(read_fd, "r", encoding="utf-8")
        writer = os.fdopen(write_fd, "w", encoding="utf-8")
        self.addCleanup(stdin_stream.close)
        self.addCleanup(writer.close)

        def emit(payload: dict[str, object]) -> None:
            nonlocal turn_done_count
            with cond:
                events.append(payload)
                if payload.get("event") == "ready":
                    ready_seen.set()
                if payload.get("event") == "turn_done":
                    turn_done_count += 1
                cond.notify_all()

        def send(cmd: dict[str, object]) -> None:
            writer.write(json.dumps(cmd, ensure_ascii=False) + "\n")
            writer.flush()

        def wait_turn_done(expected: int) -> None:
            deadline = time.monotonic() + 15.0
            with cond:
                while turn_done_count < expected:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        raise TimeoutError(f"timed out waiting for turn_done #{expected}: {events}")
                    cond.wait(rem)

        settings = TEST_SETTINGS.__class__(
            **{**TEST_SETTINGS.__dict__, "credential_grace_seconds": grace_seconds}
        )
        app_login: AppLoginSync | None = None
        if app_account:
            sign_in_app(self.keychain, app_account)
            app_login = AppLoginSync(self.keychain, self.store.backup_raw)
        supervisor = AcpSupervisor(
            agy_bin=FAKE_AGY,
            store=self.store,
            pool=lambda: list(pool if pool is not None else ACCOUNTS),
            all_accounts=lambda: list(ACCOUNTS),
            pick=pick_fn or pick_account,
            catalog=lambda: catalog or ModelCatalog(),
            journal=self.journal,
            events_dir=self.events_dir,
            log_file=self.log_file,
            cwd=self.workdir,
            initial_account=initial_account,
            pinned=pinned,
            initial_model=initial_model,
            initial_mode=initial_mode,
            load_id=load_id,
            emit=emit,
            stdin_stream=stdin_stream,
            settings=settings,
            app_login=app_login,
        )

        def driver() -> None:
            assert ready_seen.wait(timeout=15.0), f"never became ready: {events}"
            try:
                if drive is not None:
                    drive(send, events, wait_turn_done, cond)
            finally:
                send({"cmd": "shutdown"})

        t = threading.Thread(target=driver, daemon=True)
        with mock.patch.dict(os.environ, {"FAKE_AGY_PLAN": str(plan)}):
            t.start()
            code = supervisor.run()
            t.join(timeout=10.0)
        return code, events

    @staticmethod
    def _safe_close(fd: int) -> None:
        with contextlib.suppress(OSError):
            os.close(fd)
