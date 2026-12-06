"""How agy's probes can end, as the quota and model-list tests see them."""

from __future__ import annotations

from agylib.probe import AgyResult
from tests.support import FIXTURES

REAL_USAGE = (FIXTURES / "usage_real.json").read_text(encoding="utf-8")
GOOD = AgyResult(0, REAL_USAGE, "")
# An account whose plan has one limit only: Gemini's weekly one, with no 5-hour window and no
# Claude/GPT group.
WEEKLY_ONLY = AgyResult(0, (FIXTURES / "usage_weekly_only.json").read_text(encoding="utf-8"), "")
# What `agy models` prints for an account without Gemini 4.
STANDARD_LIST = (FIXTURES / "agy_models_standard.txt").read_text(encoding="utf-8")
MODELS_OK = AgyResult(0, STANDARD_LIST, "")
LOGIN_PROMPT = AgyResult(-1, "", "login failed", "oauth_prompt")
TIMED_OUT = AgyResult(-1, "", "timed out", "timeout")
# What agy prints when Google refuses the account's location; it also says "not eligible".
LOCATION_REFUSAL = AgyResult(
    1,
    "",
    "Eligibility check failed: Your current account is not eligible for Antigravity, "
    "because it is not currently available in your location.",
)
