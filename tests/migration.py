"""The scratch machine every migration test runs on: agy-bar installed, agy管家 not yet there."""

from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

from agylib.token_slot import AccountError
from tests.agy_bar_fixture import unpack
from tests.core_command import CoreCommandTest
from tests.support import FileKeychain

Tree = dict[str, str]


def tree_of(root: Path) -> Tree:
    """Everything under `root`: a file's text, `-> target` for a link, `/` for a folder."""
    found: Tree = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            found[relative] = f"-> {path.readlink()}"
        elif path.is_dir():
            found[relative] = "/"
        else:
            found[relative] = path.read_text(encoding="utf-8")
    return found


class RefusingKeychain:
    """A keychain that is locked, or that the user did not let anything read."""

    def read(self, service: str, account: str) -> str | None:
        raise AccountError("locked")

    def write(self, service: str, account: str, secret: str) -> None:
        raise AssertionError("agy-bar's keychain is never written")

    def delete(self, service: str, account: str) -> None:
        raise AssertionError("agy-bar's keychain is never changed")


@unittest.skipIf(sys.platform == "win32", "migrating from agy-bar is for macOS")
class MigrationTest(CoreCommandTest):
    """`self.env` points everything agy管家 and agy-bar keep into one scratch home folder."""

    def setUp(self) -> None:
        super().setUp()
        self.home = self.env.terminal.home
        self.bar_keychain = FileKeychain(self.tmp / "agy-bar-keychain.json")
        gemini = self.home / ".gemini"
        self.env = replace(
            self.env,
            terminal=replace(self.env.terminal, darwin=True, supported=True),
            agy_bar_keychain=self.bar_keychain,
            hooks_file=gemini / "config" / "hooks.json",
            hook_bin=self.home / ".local" / "bin" / "agy-auto-hook",
            cli_data_dir=gemini / "antigravity-cli",
            skills_dir=gemini / "antigravity-cli" / "skills",
            migrations_dir=self.tmp / "migrations",
        )

    def use_shell(self, shell: str) -> None:
        terminal = replace(self.env.terminal, environ={"SHELL": shell, "PATH": "/usr/bin"})
        self.env = replace(self.env, terminal=terminal)

    def install_agy_bar(self, scenario: str) -> None:
        """Lay out what agy-bar's installer (and account store) left in `scenario`."""
        for service, items in unpack(scenario, self.home).items():
            for account, secret in items.items():
                self.bar_keychain.write(service, account, secret)

    def read(self, relative: str) -> str:
        return (self.home / relative).read_text(encoding="utf-8")

    def machine(self) -> Tree:
        """The scratch machine as files, without migration records, logs and (empty) lock files."""
        return {
            path: content
            for path, content in tree_of(self.tmp).items()
            if not path.startswith("migrations") and not path.endswith((".lock", ".log"))
        }
