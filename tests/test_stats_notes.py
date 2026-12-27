"""What the usage report admits at its foot: what it did not read, could not price and is."""

from __future__ import annotations

import unittest

from agylib.render import display_width
from agylib.stats_rates import SNAPSHOT_DATE, Prices
from agylib.stats_records import ModelName
from tests.stats_report_fixture import TODAY, bucket_at, entry_of, ledger_of, row
from tests.stats_view_fixture import ALPHA, ALPHA_PRICE, BETA, busy_ledger, view


class NotesTest(unittest.TestCase):
    def notes(self, text: str) -> list[str]:
        return [line.strip() for line in text.split("\n\n")[-1].split("\n")]

    def test_the_report_always_says_what_it_reads(self) -> None:
        self.assertEqual(
            self.notes(view(busy_ledger()))[-1],
            "只读取 agy 在本机保存的用量数字与账号归属，不读对话内容，也不联网",
        )

    def test_a_cost_comes_with_the_date_and_the_source_of_the_prices_and_is_no_bill(self) -> None:
        notes = self.notes(view(busy_ledger(), prices=ALPHA_PRICE))
        self.assertIn(
            f"费用按 models.dev 在 {SNAPSHOT_DATE} 的公开价目折算，是估算值，不是账单", notes
        )
        self.assertIn("agy 用的是订阅额度，不会按这个数收费", notes)

    def test_without_a_cost_no_word_is_said_about_prices(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY)), models={1532: ModelName("Mystery", "")})
        self.assertFalse(any("价目" in note for note in self.notes(view(ledger))))

    def test_unreadable_conversations_and_records_are_counted(self) -> None:
        ledger = busy_ledger()
        ledger.entries["/db/bad.db"] = entry_of(source="cli", stamp="s", readable=False)
        ledger.entries["/db/worn.db"] = entry_of(source="cli", stamp="s", damaged=1234)
        notes = self.notes(view(ledger))
        self.assertIn("有 1 个对话的记录格式认不出来，没有统计在内", notes)
        self.assertIn("有 1,234 条记录读不懂，没有统计在内", notes)

    def test_requests_of_models_without_a_price_are_counted(self) -> None:
        ledger = busy_ledger()
        notes = self.notes(view(ledger, prices=ALPHA_PRICE))
        self.assertIn("有 4 次请求的模型没有价格，没有计入费用", notes)

    def test_the_models_that_need_a_price_are_named_by_the_id_the_price_file_uses(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), requests=10),
            row(bucket_at(TODAY), model=1405, requests=4),
            row(bucket_at(TODAY), model=1999),
            models={1532: ALPHA, 1405: BETA, 1999: ModelName("Mystery", "")},
        )
        notes = self.notes(view(ledger, prices=ALPHA_PRICE))
        at = notes.index("有 5 次请求的模型没有价格，没有计入费用")
        # A model agy never gave an id has none to name, so it adds no name.
        self.assertEqual(notes[at + 1], "beta-test")

    def test_prices_the_user_gave_that_were_not_taken_are_named(self) -> None:
        prices = Prices({}, ignored=("odd-model", "worse"))
        notes = self.notes(view(busy_ledger(), prices=prices))
        self.assertIn("有 2 项自定价格没有生效（写法不对或数字不合理）：", notes)
        self.assertIn("odd-model、worse", notes)

    def test_a_price_without_a_name_is_still_counted(self) -> None:
        notes = self.notes(view(busy_ledger(), prices=Prices({}, ignored=("",))))
        self.assertIn("（没有名字）", notes)

    def test_with_every_note_on_no_line_is_wider_than_an_ordinary_terminal(self) -> None:
        ledger = busy_ledger()
        ledger.entries["/db/bad.db"] = entry_of(source="cli", stamp="s", readable=False)
        ledger.entries["/db/worn.db"] = entry_of(source="cli", stamp="s", damaged=1234)
        prices = Prices(ALPHA_PRICE.custom, ignored=("gemini-4-neon", "claude-sonnet-5-5"))
        text = view(ledger, prices=prices, pending=12, columns=80)
        for line in text.splitlines():
            with self.subTest(line=line):
                self.assertLessEqual(display_width(line), 80)

    def test_the_quota_estimate_lines_fit_an_ordinary_terminal_too(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532, input=1_000, output=100, cache_read=9_000),
            row(bucket_at(TODAY), model=1559, input=100, output=10, cache_read=0),
            models={
                1532: ModelName("Gemini 4 Neon", "gemini-4-neon"),
                1559: ModelName("Gemini Helium", "gemini-4-helium"),
            },
        )
        text = view(ledger, columns=80)
        self.assertIn("额度估算（实验性）", text)
        for line in text.splitlines():
            with self.subTest(line=line):
                self.assertLessEqual(display_width(line), 80)
