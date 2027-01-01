"""Deleting a conversation removes every local copy, not just its tab."""

from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from agylib.conversation_delete import ConversationDeleteError, delete_conversation
from agylib.stats_ledger import Entry, Ledger, load_ledger, save_ledger
from agylib.stats_refresh import Root, StatsSettings
from agylib.usage_accounts import AccountJournal, AccountSpan
from tests.tmpdir import TempDirTestCase


class ConversationDeleteTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli = self.tmp / "cli-data"
        self.conversations = self.cli / "conversations"
        self.conversations.mkdir(parents=True)
        self.stats = StatsSettings(
            roots=(Root("cli", self.conversations),),
            ledger_file=self.tmp / "usage-stats.json",
            lock_file=self.tmp / "usage-stats.lock",
            rates_file=self.tmp / "usage-rates.json",
            accounts_file=self.tmp / "usage-accounts.jsonl",
        )
        self.journal = AccountJournal(self.stats.accounts_file)

    def _summary_db(self) -> Path:
        path = self.cli / "conversation_summaries.db"
        with sqlite3.connect(path) as conn:
            conn.execute(
                "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT)"
            )
            conn.executemany(
                "INSERT INTO conversation_summaries VALUES (?, ?)",
                [("conv-1", "one"), ("conv-2", "two")],
            )
            conn.commit()
        return path

    def _seed(self) -> Path:
        db = self.conversations / "conv-1.db"
        db.write_bytes(b"db")
        for suffix in ("-wal", "-shm", "-journal"):
            db.with_name(f"{db.name}{suffix}").write_bytes(b"sidecar")
        other = self.conversations / "conv-2.db"
        other.write_bytes(b"other")
        transcript = self.cli / "brain" / "conv-1" / ".system_generated" / "logs"
        transcript.mkdir(parents=True)
        (transcript / "transcript.jsonl").write_text("{}\n", encoding="utf-8")
        self._summary_db()
        self.journal.record("conv-1", "a@x.com", 1_000)
        self.journal.record("conv-2", "b@x.com", 2_000)
        save_ledger(
            self.stats.ledger_file,
            Ledger(
                {
                    str(db): Entry("cli", "stamp", "stamp", (), 0, True),
                    str(other): Entry("cli", "stamp", "stamp", (), 0, True),
                }
            ),
        )
        return db

    def test_deletes_database_transcript_summary_attribution_and_ledger(self) -> None:
        db = self._seed()

        self.assertTrue(delete_conversation("conv-1", cli_data_dir=self.cli, stats=self.stats))

        self.assertFalse(db.exists())
        self.assertFalse(db.with_name("conv-1.db-wal").exists())
        self.assertFalse(db.with_name("conv-1.db-shm").exists())
        self.assertFalse(db.with_name("conv-1.db-journal").exists())
        self.assertFalse((self.cli / "brain" / "conv-1").exists())
        self.assertTrue((self.conversations / "conv-2.db").exists())
        with sqlite3.connect(self.cli / "conversation_summaries.db") as conn:
            rows = conn.execute("SELECT conversation_id FROM conversation_summaries").fetchall()
        self.assertEqual(rows, [("conv-2",)])
        self.assertEqual(self.journal.index().spans("conv-1"), ())
        self.assertEqual(
            self.journal.index().spans("conv-2"), (AccountSpan(2_000, "b@x.com"),)
        )
        ledger = load_ledger(self.stats.ledger_file)
        self.assertNotIn(str(db), ledger.entries)
        self.assertIn(str(self.conversations / "conv-2.db"), ledger.entries)

    def test_invalid_id_is_refused_without_touching_files(self) -> None:
        db = self.conversations / "conv-1.db"
        db.write_bytes(b"db")
        with self.assertRaises(ConversationDeleteError):
            delete_conversation("../conv-1", cli_data_dir=self.cli, stats=self.stats)
        self.assertTrue(db.exists())

    def test_missing_conversation_is_idempotent(self) -> None:
        self.assertFalse(delete_conversation("missing", cli_data_dir=self.cli, stats=self.stats))

    def test_a_busy_attribution_lock_aborts_before_deleting_content(self) -> None:
        db = self._seed()
        with (
            mock.patch.object(AccountJournal, "forget", return_value=False),
            self.assertRaises(ConversationDeleteError),
        ):
            delete_conversation("conv-1", cli_data_dir=self.cli, stats=self.stats)
        self.assertTrue(db.exists())
        self.assertTrue((self.cli / "brain" / "conv-1").exists())


if __name__ == "__main__":
    unittest.main()
