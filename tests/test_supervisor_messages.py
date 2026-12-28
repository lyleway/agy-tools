"""What the supervisor tells the user when an account runs out of quota."""

from __future__ import annotations

import unittest

from agylib.events import StopEvent
from agylib.selection import Choice
from agylib.supervisor_messages import (
    expiring_switched,
    pinned_exhausted,
    recovered_after_wait,
    short,
    stuck_words,
    switched,
    switching,
    third_party_exhausted,
    waiting_words,
)
from tests.scenario import QUOTA, THIRD_PARTY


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

    def test_a_switch_for_a_third_party_limit_names_that_limit(self) -> None:
        told = switched("a@x.com", Choice("b@x.com", 90), _event(THIRD_PARTY))
        self.assertEqual(
            told,
            "a Claude / GPT 额度已用尽（约 4 小时 59 分钟后恢复），"
            "切换到 b（剩余 90%），续接会话 conv-000",
        )

    def test_switching_names_the_limit_that_ran_out(self) -> None:
        self.assertEqual(
            switching(_event("Resets in 33m32s.")), "额度已用尽，正在寻找额度充足的账号…"
        )
        self.assertEqual(
            switching(_event(THIRD_PARTY)), "Claude / GPT 额度已用尽，正在寻找额度充足的账号…"
        )

    def test_a_third_party_limit_says_what_ran_out_when_it_returns_and_what_to_do(self) -> None:
        self.assertEqual(
            third_party_exhausted(_event(THIRD_PARTY)),
            "Claude / GPT 额度已用尽（约 4 小时 59 分钟后恢复），可输入 /model 改用 Gemini 继续",
        )

    def test_a_pinned_session_is_told_a_third_party_limit_in_its_own_words(self) -> None:
        self.assertEqual(
            pinned_exhausted(_event(THIRD_PARTY)), third_party_exhausted(_event(THIRD_PARTY))
        )

    def test_an_account_is_spoken_of_without_its_domain(self) -> None:
        self.assertEqual(
            (short("jinxiayang2025@gmail.com"), short("")), ("jinxiayang2025", "未知账号")
        )

    def test_an_expiring_weekly_switch_says_when_and_that_it_continues(self) -> None:
        told = expiring_switched("a@x.com", Choice("qyayun2023@gmail.com", 50), "conv-0001", 2159)
        self.assertEqual(
            told,
            "qyayun2023 周额度约 35 分钟后重置，从 a 主动切换过去（剩余 50%），"
            "续接会话 conv-000 并继续",
        )
        self.assertIn(
            "即将重置",
            expiring_switched("a@x.com", Choice("b@x.com", 90), "conv-0001", None),
        )

    def test_cross_family_moves_name_the_new_model(self) -> None:
        told = switched(
            "a@x.com",
            Choice("b@x.com", 80),
            _event("Resets in 33m32s."),
            model_label="Claude Sonnet 5.5 (High)",
        )
        self.assertEqual(
            told,
            "a 额度已用尽（约 33 分钟后恢复），切换到 b"
            "（剩余 80%，改用 Claude Sonnet 5.5 (High)），续接会话 conv-000",
        )
        self.assertEqual(
            expiring_switched(
                "a@x.com",
                Choice("b@x.com", 60),
                "conv-0001",
                3600,
                model_label="Claude Sonnet 5.5 (High)",
            ),
            "b 周额度约 1 小时后重置，从 a 主动切换过去"
            "（剩余 60%，改用 Claude Sonnet 5.5 (High)），续接会话 conv-000 并继续",
        )

    def test_waiting_and_recovery_wording(self) -> None:
        self.assertEqual(
            waiting_words("额度均不足", 125),
            "额度均不足（约 2 分钟后自动重试）",
        )
        self.assertEqual(
            recovered_after_wait("a@x.com", Choice("b@x.com", 80), "conv-0001"),
            "等待的额度窗口已恢复，从 a 切换到 b（剩余 80%），续接会话 conv-000 并继续",
        )
        self.assertEqual(
            recovered_after_wait("a@x.com", Choice("a@x.com", 80), "conv-0001"),
            "等待的额度窗口已恢复，在 a（剩余 80%）续接会话 conv-000 并继续",
        )


class StuckWordsTest(unittest.TestCase):
    def test_an_account_limit_keeps_its_reason_as_the_words(self) -> None:
        self.assertEqual(
            stuck_words(_event(QUOTA), "分组「G」里其余账号额度均不足", "详情"),
            ("分组「G」里其余账号额度均不足", "详情"),
        )

    def test_a_third_party_limit_is_worded_as_itself_and_the_reason_moves_to_the_journal(
        self,
    ) -> None:
        words = third_party_exhausted(_event(THIRD_PARTY))
        self.assertEqual(
            stuck_words(_event(THIRD_PARTY), "分组「G」里其余账号额度均不足", "详情"),
            (words, "分组「G」里其余账号额度均不足; 详情; " + THIRD_PARTY[:160]),
        )

    def test_a_pinned_third_party_limit_has_no_reason_beside_its_words(self) -> None:
        words = pinned_exhausted(_event(THIRD_PARTY))
        self.assertEqual(stuck_words(_event(THIRD_PARTY), words, ""), (words, THIRD_PARTY[:160]))


if __name__ == "__main__":
    unittest.main()
