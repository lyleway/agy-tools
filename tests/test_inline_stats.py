"""`/stats` in a session: an answer within seconds, and the rest read in the background."""

from __future__ import annotations

import json
import re
import sys
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from agylib import _platform
from agylib.inline_stats import start_background_reader, stats_reply
from agylib.paths import AGY_CORE_BIN
from agylib.render import display_width
from agylib.state_file import try_exclusive
from agylib.stats_query import Palette, Period, Query
from agylib.stats_refresh import Root, StatsSettings
from agylib.stats_scan import scan_database
from tests.stats_fixture import add_call, call, database_of_calls
from tests.tmpdir import TempDirTestCase

TODAY = date(2026, 12, 18)
# Noon of TODAY by this machine's clock, the clock the report counts its days by.
NOON_MS = int(time.mktime((TODAY.year, TODAY.month, TODAY.day, 12, 0, 0, 0, 0, -1)) * 1000)
NEON = {1532: ("Gemini 4 Neon (High)", "gemini-4-neon-high")}
COLOUR_CODES = re.compile(r"\033\[[0-9;]*m")


def plain(text: str) -> str:
    return COLOUR_CODES.sub("", text)


class SessionStatsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.folder = self.tmp / "conversations"
        self.settings = StatsSettings(
            roots=(Root("cli", self.folder),),
            ledger_file=self.tmp / "usage-stats.json",
            lock_file=self.tmp / "usage-stats.lock",
            rates_file=self.tmp / "usage-rates.json",
            accounts_file=self.tmp / "usage-accounts.jsonl",
        )
        self.readers = 0

    def start_reader(self) -> None:
        self.readers += 1

    def database(self, name: str, requests: int = 1, input: int = 100) -> Path:
        calls = [call(NOON_MS + number * 1000, input=input) for number in range(requests)]
        return database_of_calls(self.folder / name, calls, NEON)

    def reply(self, query: Query | None = None, read_seconds: float = 30.0) -> str:
        return stats_reply(
            query or Query(),
            self.settings,
            today=TODAY,
            start_reader=self.start_reader,
            read_seconds=read_seconds,
        )


class ReplyTest(SessionStatsTest):
    def test_what_is_read_in_time_is_the_whole_answer_and_no_reader_is_sent_after_the_rest(
        self,
    ) -> None:
        self.database("1.db", requests=3)
        text = plain(self.reply())
        self.assertIn("请求      3 次", text)
        self.assertNotIn("没有读完", text)
        self.assertEqual(self.readers, 0)

    def test_the_next_look_reads_nothing_again(self) -> None:
        self.database("1.db")
        self.reply()
        with mock.patch("agylib.stats_refresh.scan_database") as scan:
            self.reply()
        scan.assert_not_called()

    def test_what_is_not_read_in_time_is_said_so_and_left_to_a_reader_in_the_background(
        self,
    ) -> None:
        self.database("1.db")
        self.database("2.db")
        text = plain(self.reply(read_seconds=0))
        self.assertIn("还有 2 个对话没有读完", text)
        self.assertEqual(self.readers, 1)

    def test_a_reader_is_sent_once_however_many_conversations_are_left(self) -> None:
        for number in range(5):
            self.database(f"{number}.db")
        self.reply(read_seconds=0)
        self.assertEqual(self.readers, 1)

    def test_a_half_read_history_shows_what_was_read_and_the_next_look_goes_on(self) -> None:
        self.database("1.db", requests=2)
        self.reply()
        add_call(self.folder / "1.db", call(NOON_MS + 60_000))
        self.database("2.db", requests=4)
        partial = plain(self.reply(read_seconds=0))
        self.assertIn("请求      2 次", partial)
        self.assertIn("还有 2 个对话没有读完", partial)
        complete = plain(self.reply())
        self.assertIn("请求      7 次", complete)
        self.assertNotIn("没有读完", complete)

    def test_while_another_reader_is_at_work_nothing_is_read_and_no_second_reader_is_sent(
        self,
    ) -> None:
        self.database("1.db")
        with try_exclusive(self.settings.lock_file) as held:
            self.assertTrue(held)
            with mock.patch("agylib.stats_refresh.scan_database") as scan:
                text = plain(self.reply())
        scan.assert_not_called()
        self.assertIn("还有 1 个对话没有读完", text)
        self.assertEqual(self.readers, 0)

    def test_the_report_is_the_one_that_was_asked_for(self) -> None:
        self.database("1.db")
        self.assertEqual(
            plain(self.reply(Query(period=Period.TODAY))).splitlines()[0],
            ("agy管家 · 用量统计 · 今天"),
        )
        self.assertIn("全部时间", plain(self.reply(Query(period=Period.ALL))).splitlines()[0])
        self.assertIn("模型含「zzz」", plain(self.reply(Query(model="zzz"))))

    def test_the_prices_the_user_set_are_the_ones_the_cost_is_made_of(self) -> None:
        self.database("1.db", input=1_000_000)
        built_in = plain(self.reply())
        self.settings.rates_file.write_text(
            '{"gemini-4-neon": {"input": 10, "output": 10}}', encoding="utf-8"
        )
        self.assertIn("估算费用  $3.00", built_in)
        self.assertIn("估算费用  $10.00", plain(self.reply()))


