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
from agylib.exhaustion import QuotaLedger
from agylib.hooks import AUTO_BIN_ENV, PASSTHROUGH_ENV, HookConfigError
from agylib.paths import AGY_AUTO_BIN, AGY_BIN, CLI_DATA_DIR, EVENTS_DIR
from agylib.rotation_groups import RotationGroups

ACCOUNTS = ["a@x.com", "b@x.com", "c@x.com"]
GROUPS = RotationGroups({"G": tuple(ACCOUNTS)})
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


def plain_display() -> mock.Mock:
    """A `display_args` that leaves the arguments alone: the real one asks the real agy."""
    return mock.Mock(side_effect=lambda _agy, args, _settings: list(args))


def settings_display() -> mock.Mock:
    """A `display_args` that gives the session a `--settings` argument, as the real one does."""
    return mock.Mock(side_effect=lambda _agy, args, _settings: ["--settings", "{}", *args])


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
        # The groups are read while the session runs (as at every switch), with the files patched.
        supervisor.groups_seen = supervisor.call_args.kwargs["groups"]()
        if events is not None:
            events.append("agy runs")
        return 5

    supervisor.return_value.run.side_effect = run
    return supervisor


@contextlib.contextmanager
def session(
    stdin_tty: bool,
    stdout_tty: bool,
    groups: RotationGroups,
    execve: Execve,
    supervisor: mock.Mock | None = None,
    watch: mock.Mock | None = None,
    display: mock.Mock | None = None,
) -> Iterator[tuple[Terminal, Terminal]]:
    out, err = Terminal(stdout_tty), Terminal(stdout_tty)

    with (
        mock.patch("agylib.cli_auto.load_rotation_groups", side_effect=lambda: groups),
        mock.patch("agylib.cli_auto.Supervisor", supervisor or refused_supervisor()),
        mock.patch("agylib.cli_auto.watch_agy", watch or refused_watch()),
        mock.patch("agylib.cli_auto.display_args", display or plain_display()),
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
    groups: RotationGroups = GROUPS,
    execve: Execve = fake_execve,
    supervisor: mock.Mock | None = None,
    watch: mock.Mock | None = None,
    display: mock.Mock | None = None,
) -> Outcome:
    with session(stdin_tty, stdout_tty, groups, execve, supervisor, watch, display) as (out, err):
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
        groups: RotationGroups = GROUPS,
    ) -> None:
        with self.assertRaises(ExecError) as caught:
            run_main(argv, stdin_tty, stdout_tty, groups)
        self.assertEqual(caught.exception.path, str(AGY_BIN))
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), *argv])
        # Left alone on purpose: the guard hook must know not to warn about this session.
        self.assertEqual(caught.exception.env.get(PASSTHROUGH_ENV), "1")
        # Commands typed into it are answered by the agy-auto that left it alone.
        self.assertEqual(caught.exception.env.get(AUTO_BIN_ENV), str(AGY_AUTO_BIN))

    def test_a_single_account_gains_nothing_from_supervision(self) -> None:
        self.assert_becomes_agy([], groups=RotationGroups({"G": ("a@x.com",)}))

    def test_no_accounts_means_plain_agy(self) -> None:
        self.assert_becomes_agy(["--model", "m"], groups=RotationGroups({}))

    def test_accounts_in_no_group_leave_nothing_to_rotate_between(self) -> None:
        self.assert_becomes_agy([], groups=RotationGroups({}, ("a@x.com", "b@x.com")))

    def test_groups_of_one_account_leave_nothing_to_rotate_between(self) -> None:
        self.assert_becomes_agy(
            [], groups=RotationGroups({"Pro": ("a@x.com",), "Free": ("b@x.com",)})
        )

    def assert_session_on_is_plain_agy(self, account: str, groups: RotationGroups) -> str:
        supervisor = supervisor_on(account)
        with (
            session(True, True, groups, fake_execve, supervisor) as (_, err),
            self.assertRaises(ExecError) as caught,
        ):
            cli_auto.main(["--model", "m"])
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), "--model", "m"])
        supervisor.return_value.run.assert_not_called()
        return err.getvalue()

    def test_a_session_on_an_account_in_no_group_is_plain_agy_and_says_so(self) -> None:
        said = self.assert_session_on_is_plain_agy(
            "c@x.com", RotationGroups({"G": ("a@x.com", "b@x.com")}, ("c@x.com",))
        )
        self.assertIn("c@x.com 没有加入轮换分组", said)

    def test_a_session_on_an_account_alone_in_its_group_is_plain_agy_and_says_so(self) -> None:
        said = self.assert_session_on_is_plain_agy(
            "c@x.com", RotationGroups({"G": ("a@x.com", "b@x.com"), "Solo": ("c@x.com",)})
        )
        self.assertIn("分组「Solo」里没有其它账号", said)

    def test_a_session_without_a_full_terminal_is_never_supervised(self) -> None:
        for stdin_tty, stdout_tty in ((False, False), (True, False), (False, True)):
            with self.subTest(stdin_tty=stdin_tty, stdout_tty=stdout_tty):
                self.assert_becomes_agy([], stdin_tty, stdout_tty)

    def test_print_mode_and_subcommands_are_never_supervised(self) -> None:
        for argv in (["-p", "hello"], ["--version"], ["mcp", "list"], ["--help"]):
            with self.subTest(argv=argv):
                self.assert_becomes_agy(argv)

    def test_an_interactive_session_left_alone_still_gets_the_display(self) -> None:
        display = settings_display()
        with self.assertRaises(ExecError) as caught:
            run_main(["--model", "m"], groups=RotationGroups({}), display=display)
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), "--settings", "{}", "--model", "m"])
        display.assert_called_once_with(AGY_BIN, ["--model", "m"], CLI_DATA_DIR / "settings.json")

    def test_a_session_on_an_account_alone_in_its_group_gets_the_display_too(self) -> None:
        display = settings_display()
        groups = RotationGroups({"G": ("a@x.com", "b@x.com"), "Solo": ("c@x.com",)})
        with (
            session(True, True, groups, fake_execve, supervisor_on("c@x.com"), display=display),
            self.assertRaises(ExecError) as caught,
        ):
            cli_auto.main(["--model", "m"])
        self.assertEqual(caught.exception.argv, [str(AGY_BIN), "--settings", "{}", "--model", "m"])

    def test_print_mode_subcommands_and_pipes_get_no_display(self) -> None:
        for argv, stdin_tty, stdout_tty in (
            (["-p", "hello"], True, True),
            (["mcp", "list"], True, True),
            ([], False, True),
            ([], True, False),
        ):
            display = settings_display()
            with self.subTest(argv=argv, stdin_tty=stdin_tty, stdout_tty=stdout_tty):
                with self.assertRaises(ExecError) as caught:
                    run_main(argv, stdin_tty, stdout_tty, RotationGroups({}), display=display)
                self.assertEqual(caught.exception.argv, [str(AGY_BIN), *argv])
                display.assert_not_called()

    def test_an_unlaunchable_agy_exits_127_with_the_reason(self) -> None:
        broken = mock.Mock(side_effect=OSError("no such file"))
        outcome = run_main([], groups=RotationGroups({}), execve=broken)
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
        groups: RotationGroups = GROUPS,
        account: str = ACCOUNTS[0],
    ) -> tuple[Outcome, mock.MagicMock]:
        supervisor = supervisor_on(account, self.events)
        with mock.patch("agylib.cli_auto.hooks.problem", return_value=problem):
            outcome = run_main(args, groups=groups, supervisor=supervisor, watch=self.watch)
        return outcome, supervisor

    def test_interactive_sessions_run_under_the_supervisor(self) -> None:
        outcome, supervisor = self.supervised(["--model", "m"])
        self.assertEqual((outcome.code, outcome.err), (5, ""))
        kwargs = supervisor.call_args.kwargs
        self.assertEqual((kwargs["agy_bin"], supervisor.groups_seen), (AGY_BIN, GROUPS))
        self.assertEqual(kwargs["events_dir"], EVENTS_DIR)
        supervisor.return_value.run.assert_called_once_with(["--model", "m"])

    def test_a_quota_error_of_the_session_is_written_to_the_quota_cache(self) -> None:
        _, supervisor = self.supervised([])
        self.assertIsInstance(supervisor.call_args.kwargs["ledger"], QuotaLedger)

    def test_a_slot_with_no_readable_account_is_still_supervised(self) -> None:
        _, supervisor = self.supervised([], account="")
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

    def test_monitor_gets_its_arguments_and_its_status_is_the_exit_status(self) -> None:
        with mock.patch("agylib.cli_auto.monitor.run", return_value=2) as run:
            self.assertEqual(run_main(["--monitor", "--once"]).code, 2)
        run.assert_called_once_with(["--once"])


if __name__ == "__main__":
    unittest.main()
