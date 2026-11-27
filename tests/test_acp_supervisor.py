"""End-to-end tests for `AcpSupervisor`: auth grace, streaming, 429 handoff, resume, files."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import threading
import time
import unittest
from collections.abc import Callable
from unittest import mock

from agylib import acp_runtime, proctree
from agylib.accounts import AccountStore
from agylib.acp_supervisor import AcpSupervisor
from agylib.acp_turn import Picker
from agylib.catalog import Model, ModelCatalog
from agylib.journal import Journal
from agylib.launch import LaunchError
from agylib.selection import Choice, pick_account
from tests.support import (
    ACCOUNTS,
    FAKE_AGY,
    TEST_SETTINGS,
    FileKeychain,
    kill_quietly,
    write_plan,
)
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS
SendFn = Callable[[dict[str, object]], None]
WaitDoneFn = Callable[[int], None]
DriveFn = Callable[[SendFn, list[dict[str, object]], WaitDoneFn, threading.Condition], None]


def _chunk_texts(events: list[dict[str, object]]) -> str:
    parts: list[str] = []
    for ev in events:
        if ev.get("event") != "update":
            continue
        upd = ev.get("update")
        if not isinstance(upd, dict) or upd.get("sessionUpdate") != "agent_message_chunk":
            continue
        content = upd.get("content")
        if isinstance(content, dict):
            parts.append(str(content.get("text") or ""))
    return "".join(parts)


class AcpSupervisorTest(TempDirTestCase):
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

    def _run_session(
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
        drive: DriveFn | None = None,
    ) -> tuple[int, list[dict[str, object]]]:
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

    def test_ready_fires_before_slow_grace_and_restores_slot_on_exit(self) -> None:
        ready_at: list[float] = []

        def drive(_send: SendFn, _ev: list[dict[str, object]], *_rest: object) -> None:
            ready_at.append(time.monotonic())

        t0 = time.monotonic()
        code, events = self._run_session([{}], initial_account=B, grace_seconds=0.8, drive=drive)
        self.assertEqual(code, 0)
        self.assertLess(ready_at[0] - t0, 0.5)
        self.assertEqual(self.store.current_email(), A)
        ready_ev = next(e for e in events if e.get("event") == "ready")
        self.assertEqual(ready_ev["account"], B)

    def test_load_replays_history_and_applies_initial_model_and_mode(self) -> None:
        step: dict[str, object] = {
            "replay_updates": [
                {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "hi"}},
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "hello back"},
                },
            ]
        }
        code, events = self._run_session(
            [step], initial_model="gemini-4-neon-high", initial_mode="auto", load_id="hist-123"
        )
        self.assertEqual(code, 0)
        names = [e.get("event") for e in events]
        self.assertLess(names.index("replay_start"), names.index("replay_done"))
        self.assertLess(names.index("replay_done"), names.index("ready"))
        ready_ev = next(e for e in events if e.get("event") == "ready")
        self.assertEqual(ready_ev["model"], "gemini-4-neon-high")
        self.assertEqual(ready_ev["permission_mode"], "auto")
        self.assertTrue(ready_ev["loaded"])

    def test_auto_mode_suppresses_429_chunk_rotates_reaps_helpers_and_resumes(self) -> None:
        quota_msg = "\n⚠ RESOURCE_EXHAUSTED (code 429): Individual quota reached. Resets in 2h."
        step1: dict[str, object] = {
            "helpers": 1,
            "acp_turns": [
                {
                    "chunks": [quota_msg],
                    "events": [
                        {
                            "error": "RESOURCE_EXHAUSTED (code 429): Individual quota reached.",
                            "model_name": "gemini-3.8-flash-high",
                        }
                    ],
                }
            ],
        }
        step2: dict[str, object] = {"acp_turns": [{"chunks": ["Continued seamlessly!"]}]}

        def drive(
            send: SendFn,
            _events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            _c: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "build feature"})
            wait_done(2)

        code, events = self._run_session(
            [step1, step2],
            initial_account=A,
            pinned=False,
            pick_fn=lambda *_args: Choice(B, 90),
            drive=drive,
        )
        self.assertEqual(code, 0)
        done1, done2 = [e for e in events if e.get("event") == "turn_done"]
        self.assertEqual(done1["stop_reason"], "quota_handoff")
        self.assertGreaterEqual(int(str(done1["suppress_quota_chunks"])), 1)
        self.assertEqual(done2["stop_reason"], "end_turn")

        rec_lines = (self.tmp / "record.jsonl").read_text(encoding="utf-8").splitlines()
        records = [json.loads(line) for line in rec_lines]
        self.assertEqual([r["slot"] for r in records], [A, B])
        helpers = [int(p) for p in records[0]["helper_pids"]]
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(proctree.live_pids(helpers), set())

    def test_pinned_exhausted_keeps_account_and_emits_exhausted_status(self) -> None:
        msg = "RESOURCE_EXHAUSTED (code 429): Individual quota reached."
        step: dict[str, object] = {
            "acp_turns": [{"chunks": [f"\n⚠ {msg}"], "events": [{"error": msg}]}]
        }

        def drive(
            send: SendFn,
            _events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            _c: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "hi"})
            wait_done(1)

        code, events = self._run_session([step], initial_account=B, pinned=True, drive=drive)
        self.assertEqual(code, 0)
        self.assertTrue(any(e.get("state") == "exhausted" for e in events))
        lines = (self.tmp / "record.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)

    def test_manual_switch_and_workspace_files_and_permission_reply(self) -> None:
        (self.workdir / "src").mkdir()
        (self.workdir / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
        (self.workdir / ".git").mkdir()
        (self.workdir / ".git" / "config").write_text("x", encoding="utf-8")

        step1: dict[str, object] = {
            "acp_turns": [
                {
                    "permission": {
                        "toolCall": {"toolCallId": "tc1", "title": "Write"},
                        "options": [{"optionId": "allow", "name": "Allow"}],
                    },
                    "chunks": ["done1"],
                }
            ]
        }
        step2: dict[str, object] = {"acp_turns": [{"chunks": ["on-C"]}]}

        def drive(
            send: SendFn,
            events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            cond: threading.Condition,
        ) -> None:
            send({"cmd": "list_files", "request_id": "lf1", "query": "main", "limit": 10})
            send({"cmd": "prompt", "turn_id": "t1", "text": "go"})
            deadline = time.monotonic() + 15.0
            with cond:
                while not any(e.get("event") == "permission_request" for e in events):
                    self.assertTrue(cond.wait(deadline - time.monotonic()))
            req = next(e for e in events if e.get("event") == "permission_request")
            send(
                {
                    "cmd": "permission_reply",
                    "request_id": req["request_id"],
                    "outcome": "selected",
                    "option_id": "allow",
                }
            )
            wait_done(1)
            send({"cmd": "switch_account", "account": C})
            with cond:
                while sum(1 for e in events if e.get("event") == "ready") < 2:
                    self.assertTrue(cond.wait(15.0))
            send({"cmd": "prompt", "turn_id": "t2", "text": "after switch"})
            wait_done(2)

        catalog = ModelCatalog()
        catalog.record(A, [Model("gemini-3.8-flash-high", "Flash")], 0.0)
        catalog.record(C, [Model("gemini-3.8-flash-high", "Flash")], 0.0)
        code, events = self._run_session(
            [step1, step2], initial_account=A, catalog=catalog, drive=drive
        )
        self.assertEqual(code, 0)
        files_ev = next(e for e in events if e.get("event") == "workspace_files")
        raw_files = files_ev["files"]
        assert isinstance(raw_files, list)
        paths = [item["path"] for item in raw_files if isinstance(item, dict)]
        self.assertEqual(paths, ["src/main.py"])
        self.assertEqual([e["account"] for e in events if e.get("event") == "ready"], [A, C])

    def test_circuit_breaker_stops_after_max_unproductive_switches(self) -> None:
        msg = "RESOURCE_EXHAUSTED (code 429): Individual quota reached."
        quota_step: dict[str, object] = {
            "acp_turns": [{"chunks": [f"\n⚠ {msg}"], "events": [{"error": msg}]}]
        }
        steps = [quota_step for _ in range(8)]
        choices = [Choice(B, 90), Choice(A, 80)] * 4
        idx = 0

        def next_choice(*_args: object) -> Choice:
            nonlocal idx
            c = choices[idx % len(choices)]
            idx += 1
            return c

        def drive(
            send: SendFn,
            _events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            _c: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "loop"})
            wait_done(6)

        code, events = self._run_session(steps, initial_account=A, pick_fn=next_choice, drive=drive)
        self.assertEqual(code, 0)
        exhausted = [e for e in events if e.get("state") == "exhausted"]
        self.assertTrue(exhausted)
        self.assertIn("连续多个账号", str(exhausted[-1]["message"]))

    def test_cancel_turn_elicitation_and_attachments(self) -> None:
        note = self.workdir / "note.txt"
        note.write_text("file body", encoding="utf-8")
        step: dict[str, object] = {
            "acp_turns": [
                {"wait_for_cancel": True},
                {
                    "elicitation": {
                        "elicitationId": "el-2",
                        "message": "Pick env",
                        "requestedSchema": {"type": "object"},
                    },
                    "chunks": ["all-set"],
                },
            ]
        }

        def drive(
            send: SendFn,
            events: list[dict[str, object]],
            wait_done: WaitDoneFn,
            cond: threading.Condition,
        ) -> None:
            send({"cmd": "prompt", "turn_id": "t1", "text": "slow"})
            with cond:
                while not any(e.get("event") == "turn_start" for e in events):
                    self.assertTrue(cond.wait(15.0))
            send({"cmd": "cancel"})
            wait_done(1)

            send(
                {
                    "cmd": "prompt",
                    "turn_id": "t2",
                    "text": "check attachments",
                    "attachments": [
                        {"kind": "file", "path": str(note), "name": "note.txt"},
                        {"kind": "image", "mime_type": "image/png", "data_base64": "AQID"},
                    ],
                }
            )
            with cond:
                while not any(e.get("event") == "elicitation_request" for e in events):
                    self.assertTrue(cond.wait(15.0))
            req = next(e for e in events if e.get("event") == "elicitation_request")
            send(
                {
                    "cmd": "elicitation_reply",
                    "request_id": req["request_id"],
                    "action": "accept",
                    "content": {"env": "prod"},
                }
            )
            wait_done(2)

        code, events = self._run_session([step], initial_account=A, drive=drive)
        self.assertEqual(code, 0)
        dones = [e for e in events if e.get("event") == "turn_done"]
        self.assertEqual([d["stop_reason"] for d in dones], ["cancelled", "end_turn"])
        self.assertIn('"env": "prod"', _chunk_texts(events))

    def test_failed_manual_switch_preserves_account_and_reports_failed(self) -> None:
        real_spawn = acp_runtime.spawn_and_handshake
        calls = 0

        def fail_second(**kwargs: object) -> acp_runtime.HandshakeResult:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise LaunchError("无法切换到目标账号", "auth rejected")
            return real_spawn(**kwargs)  # type: ignore[arg-type]

        def drive(
            send: SendFn,
            events: list[dict[str, object]],
            _wait_done: WaitDoneFn,
            cond: threading.Condition,
        ) -> None:
            send({"cmd": "switch_account", "account": C})
            with cond:
                while not any(e.get("state") == "failed" for e in events):
                    self.assertTrue(cond.wait(15.0))

        with mock.patch("agylib.acp_supervisor.spawn_and_handshake", side_effect=fail_second):
            code, events = self._run_session([{}], initial_account=A, drive=drive)
        self.assertEqual(code, 0)
        failed = [e for e in events if e.get("state") == "failed"][-1]
        self.assertEqual(failed["account"], A)

    def test_same_account_startup_skips_credential_grace_sleep(self) -> None:
        ready_at: list[float] = []

        def drive(_send: SendFn, _ev: list[dict[str, object]], *_rest: object) -> None:
            ready_at.append(time.monotonic())

        t0 = time.monotonic()
        # `live=A` matches `initial_account=A`: supervisor should not sleep `grace_seconds=0.8`.
        code, _events = self._run_session([{}], initial_account=A, grace_seconds=0.8, drive=drive)
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - t0, 0.7)

    def test_workspace_file_search_coalesces_without_blocking_cancel_or_shutdown(self) -> None:
        from agylib import acp_commands
        from agylib.acp_session_helpers import ConfigState

        started = threading.Event()
        release = threading.Event()
        emitted: list[dict[str, object]] = []
        stop_event = threading.Event()
        emit_lock = threading.Lock()
        cancel_calls: list[str] = []

        class Host:
            cwd = self.workdir
            store = self.store
            journal = self.journal

            def __init__(self) -> None:
                self.search = acp_commands.WorkspaceFileSearch(
                    self.cwd, self.emit_json, stop_event
                )

            def request_shutdown(self) -> None:
                stop_event.set()
                self.search.close()

            def cancel_active_turn(self) -> None:
                cancel_calls.append("cancelled")

            def set_pinned_mode(self, _pinned: bool) -> None:
                return

            def current_client(self) -> tuple[None, str, str, str]:
                return (None, "", "", "")

            def current_config(self) -> ConfigState:
                return ConfigState()

            def update_config_from_server(self, *_args: object) -> None:
                return

            def pool(self) -> list[str]:
                return []

            def all_accounts(self) -> list[str]:
                return []

            def catalog(self) -> ModelCatalog:
                return ModelCatalog()

            def pick(self, *_args: object) -> None:
                return None

            def current_state(self) -> str:
                return "running"

            def emit_json(self, payload: dict[str, object]) -> None:
                with emit_lock:
                    emitted.append(payload)

            def emit_status(self, *_args: object) -> None:
                return

            def emit_notice(self, *_args: object) -> None:
                return

            def request_workspace_files(self, request_id: str, query: str, limit: int) -> None:
                self.search.enqueue(request_id, query, limit)

            def resume_on(self, _email: str, _session_id: str) -> None:
                return

        def slow_scan(
            _cwd: object,
            query: str,
            *,
            limit: int = 40,
            should_abort: Callable[[], bool] | None = None,
        ) -> list[dict[str, object]]:
            _ = limit
            if query == "slow":
                started.set()
                release.wait(timeout=2.0)
                if should_abort is not None and should_abort():
                    return []
            return [{"path": f"{query}.py", "name": f"{query}.py", "ext": "py", "is_dir": False}]

        host = Host()
        self.addCleanup(host.search.close)
        q: queue.Queue[acp_commands.WorkItem] = queue.Queue()
        with mock.patch.object(acp_commands, "list_workspace_files", side_effect=slow_scan):
            t0 = time.monotonic()
            acp_commands.dispatch_stdin_line(
                host,  # type: ignore[arg-type]
                q,
                json.dumps({"cmd": "list_files", "request_id": "r1", "query": "slow"}),
            )
            self.assertTrue(started.wait(timeout=2.0))
            acp_commands.dispatch_stdin_line(
                host,  # type: ignore[arg-type]
                q,
                json.dumps({"cmd": "list_files", "request_id": "r2", "query": "fast"}),
            )
            acp_commands.dispatch_stdin_line(
                host,  # type: ignore[arg-type]
                q,
                json.dumps({"cmd": "cancel"}),
            )
            dispatch_elapsed = time.monotonic() - t0
            self.assertLess(dispatch_elapsed, 0.3)
            self.assertEqual(cancel_calls, ["cancelled"])

            release.set()
            deadline = time.monotonic() + 2.0
            while not emitted and time.monotonic() < deadline:
                time.sleep(0.01)
            host.search.close()
            host.search.join(timeout=1.0)

        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["request_id"], "r2")
        self.assertEqual(emitted[0]["query"], "fast")


if __name__ == "__main__":
    unittest.main()
