"""quota_from_result: how the way `agy usage` ended decides an account's status."""

from __future__ import annotations

import unittest

from agylib import account_probe
from agylib.probe import AgyResult
from tests.probe_results import GOOD, LOCATION_REFUSAL, LOGIN_PROMPT, REAL_USAGE, TIMED_OUT

# The same prefix as LOCATION_REFUSAL, but the connection dropped before Google answered, so
# there is no verdict to report.
CONNECTION_DROPPED = AgyResult(
    1,
    "",
    'Eligibility check failed: Post "https://daily-cloudcode-pa.googleapis.com/v1internal:'
    'loadCodeAssist": EOF',
)


class QuotaFromResultTest(unittest.TestCase):
    def test_how_agy_ended_decides_the_status(self) -> None:
        cases: list[tuple[AgyResult, str]] = [
            (GOOD, "ok"),
            (AgyResult(0, "no report here", ""), "parse_err"),
            (LOGIN_PROMPT, "auth_failed"),
            (TIMED_OUT, "timeout"),
            (AgyResult(1, "", "Account is NOT ELIGIBLE"), "ineligible"),
            (AgyResult(1, "", "This account is not eligible for Antigravity."), "ineligible"),
            (LOCATION_REFUSAL, "unsupported_region"),
            (AgyResult(1, "", "Not available in your location"), "unsupported_region"),
            (CONNECTION_DROPPED, "error"),
            (AgyResult(1, "", "proxyconnect tcp: dial tcp: i/o timeout"), "error"),
            (AgyResult(-1, "", "no such file"), "error"),
        ]
        for result, status in cases:
            self.assertEqual(account_probe.quota_from_result(result).status, status, result)

    def test_the_models_sharing_each_limit_are_kept_with_the_quota(self) -> None:
        quota = account_probe.quota_from_result(GOOD)
        self.assertEqual(quota.members["gemini"], ("Gemini 3.8 Flash",))
        self.assertIn("Claude Opus 4.6", quota.members["claude"])

    def test_error_text_is_kept_on_one_line(self) -> None:
        quota = account_probe.quota_from_result(AgyResult(1, "", " first\n\tsecond  third \n"))
        self.assertEqual((quota.status, quota.message), ("error", "first second third"))

    def test_login_prompt_wins_over_a_clean_exit_code(self) -> None:
        # The prompt outcome carries no exit code of its own; it must not be read as success.
        result = AgyResult(0, REAL_USAGE, "", "oauth_prompt")
        self.assertEqual(account_probe.quota_from_result(result).status, "auth_failed")


if __name__ == "__main__":
    unittest.main()
