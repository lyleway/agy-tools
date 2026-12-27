"""The usage report as text: what it says and in what order."""

from __future__ import annotations

import re
import unittest

from agylib.render import display_width
from agylib.stats_ledger import Ledger
from agylib.stats_query import Period, Query, Source
from agylib.stats_rates import Prices, Rate
from agylib.stats_records import ModelName
from agylib.stats_totals import RECENT_DAYS
from tests.stats_report_fixture import (
    TODAY,
    bucket_at,
    days_ago,
    entry_of,
    ledger_of,
    row,
)
from tests.stats_view_fixture import ALPHA, ALPHA_PRICE, alpha_ledger, block, busy_ledger, view


class HeaderTest(unittest.TestCase):
    def test_it_names_the_period_and_the_days_it_covers(self) -> None:
        for period, head in (
            (Period.WEEK, "近 7 天（12-12 至 12-18）"),
            (Period.MONTH, "近 30 天（11-19 至 12-18）"),
            (Period.TODAY, "今天"),
            (Period.ALL, "全部时间"),
        ):
            with self.subTest(period):
                first = view(busy_ledger(), Query(period=period)).split("\n")[0]
                self.assertEqual(first, f"agy管家 · 用量统计 · {head}")

    def test_the_filters_are_named(self) -> None:
        text = view(busy_ledger(), Query(model="neon", source=Source.CLI))
        self.assertIn("筛选：模型含「neon」、只看命令行", text)
        self.assertNotIn("筛选", view(busy_ledger()))

    def test_a_database_not_read_to_the_end_is_warned_about_right_under_the_title(self) -> None:
        lines = view(busy_ledger(), pending=3).split("\n")
        self.assertEqual(
            lines[1], "还有 3 个对话没有读完，下面的数字还不完整；过一会儿再看会更完整"
        )
        self.assertNotIn("没有读完", view(busy_ledger()))


class NothingToShowTest(unittest.TestCase):
    def test_with_no_conversations_it_says_there_is_nothing_yet(self) -> None:
        text = view(Ledger())
        self.assertIn("还没有找到 agy 的用量记录", text)
        self.assertNotIn("按模型", text)

    def test_when_every_conversation_is_in_a_form_not_understood_it_says_so_and_asks_for_an_update(
        self,
    ) -> None:
        ledger = Ledger({"/db/1.db": entry_of(source="cli", stamp="s", readable=False)})
        text = view(ledger)
        self.assertIn("读不懂 agy 保存用量的方式", text)
        self.assertIn("请更新 agy管家", text)

    def test_when_the_filters_leave_nothing_it_blames_the_filters(self) -> None:
        text = view(busy_ledger(), Query(model="no-such-model"))
        self.assertIn("这些筛选条件下没有用量记录", text)

    def test_a_conversation_that_never_made_a_request_is_not_an_unreadable_one(self) -> None:
        ledger = Ledger({"/db/1.db": entry_of(source="cli", stamp="s")})
        self.assertIn("还没有找到 agy 的用量记录", view(ledger))

    def test_when_the_only_records_could_not_be_read_it_says_so(self) -> None:
        ledger = Ledger({"/db/1.db": entry_of(source="cli", stamp="s", damaged=4)})
        text = view(ledger)
        self.assertIn("有 4 条记录读不懂，没有统计在内", text)
        self.assertNotIn("还没有找到 agy 的用量记录", text)

    def test_a_pending_conversation_is_still_mentioned_when_there_is_nothing(self) -> None:
        self.assertIn("还有 2 个对话没有读完", view(Ledger(), pending=2))


class CardsTest(unittest.TestCase):
    def test_the_cards_sum_up_all_time_today_the_month_and_the_year(self) -> None:
        cards = [line.strip() for line in view(busy_ledger()).split("\n\n")[1].split("\n")]
        self.assertEqual(
            cards,
            [
                "累计      1,020 万 tokens · 16 次请求 · 活跃 3 天",
                "今天      1,020 万 · 10 次请求",
                "本月      1,020 万 · 日均 510 万（活跃 2 天）",
                "今年      1,020 万 · 活跃 3 天 · 连续 1 天",
            ],
        )

    def test_the_cards_do_not_change_with_the_period(self) -> None:
        week = view(busy_ledger(), Query(period=Period.WEEK)).split("\n\n")[1]
        everything = view(busy_ledger(), Query(period=Period.ALL)).split("\n\n")[1]
        self.assertEqual(week, everything)


