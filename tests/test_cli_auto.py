"""agy-auto entry point: when it supervises, when it steps aside, and the hook commands."""

from __future__ import annotations

import contextlib
import io
import unittest
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn
from unittest import mock

from agylib import cli_auto
from agylib.hooks import PASSTHROUGH_ENV, HookConfigError
from agylib.paths import ACCOUNTS_FILE, AGY_BIN, EVENTS_DIR, MANUAL_ONLY_FILE

ACCOUNTS = ["a@x.com", "b@x.com", "c@x.com"]
Execve = Callable[[Path, Sequence[str], Mapping[str, str]], NoReturn]


class ExecError(Exception):
    """Raised by the execve stand-in, which (like the real one) never returns."""

    def __init__(self, path: str, argv: list[str], env: Mapping[str, str]) -> None:
        super().__init__(path)
        self.path, self.argv, self.env = path, argv, env


def fake_execve(binary: Path, args: Sequence[str], env: Mapping[str, str]) -> NoReturn:
    raise ExecError(str(binary), [str(binary), *args], env)


class Terminal(io.StringIO):
    """A captured stream that can claim to be (or not be) a terminal."""

    def __init__(self, tty: bool) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


@dataclass(frozen=True)
class Outcome:
    code: int | None
    out: str
    err: str


def refused_supervisor() -> mock.Mock:
    """A `Supervisor` class that fails the test building it: such a launch must be plain agy."""
    return mock.Mock(side_effect=AssertionError("this launch must not be supervised"))


def refused_watch() -> mock.Mock:
    """A `watch_agy` that fails the test calling it: plain agy needs no watching."""
    return mock.Mock(side_effect=AssertionError("this launch must not watch the agy build"))


def recording_watch(events: list[str]) -> mock.MagicMock:
    """A `watch_agy` that notes in `events` when its block begins and ends."""
    watch = mock.MagicMock()
    watch.return_value.__enter__.side_effect = lambda: events.append("watch begins")
    watch.return_value.__exit__.side_effect = lambda *_: events.append("watch ends")
    return watch


def supervisor_on(account: str, events: list[str] | None = None) -> mock.MagicMock:
    """A `Supervisor` class whose instances find `account` in the slot and run agy to status 5."""
    supervisor = mock.MagicMock()
    supervisor.return_value.settled_account.return_value = account

    def run(_args: list[str]) -> int:
        # The pool is read while the session runs (as at every switch), with the files patched.
        supervisor.pool_seen = supervisor.call_args.kwargs["pool"]()
        if events is not None:
            events.append("agy runs")
        return 5

    supervisor.return_value.run.side_effect = run
    return supervisor


