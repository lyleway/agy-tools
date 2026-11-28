"""The identity Cloud Code is introduced to, and what Cloud Code does to a caller without one."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from agylib import cloud_identity
from agylib.cloud_probe import HttpResponse, probe_account
from tests.support import make_token

_PRODUCT_TOKEN = r"^antigravity/cli/\d+(?:\.\d+)+ \(aidev_client; "
_ASKED = ["agy", "--version"]


def _answer(stdout: str, code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(_ASKED, code, stdout, "")


class UserAgentTest(unittest.TestCase):
    def setUp(self) -> None:
        cloud_identity.user_agent.cache_clear()
        self.addCleanup(cloud_identity.user_agent.cache_clear)

    def test_carries_the_version_the_installed_agy_reports(self) -> None:
        with mock.patch.object(subprocess, "run", return_value=_answer("1.7.3\n")):
            agent = cloud_identity.user_agent()
        self.assertRegex(
            agent,
            r"^antigravity/cli/1\.7\.3 \(aidev_client; os_type=(?:darwin|windows); "
            r"arch=(?:arm64|amd64); auth_method=consumer\)$",
        )

    def test_finds_the_version_inside_a_longer_answer(self) -> None:
        with mock.patch.object(subprocess, "run", return_value=_answer("agy version 2.0.1 (b9)\n")):
            self.assertIn("antigravity/cli/2.0.1 (", cloud_identity.user_agent())

    def test_falls_back_when_agy_cannot_be_asked(self) -> None:
        failures = (FileNotFoundError(), PermissionError(), subprocess.TimeoutExpired("agy", 5))
        for failure in failures:
            cloud_identity.user_agent.cache_clear()
            with (
                self.subTest(failure=type(failure).__name__),
                mock.patch.object(subprocess, "run", side_effect=failure),
            ):
                fallback = f"antigravity/cli/{cloud_identity._FALLBACK_VERSION} ("
                self.assertIn(fallback, cloud_identity.user_agent())

    def test_falls_back_when_agy_answers_without_a_usable_version(self) -> None:
        answers = (_answer("no version here\n"), _answer(""), _answer("7\n"), _answer("1.7.3", 1))
        for answer in answers:
            cloud_identity.user_agent.cache_clear()
            with (
                self.subTest(answer=answer),
                mock.patch.object(subprocess, "run", return_value=answer),
            ):
                fallback = f"antigravity/cli/{cloud_identity._FALLBACK_VERSION} ("
                self.assertIn(fallback, cloud_identity.user_agent())

    def test_asks_agy_once_per_process(self) -> None:
        with mock.patch.object(subprocess, "run", return_value=_answer("1.7.3")) as run:
            first, second = cloud_identity.user_agent(), cloud_identity.user_agent()
        self.assertEqual(first, second)
        run.assert_called_once()

    def test_asks_with_a_bounded_wait_and_no_input(self) -> None:
        with mock.patch.object(subprocess, "run", return_value=_answer("1.7.3")) as run:
            cloud_identity.user_agent()
        self.assertIsNotNone(run.call_args)
        self.assertEqual(run.call_args.args[0][-1], "--version")
        self.assertEqual(run.call_args.kwargs["timeout"], cloud_identity._VERSION_TIMEOUT_SECONDS)
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_names_the_host_the_way_agys_go_runtime_does(self) -> None:
        hosts = (
            ("arm64", "darwin", "os_type=darwin; arch=arm64;"),
            ("x86_64", "darwin", "os_type=darwin; arch=amd64;"),
            ("AMD64", "win32", "os_type=windows; arch=amd64;"),
            ("aarch64", "win32", "os_type=windows; arch=arm64;"),
        )
        for machine, host_platform, expected in hosts:
            cloud_identity.user_agent.cache_clear()
            with (
                self.subTest(machine=machine, host_platform=host_platform),
                mock.patch.object(platform, "machine", return_value=machine),
                mock.patch.object(sys, "platform", host_platform),
                mock.patch.object(subprocess, "run", return_value=_answer("1.7.3")),
            ):
                self.assertIn(expected, cloud_identity.user_agent())

    def test_asks_a_real_executable_for_its_version(self) -> None:
        # The one test that really spawns a process, to prove the command line and environment
        # work on every platform; the interpreter stands in for agy because it answers `--version`.
        with mock.patch.object(cloud_identity, "AGY_BIN", Path(sys.executable)):
            agent = cloud_identity.user_agent()
        python_version = f"{sys.version_info.major}.{sys.version_info.minor}."
        self.assertTrue(agent.startswith(f"antigravity/cli/{python_version}"), agent)


_LOAD_OK = {
    "paidTier": {"id": "free-tier", "name": "Antigravity Starter Quota"},
    "cloudaicompanionProject": "proj-1",
}
_QUOTA = {
    "groups": [
        {
            "displayName": "Gemini Models",
            "buckets": [{"window": "weekly", "remainingFraction": 0.5, "resetTime": "t"}],
        }
    ]
}
_MODELS = {"defaultAgentModelId": "m1", "models": {"m1": {"displayName": "Model 1"}}}
_REFUSED_CLIENT = {
    "allowedTiers": [{"id": "standard-tier"}],
    "ineligibleTiers": [
        {
            "reasonCode": "UNSUPPORTED_CLIENT",
            "reasonMessage": "This client is no longer supported for Gemini Code Assist.",
            "tierId": "free-tier",
        }
    ],
}
_NO_LICENSE = {
    "error": {"code": 403, "message": "You do not have a valid license of this product."}
}
_ANSWERS: dict[str, Mapping[str, object]] = {
    "loadCodeAssist": _LOAD_OK,
    "retrieveUserQuotaSummary": _QUOTA,
    "fetchUserInfo": {"regionCode": "SG"},
    "fetchAvailableModels": _MODELS,
}


def _json(status: int, payload: Mapping[str, object]) -> HttpResponse:
    return HttpResponse(status, json.dumps(payload).encode("utf-8"))


class FakeCloudCode:
    """Answers the way Cloud Code was measured to: only the Antigravity CLI is served.

    A caller that does not introduce itself as that gets `UNSUPPORTED_CLIENT` from
    `loadCodeAssist` and a 403 from everything else, whatever account it signs in as.
    """

    def __init__(self) -> None:
        self.requests: list[tuple[str, Mapping[str, str], dict[str, object]]] = []

    def __call__(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        _ = timeout
        method = url.rsplit(":", 1)[-1]
        self.requests.append((method, dict(headers), json.loads(body)))
        if headers.get("User-Agent", "").startswith("antigravity/cli/"):
            return _json(200, _ANSWERS[method])
        if method == "loadCodeAssist":
            return _json(200, _REFUSED_CLIENT)
        return _json(403, _NO_LICENSE)


def _fresh_login() -> str:
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return make_token("gate@x.com", access="fresh-at", expiry=expiry)


class CloudCodeGateTest(unittest.TestCase):
    def test_every_request_introduces_itself_as_the_antigravity_cli(self) -> None:
        cloud = FakeCloudCode()
        result = probe_account(
            _fresh_login(), need_models=True, endpoint="https://cloud.test", http_post=cloud
        )

        self.assertEqual(result.quota.status, "ok")
        self.assertEqual({method for method, _, _ in cloud.requests}, set(_ANSWERS))
        for method, headers, _ in cloud.requests:
            with self.subTest(method=method):
                self.assertRegex(headers["User-Agent"], _PRODUCT_TOKEN)

    def test_asks_for_the_metadata_agy_sends_and_the_reason_for_any_refusal(self) -> None:
        cloud = FakeCloudCode()
        probe_account(_fresh_login(), endpoint="https://cloud.test", http_post=cloud)

        load = next(body for method, _, body in cloud.requests if method == "loadCodeAssist")
        self.assertEqual(
            load, {"metadata": {"ideType": "ANTIGRAVITY"}, "mode": "FULL_ELIGIBILITY_CHECK"}
        )

    def test_a_caller_cloud_code_refuses_is_an_error_never_a_refused_account(self) -> None:
        cloud = FakeCloudCode()
        with mock.patch.object(cloud_identity, "user_agent", return_value="Python-urllib/3.12"):
            result = probe_account(_fresh_login(), endpoint="https://cloud.test", http_post=cloud)

        self.assertEqual(result.quota.status, "error")
        self.assertIn("UNSUPPORTED_CLIENT", result.quota.message)
        self.assertTrue(result.quota.failed)
        self.assertFalse(result.quota.refused)

    def test_a_403_after_a_served_first_call_is_an_error_too(self) -> None:
        def refuses_all_but_the_first(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            _ = (headers, body, timeout)
            if url.endswith(":loadCodeAssist"):
                return _json(200, _LOAD_OK)
            return _json(403, _NO_LICENSE)

        result = probe_account(
            _fresh_login(), endpoint="https://cloud.test", http_post=refuses_all_but_the_first
        )

        self.assertEqual(result.quota.status, "error")
        self.assertIn("valid license", result.quota.message)


if __name__ == "__main__":
    unittest.main()