class HeatmapBlockTest(unittest.TestCase):
    def test_the_screen_width_chooses_how_many_weeks_are_shown(self) -> None:
        for columns, title in (
            (120, "近 52 周活跃度"),
            (90, "近 32 周活跃度"),
            (60, "近 20 周活跃度"),
        ):
            with self.subTest(columns):
                self.assertIn(title, view(busy_ledger(), columns=columns))

    def test_a_whole_year_can_be_asked_for_on_a_narrow_screen(self) -> None:
        text = view(busy_ledger(), Query(full_year=True), columns=60)
        self.assertIn("近 52 周活跃度", text)

    def test_the_legend_names_the_busiest_day_and_the_longest_run(self) -> None:
        lines = block(view(busy_ledger()), "近 52 周活跃度")
        self.assertEqual(
            lines[-1].strip(), "少 · ░ ▒ ▓ █ 多   峰值 12-18 · 1,020 万 · 最长连续 1 天"
        )


class PeriodBlockTest(unittest.TestCase):
    def test_it_lists_what_was_sent_what_came_back_and_how_much_the_cache_gave(self) -> None:
        ledger = alpha_ledger(
            row(
                bucket_at(TODAY),
                requests=10,
                input=1_000_000,
                output=200_000,
                cache_read=9_000_000,
                thinking=50_000,
            )
        )
        lines = [line.strip() for line in block(view(ledger), "近 7 天")[1:6]]
        self.assertEqual(
            lines,
            [
                "请求      10 次",
                "输入      100 万",
                "输出      20 万（其中思考 5 万）",
                "缓存读取  900 万（命中率 90%）",
                "合计      1,020 万 tokens",
            ],
        )

    def test_the_wait_for_the_first_text_and_the_speed_are_shown_when_requests_were_timed(
        self,
    ) -> None:
        ledger = alpha_ledger(
            row(
                bucket_at(TODAY),
                requests=10,
                timed=8,
                wait_ms=32_000,
                streamed=4000,
                stream_ms=40_000,
            )
        )
        lines = [line.strip() for line in block(view(ledger), "近 7 天")]
        self.assertIn("首字等待  4.0 秒", lines)
        self.assertIn("输出速度  100 tokens/秒", lines)

    def test_without_any_timing_there_are_no_lines_about_it(self) -> None:
        text = "\n".join(block(view(busy_ledger()), "近 7 天"))
        self.assertNotIn("首字等待", text)
        self.assertNotIn("输出速度", text)

    def test_the_cost_is_an_estimate_with_what_the_cache_saved(self) -> None:
        ledger = alpha_ledger(
            row(bucket_at(TODAY), input=1_000_000, output=200_000, cache_read=9_000_000, thinking=0)
        )
        lines = block(view(ledger, prices=ALPHA_PRICE), "近 7 天")
        self.assertEqual(lines[-1].strip(), "估算费用  $5.90（缓存省下约 $4.50）")

    def test_models_without_a_price_are_not_priced_and_the_report_says_so(self) -> None:
        text = view(busy_ledger())
        self.assertIn("估算费用  这些模型都没有价格，没法估算", text)
        self.assertNotIn("$", text)

    def test_nothing_is_said_about_cost_when_nothing_was_used(self) -> None:
        ledger = alpha_ledger(row(bucket_at(days_ago(40))))
        lines = block(view(ledger, prices=ALPHA_PRICE), "近 7 天")
        self.assertEqual(lines[1].strip(), "这段时间没有用量记录")
        self.assertNotIn("估算费用", "\n".join(lines))

    def test_a_period_may_be_empty_while_the_rest_of_the_history_is_not(self) -> None:
        text = view(busy_ledger(), Query(period=Period.TODAY))
        self.assertIn("  合计      1,020 万 tokens", block(text, "今天"))
        text = view(ledger_of(row(bucket_at(days_ago(5)))), Query(period=Period.TODAY))
        self.assertIn("这段时间没有用量记录", text)
        self.assertIn("累计", text)

    def test_a_small_saving_from_the_cache_is_not_boasted_of(self) -> None:
        ledger = alpha_ledger(
            row(bucket_at(TODAY), input=1_000_000, output=0, cache_read=1, thinking=0)
        )
        lines = block(view(ledger, prices=ALPHA_PRICE), "近 7 天")
        self.assertEqual(lines[-1].strip(), "估算费用  $1.00")


