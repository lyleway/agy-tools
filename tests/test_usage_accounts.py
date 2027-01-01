"""Who a supervised conversation ran as: the attribution journal and the supervisor's recorder."""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from agylib.usage_accounts import (
    AccountJournal,
    AccountRecorder,
    AccountSpan,
    SpanIndex,
    conversation_from_args,
)
from tests.tmpdir import TempDirTestCase


class JournalTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "usage-accounts.jsonl"
        self.journal = AccountJournal(self.path)

    def test_a_record_is_read_back_as_one_span(self) -> None:
        self.assertTrue(self.journal.record("conv-1", "a@x.com", 1_000))

        index = self.journal.index()

        self.assertEqual(index.spans("conv-1"), (AccountSpan(1_000, "a@x.com"),))
        self.assertEqual(index.account_at("conv-1", 999), "")
        self.assertEqual(index.account_at("conv-1", 1_000), "a@x.com")
        self.assertEqual(index.spans("missing"), ())

    def test_accounts_are_ordered_and_the_latest_covering_span_wins(self) -> None:
        self.journal.record("conv-1", "a@x.com", 1_000)
        self.journal.record("conv-1", "b@x.com", 5_000)
        self.journal.record("conv-1", "a@x.com", 9_000)
        self.journal.record("conv-2", "c@x.com", 0)  # invalid: ignored

        index = self.journal.index()

        self.assertEqual(
            index.spans("conv-1"),
            (
                AccountSpan(1_000, "a@x.com"),
                AccountSpan(5_000, "b@x.com"),
                AccountSpan(9_000, "a@x.com"),
            ),
        )
        self.assertEqual(
            [index.account_at("conv-1", at) for at in (1_000, 4_999, 5_000, 8_999, 9_000, 99_999)],
            ["a@x.com", "a@x.com", "b@x.com", "b@x.com", "a@x.com", "a@x.com"],
        )

    def test_adjacent_spans_of_the_same_account_collapse_to_the_first_start(self) -> None:
        self.journal.record("conv-1", "a@x.com", 2_000)
        self.journal.record("conv-1", "a@x.com", 1_000)

        index = self.journal.index()

        self.assertEqual(index.spans("conv-1"), (AccountSpan(1_000, "a@x.com"),))

    def test_two_accounts_written_for_one_moment_keep_the_later_record(self) -> None:
        self.journal.record("conv-1", "a@x.com", 1_000)
        self.journal.record("conv-1", "b@x.com", 1_000)

        self.assertEqual(self.journal.index().account_at("conv-1", 1_000), "b@x.com")

    def test_damaged_lines_and_absent_files_do_not_break_the_index(self) -> None:
        self.path.write_text(
            "\n"
            + json.dumps({"conversation": "conv-1", "account": "a@x.com", "started_ms": 5})
            + "\n"
            + "not json\n"
            + json.dumps(["list"])
            + "\n"
            + json.dumps({"conversation": "", "account": "a@x.com", "started_ms": 5})
            + "\n"
            + json.dumps({"conversation": "conv-1", "account": "", "started_ms": 5})
            + "\n"
            + json.dumps({"conversation": "conv-1", "account": "b@x.com", "started_ms": True})
            + "\n"
            + json.dumps({"conversation": "conv-1", "account": "b@x.com", "started_ms": 0})
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(self.journal.index().spans("conv-1"), (AccountSpan(5, "a@x.com"),))
        self.assertEqual(
            AccountJournal(self.tmp / "absent.jsonl").index().stamp("conv-1"),
            SpanIndex({}).stamp("conv-1"),
        )

    def test_the_stamp_changes_only_for_the_conversation_whose_spans_changed(self) -> None:
        self.journal.record("conv-1", "a@x.com", 1_000)
        first = self.journal.index()
        stamp_two = first.stamp("conv-2")
        self.journal.record("conv-2", "b@x.com", 2_000)
        second = self.journal.index()

        self.assertEqual(first.stamp("conv-1"), second.stamp("conv-1"))
        self.assertNotEqual(second.stamp("conv-2"), stamp_two)
        self.assertNotEqual(first.stamp("conv-1"), first.stamp("conv-2"))

    def test_records_must_be_usable_and_a_write_failure_is_told(self) -> None:
        self.assertFalse(self.journal.record("", "a@x.com", 1))
        self.assertFalse(self.journal.record("conv", "", 1))
        self.assertFalse(self.journal.record("conv", "a@x.com", 0))
        with mock.patch("agylib.usage_accounts.wait_exclusive") as lock:
            lock.return_value.__enter__.return_value = False
            self.assertFalse(self.journal.record("conv", "a@x.com", 1))
        with mock.patch.object(Path, "open", side_effect=OSError("disk full")):
            self.assertFalse(self.journal.record("conv", "a@x.com", 1))

    def test_forget_drops_only_the_named_conversation_and_keeps_other_lines(self) -> None:
        self.journal.record("conv-1", "a@x.com", 1_000)
        self.journal.record("conv-2", "b@x.com", 2_000)
        self.journal.record("conv-1", "c@x.com", 3_000)

        self.assertTrue(self.journal.forget("conv-1"))

        index = self.journal.index()
        self.assertEqual(index.spans("conv-1"), ())
        self.assertEqual(index.spans("conv-2"), (AccountSpan(2_000, "b@x.com"),))
        self.assertTrue(self.journal.forget("missing"))

    def test_forget_is_false_when_the_lock_is_busy(self) -> None:
        self.journal.record("conv-1", "a@x.com", 1_000)
        with mock.patch("agylib.usage_accounts.wait_exclusive") as lock:
            lock.return_value.__enter__.return_value = False
            self.assertFalse(self.journal.forget("conv-1"))

    def test_conversation_id_is_read_from_the_command_line(self) -> None:
        self.assertEqual(conversation_from_args(["--model", "m", "--conversation=abc"]), "abc")
        self.assertEqual(conversation_from_args(["--conversation", "abc", "-i", "继续"]), "abc")
        self.assertEqual(conversation_from_args(["--conversation"]), "")
        self.assertEqual(conversation_from_args(["--model", "m"]), "")


class RecorderTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.journal = AccountJournal(self.tmp / "usage-accounts.jsonl")
        self.clock = iter((1_000, 2_000, 3_000, 4_000))
        self.recorder = AccountRecorder(self.journal, clock=lambda: next(self.clock))

    def test_a_known_conversation_is_written_at_launch(self) -> None:
        self.recorder.launched("a@x.com", "conv-1")
        self.assertEqual(self.journal.index().spans("conv-1"), (AccountSpan(1_000, "a@x.com"),))

    def test_a_new_conversation_is_bound_once_its_id_is_known_and_keeps_launch_time(self) -> None:
        self.recorder.launched("a@x.com")
        self.assertEqual(self.journal.index().spans("conv-1"), ())
        self.recorder.bind("")
        self.assertEqual(self.journal.index().spans("conv-1"), ())

        self.recorder.bind("conv-1")
        self.recorder.bind("conv-1")

        self.assertEqual(self.journal.index().spans("conv-1"), (AccountSpan(1_000, "a@x.com"),))

    def test_a_switch_records_the_new_account_at_its_own_start(self) -> None:
        self.recorder.launched("a@x.com")
        self.recorder.bind("conv-1")
        self.recorder.relaunched("b@x.com", "conv-1")

        self.assertEqual(
            self.journal.index().spans("conv-1"),
            (AccountSpan(1_000, "a@x.com"), AccountSpan(2_000, "b@x.com")),
        )

    def test_a_failed_write_is_retried_on_the_next_bind(self) -> None:
        with mock.patch.object(self.journal, "record", return_value=False) as record:
            self.recorder.launched("a@x.com", "conv-1")
            record.assert_called_once_with("conv-1", "a@x.com", 1_000)
            self.assertEqual(self.journal.index().spans("conv-1"), ())
            record.return_value = True
            self.recorder.bind("conv-1")
        self.assertEqual(record.call_count, 2)
        self.assertEqual(record.call_args.args, ("conv-1", "a@x.com", 1_000))

    def test_without_a_journal_or_an_account_nothing_is_written(self) -> None:
        AccountRecorder().launched("a@x.com", "conv-1")
        self.recorder.launched("", "conv-1")
        self.assertFalse(self.journal.path.exists())
