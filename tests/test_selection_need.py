from __future__ import annotations

import unittest

from agylib.catalog import Model, ModelCatalog
from agylib.selection import Need, family_of, need_of


class FamilyTest(unittest.TestCase):
    def test_models(self) -> None:
        self.assertEqual(family_of("gemini-3.8-flash-high"), "gemini")
        self.assertEqual(family_of("Gemini-Pro"), "gemini")
        self.assertEqual(family_of("claude-sonnet-4"), "claude")
        self.assertEqual(family_of("gpt-oss-120b"), "claude")
        self.assertIsNone(family_of("mystery"))
        self.assertIsNone(family_of(""))


NEON = Model("gemini-4-neon-high", "Gemini 4 Neon (High)")
FLASH = Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)")


def catalog_of(**lists: list[Model]) -> ModelCatalog:
    """A catalog in which the account named `a`, `b`, ... lists the given models."""
    catalog = ModelCatalog()
    for name, models in lists.items():
        catalog.record(f"{name}@x.com", models, 0.0)
    return catalog


class NeedTest(unittest.TestCase):
    catalog = catalog_of(a=[NEON, FLASH], b=[FLASH], c=[NEON, FLASH])

    def test_the_model_is_held_when_the_account_it_ran_on_lists_it(self) -> None:
        need = need_of(NEON.id, self.catalog, ["a@x.com"])
        self.assertEqual(need, Need("gemini", NEON))
        self.assertEqual((need.model_id, need.label), (NEON.id, NEON.name))

    def test_the_model_is_not_held_when_that_account_does_not_list_it(self) -> None:
        # agy may name a model differently from `agy models`; such a session switches as ever.
        for listed_on in (["b@x.com"], ["nobody@x.com"], []):
            need = need_of(NEON.id, self.catalog, listed_on)
            self.assertEqual((need.model, need.model_id, need.family), (None, None, "gemini"))
        self.assertEqual(need_of("", self.catalog, ["a@x.com"]), Need(None))

    def test_the_family_follows_the_model_name(self) -> None:
        self.assertEqual(need_of("claude-sonnet-4-6", ModelCatalog(), []).family, "claude")

    def test_only_accounts_that_list_a_held_model_are_capable(self) -> None:
        need = Need("gemini", NEON)
        everyone = ["a@x.com", "b@x.com", "c@x.com", "d@x.com"]
        self.assertEqual(need.capable(everyone, self.catalog), ["a@x.com", "c@x.com"])
        self.assertEqual(need.capable(everyone, self.catalog, exclude="a@x.com"), ["c@x.com"])

    def test_everyone_but_the_excluded_is_capable_when_no_model_is_held(self) -> None:
        everyone = ["a@x.com", "b@x.com", "d@x.com"]
        self.assertEqual(Need("gemini").capable(everyone, self.catalog, "a@x.com"), everyone[1:])

    def test_a_shortage_of_models_is_told_apart_from_a_shortage_of_quota(self) -> None:
        held = Need("gemini", NEON)
        self.assertEqual(held.shortage([]), "没有其它账号支持 Gemini 4 Neon (High)，保持当前会话")
        self.assertEqual(held.shortage(["c@x.com"]), "其余账号额度均不足，保持当前会话")
        self.assertEqual(Need("gemini").shortage([]), "其余账号额度均不足，保持当前会话")