class ModelsBlockTest(unittest.TestCase):
    def test_models_are_listed_by_tokens_with_requests_cache_and_cost(self) -> None:
        lines = block(view(busy_ledger(), prices=ALPHA_PRICE), "按模型")[1:]
        cells = [re.split(r"\s{2,}", line.strip()) for line in lines]
        self.assertEqual(
            cells[0], ["模型", "请求", "Tokens", "缓存命中", "首字", "速度", "估算费用"]
        )
        self.assertEqual(cells[1], ["Alpha Test", "10", "1,020 万", "90%", "—", "—", "$5.90"])
        self.assertEqual(cells[2], ["Beta Test", "4", "400", "0%", "—", "—", "—"])

    def test_a_model_shows_how_long_it_took_to_answer_and_how_fast_it_wrote(self) -> None:
        ledger = alpha_ledger(
            row(
                bucket_at(TODAY),
                requests=10,
                timed=8,
                wait_ms=32_000,
                streamed=4000,
                stream_ms=40_000,
            )
        )
        cells = re.split(r"\s{2,}", block(view(ledger), "按模型")[1:][1].strip())
        self.assertEqual(cells[4:6], ["4.0 秒", "100/秒"])

    def test_every_line_of_the_table_is_as_wide_as_the_others_with_names_in_chinese_too(
        self,
    ) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), input=900),
            row(bucket_at(TODAY), model=2, input=100),
            models={1532: ModelName("中文模型名", "zh"), 2: ALPHA},
        )
        lines = block(view(ledger), "按模型")[1:]
        self.assertEqual(len({display_width(line) for line in lines}), 1)

    def test_the_models_beyond_the_eighth_are_added_up_in_one_line(self) -> None:
        names = {1000 + n: ModelName(f"Model {n}", f"model-{n}") for n in range(11)}
        ledger = ledger_of(
            *(
                row(bucket_at(TODAY), model=1000 + n, input=1_000_000 - 10_000 * n, output=0)
                for n in range(11)
            ),
            models=names,
        )
        prices = Prices({"model-9": Rate(1.0, 1.0, 1.0), "model-10": Rate(1.0, 1.0, 1.0)})
        lines = block(view(ledger, prices=prices), "按模型")[1:]
        self.assertEqual(len(lines), 1 + 8 + 1)
        rest = re.split(r"\s{2,}", lines[-1].strip())
        # Model 8 has no price: only the two that have one are in the cost.
        self.assertEqual(rest, ["其余 3 个模型", "3", "273 万", "0%", "—", "—", "$1.81"])
        self.assertEqual(re.split(r"\s{2,}", lines[1].strip())[0], "Model 0")

    def test_the_rest_without_any_price_has_no_cost_rather_than_a_zero(self) -> None:
        names = {1000 + n: ModelName(f"Model {n}", f"model-{n}") for n in range(10)}
        ledger = ledger_of(
            *(row(bucket_at(TODAY), model=1000 + n, input=1000 - n, thinking=0) for n in range(10)),
            models=names,
        )
        last = block(view(ledger), "按模型")[-1]
        self.assertTrue(last.rstrip().endswith("—"))

    def test_the_split_between_the_command_line_and_the_app_is_shown_when_both_were_used(
        self,
    ) -> None:
        ledger = ledger_of(row(bucket_at(TODAY), input=100_000, output=0, cache_read=0, thinking=0))
        ledger.entries["/db/2.db"] = entry_of(row(bucket_at(TODAY)), source="desktop", stamp="s")
        lines = block(view(ledger), "按模型")
        self.assertEqual(lines[-1].strip(), "来源：命令行 10 万 · 桌面应用 60")
        self.assertNotIn("来源", view(busy_ledger()))


class QuotaEstimateBlockTest(unittest.TestCase):
    def test_calibrated_models_list_weights_raw_estimates_and_the_warning(self) -> None:
        helium = ModelName("Gemini Helium", "gemini-4-helium")
        ledger = ledger_of(
            row(bucket_at(TODAY), model=1532, input=1_000, output=100, cache_read=9_000),
            row(bucket_at(TODAY), model=1559, input=100, output=10, cache_read=0),
            models={1532: ModelName("Gemini 4 Neon", "gemini-4-neon"), 1559: helium},
        )
        lines = block(view(ledger), "额度估算（实验性）")
        self.assertTrue(lines[0].startswith("额度估算（实验性）"))
        rows = [re.split(r"\s{2,}", line.strip()) for line in lines[1:4]]
        self.assertEqual([row[0] for row in rows], ["模型", "Gemini 4 Neon", "Gemini Helium"])
        self.assertEqual([row[1] for row in rows], ["权重", "1.00", "0.49"])
        self.assertIn("内置校准 · 8 组样本（2026-12-27）；非官方估算", "\n".join(lines))
        self.assertIn("月为周", "\n".join(lines))

    def test_without_any_calibrated_model_usage_the_block_is_omitted(self) -> None:
        text = view(busy_ledger())
        self.assertNotIn("额度估算", text)


