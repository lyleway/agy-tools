"""The words that choose a usage report."""

from __future__ import annotations

import unittest

from agylib.stats_query import (
    MAX_COLUMNS,
    MIN_COLUMNS,
    Palette,
    Period,
    Query,
    Source,
    parse_options,
)


class ParseOptionsTest(unittest.TestCase):
    def test_no_words_ask_for_the_default_report(self) -> None:
        self.assertEqual(parse_options([]), Query())
        self.assertEqual(Query(), Query(Period.WEEK, Source.ALL, "", Palette.PURPLE, False))

    def test_a_period_is_a_word_in_any_letter_case(self) -> None:
        for word, period in (("today", Period.TODAY), ("7d", Period.WEEK), ("30D", Period.MONTH)):
            with self.subTest(word):
                self.assertEqual(parse_options([word]), Query(period=period))
        self.assertEqual(parse_options(["ALL"]), Query(period=Period.ALL))

    def test_every_option_can_be_given_in_any_order(self) -> None:
        expected = Query(Period.ALL, Source.CLI, "Neon", Palette.GREEN, True, 120, True, True, True)
        for words in (
            "all --model Neon --source CLI --palette Green --width 120 --52w --plain --json"
            " --no-cache",
            "--no-cache --json --plain --52w --width 120 --palette green --source cli"
            " --model Neon all",
            "--model=Neon --source=cli --palette=GREEN --width=120 --52W --PLAIN --JSON"
            " --NO-CACHE ALL",
        ):
            with self.subTest(words):
                self.assertEqual(parse_options(words.split()), expected)

    def test_each_switch_turns_on_only_its_own_option(self) -> None:
        for word, expected in (
            ("--52w", Query(full_year=True)),
            ("--plain", Query(plain=True)),
            ("--json", Query(as_json=True)),
            ("--no-cache", Query(reread=True)),
        ):
            with self.subTest(word):
                self.assertEqual(parse_options([word]), expected)

    def test_a_width_is_a_whole_number_within_what_a_screen_can_be(self) -> None:
        self.assertEqual(parse_options(["--width", str(MIN_COLUMNS)]), Query(columns=MIN_COLUMNS))
        self.assertEqual(parse_options([f"--width={MAX_COLUMNS}"]), Query(columns=MAX_COLUMNS))
        for width in (MIN_COLUMNS - 1, MAX_COLUMNS + 1, 0, -80, "wide", "80.5", "1_20", "８０", ""):
            with self.subTest(width):
                self.assertIsNone(parse_options(["--width", str(width)]))

    def test_the_word_after_an_option_is_its_value_whatever_it_looks_like(self) -> None:
        self.assertEqual(parse_options(["--model", "7d"]), Query(model="7d"))
        self.assertEqual(parse_options(["--model=a=b"]), Query(model="a=b"))

    def test_the_last_period_given_counts(self) -> None:
        self.assertEqual(parse_options(["7d", "30d"]), Query(period=Period.MONTH))

    def test_words_that_make_no_sense_are_refused(self) -> None:
        for words in (
            ["week"],
            ["7d", "now"],
            ["--source", "web"],
            ["--source=web"],
            ["--source", "ledger"],
            ["--palette", "red"],
            ["--model"],
            ["--model", ""],
            ["--model="],
            ["--model", "  "],
            ["--palette"],
            ["--width"],
            ["--52w=1"],
            ["--plain=1"],
            ["--json=true"],
            ["--no-cache=1"],
            ["--refresh"],
        ):
            with self.subTest(words):
                self.assertIsNone(parse_options(words))


if __name__ == "__main__":
    unittest.main()