@contextlib.contextmanager
def session(
    stdin_tty: bool,
    stdout_tty: bool,
    accounts: Sequence[str],
    execve: Execve,
    manual_only: Sequence[str] = (),
    supervisor: mock.Mock | None = None,
    watch: mock.Mock | None = None,
) -> Iterator[tuple[Terminal, Terminal]]:
    out, err = Terminal(stdout_tty), Terminal(stdout_tty)

    def listed(path: Path = ACCOUNTS_FILE) -> list[str]:
        return list(manual_only if path == MANUAL_ONLY_FILE else accounts)

    with (
        mock.patch("agylib.accounts.load_accounts", side_effect=listed),
        mock.patch("agylib.cli_auto.Supervisor", supervisor or refused_supervisor()),
        mock.patch("agylib.cli_auto.watch_agy", watch or refused_watch()),
        mock.patch("agylib.cli_auto._platform.exec_or_run", execve),
        mock.patch("sys.stdin", Terminal(stdin_tty)),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        yield out, err


def run_main(
    argv: list[str],
    stdin_tty: bool = True,
    stdout_tty: bool = True,
    accounts: Sequence[str] = ACCOUNTS,
    execve: Execve = fake_execve,
    manual_only: Sequence[str] = (),
    supervisor: mock.Mock | None = None,
    watch: mock.Mock | None = None,
) -> Outcome:
    with session(stdin_tty, stdout_tty, accounts, execve, manual_only, supervisor, watch) as (
        out,
        err,
    ):
        try:
            code: int | None = cli_auto.main(argv)
        except SystemExit as request:
            code = request.code if isinstance(request.code, int) else None
    return Outcome(code, out.getvalue(), err.getvalue())


class PassThroughTest(unittest.TestCase):
    def assert_becomes_agy(
        self,
        argv: list[str],
        stdin_tty: bool = True,
        stdout_tty: bool = True,
        accounts: Sequence[str] = ACCOUNTS,
        manual_only: Sequence[str] = (),
    ) -> None:
        with self.assertRaises(ExecError) as caught:
            run_main(argv, stdin_tty, stdout_tty, accounts, manual_only=manual_only)
        self.assertEqual(caught.exception.path, str(AGY_BIN))
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), *argv])
        # Left alone on purpose: the guard hook must know not to warn about this session.
        self.assertEqual(caught.exception.env.get(PASSTHROUGH_ENV), "1")

    def test_a_single_account_gains_nothing_from_supervision(self) -> None:
        self.assert_becomes_agy([], accounts=["a@x.com"])

    def test_no_accounts_file_means_plain_agy(self) -> None:
        self.assert_becomes_agy(["--model", "m"], accounts=[])

    def test_manual_only_accounts_leave_nothing_to_rotate_between(self) -> None:
        self.assert_becomes_agy([], accounts=["a@x.com", "b@x.com"], manual_only=["b@x.com"])

    def test_a_session_on_a_manual_only_account_is_plain_agy_and_says_so(self) -> None:
        supervisor = supervisor_on("c@x.com")
        with (
            session(True, True, ACCOUNTS, fake_execve, ["c@x.com"], supervisor) as (_, err),
            self.assertRaises(ExecError) as caught,
        ):
            cli_auto.main(["--model", "m"])
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), "--model", "m"])
        self.assertIn("c@x.com", err.getvalue())
        supervisor.return_value.run.assert_not_called()

    def test_a_session_without_a_full_terminal_is_never_supervised(self) -> None:
        for stdin_tty, stdout_tty in ((False, False), (True, False), (False, True)):
            with self.subTest(stdin_tty=stdin_tty, stdout_tty=stdout_tty):
                self.assert_becomes_agy([], stdin_tty, stdout_tty)

    def test_print_mode_and_subcommands_are_never_supervised(self) -> None:
        for argv in (["-p", "hello"], ["--version"], ["mcp", "list"], ["--help"]):
            with self.subTest(argv=argv):
                self.assert_becomes_agy(argv)

    def test_an_unlaunchable_agy_exits_127_with_the_reason(self) -> None:
        broken = mock.Mock(side_effect=OSError("no such file"))
        outcome = run_main([], accounts=["a@x.com"], execve=broken)
        self.assertEqual(outcome.code, 127)
        self.assertIn("no such file", outcome.err)


class SupervisedTest(unittest.TestCase):
    def setUp(self) -> None:
        # In order: the watch beginning, agy running, the watch ending.
        self.events: list[str] = []
        self.watch = recording_watch(self.events)

    def supervised(
        self,
        args: list[str],
        problem: str | None = None,
        manual_only: Sequence[str] = (),
        account: str = ACCOUNTS[0],
    ) -> tuple[Outcome, mock.MagicMock]:
        supervisor = supervisor_on(account, self.events)
        with mock.patch("agylib.cli_auto.hooks.problem", return_value=problem):
            outcome = run_main(
                args, manual_only=manual_only, supervisor=supervisor, watch=self.watch
            )
        return outcome, supervisor

    def test_interactive_sessions_run_under_the_supervisor(self) -> None:
        outcome, supervisor = self.supervised(["--model", "m"])
        self.assertEqual((outcome.code, outcome.err), (5, ""))
        kwargs = supervisor.call_args.kwargs
        self.assertEqual((kwargs["agy_bin"], supervisor.pool_seen), (AGY_BIN, ACCOUNTS))
        self.assertEqual(kwargs["events_dir"], EVENTS_DIR)
        supervisor.return_value.run.assert_called_once_with(["--model", "m"])

    def test_manual_only_accounts_are_not_rotation_candidates(self) -> None:
        _, supervisor = self.supervised([], manual_only=["c@x.com"])
        self.assertEqual(supervisor.pool_seen, ["a@x.com", "b@x.com"])

    def test_a_slot_with_no_readable_account_is_still_supervised(self) -> None:
        _, supervisor = self.supervised([], manual_only=["c@x.com"], account="")
        supervisor.return_value.run.assert_called_once_with([])

    def test_ctrl_c_while_waiting_for_another_account_operation_starts_nothing(self) -> None:
        supervisor = supervisor_on(ACCOUNTS[0])
        supervisor.return_value.settled_account.side_effect = KeyboardInterrupt
        outcome = run_main([], supervisor=supervisor)
        self.assertEqual((outcome.code, outcome.err), (130, ""))
        supervisor.return_value.run.assert_not_called()

    def test_a_hook_problem_is_shown_before_agy_starts(self) -> None:
        outcome, supervisor = self.supervised([], problem="钩子缺失")
        self.assertEqual(outcome.err, "[agy-auto] 钩子缺失\n")
        supervisor.return_value.run.assert_called_once()

    def test_the_session_runs_inside_the_background_watch_of_the_agy_build(self) -> None:
        self.supervised([])
        self.assertEqual(self.events, ["watch begins", "agy runs", "watch ends"])

    def test_the_watch_speaks_through_the_sessions_own_journal_about_the_agy_it_runs(self) -> None:
        _, supervisor = self.supervised([])
        journal, agy_bin = self.watch.call_args.args
        self.assertIs(journal, supervisor.call_args.kwargs["journal"])
        self.assertEqual(agy_bin, AGY_BIN)


