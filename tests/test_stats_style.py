"""What colour a usage report may use, what each look paints and what a coloured report is."""

from __future__ import annotations

import re
import unittest

from agylib.stats_query import Palette
from agylib.stats_style import Color, Look, detect_color
from tests.stats_view_fixture import ALPHA_PRICE, busy_ledger, view

ESC = "\033["


class DetectColorTest(unittest.TestCase):
    def test_a_pipe_or_a_file_gets_no_colour(self) -> None:
        self.assertIs(detect_color({"TERM": "xterm-256color"}, is_tty=False), Color.NONE)

    def test_no_color_asks_for_none_but_an_empty_one_does_not(self) -> None:
        self.assertIs(detect_color({"NO_COLOR": "1", "TERM": "xterm"}, is_tty=True), Color.NONE)
        self.assertIs(detect_color({"NO_COLOR": "", "TERM": "xterm"}, is_tty=True), Color.BASIC)

    def test_a_dumb_terminal_gets_none(self) -> None:
        self.assertIs(detect_color({"TERM": "dumb"}, is_tty=True), Color.NONE)

    def test_true_colour_and_256_colour_terminals_get_the_rich_palette(self) -> None:
        for environ in (
            {"COLORTERM": "truecolor", "TERM": "xterm"},
            {"COLORTERM": "24BIT"},
            {"TERM": "xterm-256color"},
            {"TERM": "screen-256color"},
        ):
            with self.subTest(environ):
                self.assertIs(detect_color(environ, is_tty=True), Color.RICH)

    def test_any_other_terminal_gets_the_eight_basic_colours(self) -> None:
        for environ in ({"TERM": "xterm"}, {"TERM": "linux"}, {}):
            with self.subTest(environ):
                self.assertIs(detect_color(environ, is_tty=True), Color.BASIC)


class LookTest(unittest.TestCase):
    def test_with_no_colour_nothing_is_changed(self) -> None:
        look = Look(Color.NONE)
        for text in (look.bold("a"), look.dim("a"), look.accent("a"), look.warning("a")):
            self.assertEqual(text, "a")
        self.assertEqual([look.level("·", level) for level in range(5)], ["·"] * 5)

    def test_empty_text_is_never_wrapped_in_codes(self) -> None:
        self.assertEqual(Look(Color.RICH).accent(""), "")

    def test_the_basic_look_uses_only_the_eight_colours(self) -> None:
        look = Look(Color.BASIC)
        for text in (look.accent("a"), look.warning("a"), look.level("█", 3), look.level("·", 0)):
            self.assertNotIn("38;5", text)
        self.assertEqual(look.accent("a"), f"{ESC}35ma{ESC}0m")
        self.assertEqual(look.warning("a"), f"{ESC}33ma{ESC}0m")

    def test_the_busiest_cell_of_the_basic_look_is_bold_and_the_others_are_not(self) -> None:
        look = Look(Color.BASIC)
        self.assertTrue(look.level("█", 4).startswith(f"{ESC}1;"))
        self.assertFalse(look.level("▓", 3).startswith(f"{ESC}1;"))

    def test_the_rich_look_uses_the_256_colour_palette(self) -> None:
        look = Look(Color.RICH)
        self.assertEqual(look.level("■", 4), f"{ESC}38;5;177m■{ESC}0m")
        self.assertEqual(look.level("■", 1), f"{ESC}38;5;61m■{ESC}0m")
        self.assertIn("38;5;240", look.level("·", 0))

    def test_each_palette_has_its_own_colours(self) -> None:
        cells = {palette: Look(Color.RICH, palette).level("■", 4) for palette in Palette}
        self.assertEqual(len(set(cells.values())), len(Palette))

    def test_a_brighter_level_is_a_different_colour_in_every_palette(self) -> None:
        for palette in Palette:
            with self.subTest(palette):
                look = Look(Color.RICH, palette)
                self.assertEqual(len({look.level("■", level) for level in range(1, 5)}), 4)

    def test_bold_and_dim_are_not_colours_and_survive_a_basic_terminal(self) -> None:
        for color in (Color.BASIC, Color.RICH):
            with self.subTest(color):
                look = Look(color)
                self.assertEqual(look.bold("a"), f"{ESC}1ma{ESC}0m")
                self.assertEqual(look.dim("a"), f"{ESC}2ma{ESC}0m")


class ColourTest(unittest.TestCase):
    CODES = re.compile(r"\033\[[0-9;]*m")

    def test_a_plain_report_has_no_escape_codes(self) -> None:
        self.assertNotIn("\033", view(busy_ledger(), prices=ALPHA_PRICE, pending=1))

    def test_a_basic_report_is_the_plain_text_with_codes_around_it(self) -> None:
        plain = view(busy_ledger(), prices=ALPHA_PRICE, pending=1)
        coloured = view(busy_ledger(), prices=ALPHA_PRICE, pending=1, look=Look(Color.BASIC))
        self.assertIn("\033[", coloured)
        self.assertEqual(self.CODES.sub("", coloured), plain)

    def test_a_rich_report_differs_from_the_plain_one_only_in_the_heatmap(self) -> None:
        def parts(text: str) -> list[str]:
            return [part for part in text.split("\n\n") if not part.startswith("近 52 周")]

        plain = view(busy_ledger(), prices=ALPHA_PRICE)
        rich = view(busy_ledger(), prices=ALPHA_PRICE, look=Look(Color.RICH))
        self.assertIn("■", rich)
        self.assertEqual(parts(self.CODES.sub("", rich)), parts(plain))
