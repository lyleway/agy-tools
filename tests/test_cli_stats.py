"""agy-core stats: the report read from agy's own conversation databases."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from agylib import cli_core, cli_stats, stats_refresh
from agylib.state_file import try_exclusive
from agylib.stats_query import parse_options
from agylib.stats_rates import BUILT_IN_RATES
from agylib.stats_scan import scan_database
from agylib.stats_style import Color
from tests.core_command import CoreCommandTest
from tests.stats_fixture import add_call, call, database_of_calls, foreign_database

TODAY = date(2026, 12, 18)
NEON = {1532: ("Gemini 4 Neon (High)", "gemini-4-neon-high")}


class Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def requests_of(report: object) -> object:
    assert isinstance(report, dict)
    usage = report["usage"]
    assert isinstance(usage, dict)
    return usage["requests"]


def at(days_back: int = 0, hour: int = 12) -> int:
    """Milliseconds of `hour` o'clock on the machine's clock, `days_back` days before TODAY."""
    moment = datetime(TODAY.year, TODAY.month, TODAY.day, hour) - timedelta(days=days_back)
    return int(moment.timestamp() * 1000)


class StatsCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        self.cli, self.desktop = (root.directory for root in self.env.stats.roots)
        patch = mock.patch.object(cli_stats, "date", mock.Mock(today=lambda: TODAY))
        patch.start()
        self.addCleanup(patch.stop)

    def database(self, folder: Path, name: str, *calls: int, **usage: int) -> Path:
        return database_of_calls(folder / name, [call(when, **usage) for when in calls], NEON)

    def section(self, key: str, *argv: str) -> dict[str, object]:
        """One part of the JSON report `agy-core stats <argv> --json`."""
        value = self.result("stats", *argv, "--json")[key]
        assert isinstance(value, dict)
        return value

    def usage(self, *argv: str) -> dict[str, object]:
        return self.section("usage", *argv)

    def scans(self) -> contextlib.AbstractContextManager[mock.MagicMock]:
        return mock.patch.object(stats_refresh, "scan_database", wraps=scan_database)

    def on_terminal(self, *argv: str) -> tuple[str, str]:
        """What `agy-core stats <argv>` prints, to a screen that shows colours: stdout, stderr."""
        out, err = Terminal(), Terminal()
        with (
            mock.patch.object(cli_stats, "detect_color", return_value=Color.RICH),
            mock.patch("shutil.get_terminal_size", return_value=mock.Mock(columns=120)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            self.assertEqual(cli_core.main(["stats", *argv], self.env), 0)
        return out.getvalue(), err.getvalue()


class ReportTest(StatsCommandTest):
    def test_both_of_agys_folders_are_read_into_one_report(self) -> None:
        self.database(self.cli, "1.db", at(), at(1), at(2), input=100, output=50, cache_read=1000)
        self.database(self.desktop, "2.db", at(), input=7, output=3, cache_read=0)
        usage = self.usage()
        self.assertEqual(
            (usage["requests"], usage["input"], usage["output"], usage["cache_read"]),
            (4, 307, 153, 3000),
        )
        self.assertEqual(sorted(self.section("sources")), ["cli", "desktop"])

    def test_the_text_is_plain_when_it_is_not_for_a_terminal(self) -> None:
        self.database(self.cli, "1.db", at(), input=100)
        code, out, err = self.run_command("stats")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("agy管家 · 用量统计 · 近 7 天（12-12 至 12-18）\n"))
        self.assertIn("Gemini 4 Neon", out)
        self.assertNotIn("\033", out)

    def test_the_period_the_source_and_the_model_choose_what_is_counted(self) -> None:
        self.database(self.cli, "1.db", at(), at(3), at(20), at(100))
        self.database(self.desktop, "2.db", at())
        self.assertEqual(self.usage("today")["requests"], 2)
        self.assertEqual(self.usage()["requests"], 3)
        self.assertEqual(self.usage("30d")["requests"], 4)
        self.assertEqual(self.usage("all")["requests"], 5)
        self.assertEqual(self.usage("all", "--source", "desktop")["requests"], 1)
        self.assertEqual(self.usage("all", "--model", "neon")["requests"], 5)
        self.assertEqual(self.usage("all", "--model=helium")["requests"], 0)

    def test_every_period_comes_out_of_one_reading_when_asked_for_together(self) -> None:
        self.database(self.cli, "1.db", at(), at(3), at(20), at(100))
        self.database(self.desktop, "2.db", at())
        with self.scans() as scan:
            # The period typed alongside is not looked at: all of them are given.
            periods = self.result("stats", "today", "--all-periods")
        self.assertEqual(scan.call_count, 2)
        self.assertEqual(list(periods), ["today", "7d", "30d", "all"])
        self.assertEqual(
            {name: requests_of(one) for name, one in periods.items()},
            {"today": 2, "7d": 3, "30d": 4, "all": 5},
        )
        for name, one in periods.items():
            with self.subTest(name):
                self.assertEqual(one, self.result("stats", name, "--json"))

    def test_the_filters_hold_for_every_period_asked_for_together(self) -> None:
        self.database(self.cli, "1.db", at(), at(20))
        self.database(self.desktop, "2.db", at())
        periods = self.result("stats", "--all-periods", "--source", "desktop")
        self.assertEqual([requests_of(one) for one in periods.values()], [1, 1, 1, 1])

    def test_the_flags_of_the_text_report_are_accepted(self) -> None:
        self.database(self.cli, "1.db", at())
        for flags in (
            ["--palette", "green"],
            ["--52w"],
            ["30d", "--source", "cli"],
            ["--plain"],
            ["--width", "90"],
            ["--no-cache"],
        ):
            with self.subTest(flags):
                code, out, _ = self.run_command("stats", *flags)
                self.assertEqual(code, 0, out)
                self.assertIn("用量统计", out)

    def test_a_full_year_is_drawn_when_asked_for(self) -> None:
        self.database(self.cli, "1.db", at())
        with mock.patch("shutil.get_terminal_size", return_value=mock.Mock(columns=50)):
            _, narrow, _ = self.run_command("stats")
            _, wide, _ = self.run_command("stats", "--52w")
        self.assertIn("近 20 周活跃度", narrow)
        self.assertIn("近 52 周活跃度", wide)

    def test_a_screen_that_shows_colours_gets_them_unless_plain_is_asked_for(self) -> None:
        self.database(self.cli, "1.db", at())
        coloured, _ = self.on_terminal()
        plain, _ = self.on_terminal("--plain")
        self.assertIn("\033[", coloured)
        self.assertNotIn("\033", plain)
        self.assertIn("近 52 周活跃度", plain)

    def test_a_width_decides_the_heatmap_whatever_the_screen_is(self) -> None:
        self.database(self.cli, "1.db", at())
        for screen, argv, weeks in ((200, "--width=60", 20), (50, "--width=120", 52)):
            with (
                self.subTest(argv),
                mock.patch("shutil.get_terminal_size", return_value=mock.Mock(columns=screen)),
            ):
                _, out, _ = self.run_command("stats", argv)
            self.assertIn(f"近 {weeks} 周活跃度", out)

    def test_what_is_not_a_choice_is_refused_by_the_parser(self) -> None:
        for argv in (
            ["yesterday"],
            ["--source", "web"],
            ["--source", "ledger"],
            ["--palette", "red"],
            ["--width", "59"],
            ["--width", "241"],
            ["--width", "wide"],
        ):
            with self.subTest(argv), self.assertRaises(SystemExit) as refused:
                self.run_command("stats", *argv)
            self.assertEqual(refused.exception.code, 2)

    def test_without_any_conversation_it_says_there_is_nothing_yet(self) -> None:
        _, out, _ = self.run_command("stats")
        self.assertIn("还没有找到 agy 的用量记录", out)
        self.assertEqual(self.usage()["requests"], 0)

    def test_a_database_in_a_layout_not_known_is_left_out_and_said_so(self) -> None:
        self.database(self.cli, "1.db", at())
        foreign_database(self.cli / "odd.db")
        coverage = self.section("coverage")
        self.assertEqual((coverage["databases"], coverage["unrecognized"]), (2, 1))
        _, out, _ = self.run_command("stats")
        self.assertIn("有 1 个对话的记录格式认不出来，没有统计在内", out)

    def test_the_prices_the_user_set_are_the_ones_used(self) -> None:
        self.database(self.cli, "1.db", at(), input=1_000_000, output=0, cache_read=0)
        self.env.stats.rates_file.write_text(
            json.dumps({"gemini-4-neon": {"input": 2, "output": 4}}), encoding="utf-8"
        )
        self.assertEqual(self.section("cost")["estimated"], 2.0)
        _, out, _ = self.run_command("stats")
        self.assertIn("估算费用  $2.00", out)

    def test_a_prices_file_that_cannot_be_read_is_named_and_the_built_in_prices_stay(self) -> None:
        self.database(self.cli, "1.db", at(), input=1_000_000, output=0, cache_read=0)
        self.env.stats.rates_file.write_text("not json", encoding="utf-8")
        cost = self.section("cost")
        self.assertEqual(cost["custom_prices_ignored"], ["usage-rates.json"])
        self.assertEqual(cost["estimated"], BUILT_IN_RATES["gemini-4-neon"].input)


class SameWordsTest(unittest.TestCase):
    def test_the_command_and_a_session_read_the_same_words_the_same_way(self) -> None:
        parser = argparse.ArgumentParser()
        cli_stats.add_stats_command(parser.add_subparsers())
        for words in (
            [],
            ["today"],
            ["all", "--model", "Neon", "--palette", "amber", "--source", "desktop"],
            ["30d", "--source=cli", "--model=a=b"],
            ["--model", "7d", "--model", "  padded "],
            ["--width", "120", "--52w"],
            ["--width=60", "--plain", "--json", "--no-cache"],
        ):
            with self.subTest(words):
                args = parser.parse_args(["stats", *words])
                self.assertEqual(cli_stats.query_of(args), parse_options(words))


class RefreshTest(StatsCommandTest):
    def test_a_database_is_read_once_and_again_only_when_it_changes(self) -> None:
        path = self.database(self.cli, "1.db", at())
        self.assertEqual(self.usage()["requests"], 1)
        self.assertTrue(self.env.stats.ledger_file.exists())
        with self.scans() as scan:
            self.assertEqual(self.usage()["requests"], 1)
        scan.assert_not_called()
        add_call(path, call(at(1)))
        with self.scans() as scan:
            self.assertEqual(self.usage()["requests"], 2)
        self.assertEqual([item.args[0] for item in scan.call_args_list], [path])

    def test_no_cache_throws_the_saved_totals_away_and_reads_everything_again(self) -> None:
        first = self.database(self.cli, "1.db", at())
        second = self.database(self.desktop, "2.db", at(), at(1))
        self.assertEqual(self.usage()["requests"], 3)
        with self.scans() as scan:
            self.assertEqual(self.usage()["requests"], 3)
        scan.assert_not_called()
        with self.scans() as scan:
            self.assertEqual(self.usage("--no-cache")["requests"], 3)
        self.assertCountEqual([item.args[0] for item in scan.call_args_list], [first, second])

    def test_no_cache_with_refresh_reads_everything_again_and_prints_nothing(self) -> None:
        path = self.database(self.cli, "1.db", at())
        self.assertEqual(self.usage()["requests"], 1)
        with self.scans() as scan:
            self.assertEqual(self.run_command("stats", "--refresh", "--no-cache"), (0, "", ""))
        self.assertEqual([item.args[0] for item in scan.call_args_list], [path])

    def test_no_cache_leaves_what_a_reader_at_work_is_saving_alone(self) -> None:
        self.database(self.cli, "1.db", at())
        self.assertEqual(self.usage()["requests"], 1)
        saved = self.env.stats.ledger_file.read_bytes()
        with try_exclusive(self.env.stats.lock_file) as held, self.scans() as scan:
            self.assertTrue(held)
            self.assertEqual(self.run_command("stats", "--refresh", "--no-cache"), (0, "", ""))
        scan.assert_not_called()
        self.assertEqual(self.env.stats.ledger_file.read_bytes(), saved)

    def test_a_conversation_that_is_deleted_is_no_longer_counted(self) -> None:
        self.database(self.cli, "1.db", at())
        gone = self.database(self.cli, "2.db", at())
        self.assertEqual(self.usage()["requests"], 2)
        gone.unlink()
        self.assertEqual(self.usage()["requests"], 1)

    def test_refreshing_only_updates_the_saved_totals_and_prints_nothing(self) -> None:
        self.database(self.cli, "1.db", at())
        code, out, err = self.run_command("stats", "--refresh")
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertTrue(self.env.stats.ledger_file.exists())
        with self.scans() as scan:
            self.assertEqual(self.usage()["requests"], 1)
        scan.assert_not_called()

    def test_refreshing_leaves_the_work_to_the_reader_already_at_it(self) -> None:
        self.database(self.cli, "1.db", at())
        with try_exclusive(self.env.stats.lock_file) as held, self.scans() as scan:
            self.assertTrue(held)
            self.assertEqual(self.run_command("stats", "--refresh"), (0, "", ""))
        scan.assert_not_called()
        self.assertFalse(self.env.stats.ledger_file.exists())

    def test_a_reader_kept_waiting_too_long_shows_what_was_saved_and_how_much_is_behind(
        self,
    ) -> None:
        path = self.database(self.cli, "1.db", at())
        self.assertEqual(self.usage()["requests"], 1)
        add_call(path, call(at(1)))
        self.database(self.desktop, "2.db", at())
        with (
            mock.patch.object(cli_stats, "_LOCK_WAIT_SECONDS", 0.05),
            try_exclusive(self.env.stats.lock_file),
            self.scans() as scan,
        ):
            usage, coverage = self.usage(), self.section("coverage")
        scan.assert_not_called()
        self.assertEqual(usage["requests"], 1)
        self.assertEqual(coverage["pending"], 2)
        self.assertEqual(self.section("coverage")["pending"], 0)

    def test_a_report_is_complete_once_everything_is_read(self) -> None:
        self.database(self.cli, "1.db", at())
        self.assertEqual(self.section("coverage")["pending"], 0)
        _, out, _ = self.run_command("stats")
        self.assertNotIn("没有读完", out)


class ProgressTest(StatsCommandTest):
    def run_on_terminal(self) -> str:
        return self.on_terminal()[1]

    def test_a_terminal_is_told_how_far_the_reading_has_got_and_the_line_is_cleared(self) -> None:
        self.database(self.cli, "1.db", at())
        self.database(self.cli, "2.db", at())
        shown = self.run_on_terminal()
        self.assertIn("正在读取 agy 的对话记录 1/2", shown)
        self.assertIn("正在读取 agy 的对话记录 2/2", shown)
        self.assertTrue(shown.endswith("\r\033[K"))

    def test_a_pipe_is_told_nothing(self) -> None:
        self.database(self.cli, "1.db", at())
        _, _, err = self.run_command("stats")
        self.assertEqual(err, "")

    def test_nothing_is_shown_when_nothing_needs_reading(self) -> None:
        self.database(self.cli, "1.db", at())
        self.run_command("stats")
        self.assertNotIn("正在读取", self.run_on_terminal())
