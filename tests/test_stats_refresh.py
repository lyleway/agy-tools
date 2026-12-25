"""Keeping the usage ledger up to date with the conversation databases."""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from agylib import stats_refresh
from agylib.stats_ledger import Ledger, load_ledger
from agylib.stats_records import ModelName
from agylib.stats_refresh import (
    Progress,
    Root,
    StatsSettings,
    forget_saved,
    outstanding,
    refresh,
)
from agylib.stats_scan import Unreadable, scan_database, version_stamp
from agylib.usage_accounts import AccountJournal
from tests.stats_fixture import NOON_MS, add_call, call, database_of_calls, foreign_database
from tests.tmpdir import TempDirTestCase

NEON = ("Gemini 4 Neon (High)", "gemini-4-neon-high")


class RefreshTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli = self.tmp / "cli"
        self.desktop = self.tmp / "desktop"
        self.settings = StatsSettings(
            roots=(Root("cli", self.cli), Root("desktop", self.desktop)),
            ledger_file=self.tmp / "state" / "usage.json",
            lock_file=self.tmp / "state" / "usage.lock",
            rates_file=self.tmp / "rates.json",
            accounts_file=self.tmp / "usage-accounts.jsonl",
        )
        self.ledger = Ledger()

    def database(self, folder: Path, name: str, requests: int = 1, age: int = 0) -> Path:
        """A database of `requests` requests, last changed `age` seconds ago."""
        path = database_of_calls(
            folder / name, [call(NOON_MS + number) for number in range(requests)], {1532: NEON}
        )
        changed = time.time_ns() - age * 10**9
        os.utime(path, ns=(changed, changed))
        return path

    def refresh(
        self,
        deadline: float | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> Progress:
        return refresh(self.settings, self.ledger, deadline=deadline, on_progress=on_progress)

    def scans(self) -> contextlib.AbstractContextManager[mock.MagicMock]:
        return mock.patch.object(stats_refresh, "scan_database", wraps=scan_database)

    def requests_in(self, path: Path) -> int:
        return sum(row[2] for row in self.ledger.entries[str(path)].rows)

    def test_every_database_of_both_folders_is_read_and_remembered(self) -> None:
        one = self.database(self.cli, "1.db", requests=2)
        two = self.database(self.desktop, "2.db")
        self.assertEqual(self.refresh(), Progress(total=2, pending=0))
        first, second = self.ledger.entries[str(one)], self.ledger.entries[str(two)]
        self.assertEqual((first.source, self.requests_in(one)), ("cli", 2))
        self.assertEqual((second.source, self.requests_in(two)), ("desktop", 1))
        self.assertEqual(first.stamp, version_stamp(one))
        self.assertEqual(self.ledger.models, {1532: ModelName("Gemini 4 Neon", "gemini-4-neon")})
        self.assertEqual(load_ledger(self.settings.ledger_file), self.ledger)

    def test_nothing_is_read_again_while_nothing_changed(self) -> None:
        self.database(self.cli, "1.db")
        self.refresh()
        with self.scans() as scan:
            self.assertEqual(self.refresh(), Progress(total=1, pending=0))
        scan.assert_not_called()

    def test_only_the_database_that_changed_is_read_again(self) -> None:
        stays = self.database(self.cli, "1.db")
        changes = self.database(self.cli, "2.db")
        self.refresh()
        add_call(changes, call(NOON_MS + 10, input=5))
        with self.scans() as scan:
            self.refresh()
        self.assertEqual([item.args[0] for item in scan.call_args_list], [changes])
        self.assertEqual((self.requests_in(stays), self.requests_in(changes)), (1, 2))

    def test_attribution_is_used_for_requests_and_changes_reread_only_that_database(self) -> None:
        path = self.database(self.cli, "conv-1.db", requests=2)
        journal = AccountJournal(self.settings.accounts_file)
        journal.record("conv-1", "a@x.com", NOON_MS - 1000)
        journal.record("conv-1", "b@x.com", NOON_MS + 1)
        self.refresh()
        entry = self.ledger.entries[str(path)]
        self.assertEqual(
            [(block.account, len(block.rows)) for block in entry.accounts],
            [("a@x.com", 1), ("b@x.com", 1)],
        )
        before_stamp = entry.accounts_stamp

        journal.record("conv-1", "c@x.com", NOON_MS + 500)
        with self.scans() as scan:
            self.refresh()

        self.assertEqual([item.args[0] for item in scan.call_args_list], [path])
        self.assertNotEqual(self.ledger.entries[str(path)].accounts_stamp, before_stamp)
        self.assertEqual(
            [block.account for block in self.ledger.entries[str(path)].accounts],
            ["a@x.com", "b@x.com"],
        )

    def test_a_database_that_is_gone_leaves_the_ledger(self) -> None:
        gone = self.database(self.cli, "1.db")
        kept = self.database(self.cli, "2.db")
        self.refresh()
        gone.unlink()
        self.assertEqual(self.refresh(), Progress(total=1, pending=0))
        self.assertEqual(list(self.ledger.entries), [str(kept)])

    def test_a_folder_that_is_gone_loses_its_databases_but_one_not_listed_keeps_them(self) -> None:
        cli = self.database(self.cli, "1.db")
        desktop = self.database(self.desktop, "2.db")
        self.refresh()
        # The terminal's folder cannot be listed just now, the app's folder is not there at all.
        with mock.patch("os.scandir", side_effect=[PermissionError(), FileNotFoundError()]):
            self.refresh()
        self.assertEqual(set(self.ledger.entries), {str(cli)})
        self.assertNotIn(str(desktop), self.ledger.entries)

    def test_a_layout_not_known_is_remembered_as_such_and_not_read_again(self) -> None:
        odd = foreign_database(self.cli / "odd.db")
        self.refresh()
        entry = self.ledger.entries[str(odd)]
        self.assertEqual((entry.readable, entry.rows, entry.damaged), (False, (), 0))
        with self.scans() as scan:
            self.assertEqual(self.refresh(), Progress(total=1, pending=0))
        scan.assert_not_called()

    def test_a_database_that_cannot_be_read_just_now_stays_pending_until_it_can(self) -> None:
        busy = self.database(self.cli, "1.db")
        unreadable = Unreadable(transient=True)
        with mock.patch.object(stats_refresh, "scan_database", return_value=unreadable):
            self.assertEqual(self.refresh(), Progress(total=1, pending=1))
        self.assertEqual(self.ledger.entries, {})
        self.assertEqual(self.refresh(), Progress(total=1, pending=0))
        self.assertIn(str(busy), self.ledger.entries)

    def test_what_is_not_done_by_the_deadline_stays_pending(self) -> None:
        for number in range(3):
            self.database(self.cli, f"{number}.db")
        past = time.monotonic() - 1
        self.assertEqual(self.refresh(deadline=past), Progress(total=3, pending=3))
        self.assertEqual(self.ledger.entries, {})
        self.assertEqual(self.refresh(), Progress(total=3, pending=0))

    def test_a_database_given_up_on_and_those_after_the_deadline_are_all_pending(self) -> None:
        for number in range(3):
            self.database(self.cli, f"{number}.db")

        def slow_and_unfinished(*_: object) -> Unreadable:
            time.sleep(0.06)
            return Unreadable(transient=True)

        with mock.patch.object(stats_refresh, "scan_database", side_effect=slow_and_unfinished):
            progress = self.refresh(deadline=time.monotonic() + 0.03)
        self.assertEqual(progress, Progress(total=3, pending=3))

    def test_the_newest_databases_are_read_first(self) -> None:
        old = self.database(self.cli, "old.db", age=3000)
        new = self.database(self.cli, "new.db", age=10)
        mid = self.database(self.desktop, "mid.db", age=500)
        with self.scans() as scan:
            self.refresh()
        self.assertEqual([item.args[0] for item in scan.call_args_list], [new, mid, old])

    def test_a_model_name_learned_once_is_never_replaced(self) -> None:
        self.ledger.models[1532] = ModelName("Mine", "mine")
        self.database(self.cli, "1.db")
        self.refresh()
        self.assertEqual(self.ledger.models[1532], ModelName("Mine", "mine"))

    def test_the_caller_is_told_how_far_the_reading_has_got(self) -> None:
        for number in range(3):
            self.database(self.cli, f"{number}.db")
        told: list[tuple[int, int]] = []
        self.refresh(on_progress=lambda done, total: told.append((done, total)))
        self.assertEqual(told, [(0, 3), (1, 3), (2, 3)])

    def test_a_ledger_that_cannot_be_saved_does_not_stop_the_reading(self) -> None:
        self.settings.ledger_file.mkdir(parents=True)
        self.database(self.cli, "1.db")
        self.assertEqual(self.refresh(), Progress(total=1, pending=0))
        self.assertEqual(len(self.ledger.entries), 1)

    def test_no_folders_at_all_is_no_databases_and_leaves_no_file(self) -> None:
        self.assertEqual(self.refresh(), Progress(total=0, pending=0))
        self.assertFalse(self.settings.ledger_file.exists())

    def test_files_that_are_no_conversation_databases_are_not_looked_at(self) -> None:
        self.database(self.cli, "1.db")
        (self.cli / "1.db-wal").write_bytes(b"x")
        (self.cli / "notes.txt").write_text("x", encoding="utf-8")
        (self.cli / "folder.db").mkdir()
        self.assertEqual(self.refresh().total, 1)

    def test_counting_what_is_outstanding_reads_and_changes_nothing(self) -> None:
        self.database(self.cli, "1.db")
        changes = self.database(self.cli, "2.db")
        self.assertEqual(outstanding(self.settings, self.ledger), Progress(total=2, pending=2))
        self.refresh()
        self.assertEqual(outstanding(self.settings, self.ledger), Progress(total=2, pending=0))
        add_call(changes, call(NOON_MS + 10))
        before = dict(self.ledger.entries)
        saved = self.settings.ledger_file.read_bytes()
        with self.scans() as scan:
            self.assertEqual(outstanding(self.settings, self.ledger), Progress(total=2, pending=1))
        scan.assert_not_called()
        self.assertEqual(self.ledger.entries, before)
        self.assertEqual(self.settings.ledger_file.read_bytes(), saved)

    def test_forgetting_the_saved_totals_makes_every_database_unread_again(self) -> None:
        self.database(self.cli, "1.db")
        self.database(self.desktop, "2.db")
        self.refresh()
        self.assertTrue(self.settings.ledger_file.exists())
        forget_saved(self.settings)
        self.assertFalse(self.settings.ledger_file.exists())
        self.ledger = load_ledger(self.settings.ledger_file)
        self.assertEqual(outstanding(self.settings, self.ledger), Progress(total=2, pending=2))

    def test_forgetting_what_was_never_saved_or_cannot_be_removed_is_no_error(self) -> None:
        forget_saved(self.settings)
        self.settings.ledger_file.mkdir(parents=True)
        forget_saved(self.settings)
