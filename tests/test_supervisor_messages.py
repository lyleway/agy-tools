"""What the supervisor tells the user when an account runs out of quota."""

from __future__ import annotations

import unittest

from agylib.events import StopEvent
from agylib.selection import Choice
from agylib.supervisor_messages import pinned_exhausted, short, switched, third_party_exhausted
from tests.scenario import THIRD_PARTY


def _event(error: str) -> StopEvent:
    return StopEvent("conv-0001-aaaa", "gemini-3.8-flash-high", "ERROR", error)


class RecoveryTest(unittest.TestCase):
    def test_the_time_left_is_told_in_whole_minutes_as_a_countdown_is_read(self) -> None:
        for left, told in (
            ("4h59m45s", "（约 4 小时 59 分钟后恢复）"),
            ("33m32s", "（约 33 分钟后恢复）"),
            ("2h5m", "（约 2 小时 5 分钟后恢复）"),
            ("2h", "（约 2 小时后恢复）"),
            ("45s", "（约 1 分钟后恢复）"),
        ):
            self.assertEqual(
                pinned_exhausted(_event(f"Resets in {left}.")),
                f"额度已用尽{told}，此会话固定使用该账号，不会自动切换",
                left,
            )

    def test_an_error_that_names_no_time_promises_none(self) -> None:
        self.assertEqual(
            pinned_exhausted(_event("RESOURCE_EXHAUSTED")),
            "额度已用尽，此会话固定使用该账号，不会自动切换",
        )


class MessagesTest(unittest.TestCase):
    def test_a_switch_names_both_accounts_what_is_left_and_the_conversation(self) -> None:
        told = switched("a@x.com", Choice("b@x.com", 90), _event("Resets in 33m32s."))
        self.assertEqual(
            told, "a 额度已用尽（约 33 分钟后恢复），切换到 b（剩余 90%），续接会话 conv-000"
        )

    def test_a_third_party_limit_says_what_ran_out_when_it_returns_and_what_to_do(self) -> None:
        self.assertEqual(
            third_party_exhausted(_event(THIRD_PARTY)),
            "Claude / GPT 额度已用尽（约 4 小时 59 分钟后恢复），可输入 /model 改用 Gemini 继续",
        )

    def test_an_account_is_spoken_of_without_its_domain(self) -> None:
        self.assertEqual(
            (short("jinxiayang2025@gmail.com"), short("")), ("jinxiayang2025", "未知账号")
        )


if __name__ == "__main__":
    unittest.main()