class AccountsBlockTest(unittest.TestCase):
    def accounts_ledger(self) -> Ledger:
        return ledger_of(
            row(bucket_at(TODAY), requests=3, input=100, output=0, cache_read=0, thinking=0),
            account="alice@example.com",
        )

    def test_accounts_are_listed_with_the_four_windows_and_tokens(self) -> None:
        lines = block(view(self.accounts_ledger()), "按账号")[1:]
        cells = [re.split(r"\s{2,}", line.strip()) for line in lines]
        self.assertEqual(cells[0], ["账号", "近 5 小时", "近 7 天", "近 30 天", "全部"])
        self.assertEqual(cells[1], ["alice", "—", "100", "100", "100"])

    def test_accounts_sharing_a_local_part_are_told_apart_by_their_full_address(self) -> None:
        ledger = Ledger(
            {
                "/db/one.db": entry_of(
                    row(bucket_at(TODAY), input=10), account="alice@one.example"
                ),
                "/db/two.db": entry_of(
                    row(bucket_at(TODAY), input=10), account="alice@two.example"
                ),
            }
        )
        lines = block(view(ledger), "按账号")[1:]
        cells = [re.split(r"\s{2,}", line.strip()) for line in lines]
        self.assertEqual(cells[1][0], "alice@one.example")
        self.assertEqual(cells[2][0], "alice@two.example")

    def test_unattributed_history_is_named_and_explained(self) -> None:
        ledger = ledger_of(row(bucket_at(TODAY)), account="")
        text = view(ledger)
        section = block(text, "按账号")
        self.assertIn("未归因（旧记录）", text)
        self.assertIn("按账号从本版本开始记录", "\n".join(section))
        cells = [re.split(r"\s{2,}", line.strip()) for line in section[1:3]]
        self.assertEqual(cells[1], ["未归因（旧记录）", "—", "60", "60", "60"])


class RecentBlockTest(unittest.TestCase):
    def test_every_one_of_the_last_days_has_a_line_oldest_first(self) -> None:
        lines = block(view(busy_ledger()), "最近")
        self.assertEqual(lines[0], f"最近 {RECENT_DAYS} 天")
        days = [line.split()[0] for line in lines[1:]]
        self.assertEqual(len(days), RECENT_DAYS)
        self.assertEqual((days[0], days[-1]), ("12-05", "12-18"))

    def test_a_day_without_use_is_a_dot_and_the_busiest_day_has_the_longest_bar(self) -> None:
        lines = block(view(busy_ledger()), "最近")[1:]
        by_day = {line.split()[0]: line for line in lines}
        self.assertEqual(by_day["12-17"].split(), ["12-17", "·"])
        self.assertEqual(by_day["12-18"].count("█"), 24)
        self.assertEqual(by_day["12-13"].count("█"), 1)
        self.assertEqual(by_day["12-18"].split()[2:], ["1,020", "万", "10", "次"])

    def test_the_numbers_of_the_days_line_up_in_columns(self) -> None:
        lines = block(view(busy_ledger()), "最近")[1:]
        busy = [line for line in lines if "█" in line]
        self.assertEqual(len(busy), 2)
        self.assertEqual(len({display_width(line) for line in busy}), 1)

    def test_a_day_shows_what_its_priced_requests_cost_and_no_cost_where_nothing_is_priced(
        self,
    ) -> None:
        lines = block(view(busy_ledger(), prices=ALPHA_PRICE), "最近")[1:]
        by_day = {line.split()[0]: line.split() for line in lines}
        self.assertEqual(by_day["12-18"][-1], "$5.90")
        # The day of the model without a price has nothing to show.
        self.assertEqual(by_day["12-13"][-1], "次")

    def test_a_day_with_a_little_use_still_has_a_bar(self) -> None:
        ledger = ledger_of(
            row(bucket_at(TODAY), input=10_000_000_000), row(bucket_at(days_ago(1)), input=1)
        )
        by_day = {line.split()[0]: line for line in block(view(ledger), "最近")[1:]}
        self.assertEqual(by_day["12-17"].count("█"), 1)
