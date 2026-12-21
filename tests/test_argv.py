from __future__ import annotations

import unittest

from agylib.argv import resume_args, should_supervise

RESUME = ["--conversation=ID", "-i", "继续"]


class ShouldSuperviseTest(unittest.TestCase):
    def test_interactive_sessions_are_supervised(self) -> None:
        for args in (
            [],
            ["--model", "gemini-3.8-flash-high"],
            ["-c"],
            ["--continue"],
            ["--conversation=abc"],
            ["--conversation", "abc", "-i", "hello"],
            ["--dangerously-skip-permissions", "--effort", "high"],
        ):
            self.assertTrue(should_supervise(args, interactive=True), args)

    def test_no_terminal_means_no_supervision(self) -> None:
        self.assertFalse(should_supervise([], interactive=False))

    def test_print_help_and_version_pass_through(self) -> None:
        for args in (
            ["-p", "hi"],
            ["--print", "hi"],
            ["--print=hi"],
            ["-print", "hi"],
            ["--prompt", "hi"],
            ["--model", "x", "-p", "hi"],
            ["-h"],
            ["--help"],
            ["--version"],
        ):
            self.assertFalse(should_supervise(args, interactive=True), args)

    def test_subcommands_pass_through(self) -> None:
        for args in (
            ["mcp", "list"],
            ["plugin", "install", "x"],
            ["--model", "m", "update"],
            ["models"],
        ):
            self.assertFalse(should_supervise(args, interactive=True), args)


class ResumeArgsTest(unittest.TestCase):
    def test_plain_session(self) -> None:
        self.assertEqual(resume_args([], "ID", "继续"), RESUME)

    def test_other_options_survive(self) -> None:
        args = ["--model", "m", "--effort", "high", "--dangerously-skip-permissions"]
        self.assertEqual(resume_args(args, "ID", "继续"), [*args, *RESUME])

    def test_session_selecting_flags_are_replaced(self) -> None:
        cases = {
            ("-c",): [],
            ("--continue",): [],
            ("--conversation", "old"): [],
            ("--conversation=old",): [],
            ("-conversation", "old"): [],
            ("-i", "hello"): [],
            ("-i=hello",): [],
            ("--prompt-interactive", "hello"): [],
            ("--prompt-interactive=hello",): [],
            ("--new-project",): [],
            ("--model", "m", "-c", "--effort", "low"): ["--model", "m", "--effort", "low"],
            ("--conversation", "old", "-i", "hi", "--mode", "plan"): ["--mode", "plan"],
            # `=` carries the value, so the next token is an unrelated option to keep.
            ("--conversation=old", "--model", "m"): ["--model", "m"],
            ("-i=hello", "--effort", "high"): ["--effort", "high"],
        }
        for args, kept in cases.items():
            self.assertEqual(resume_args(list(args), "ID", "继续"), [*kept, *RESUME], args)

    def test_a_given_model_replaces_whichever_one_the_options_name(self) -> None:
        cases = {
            (): [],
            ("--model", "old"): [],
            ("--model=old",): [],
            ("-model", "old"): [],
            ("-model=old",): [],
            ("--model", "old", "--model=older"): [],
            ("--effort", "high", "--model", "old", "-c"): ["--effort", "high"],
            ("--model=old", "--effort", "high"): ["--effort", "high"],
        }
        for args, kept in cases.items():
            expected = [*kept, "--model", "new", *RESUME]
            self.assertEqual(resume_args(list(args), "ID", "继续", model="new"), expected, args)

    def test_without_a_model_the_one_in_the_options_is_left_alone(self) -> None:
        self.assertEqual(
            resume_args(["--model=old"], "ID", "继续", model=None), ["--model=old", *RESUME]
        )

    def test_without_a_prompt_the_conversation_is_only_reopened(self) -> None:
        args = ["--model", "m", "-c", "-i", "hello", "--effort", "high"]
        self.assertEqual(
            resume_args(args, "ID", None), ["--model", "m", "--effort", "high", "--conversation=ID"]
        )
        self.assertEqual(
            resume_args(args, "ID", None, model="new"),
            ["--effort", "high", "--model", "new", "--conversation=ID"],
        )

    def test_dangling_model_flag_does_not_crash(self) -> None:
        self.assertEqual(
            resume_args(["--effort", "high", "--model"], "ID", "继续", model="new"),
            ["--effort", "high", "--model", "new", *RESUME],
        )

    def test_dangling_value_flag_does_not_crash(self) -> None:
        self.assertEqual(
            resume_args(["--model", "m", "--conversation"], "ID", "继续"), ["--model", "m", *RESUME]
        )


if __name__ == "__main__":
    unittest.main()
