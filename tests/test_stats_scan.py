"""Reading the requests out of one conversation database."""

from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import time
from pathlib import Path

from agylib.stats_records import ModelName
from agylib.stats_scan import BUCKET_MS, DatabaseUsage, Unreadable, scan_database, version_stamp
from tests.stats_fixture import (
    CHECKPOINT,
    CLEARED,
    DONE,
    GENERIC,
    HOUR_MS,
    MODEL_REQUEST,
    NOON_MS,
    call,
    database_of_calls,
    field,
    foreign_database,
    make_database,
    step_metadata,
)
from tests.tmpdir import TempDirTestCase

NEON = ModelName("Gemini 4 Neon", "gemini-4-neon")


class ScanTest(TempDirTestCase):
    def scan(self, path: Path, known: dict[int, ModelName] | None = None) -> DatabaseUsage:
        found = scan_database(path, known or {})
        assert isinstance(found, DatabaseUsage), found
        return found

    def test_every_model_request_counts_whatever_state_its_step_is_in(self) -> None:
        path = make_database(
            self.tmp / "a.db",
            [
                (MODEL_REQUEST, DONE, step_metadata(call(input=1, output=2, cache_read=3))),
                (MODEL_REQUEST, CLEARED, step_metadata(call(input=10, output=20, cache_read=30))),
                (MODEL_REQUEST, 7, step_metadata(call(input=100, output=200, cache_read=300))),
            ],
        )
        (row,) = self.scan(path).rows
        self.assertEqual(row[2:7], (3, 111, 222, 333, 0))

    def test_the_summary_agy_makes_of_a_long_conversation_is_a_request_too(self) -> None:
        path = make_database(
            self.tmp / "a.db",
            [
                (MODEL_REQUEST, DONE, step_metadata(call(input=1, output=2, cache_read=3))),
                (CHECKPOINT, CLEARED, step_metadata(call(input=1000, output=2000, cache_read=0))),
            ],
        )
        (row,) = self.scan(path).rows
        self.assertEqual(row[2:7], (2, 1001, 2002, 3, 0))

    def test_steps_that_are_no_requests_do_not_count(self) -> None:
        path = make_database(
            self.tmp / "a.db",
            [
                (GENERIC, DONE, step_metadata(call(input=999))),
                (MODEL_REQUEST, DONE, None),
                (MODEL_REQUEST, DONE, field(1, 5)),
                (MODEL_REQUEST, DONE, step_metadata(call(input=0, output=0))),
                (MODEL_REQUEST, DONE, step_metadata(call(input=7))),
            ],
        )
        usage = self.scan(path)
        self.assertEqual([row[2:4] for row in usage.rows], [(1, 7)])
        self.assertEqual(usage.damaged, 0)

    def test_requests_of_one_model_in_one_quarter_of_an_hour_are_one_row(self) -> None:
        start = NOON_MS // BUCKET_MS * BUCKET_MS
        path = database_of_calls(
            self.tmp / "a.db",
            [
                call(start + 1000, input=1, output=1, thinking=1),
                call(start + BUCKET_MS - 1, input=2, output=3, cache_read=4, thinking=2),
            ],
        )
        (row,) = self.scan(path).rows
        self.assertEqual(row, (start // BUCKET_MS, 1532, 2, 3, 4, 4, 3, 0, 0, 0, 0))

    def test_the_waits_and_the_streams_are_added_up_for_the_requests_that_have_them(self) -> None:
        start = NOON_MS // BUCKET_MS * BUCKET_MS
        path = database_of_calls(
            self.tmp / "a.db",
            [
                call(start + 1000, output=100, wait_ms=3000, stream_ms=1000),
                call(start + 2000, output=300, wait_ms=5000, stream_ms=2000),
                call(start + 3000, output=50, wait_ms=7000),
                call(start + 4000, output=999),
            ],
        )
        (row,) = self.scan(path).rows
        # Four requests; three with a known wait; two, which wrote 400 tokens, with a stream.
        self.assertEqual((row[2], row[7:]), (4, (3, 15_000, 400, 3000)))

    def test_requests_of_another_quarter_or_model_are_rows_of_their_own_in_order(self) -> None:
        start = NOON_MS // BUCKET_MS * BUCKET_MS
        path = database_of_calls(
            self.tmp / "a.db",
            [
                call(start + BUCKET_MS, model=2),
                call(start + BUCKET_MS, model=1),
                call(start, model=2),
                call(start + HOUR_MS, model=1),
            ],
        )
        keys = [(row[0] - start // BUCKET_MS, row[1]) for row in self.scan(path).rows]
        self.assertEqual(keys, [(0, 2), (1, 1), (1, 2), (4, 1)])

    def test_the_names_of_the_models_used_are_learned_from_the_generation_records(self) -> None:
        path = database_of_calls(
            self.tmp / "a.db",
            [call(model=1532), call(model=1405)],
            {
                1532: ("Gemini 4 Neon (High)", "gemini-4-neon-high"),
                1405: ("Claude Sonnet 5.5 (High)", "claude-sonnet-5-5-high"),
                1559: ("Gemini Helium (XHigh)", "gemini-4-helium"),
            },
        )
        self.assertEqual(
            self.scan(path).names,
            {
                1532: NEON,
                1405: ModelName("Claude Sonnet 5.5", "claude-sonnet-5-5"),
            },
        )

    def test_a_name_the_caller_knows_is_not_looked_up_again(self) -> None:
        path = database_of_calls(
            self.tmp / "a.db", [call(model=1532)], {1532: ("Gemini 4 Neon (High)", "")}
        )
        self.assertEqual(self.scan(path, {1532: NEON}).names, {})

    def test_a_model_no_record_names_simply_has_no_name(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call(model=77)], {1532: ("Gemini", "")})
        usage = self.scan(path)
        self.assertEqual(usage.names, {})
        self.assertEqual(usage.rows[0][1], 77)

    def test_a_database_without_generation_records_is_still_counted(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call()])
        with contextlib.closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("DROP TABLE gen_metadata")
        usage = self.scan(path)
        self.assertEqual((len(usage.rows), usage.names), (1, {}))

    def test_a_record_that_cannot_be_read_is_counted_and_the_rest_still_are(self) -> None:
        path = make_database(
            self.tmp / "a.db",
            [
                (MODEL_REQUEST, DONE, step_metadata(call(input=5))),
                (MODEL_REQUEST, DONE, b"\xff\xff"),
                (MODEL_REQUEST, DONE, field(9, field(2, 5))),
            ],
        )
        usage = self.scan(path)
        self.assertEqual((usage.rows[0][3], usage.damaged), (5, 2))

    def test_a_database_whose_records_are_all_unreadable_is_not_a_layout_we_know(self) -> None:
        path = make_database(self.tmp / "a.db", [(MODEL_REQUEST, DONE, b"\xff\xff")] * 3)
        self.assertEqual(scan_database(path, {}), Unreadable(transient=False))

    def test_a_database_without_the_steps_agy_keeps_is_not_a_layout_we_know(self) -> None:
        columns = self.tmp / "columns.db"
        with contextlib.closing(sqlite3.connect(columns)) as conn, conn:
            conn.execute("CREATE TABLE steps (idx INTEGER, kind INTEGER)")
        garbage = self.tmp / "garbage.db"
        garbage.write_bytes(b"this is not a database at all" * 100)
        for path in (foreign_database(self.tmp / "other.db"), columns, garbage):
            with self.subTest(path.name):
                self.assertEqual(scan_database(path, {}), Unreadable(transient=False))

    def test_requests_are_attributed_to_the_account_active_at_their_time(self) -> None:
        start = NOON_MS // BUCKET_MS * BUCKET_MS
        path = database_of_calls(
            self.tmp / "a.db",
            [
                call(start + 1000, input=1),
                call(start + 2000, input=10),
                call(start + 3000, input=100),
            ],
        )

        def account_at(when: int) -> str:
            return "b@x.com" if when >= start + 2000 else "a@x.com"

        usage = scan_database(path, {}, account_at=account_at)
        assert isinstance(usage, DatabaseUsage)
        self.assertEqual(
            [(block.account, [row[3] for row in block.rows]) for block in usage.accounts],
            [("a@x.com", [1]), ("b@x.com", [110])],
        )
        self.assertEqual(sum(row[3] for row in usage.rows), 111)

    def test_unattributed_requests_are_kept_apart_and_listed_last(self) -> None:
        start = NOON_MS // BUCKET_MS * BUCKET_MS
        path = database_of_calls(
            self.tmp / "a.db",
            [call(start + 1000, input=2), call(start + 2000, input=3)],
        )
        usage = scan_database(
            path, {}, account_at=lambda when: "" if when >= start + 2000 else "a@x.com"
        )
        assert isinstance(usage, DatabaseUsage)
        self.assertEqual(
            [(block.account, block.rows[0][3]) for block in usage.accounts],
            [("a@x.com", 2), ("", 3)],
        )

    def test_a_database_that_is_not_there_may_be_there_next_time(self) -> None:
        self.assertEqual(scan_database(self.tmp / "gone.db", {}), Unreadable(transient=True))

    def test_a_database_with_no_requests_is_an_empty_one_not_an_unreadable_one(self) -> None:
        usage = self.scan(make_database(self.tmp / "a.db"))
        self.assertEqual((usage.rows, usage.names, usage.damaged), ((), {}, 0))

    def test_a_scan_that_runs_past_its_deadline_is_given_up(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call()])
        late = time.monotonic() - 1
        self.assertEqual(scan_database(path, {}, late), Unreadable(transient=True))
        self.assertIsInstance(scan_database(path, {}, time.monotonic() + 60), DatabaseUsage)

    def test_a_scan_never_changes_the_database(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call(), call(NOON_MS + 1)])
        before = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        self.scan(path)
        after = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.db"])

    def test_requests_still_in_the_write_ahead_log_are_read(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call(input=1)])
        writer = sqlite3.connect(path)
        self.addCleanup(writer.close)
        self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        writer.execute(
            "INSERT INTO steps (idx, step_type, status, metadata) VALUES (99, 15, 3, ?)",
            (step_metadata(call(NOON_MS + 5 * HOUR_MS, input=20)),),
        )
        writer.commit()
        self.assertTrue(path.with_name("a.db-wal").exists())
        self.assertEqual(sum(row[3] for row in self.scan(path).rows), 21)


class VersionStampTest(TempDirTestCase):
    def test_the_stamp_changes_with_the_database_and_with_its_log(self) -> None:
        path = database_of_calls(self.tmp / "a.db", [call()])
        first = version_stamp(path)
        self.assertIsNotNone(first)
        self.assertEqual(version_stamp(path), first)

        log = path.with_name("a.db-wal")
        log.write_bytes(b"x" * 10)
        with_log = version_stamp(path)
        self.assertNotEqual(with_log, first)
        log.write_bytes(b"y" * 10)
        os.utime(log, ns=(1, 1))
        self.assertNotEqual(version_stamp(path), with_log)

        with path.open("ab") as handle:
            handle.write(b"\0")
        self.assertNotEqual(version_stamp(path), with_log)

    def test_a_database_that_is_gone_has_no_stamp(self) -> None:
        self.assertIsNone(version_stamp(self.tmp / "gone.db"))
