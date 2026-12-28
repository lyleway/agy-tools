"""Cross-family failover when the current model family has no usable quota."""

from __future__ import annotations

import unittest

from agylib.catalog import Model, ModelCatalog
from agylib.rotation_groups import RotationGroups
from agylib.selection import Choice, Shortfall
from tests.scenario import RESUME, Scenario, quota_event, third_party_event
from tests.support import ACCOUNTS

A, B, C = ACCOUNTS
NEON = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")
FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")
NEON_XHIGH = Model("gemini-4-neon-xhigh", "Gemini 4 Neon (XHigh)")
SONNET = Model("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")
OPUS = Model("claude-opus-5-5-high", "Claude Opus 5.5 (High)")


def catalog_of(**lists: list[Model]) -> ModelCatalog:
    catalog = ModelCatalog()
    for name, models in lists.items():
        catalog.record(f"{name}@x.com", models, 0.0)
    return catalog


def on(model: Model, after: float = 0.1) -> dict[str, object]:
    return quota_event(after, model_name=model.id)


class CrossFamilyFailoverTest(unittest.TestCase):
    def test_no_same_family_candidate_falls_back_to_the_other_family_default_model(self) -> None:
        catalog = catalog_of(a=[NEON], b=[SONNET], c=[SONNET])
        s = Scenario(
            self,
            [{"events": [on(NEON)]}, {"exit_after": 0.2}],
            [Choice(C, 80)],
            anchor=A,
            catalog=lambda: catalog,
        )
        s.run(["--model", NEON.id])
        self.assertEqual(s.pick_calls, [("", "claude")])
        self.assertEqual(s.pick_pools, [[B, C]])
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, C))
        self.assertEqual(second["argv"], ["--model", SONNET.id, *RESUME])
        status = s.status()
        self.assertEqual(
            (status["state"], status["account"], status["model"]), ("running", C, SONNET.id)
        )
        self.assertEqual(s.supervisor._tracker.model_id, SONNET.id)
        self.assertIn("改用 Claude Sonnet 5.5 (High)", s.journal())

    def test_the_other_family_uses_a_listed_same_family_fallback_model(self) -> None:
        catalog = catalog_of(a=[NEON], b=[OPUS], c=[])
        s = Scenario(
            self,
            [{"events": [on(NEON)]}, {"exit_after": 0.2}],
            [Choice(B, 60)],
            catalog=lambda: catalog,
        )
        s.run()
        self.assertEqual(s.pick_pools, [[B]])
        self.assertEqual(s.launches()[1]["argv"], ["--model", OPUS.id, *RESUME])
        self.assertEqual(s.launches()[1]["slot"], B)

    def test_the_current_account_is_a_candidate_for_the_other_family(self) -> None:
        catalog = catalog_of(a=[NEON, SONNET], b=[FLASH], c=[FLASH])
        s = Scenario(
            self,
            [{"events": [on(NEON)]}, {"exit_after": 0.2}],
            [Choice(A, 75)],
            anchor=A,
            catalog=lambda: catalog,
        )
        s.run()
        self.assertEqual(s.pick_pools, [[A]])
        self.assertEqual(s.pick_calls, [("", "claude")])
        first, second = s.launches()
        self.assertEqual((first["slot"], second["slot"]), (A, A))
        self.assertEqual(second["argv"], ["--model", SONNET.id, *RESUME])
        status = s.status()
        self.assertEqual((status["account"], status["model"]), (A, SONNET.id))
        self.assertEqual(s.supervisor._tracker.model_id, SONNET.id)

    def test_same_family_shortfall_tries_the_other_family(self) -> None:
        catalog = catalog_of(a=[NEON], b=[NEON, SONNET], c=[SONNET])
        s = Scenario(
            self,
            [{"events": [on(NEON)]}, {"exit_after": 0.2}],
            [Shortfall("b: 0%"), Choice(B, 70)],
            catalog=lambda: catalog,
        )
        s.run()
        self.assertEqual(s.pick_calls, [(A, "gemini"), ("", "claude")])
        self.assertEqual(s.pick_pools, [[B], [B, C]])
        self.assertEqual(s.launches()[1]["argv"], ["--model", SONNET.id, *RESUME])

    def test_a_low_other_family_remainder_is_not_switched_to(self) -> None:
        catalog = catalog_of(a=[NEON], b=[SONNET], c=[SONNET])
        s = Scenario(
            self,
            [{"events": [on(NEON)], "exit_after": 0.5, "exit_code": 4}],
            [Choice(C, 10)],
            anchor=A,
            catalog=lambda: catalog,
        )
        code, _ = s.run()
        self.assertEqual((code, len(s.launches())), (4, 1))
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("exhausted", A))
        self.assertIn("额度均不足", str(status["message"]))
        self.assertIn("后自动重试", str(status["message"]))
        self.assertIn("c@x.com: 10%", s.journal())

    def test_a_third_party_limit_falls_back_to_gemini_with_the_mapped_model(self) -> None:
        catalog = catalog_of(a=[OPUS], b=[NEON_XHIGH], c=[NEON_XHIGH])
        s = Scenario(
            self,
            [{"events": [third_party_event()]}, {"exit_after": 0.2}],
            [Choice(C, 80)],
            anchor=A,
            catalog=lambda: catalog,
        )
        s.run()
        self.assertEqual(s.pick_calls, [("", "gemini")])
        second = s.launches()[1]
        self.assertEqual((second["slot"], second["argv"]), (C, ["--model", NEON_XHIGH.id, *RESUME]))
        self.assertIn("Claude / GPT 额度已用尽", s.journal())

    def test_an_account_alone_in_its_group_never_falls_back_to_another_family(self) -> None:
        catalog = catalog_of(a=[NEON, SONNET])
        groups = RotationGroups({"Free": (A,)})
        s = Scenario(
            self,
            [{"events": [on(NEON)], "exit_after": 0.4}],
            [],
            anchor=A,
            catalog=lambda: catalog,
            groups=lambda: groups,
        )
        s.run()
        self.assertEqual((s.pick_calls, len(s.launches())), ([], 1))
        status = s.status()
        self.assertEqual((status["state"], status["account"]), ("exhausted", A))
        self.assertIn("分组「Free」里没有其它账号", str(status["message"]))
        self.assertNotIn("后自动重试", str(status["message"]))


if __name__ == "__main__":
    unittest.main()
