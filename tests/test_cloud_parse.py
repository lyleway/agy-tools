"""Cloud Code `v1internal` response parsers: quota summaries, refusals, model lists, HTTP errors."""

from __future__ import annotations

import json
import unittest

from agylib.catalog import Model
from agylib.cloud_parse import (
    error_quota_from_http,
    fallback_quota_from_models,
    parse_available_models_response,
    parse_ineligible,
    parse_quota_summary,
)

_BUCKET_W = {
    "window": "weekly",
    "remainingFraction": 0.728,
    "resetTime": "2026-11-25T07:03:14Z",
}

_VERIFY_URL = "https://accounts.google.com/v3/signin/continue?plt=abc&authuser"


def _verification_required(url: object) -> bytes:
    """The 403 body Google answers with while an account still has to verify itself."""
    error = {
        "code": 403,
        "message": "Verify your account to continue.",
        "status": "PERMISSION_DENIED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "VALIDATION_REQUIRED",
                "metadata": {"validation_url": url},
            },
            {
                "@type": "type.googleapis.com/google.rpc.Help",
                "links": [{"description": "Verify your account", "url": url}],
            },
        ],
    }
    return json.dumps({"error": error}).encode("utf-8")


class CloudParseTest(unittest.TestCase):
    def test_parses_summary_buckets_including_zero_percent_depleted_bucket(self) -> None:
        payload = {
            "groups": [
                {
                    "displayName": "Gemini Models",
                    "description": "Models within this group: Gemini 4 Neon, Gemini 3.8 Flash",
                    "buckets": [
                        _BUCKET_W,
                        {"window": "5h", "resetTime": "2026-11-20T16:16:02Z"},
                    ],
                },
                {
                    "displayName": "Claude and GPT models",
                    "description": "Models within this group: Claude Sonnet 4.6",
                    "buckets": [
                        {
                            "bucketId": "3p-weekly",
                            "window": "WEEKLY",
                            "remainingFraction": 1,
                            "resetTime": "t1",
                        },
                        {
                            "bucketId": "3p-5h",
                            "displayName": "Five Hour Limit",
                            "remainingFraction": 0.4,
                            "resetTime": "t2",
                        },
                    ],
                },
                {
                    "displayName": "Gemini 4 Argon",
                    "buckets": [{"window": "weekly", "remainingFraction": 0.1, "resetTime": "t3"}],
                },
            ]
        }
        quota = parse_quota_summary(
            payload, tier_id="g1-pro-tier", tier_name="Google AI Pro", region_code="US"
        )
        assert quota is not None
        self.assertEqual(quota.status, "ok")
        self.assertEqual(quota.buckets["gw"].pct, 73)
        self.assertEqual(quota.buckets["g5"].pct, 0)
        self.assertEqual(quota.buckets["cw"].pct, 100)
        self.assertEqual(quota.buckets["c5"].pct, 40)
        self.assertEqual(quota.tier_id, "g1-pro-tier")
        self.assertEqual(quota.tier_name, "Google AI Pro")
        self.assertEqual(quota.region_code, "US")
        self.assertEqual(quota.members["gemini"], ("Gemini 4 Neon", "Gemini 3.8 Flash"))

    def test_parses_ineligible_and_location_refusals(self) -> None:
        loc = {"ineligibleTiers": [{"reasonCode": "UNSUPPORTED_LOCATION"}]}
        self.assertEqual(parse_ineligible(loc).status, "unsupported_region")  # type: ignore[union-attr]

        verify = {
            "ineligibleTiers": [
                {
                    "reasonCode": "VALIDATION_REQUIRED",
                    "validationUrl": "https://accounts.google.com/v3/signin/continue?plt=abc",
                }
            ]
        }
        quota = parse_ineligible(verify)
        assert quota is not None
        self.assertEqual(
            (quota.status, quota.message),
            ("ineligible", "https://accounts.google.com/v3/signin/continue?plt=abc"),
        )

    def test_a_refused_client_is_an_error_that_blames_nobody(self) -> None:
        refused_client = {
            "reasonCode": "UNSUPPORTED_CLIENT",
            "reasonMessage": "This client is no longer supported.",
            "tierId": "free-tier",
        }
        quota = parse_ineligible({"ineligibleTiers": [refused_client]})
        assert quota is not None
        self.assertEqual(quota.status, "error")
        self.assertEqual(quota.message, "UNSUPPORTED_CLIENT: This client is no longer supported.")
        self.assertTrue(quota.failed)
        self.assertFalse(quota.refused)

        bare = parse_ineligible({"ineligibleTiers": [{"reasonCode": "UNSUPPORTED_CLIENT"}]})
        assert bare is not None
        self.assertEqual((bare.status, bare.message), ("error", "UNSUPPORTED_CLIENT"))

    def test_a_refused_client_outranks_the_other_reasons_wherever_it_is_listed(self) -> None:
        # Google never judged the account, so no other tier's verdict can be trusted either.
        verify = {"reasonCode": "VALIDATION_REQUIRED", "validationUrl": "https://example.test/v"}
        location = {"reasonCode": "UNSUPPORTED_LOCATION"}
        refused_client = {"reasonCode": "UNSUPPORTED_CLIENT"}
        for tiers in (
            [verify, refused_client],
            [location, refused_client],
            ["noise", refused_client],
            [refused_client, verify],
        ):
            with self.subTest(tiers=tiers):
                quota = parse_ineligible({"ineligibleTiers": tiers})
                assert quota is not None
                self.assertEqual(quota.status, "error")

    def test_parses_available_models_preserving_agent_sort_and_skipping_internal(self) -> None:
        payload = {
            "defaultAgentModelId": "gemini-4-neon-high",
            "deprecatedModelIds": {"old-dep": {"newModelId": "gemini-4-neon-high"}},
            "agentModelSorts": [
                {
                    "displayName": "Recommended",
                    "groups": [
                        {
                            "modelIds": [
                                "gemini-4-neon-high",
                                "claude-sonnet-4-6",
                                "old-dep",
                                "secret-internal",
                            ]
                        },
                    ],
                }
            ],
            "models": {
                "gemini-4-neon-high": {"displayName": "Gemini 4 Neon (High)", "tagTitle": "New"},
                "claude-sonnet-4-6": {"displayName": "Claude Sonnet 4.6 (Thinking)"},
                "old-dep": {"displayName": "Old"},
                "secret-internal": {"displayName": "Internal", "isInternal": True},
                "disabled-one": {"displayName": "Disabled", "disabled": True},
            },
        }
        models, default_model = parse_available_models_response(payload)
        self.assertEqual(default_model, "gemini-4-neon-high")
        self.assertEqual(
            models,
            (
                Model("gemini-4-neon-high", "Gemini 4 Neon (High)", "New"),
                Model("claude-sonnet-4-6", "Claude Sonnet 4.6 (Thinking)"),
            ),
        )

    def test_fallback_quota_and_http_error_classification(self) -> None:
        fallback = fallback_quota_from_models(
            {
                "models": {
                    "gemini-3.8-flash-high": {
                        "displayName": "Gemini 3.8 Flash",
                        "quotaInfo": {"remainingFraction": 0.55, "resetTime": "t1"},
                    },
                    "claude-sonnet-4-6": {
                        "displayName": "Claude Sonnet 4.6",
                        "quotaInfo": {"remainingFraction": 0.9, "resetTime": "t2"},
                    },
                }
            },
            tier_id="standard",
            tier_name="Free",
            region_code="JP",
        )
        assert fallback is not None
        self.assertEqual((fallback.buckets["gw"].pct, fallback.buckets["c5"].pct), (55, 90))
        self.assertEqual(error_quota_from_http(401, b"bad token").status, "auth_failed")
        self.assertEqual(
            error_quota_from_http(403, b"not available in this location").status,
            "unsupported_region",
        )
        self.assertEqual(error_quota_from_http(503, b"unavailable").status, "error")

    def test_a_403_that_asks_for_verification_keeps_the_link_google_sent(self) -> None:
        quota = error_quota_from_http(403, _verification_required(_VERIFY_URL))
        self.assertEqual((quota.status, quota.message), ("ineligible", _VERIFY_URL))

    def test_a_verification_403_without_a_usable_link_stays_ineligible_without_one(self) -> None:
        plain = json.dumps({"error": {"code": 403, "message": "Verify your account."}}).encode()
        for body in (
            plain,
            b"Verify your account to continue.",
            _verification_required(None),
            _verification_required("javascript:alert(1)"),
        ):
            with self.subTest(body=body):
                quota = error_quota_from_http(403, body)
                self.assertEqual((quota.status, quota.message), ("ineligible", ""))


if __name__ == "__main__":
    unittest.main()
