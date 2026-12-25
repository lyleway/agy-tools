"""Everything the core can put in front of the person using the app is worded for them."""

from __future__ import annotations

import ast
import re
import unittest
from collections.abc import Iterator
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "agylib"
# Calls whose argument at the given position the app shows as it is: the message of an
# error class, the reason a session gives up, the text of the session banner, the desktop
# notification of an alert, the refusal a command typed in a session is answered with. What went
# wrong technically belongs in `detail`, which only the journal receives.
TEXT_AT = {
    "AccountError": 0,
    "AddAccountCancelledError": 0,
    "AddAccountError": 0,
    "AppEngineError": 0,
    "AppSwitchError": 0,
    "GroupError": 0,
    "HookConfigError": 0,
    "LaunchError": 0,
    "MigrationError": 0,
    "SkillsError": 0,
    "SubscriptionError": 0,
    "TerminalError": 0,
    "UnjudgedAccountsError": 0,
    "UserFacingError": 0,
    "WeightError": 0,
    "_give_up": 0,
    "_report": 1,
    "_stuck": 0,
    "_tell_stuck": 0,
    "alert": 0,
    "refusal": 0,
}
# A login's `token` is technical; `tokens` is the unit a usage report counts, which is what its
# reader came to see.
JARGON = re.compile(
    r"槽位|校验|OAuth|JSON|token(?!s\b)|stderr|traceback|errno|pid|keychain|slot|agy-auto|agy-core",
    re.IGNORECASE,
)
CJK = re.compile(r"[\u4e00-\u9fff]")
# What a migration from another tool says, apart from the command line's own hints: the words of
# these modules are shown by the app as they are.
MIGRATION_WORDING = (
    "agy_bar_files",
    "agy_bar_logins",
    "migrate_apply",
    "migrate_journal",
    "migrate_plan",
)
# What the usage report says, in the terminal and in a session.
REPORT_WORDING = ("stats_view",)
# The terminal report names the commands the user types.
COMMANDS_NAMED = re.compile(r"agy-auto|agy-core")


def _wording(node: ast.expr, constants: dict[str, str]) -> str:
    """The fixed text of a string, an f-string or a module constant; interpolations are data."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_wording(part, constants) for part in node.values)
    if isinstance(node, ast.Name):
        return constants.get(node.id, "")
    return ""


def _module_constants(tree: ast.Module) -> dict[str, str]:
    return {
        target.id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _called(call: ast.Call) -> str:
    if isinstance(call.func, ast.Name):
        return call.func.id
    return call.func.attr if isinstance(call.func, ast.Attribute) else ""


def _user_texts(path: Path) -> Iterator[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    constants = _module_constants(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        position = TEXT_AT.get(_called(node))
        if position is not None and len(node.args) > position:
            yield node.lineno, _wording(node.args[position], constants)


def _phrases(path: Path) -> Iterator[tuple[int, str]]:
    """Every Chinese string of a module that is not a docstring."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and CJK.search(node.value)
        ):
            yield node.lineno, node.value


class UserCopyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.texts = [
            (f"{path.name}:{line}", text)
            for path in sorted(PACKAGE.glob("*.py"))
            for line, text in _user_texts(path)
            if text
        ]

    def test_the_scan_keeps_finding_the_wording(self) -> None:
        # A guard that matches nothing would pass for the wrong reason.
        self.assertGreater(len(self.texts), 20)

    def test_no_technical_vocabulary_reaches_the_user(self) -> None:
        leaks = [f"{where} {text}" for where, text in self.texts if JARGON.search(text)]
        self.assertEqual(leaks, [])

    def test_the_words_of_the_usage_report_are_plain(self) -> None:
        phrases = [
            (name, line, text)
            for name in REPORT_WORDING
            for line, text in _phrases(PACKAGE / f"{name}.py")
        ]
        self.assertGreater(len(phrases), 10)
        leaks = [f"{name}.py:{line} {text}" for name, line, text in phrases if JARGON.search(text)]
        self.assertEqual(leaks, [])

    def test_the_words_of_a_migration_are_plain(self) -> None:
        leaks = [
            f"{name}.py:{line} {text}"
            for name in MIGRATION_WORDING
            for line, text in _phrases(PACKAGE / f"{name}.py")
            if JARGON.search(text)
        ]
        self.assertEqual(leaks, [])

    def test_the_terminal_report_of_a_migration_is_plain_but_for_the_commands_it_names(
        self,
    ) -> None:
        leaks = [
            f"{name}.py:{line} {text}"
            for name in ("migrate_report", "cli_migrate")
            for line, text in _phrases(PACKAGE / f"{name}.py")
            if JARGON.search(COMMANDS_NAMED.sub("", text))
        ]
        self.assertEqual(leaks, [])

    def test_the_migration_wording_scan_keeps_finding_the_wording(self) -> None:
        found = [text for name in MIGRATION_WORDING for _, text in _phrases(PACKAGE / f"{name}.py")]
        self.assertGreater(len(found), 20)

    def test_everything_the_user_reads_is_in_chinese(self) -> None:
        other = [f"{where} {text}" for where, text in self.texts if not CJK.search(text)]
        self.assertEqual(other, [])


if __name__ == "__main__":
    unittest.main()
