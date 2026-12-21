"""The activity heatmap: its shape, its days and its brightness."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from agylib.render import display_width
from agylib.stats_heatmap import legend, level_of, render, weeks_for
from agylib.stats_query import Palette
from agylib.stats_style import Color, Look

PLAIN = Look(Color.NONE)
# A Friday: the present week's Saturday and Sunday are still to come.
FRIDAY = date(2026, 12, 18)
# The row names take three columns, and every week two.
LABEL_WIDTH, CELL_WIDTH = 3, 2


def glyph_at(line: str, column: int) -> str:
    """What stands `column` screen columns from the left of `line` (a blank past its end)."""
    shown = 0
    for char in line:
        if shown == column:
            return char
        shown += display_width(char)
    return " "


def cell(lines: list[str], weekday: int, column: int) -> str:
    """The glyph of a day: `weekday` 0 is Monday, `column` 0 the first week shown."""
    return glyph_at(lines[1 + weekday], LABEL_WIDTH + CELL_WIDTH * column)


class WeeksForTest(unittest.TestCase):
    def test_a_wide_screen_shows_a_year_and_a_narrow_one_fewer_weeks(self) -> None:
        self.assertEqual(weeks_for(200, full_year=False), 52)
        self.assertEqual(weeks_for(116, full_year=False), 52)
        self.assertEqual(weeks_for(115, full_year=False), 32)
        self.assertEqual(weeks_for(74, full_year=False), 32)
        self.assertEqual(weeks_for(73, full_year=False), 20)
        self.assertEqual(weeks_for(20, full_year=False), 20)

    def test_a_whole_year_can_be_asked_for_on_any_screen(self) -> None:
        self.assertEqual(weeks_for(40, full_year=True), 52)

    def test_the_weeks_chosen_fit_the_screen_that_chose_them(self) -> None:
        for weeks, columns in ((52, 116), (32, 74)):
            with self.subTest(weeks):
                self.assertLessEqual(LABEL_WIDTH + CELL_WIDTH * weeks, columns)


class LevelOfTest(unittest.TestCase):
    def test_a_day_without_use_is_dark_whatever_the_peak(self) -> None:
        self.assertEqual(level_of(0, 1_000_000), 0)
        self.assertEqual(level_of(0, 0), 0)

    def test_the_busiest_day_is_the_brightest_and_any_use_shows(self) -> None:
        self.assertEqual(level_of(1_000_000, 1_000_000), 4)
        self.assertEqual(level_of(1, 1_000_000_000), 1)

    def test_brightness_never_falls_as_use_grows(self) -> None:
        used = (1, 10, 1_000, 10_000, 100_000, 1_000_000, 10_000_000)
        levels = [level_of(tokens, 10_000_000) for tokens in used]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(set(levels), {1, 2, 3, 4})

    def test_the_logarithm_keeps_a_small_day_visible_next_to_a_huge_one(self) -> None:
        # Linear, 1% of the peak would be the dimmest; by the logarithm it is two thirds up.
        self.assertGreaterEqual(level_of(10_000, 1_000_000), 3)


class RenderTest(unittest.TestCase):
    def lines(self, daily: dict[date, int], weeks: int = 12, today: date = FRIDAY) -> list[str]:
        return render(daily, today, weeks, PLAIN)

    def test_there_is_a_month_line_and_a_line_for_each_day_of_the_week(self) -> None:
        self.assertEqual(len(self.lines({})), 8)

    def test_the_rows_run_from_monday_and_name_every_other_one(self) -> None:
        names = [line[:2].strip() for line in self.lines({})[1:]]
        self.assertEqual(names, ["一", "", "三", "", "五", "", "日"])

    def test_today_is_in_the_last_column_on_its_own_weekday(self) -> None:
        lines = self.lines({FRIDAY: 500})
        self.assertEqual(cell(lines, FRIDAY.weekday(), 11), "█")
        marks = [
            (row, column)
            for row in range(7)
            for column in range(12)
            if cell(lines, row, column) == "█"
        ]
        self.assertEqual(marks, [(4, 11)])

    def test_the_days_to_come_this_week_are_blank_and_the_days_gone_are_not(self) -> None:
        lines = self.lines({})
        self.assertEqual([cell(lines, row, 11) for row in range(7)], ["·"] * 5 + [" "] * 2)
        self.assertEqual([cell(lines, row, 10) for row in range(7)], ["·"] * 7)

    def test_a_day_lands_in_the_column_of_its_week(self) -> None:
        for weeks_back in (0, 1, 5, 11):
            day = FRIDAY - timedelta(weeks=weeks_back)
            with self.subTest(weeks_back):
                lines = self.lines({day: 7})
                self.assertEqual(cell(lines, 4, 11 - weeks_back), "█")

    def test_days_before_the_first_week_are_not_drawn(self) -> None:
        lines = self.lines({FRIDAY - timedelta(weeks=12): 1_000_000, FRIDAY: 10})
        # Only today's own cell is lit: the one outside the window does not set the scale.
        self.assertEqual(cell(lines, 4, 11), "█")

    def test_brightness_is_relative_to_the_busiest_day_shown(self) -> None:
        daily = {FRIDAY: 1_000_000, FRIDAY - timedelta(days=1): 1_000}
        lines = self.lines(daily)
        self.assertEqual(cell(lines, 4, 11), "█")
        self.assertIn(cell(lines, 3, 11), "░▒▓")

    def test_a_sunday_ends_its_own_week_and_a_monday_begins_the_next(self) -> None:
        sunday = date(2026, 12, 13)
        lines = self.lines({sunday: 5, sunday + timedelta(days=1): 5})
        self.assertEqual(cell(lines, 6, 10), "█")
        self.assertEqual(cell(lines, 0, 11), "█")

    def test_no_rows_are_wider_than_the_weeks_asked_for(self) -> None:
        for weeks in (20, 32, 52):
            with self.subTest(weeks):
                widest = max(display_width(line) for line in self.lines({FRIDAY: 1}, weeks))
                self.assertLessEqual(widest, LABEL_WIDTH + CELL_WIDTH * weeks)


class MonthLineTest(unittest.TestCase):
    def months(self, weeks: int, today: date = FRIDAY) -> list[str]:
        return render({}, today, weeks, PLAIN)[0].split()

    def test_each_month_is_named_over_the_first_week_that_begins_in_it(self) -> None:
        self.assertEqual(self.months(20), ["8月", "9月", "10月", "11月", "12月"])

    def test_a_name_is_above_its_week(self) -> None:
        axis = render({}, FRIDAY, 20, PLAIN)[0]
        # The week of Monday 2026-12-07 is the 19th of 20 (index 18) and the first of December.
        self.assertEqual(display_width(axis[: axis.index("12月")]), LABEL_WIDTH + CELL_WIDTH * 18)

    def test_a_month_too_close_to_the_next_to_be_named_gives_way_to_it(self) -> None:
        # 12月 of the year before begins one week ahead of January: both cannot be written.
        months = self.months(52)
        self.assertEqual(months[0], "1月")
        self.assertEqual(months[-1], "12月")
        self.assertEqual(len(months), 12)

    def test_names_never_run_into_one_another(self) -> None:
        for weeks in (20, 32, 52):
            with self.subTest(weeks):
                axis = render({}, FRIDAY, weeks, PLAIN)[0]
                self.assertNotRegex(axis, r"月\d")
                self.assertEqual(axis, axis.rstrip())


class ColourTest(unittest.TestCase):
    def test_plain_text_has_no_escape_codes(self) -> None:
        self.assertNotIn("\033", "".join(render({FRIDAY: 5}, FRIDAY, 12, PLAIN)))

    def test_a_256_colour_terminal_gets_coloured_squares(self) -> None:
        text = "".join(render({FRIDAY: 5}, FRIDAY, 12, Look(Color.RICH, Palette.GREEN)))
        self.assertIn("■", text)
        self.assertNotIn("█", text)

    def test_a_basic_terminal_keeps_the_shades_as_the_glyphs(self) -> None:
        text = "".join(render({FRIDAY: 5}, FRIDAY, 12, Look(Color.BASIC)))
        self.assertIn("█", text)
        self.assertNotIn("■", text)


class LegendTest(unittest.TestCase):
    def test_the_legend_runs_from_little_to_much(self) -> None:
        self.assertEqual(legend(PLAIN), "少 · ░ ▒ ▓ █ 多")
