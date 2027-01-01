"""The context line of the HUD: the tokens against the size agy compacts at, in the room left."""

from __future__ import annotations

import json
import re
import unicodedata
import unittest
from collections.abc import Mapping

from agylib import hud
from tests.support import STATUS_FIXTURES, recorded_status

_SGR = re.compile(r"\x1b\[[0-9;]*m")
COMPACTS_AT = 512_000  # what agy compacts a conversation at unless the user changes it
WINDOW = 1_048_576
USED_70, USED_90, USED_OVER = 358_400, 460_800, 558_000


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in _SGR.sub("", text))


def _usage(used: int) -> dict[str, object]:
    """What agy says of a conversation with `used` prompt tokens against `COMPACTS_AT`."""
    return {
        "total_input_tokens": used,
        "context_window_size": WINDOW,
        "used_percentage": used / (COMPACTS_AT / 100),
        "current_usage": {
            "input_tokens": used,
            "output_tokens": 0,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    }


def _row(usage: Mapping[str, object], width: int = 100, color: bool = False) -> str:
    """The context line the HUD shows for `usage` in a terminal `width` cells wide; "" if none."""
    payload = recorded_status(context_window=usage, terminal_width=width)
    environ = {} if color else {"NO_COLOR": "1"}
    text = hud.run(["agy-hud.py"], json.dumps(payload).encode(), environ)
    return next((line for line in text.splitlines() if line.startswith("上下文")), "")


def _context(**usage: object) -> hud.Context | None:
    status = hud.parse(json.dumps({"context_window": usage}))
    assert status is not None
    return status.context


class ParseTest(unittest.TestCase):
    def test_the_size_agy_compacts_at_is_what_the_tokens_come_to(self) -> None:
        status = hud.parse((STATUS_FIXTURES / "idle.json").read_bytes())
        assert status is not None and status.context is not None
        context = status.context
        self.assertEqual((context.used, context.window), (9_980, WINDOW))
        self.assertEqual(context.compacts_at, COMPACTS_AT)
        self.assertAlmostEqual(context.share, 9_980 / COMPACTS_AT)

    def test_a_share_the_payload_rounded_gives_the_same_size(self) -> None:
        context = _context(
            used_percentage=109,
            total_input_tokens=USED_OVER,
            current_usage={"input_tokens": USED_OVER},
        )
        assert context is not None
        self.assertEqual(context.compacts_at, COMPACTS_AT)
        self.assertAlmostEqual(context.share, USED_OVER / COMPACTS_AT)

    def test_the_model_reported_prompt_is_what_counts_against_the_size(self) -> None:
        usage: dict[str, object] = {
            "total_input_tokens": 574_694,
            "context_window_size": WINDOW,
            "used_percentage": 112.244921875,
            "current_usage": {
                "input_tokens": 2_279,
                "output_tokens": 2_797,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 489_247,
            },
        }
        context = _context(**usage)
        assert context is not None
        self.assertEqual(context.used, 491_526)
        self.assertEqual(context.compacts_at, COMPACTS_AT)
        self.assertAlmostEqual(context.share, 491_526 / COMPACTS_AT)
        self.assertEqual(
            _row(usage),
            "上下文 " + "█" * 15 + "▍" + " 96% · 49.2万 / 51.2万 · 离自动压缩还差 2.0万",
        )

    def test_cache_read_and_creation_are_prompt_tokens(self) -> None:
        context = _context(
            used_percentage=1_000 / (COMPACTS_AT / 100),
            total_input_tokens=1_000,
            current_usage={
                "input_tokens": 100,
                "cache_creation_input_tokens": 20,
                "cache_read_input_tokens": 30,
                "output_tokens": 999,
            },
        )
        assert context is not None
        self.assertEqual((context.used, context.compacts_at), (150, 512_000))
        self.assertAlmostEqual(context.share, 150 / COMPACTS_AT)

    def test_without_model_reported_prompt_tokens_there_is_no_context(self) -> None:
        snapshots: tuple[object, ...] = (
            None,
            {},
            "bad",
            [],
            {"input_tokens": 0, "cache_read_input_tokens": 0},
            {"input_tokens": -5, "cache_creation_input_tokens": "9", "cache_read_input_tokens": []},
        )
        for snapshot in snapshots:
            usage: dict[str, object] = {
                "used_percentage": 106,
                "total_input_tokens": 542_643,
                "current_usage": snapshot,
            }
            self.assertIsNone(_context(**usage), snapshot)
            self.assertEqual(_row(usage), "", snapshot)

    def test_the_size_stays_unknown_without_tokens_to_tell_it_by(self) -> None:
        for usage in (
            {"used_percentage": 3, "current_usage": {"input_tokens": 10}},
            {
                "used_percentage": 0,
                "total_input_tokens": 0,
                "current_usage": {"input_tokens": 10},
            },
            {
                "used_percentage": 0,
                "total_input_tokens": 5,
                "current_usage": {"input_tokens": 10},
            },
        ):
            context = _context(**usage)
            assert context is not None
            self.assertEqual(context.compacts_at, 0, usage)

    def test_a_negative_share_is_held_to_zero(self) -> None:
        context = _context(
            used_percentage=-4,
            total_input_tokens=9,
            current_usage={"input_tokens": 10},
        )
        assert context is not None
        self.assertEqual((context.share, context.compacts_at), (0.0, 0))

    def test_tokens_that_are_not_a_count_are_left_out(self) -> None:
        for odd in (-5, "9", True, None, [1]):
            context = _context(
                used_percentage=3,
                total_input_tokens=odd,
                current_usage={"input_tokens": 10},
            )
            assert context is not None
            self.assertEqual((context.used, context.compacts_at), (10, 0), odd)
        status = hud.parse(
            '{"context_window": {"used_percentage": 3, "total_input_tokens": NaN, '
            '"current_usage": {"input_tokens": 10}}}'
        )
        assert status is not None and status.context is not None
        self.assertEqual(status.context.used, 10)

    def test_without_a_share_there_is_no_context(self) -> None:
        for usage in (
            {},
            {"total_input_tokens": 9, "current_usage": {"input_tokens": 10}},
            {"used_percentage": "3", "current_usage": {"input_tokens": 10}},
        ):
            self.assertIsNone(_context(**usage), usage)

    def test_numbers_beyond_reason_never_stop_the_parse(self) -> None:
        for usage in (
            {
                "used_percentage": 5e-324,
                "total_input_tokens": 1e308,
                "current_usage": {"input_tokens": 10},
            },
            {
                "used_percentage": 1e-300,
                "total_input_tokens": 5,
                "current_usage": {"input_tokens": 10},
            },
            {
                "used_percentage": 1e308,
                "total_input_tokens": 1.7e308,
                "current_usage": {"input_tokens": 10},
            },
        ):
            self.assertIsNotNone(_context(**usage), usage)
            _row(usage)  # nor the drawing


class RowTest(unittest.TestCase):
    def test_a_small_context_shows_the_tokens_against_the_size_and_no_hint(self) -> None:
        self.assertEqual(_row(_usage(14_337)), "上下文 ▌░░░░░░░░░░░░░░░ 3% · 1.4万 / 51.2万")

    def test_from_six_tenths_it_says_how_far_the_size_is(self) -> None:
        self.assertEqual(
            _row(_usage(USED_70)),
            "上下文 " + "█" * 11 + "▎" + "░" * 4 + " 70% · 35.8万 / 51.2万 · 离自动压缩还差 15.4万",
        )
        self.assertEqual(
            _row(_usage(USED_90)),
            "上下文 " + "█" * 14 + "▍░ 90% · 46.1万 / 51.2万 · 离自动压缩还差 5.1万",
        )

    def test_beyond_the_size_it_says_by_how_much_and_the_share_is_not_held_to_100(self) -> None:
        self.assertEqual(
            _row(_usage(USED_OVER)),
            "上下文 " + "█" * 16 + " 109% · 55.8万 / 51.2万 · 已超自动压缩线 4.6万",
        )

    def test_at_the_size_there_is_nothing_to_measure(self) -> None:
        for used in (COMPACTS_AT - 400, COMPACTS_AT, COMPACTS_AT + 400):
            self.assertEqual(
                _row(_usage(used)), "上下文 " + "█" * 16 + " 100% · 51.2万 / 51.2万", used
            )
        self.assertEqual(
            _row(_usage(COMPACTS_AT - 1_000)),
            "上下文 " + "█" * 16 + " 100% · 51.1万 / 51.2万 · 离自动压缩还差 0.1万",
        )

    def test_without_the_size_only_the_share_is_shown(self) -> None:
        self.assertEqual(
            _row({"used_percentage": 40, "current_usage": {"input_tokens": 10}}),
            "上下文 " + "█" * 6 + "▍" + "░" * 9 + " 40%",
        )

    def test_the_bar_moves_by_eighths_of_a_cell(self) -> None:
        # An eighth of a cell is 1/128 of the size: 4000 tokens.
        for eighths, filled in enumerate(("", "▏", "▎", "▍", "▌", "▋", "▊", "▉", "█")):
            bar = filled + "░" * (16 - len(filled))
            used = max(eighths * 4_000, 1)  # a payload without reported tokens has no row
            self.assertEqual(_row(_usage(used)).split(" ")[1], bar, eighths)

    def test_the_colour_turns_at_six_tenths_and_at_eighty_five_hundredths(self) -> None:
        for used, percent, sgr in (
            (307_199, "60%", "32"),
            (307_200, "60%", "33"),
            (435_199, "85%", "33"),
            (435_200, "85%", "31;1"),
            (USED_OVER, "109%", "31;1"),
        ):
            self.assertIn(f"\x1b[{sgr}m{percent}\x1b[0m", _row(_usage(used), color=True), used)

    def test_the_bar_and_the_hint_take_the_colour_of_the_percentage(self) -> None:
        yellow = _row(_usage(USED_70), color=True)
        self.assertIn("\x1b[33m" + "█" * 11 + "▎\x1b[0m\x1b[2m" + "░" * 4 + "\x1b[0m", yellow)
        self.assertIn("\x1b[33m离自动压缩还差 15.4万\x1b[0m", yellow)
        red = _row(_usage(USED_90), color=True)
        self.assertIn("\x1b[31m" + "█" * 14 + "▍\x1b[0m\x1b[2m░\x1b[0m", red)
        self.assertIn("\x1b[31;1m离自动压缩还差 5.1万\x1b[0m", red)


class FitTest(unittest.TestCase):
    """Terminals of 70, 40, 29 and 11 columns are the narrowest that keep each step of the line."""

    def test_the_line_gives_up_the_hint_first_then_the_bar_then_the_tokens(self) -> None:
        usage = _usage(USED_70)
        figures = "70% · 35.8万 / 51.2万"
        shown = {
            70: "上下文 " + "█" * 11 + "▎" + "░" * 4 + f" {figures} · 离自动压缩还差 15.4万",
            69: "上下文 " + "█" * 7 + "░" * 3 + f" {figures}",
            40: "上下文 " + "█" * 7 + "░" * 3 + f" {figures}",
            39: f"上下文 {figures}",
            29: f"上下文 {figures}",
            28: "上下文 70%",
            11: "上下文 70%",
            10: "",
        }
        for columns, row in shown.items():
            self.assertEqual(_row(usage, columns), row, columns)

    def test_no_line_is_wider_than_the_terminal(self) -> None:
        for used in (0, 14_337, USED_70, USED_90, COMPACTS_AT, USED_OVER, 50 * COMPACTS_AT):
            for columns in range(1, 130):
                for color in (False, True):
                    row = _row(_usage(used), columns, color)
                    self.assertLessEqual(_cells(row), max(columns - 1, 0), (used, columns, color))

    def test_a_context_that_has_room_for_its_percentage_is_never_dropped(self) -> None:
        for used in (1, USED_70, 50 * COMPACTS_AT):
            percent = f"{used / (COMPACTS_AT / 100):.0f}%"
            needed = _cells(f"上下文 {percent}") + 1
            self.assertTrue(_row(_usage(used), needed), (used, needed))
            self.assertFalse(_row(_usage(used), needed - 1), (used, needed))


if __name__ == "__main__":
    unittest.main()
