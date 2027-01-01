"""The scratch environment every agy-core command test runs against."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from collections.abc import Mapping
from unittest import mock

from agylib import cli_core
from agylib.accounts import AccountStore
from agylib.cli_env import Environment
from agylib.proxy_detect import Candidate
from agylib.stats_refresh import Root, StatsSettings
from agylib.terminal_setup import COMMANDS, TerminalEnv
from tests.support import ACCOUNTS, FAKE_AGY, FakeAntigravityApp, FileKeychain
from tests.tmpdir import TempDirTestCase

A, B, C = ACCOUNTS


def no_proxies() -> list[Candidate]:
    """A proxy search that finds nothing: the real one would ask the machine running the tests."""
    return []


class CoreCommandTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        keychain = FileKeychain(self.tmp / "keychain.json")
        keychain.seed(ACCOUNTS, live=A)
        self.keychain = keychain
        self.app = FakeAntigravityApp(keychain)
        self.env = Environment(
            store=AccountStore(keychain, self.tmp / "slot.lock"),
            app_keychain=keychain,
            antigravity_app=self.app,
            app_daemon_dir=self.tmp / "daemon",
            app_auto_file=self.tmp / "app-auto.json",
            app_auto_lock=self.tmp / "app-auto.lock",
            accounts_file=self.tmp / "accounts.txt",
            rotation_groups_file=self.tmp / "rotation-groups.json",
            account_weights_file=self.tmp / "weights.json",
            account_aliases_file=self.tmp / "aliases.json",
            account_subscriptions_file=self.tmp / "subscriptions.json",
            cache_path=self.tmp / "quota.json",
            models_cache=self.tmp / "models.json",
            warmup_file=self.tmp / "warmup.json",
            probe_homes=self.tmp / "homes",
            agy_bin=FAKE_AGY,
            events_dir=self.tmp / "events",
            launch_log_dir=self.tmp / "launch-logs",
            journal_file=self.tmp / "journal.log",
            hooks_file=self.tmp / "hooks.json",
            hook_bin=self.tmp / "hook-bin",
            hud_bin=self.tmp / "hud-bin",
            hud_file=self.tmp / "hud.json",
            title_file=self.tmp / "title.json",
            compaction_file=self.tmp / "compaction.json",
            proxy_file=self.tmp / "proxy.json",
            find_proxies=no_proxies,
            terminal=self.terminal_env(),
            stats=StatsSettings(
                roots=(
                    Root("cli", self.tmp / "cli-conversations"),
                    Root("desktop", self.tmp / "app-conversations"),
                ),
                ledger_file=self.tmp / "usage-stats.json",
                lock_file=self.tmp / "usage-stats.lock",
                rates_file=self.tmp / "usage-rates.json",
                accounts_file=self.tmp / "usage-accounts.jsonl",
            ),
            cli_data_dir=None,
            skills_dir=None,
            live_dir=None,
            build_record_file=None,
            update_notice_file=None,
        )
        self.env.accounts_file.write_text(
            "".join(f"{email}\n" for email in ACCOUNTS), encoding="utf-8"
        )

    def terminal_env(self) -> TerminalEnv:
        """A home, a shell and an installation of their own: the terminal is never the real one."""
        source = self.tmp / "installation" / "bin"
        source.mkdir(parents=True)
        for name in COMMANDS:
            (source / name).write_text("#!/bin/sh\n", encoding="utf-8")
        home = self.tmp / "home"
        home.mkdir()
        return TerminalEnv(
            home=home,
            environ={"SHELL": "/bin/zsh", "PATH": "/usr/bin"},
            source_dir=source,
            command_dir=home / ".local" / "bin",
        )

    def run_command(self, *argv: str, stdin_fd: int | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            if stdin_fd is not None:
                reader = os.fdopen(os.dup(stdin_fd))
                stack.callback(reader.close)
                stack.enter_context(mock.patch.object(sys, "stdin", reader))
            code = cli_core.main(list(argv), self.env)
        return code, out.getvalue(), err.getvalue()

    def set_groups(self, groups: Mapping[str, str]) -> None:
        """Start from exactly these rotation groups (`{e-mail: group}`)."""
        self.env.rotation_groups_file.write_text(json.dumps(groups), encoding="utf-8")

    def lines(self, text: str) -> list[dict[str, object]]:
        return [json.loads(line) for line in text.splitlines()]

    def result(self, *argv: str) -> dict[str, object]:
        code, out, _ = self.run_command(*argv)
        self.assertEqual(code, 0, out)
        (payload,) = self.lines(out)
        return payload