class LookTest(SessionStatsTest):
    def test_a_session_gets_the_eight_basic_colours_only(self) -> None:
        self.database("1.db")
        text = self.reply(Query(palette=Palette.GREEN))
        self.assertIn("\033[", text)
        self.assertNotIn("38;5", text)
        self.assertNotIn("38;2", text)
        self.assertNotIn("■", text)

    def test_an_ordinary_window_is_assumed_so_the_heatmap_is_half_a_year(self) -> None:
        self.database("1.db")
        self.assertIn("近 32 周活跃度", plain(self.reply()))
        self.assertIn("近 52 周活跃度", plain(self.reply(Query(full_year=True))))

    def test_no_line_is_wider_than_an_ordinary_window(self) -> None:
        self.database("1.db", requests=5)
        for line in plain(self.reply()).splitlines():
            with self.subTest(line=line):
                self.assertLessEqual(display_width(line), 100)


class OptionsTest(SessionStatsTest):
    def test_plain_leaves_out_every_colour(self) -> None:
        self.database("1.db")
        self.assertIn("\033[", self.reply())
        text = self.reply(Query(plain=True))
        self.assertNotIn("\033", text)
        self.assertIn("用量统计", text)

    def test_a_width_chooses_how_many_weeks_the_heatmap_shows(self) -> None:
        self.database("1.db")
        for columns, weeks in ((60, 20), (80, 32), (120, 52)):
            with self.subTest(columns):
                self.assertIn(f"近 {weeks} 周活跃度", plain(self.reply(Query(columns=columns))))

    def test_json_is_the_numbers_of_the_report_in_lines_a_session_does_not_break(self) -> None:
        self.database("1.db", requests=3)
        text = self.reply(Query(period=Period.TODAY, as_json=True))
        data = json.loads(text)
        self.assertEqual(data["period"], "today")
        self.assertEqual(data["usage"]["requests"], 3)
        self.assertEqual(data["coverage"]["pending"], 0)
        self.assertNotIn("\033", text)
        for line in text.splitlines():
            with self.subTest(line=line):
                self.assertLessEqual(display_width(line), 100)

    def test_json_says_what_was_not_read_in_time_as_the_text_does(self) -> None:
        self.database("1.db")
        data = json.loads(self.reply(Query(as_json=True), read_seconds=0))
        self.assertEqual(data["coverage"]["pending"], 1)
        self.assertEqual(self.readers, 1)

    def test_reading_again_reads_every_conversation_once_more(self) -> None:
        self.database("1.db", requests=2)
        self.reply()
        with mock.patch("agylib.stats_refresh.scan_database", wraps=scan_database) as scan:
            self.reply()
            scan.assert_not_called()
            text = plain(self.reply(Query(reread=True)))
        scan.assert_called_once()
        self.assertIn("请求      2 次", text)
        self.assertNotIn("没有读完", text)

    def test_reading_again_that_gets_no_further_is_left_to_a_reader_in_the_background(
        self,
    ) -> None:
        self.database("1.db")
        self.database("2.db")
        self.reply()
        text = plain(self.reply(Query(reread=True), read_seconds=0))
        self.assertIn("还有 2 个对话没有读完", text)
        self.assertEqual(self.readers, 1)
        # What was saved is gone, so the reader finds everything to read, not everything done.
        with mock.patch("agylib.stats_refresh.scan_database", wraps=scan_database) as scan:
            self.assertIn("请求      2 次", plain(self.reply()))
        self.assertEqual(scan.call_count, 2)

    def test_while_another_reader_is_at_work_reading_again_leaves_what_it_saved_alone(self) -> None:
        self.database("1.db")
        self.reply()
        saved = self.settings.ledger_file.read_bytes()
        with try_exclusive(self.settings.lock_file) as held:
            self.assertTrue(held)
            with mock.patch("agylib.stats_refresh.scan_database") as scan:
                text = plain(self.reply(Query(reread=True)))
        scan.assert_not_called()
        self.assertEqual(self.settings.ledger_file.read_bytes(), saved)
        self.assertIn("请求      1 次", text)
        self.assertEqual(self.readers, 0)


class BackgroundReaderTest(unittest.TestCase):
    def test_the_rest_is_read_by_agy_core_in_a_process_of_its_own(self) -> None:
        with mock.patch.object(_platform, "spawn_detached") as spawn:
            start_background_reader()
        spawn.assert_called_once_with([sys.executable, str(AGY_CORE_BIN), "stats", "--refresh"])

    def test_a_reader_that_cannot_be_started_is_not_an_error(self) -> None:
        with mock.patch.object(_platform, "spawn_detached", side_effect=OSError):
            start_background_reader()

    def test_the_program_it_starts_is_the_agy_core_of_this_installation(self) -> None:
        self.assertTrue(AGY_CORE_BIN.is_file(), AGY_CORE_BIN)
