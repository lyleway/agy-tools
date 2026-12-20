"""How the usage report writes numbers, money and dates."""

from __future__ import annotations

import unittest
from datetime import date

from agylib.stats_format import count, money, percent, seconds, short_date, speed, tokens


class TokensTest(unittest.TestCase):
    def test_small_counts_are_written_whole(self) -> None:
        for number, text in ((0, "0"), (999, "999"), (3412, "3,412"), (9999, "9,999")):
            with self.subTest(number):
                self.assertEqual(tokens(number), text)

    def test_ten_thousands_and_hundred_millions_are_named(self) -> None:
        cases = (
            (10_000, "1 万"),
            (123_456, "12.3 万"),
            (2_350_000, "235 万"),
            (12_345_678, "1,235 万"),
            (100_000_000, "1 亿"),
            (325_000_000, "3.25 亿"),
            (3_250_000_000, "32.5 亿"),
            (123_456_789_012, "1,234.57 亿"),
        )
        for number, text in cases:
            with self.subTest(number):
                self.assertEqual(tokens(number), text)

    def test_a_number_just_short_of_a_hundred_million_is_not_written_as_ten_thousand_ten_thousands(
        self,
    ) -> None:
        self.assertEqual(tokens(99_999_999), "1 亿")


class MoneyTest(unittest.TestCase):
    def test_cents_are_shown_until_the_sum_is_large(self) -> None:
        self.assertEqual(money(0.42), "$0.42")
        self.assertEqual(money(12.5), "$12.50")
        self.assertEqual(money(1234.5), "$1,234.50")
        self.assertEqual(money(12_345.6), "$12,346")

    def test_less_than_a_cent_is_said_so_and_nothing_is_zero(self) -> None:
        self.assertEqual(money(0.004), "<$0.01")
        self.assertEqual(money(0.005), "$0.01")
        self.assertEqual(money(0), "$0")


class TimeAndSpeedTest(unittest.TestCase):
    def test_a_wait_has_a_decimal_until_it_is_long(self) -> None:
        for span, text in (
            (0.04, "0.0 秒"),
            (4.2, "4.2 秒"),
            (99.94, "99.9 秒"),
            (100.4, "100 秒"),
        ):
            with self.subTest(span):
                self.assertEqual(seconds(span), text)

    def test_a_wait_just_short_of_a_hundred_seconds_is_not_written_with_a_decimal_of_a_hundred(
        self,
    ) -> None:
        self.assertEqual(seconds(99.96), "100 秒")

    def test_a_speed_has_a_decimal_until_it_is_ten(self) -> None:
        for rate, text in ((0.0, "0.0"), (9.54, "9.5"), (84.4, "84"), (1234.6, "1235")):
            with self.subTest(rate):
                self.assertEqual(speed(rate), text)
        self.assertEqual(speed(9.96), "10")

    def test_what_was_never_timed_is_a_dash(self) -> None:
        self.assertEqual((seconds(None), speed(None)), ("—", "—"))


class SmallFormatsTest(unittest.TestCase):
    def test_a_share_is_a_whole_percent_and_no_share_is_a_dash(self) -> None:
        self.assertEqual(percent(0.974), "97%")
        self.assertEqual(percent(1.0), "100%")
        self.assertEqual(percent(None), "—")

    def test_a_count_separates_thousands(self) -> None:
        self.assertEqual(count(12_425), "12,425")

    def test_a_date_is_month_and_day(self) -> None:
        self.assertEqual(short_date(date(2026, 1, 5)), "01-05")
        self.assertEqual(short_date(date(2026, 12, 18)), "12-18")