class HookCommandsTest(unittest.TestCase):
    def test_install_reports_what_changed(self) -> None:
        for changed, expected in ((True, "已安装"), (False, "已是最新")):
            with (
                self.subTest(changed=changed),
                mock.patch("agylib.cli_auto.hooks.install", return_value=changed),
                mock.patch("agylib.cli_auto.HOOK_BIN", Path(__file__)),
                mock.patch("agylib.cli_auto.GUARD_BIN", Path(__file__)),
            ):
                outcome = run_main(["--install-hook"])
                self.assertEqual((outcome.code, outcome.err), (0, ""))
                self.assertIn(expected, outcome.out)

    def test_install_warns_about_each_missing_hook_script_and_what_it_costs(self) -> None:
        missing = Path("/nonexistent/script")
        for name, effect in (("HOOK_BIN", "自动切换"), ("GUARD_BIN", "未监管会话的提示")):
            with (
                self.subTest(script=name),
                mock.patch("agylib.cli_auto.hooks.install", return_value=True),
                mock.patch("agylib.cli_auto.HOOK_BIN", Path(__file__)),
                mock.patch("agylib.cli_auto.GUARD_BIN", Path(__file__)),
                mock.patch(f"agylib.cli_auto.{name}", missing),
            ):
                outcome = run_main(["--install-hook"])
            self.assertEqual(outcome.code, 0)
            self.assertIn(f"{missing} 不存在，{effect}暂不会生效", outcome.err)

    def test_a_hooks_file_that_cannot_be_edited_is_reported_not_overwritten(self) -> None:
        for flag, target in (("--install-hook", "install"), ("--uninstall-hook", "uninstall")):
            error = HookConfigError("坏文件")
            with (
                self.subTest(flag=flag),
                mock.patch(f"agylib.cli_auto.hooks.{target}", side_effect=error),
            ):
                outcome = run_main([flag])
                self.assertEqual((outcome.code, outcome.err), (1, "坏文件\n"))

    def test_uninstall_succeeds_whether_or_not_a_hook_was_present(self) -> None:
        for changed, expected in ((True, "已移除"), (False, "没有需要移除")):
            with (
                self.subTest(changed=changed),
                mock.patch("agylib.cli_auto.hooks.uninstall", return_value=changed),
            ):
                outcome = run_main(["--uninstall-hook"])
                self.assertEqual((outcome.code, outcome.err), (0, ""))
                self.assertIn(expected, outcome.out)

    def test_selftest_status_is_the_exit_status(self) -> None:
        with mock.patch("agylib.cli_auto.selftest.run", return_value=3):
            self.assertEqual(run_main(["--selftest"]).code, 3)

    def test_status_report_status_is_the_exit_status(self) -> None:
        with mock.patch("agylib.cli_auto.status.run", return_value=2):
            self.assertEqual(run_main(["--status"]).code, 2)


if __name__ == "__main__":
    unittest.main()
