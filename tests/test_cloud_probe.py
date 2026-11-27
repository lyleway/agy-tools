"""Direct HTTPS probing & Cloud Code v1internal response parsing tests."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from agylib import cloud_oauth, cloud_transport
from agylib.catalog import Model
from agylib.cloud_parse import (
    error_quota_from_http,
    fallback_quota_from_models,
    parse_available_models_response,
    parse_ineligible,
    parse_quota_summary,
)
from agylib.cloud_probe import HttpResponse, default_http_post, probe_account
from agylib.token_slot import decode_login_payload
from tests.support import make_token

_BUCKET_W = {
    "window": "weekly",
    "remainingFraction": 0.728,
    "resetTime": "2026-11-25T07:03:14Z",
}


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
        self.assertEqual((quota.status, quota.message), ("ineligible", "https://accounts.google.com/v3/signin/continue?plt=abc"))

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


class CloudProbeHttpTest(unittest.TestCase):
    def test_round_trip_loopback_http_with_expired_access_token_refresh_and_rotation(self) -> None:
        seen_paths: list[str] = []
        seen_clients: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                seen_paths.append(self.path)
                resp: dict[str, object]
                if self.path == "/token":
                    form_text = body.decode("utf-8")
                    seen_clients.append(form_text)
                    # Force retry onto 2nd client when 1st returns unauthorized_client.
                    if len(seen_clients) == 1:
                        status, resp = 401, {"error": "unauthorized_client"}
                    else:
                        status, resp = 200, {
                            "access_token": "fresh-at-999",
                            "expires_in": 3600,
                            "refresh_token": "rotated-rt-2",
                        }
                else:
                    auth = self.headers.get("Authorization")
                    if auth != "Bearer fresh-at-999":
                        status, resp = 401, {"error": {"message": "expired"}}
                    elif self.path == "/v1internal:loadCodeAssist":
                        status, resp = 200, {
                            "paidTier": {"id": "g1-ultra-tier", "name": "Google AI Ultra"},
                            "cloudaicompanionProject": "proj-123",
                        }
                    elif self.path == "/v1internal:retrieveUserQuotaSummary":
                        status, resp = 200, {
                            "groups": [
                                {
                                    "displayName": "Gemini Models",
                                    "description": "Models within this group: Gemini 4 Neon",
                                    "buckets": [
                                        {
                                            "window": "weekly",
                                            "remainingFraction": 0.85,
                                            "resetTime": "t",
                                        }
                                    ],
                                }
                            ]
                        }
                    elif self.path == "/v1internal:fetchUserInfo":
                        status, resp = 200, {"regionCode": "SG"}
                    elif self.path == "/v1internal:fetchAvailableModels":
                        status, resp = 200, {
                            "defaultAgentModelId": "gemini-4-neon-high",
                            "models": {
                                "gemini-4-neon-high": {"displayName": "Gemini 4 Neon (High)"}
                            },
                        }
                    else:
                        status, resp = 404, {}
                raw = json.dumps(resp).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            raw_login = make_token("alice@x.com", access="stale-at", expiry="2020-01-01T00:00:00Z")
            result = probe_account(
                raw_login,
                need_models=True,
                endpoint=base,
                oauth_url=f"{base}/token",
                oauth_clients=(
                    ("test-client-1", "test-secret-1"),
                    ("test-client-2", "test-secret-2"),
                ),
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(result.quota.status, "ok")
        self.assertEqual(result.quota.tier_name, "Google AI Ultra")
        self.assertEqual(result.quota.region_code, "SG")
        self.assertEqual(result.quota.buckets["gw"].pct, 85)
        self.assertEqual(result.default_model, "gemini-4-neon-high")
        self.assertEqual(result.models, (Model("gemini-4-neon-high", "Gemini 4 Neon (High)"),))
        self.assertEqual(len(seen_clients), 2)
        assert result.updated_login_raw is not None
        updated = decode_login_payload(result.updated_login_raw)
        tok = updated["token"]
        assert isinstance(tok, dict)
        self.assertEqual(tok["access_token"], "fresh-at-999")
        self.assertEqual(tok["refresh_token"], "rotated-rt-2")

    def test_skips_oauth_refresh_when_access_token_is_fresh_and_retries_on_401(self) -> None:
        calls: list[str] = []
        future_exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        raw_login = make_token("bob@x.com", access="cached-at", expiry=future_exp)

        def fake_post(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            _ = (body, timeout)
            calls.append(url)
            if url.endswith("/oauth"):
                return HttpResponse(
                    200, json.dumps({"access_token": "re-at", "expires_in": 3600}).encode()
                )
            if headers.get("Authorization") == "Bearer cached-at":
                return HttpResponse(401, b'{"error": {"message": "expired early"}}')
            if url.endswith(":loadCodeAssist"):
                return HttpResponse(
                    200, json.dumps({"currentTier": {"id": "free", "name": "Free"}}).encode()
                )
            if url.endswith(":retrieveUserQuotaSummary"):
                return HttpResponse(
                    200,
                    json.dumps(
                        {
                            "groups": [
                                {
                                    "displayName": "Gemini Models",
                                    "buckets": [
                                        {
                                            "window": "5h",
                                            "remainingFraction": 0.9,
                                            "resetTime": "r",
                                        }
                                    ],
                                }
                            ]
                        }
                    ).encode(),
                )
            if url.endswith(":fetchUserInfo"):
                return HttpResponse(200, json.dumps({"regionCode": "US"}).encode())
            return HttpResponse(404, b"{}")

        res = probe_account(
            raw_login,
            need_models=False,
            endpoint="https://mock.local",
            oauth_url="https://mock.local/oauth",
            http_post=fake_post,
            oauth_clients=(("test-client-1", "test-secret-1"),),
        )
        self.assertEqual(res.quota.status, "ok")
        self.assertEqual(res.quota.buckets["g5"].pct, 90)
        self.assertEqual(calls.count("https://mock.local/oauth"), 1)
        self.assertIsNotNone(res.updated_login_raw)

    def test_default_http_post_curl_transport_sends_headers_and_body(self) -> None:
        curl_bin = cloud_transport._find_curl()
        if not (shutil.which(curl_bin) or Path(curl_bin).is_file()):
            self.skipTest("system curl not installed")

        captured: dict[str, str] = {}

        class EchoHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                captured["auth"] = str(self.headers.get("Authorization") or "")
                captured["ctype"] = str(self.headers.get("Content-Type") or "")
                captured["body"] = self.rfile.read(length).decode("utf-8")
                out = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, format: str, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), EchoHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/curl"
            with mock.patch.dict(
                os.environ,
                {
                    "ALL_PROXY": "socks5h://127.0.0.1:9",
                    "NO_PROXY": "127.0.0.1",
                    "no_proxy": "127.0.0.1",
                },
            ):
                resp = default_http_post(
                    url,
                    {"Authorization": "Bearer bearer-1", "Content-Type": "application/json"},
                    b'{"ping":"pong"}',
                    5.0,
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual((resp.status, resp.body), (200, b'{"ok":true}'))
        self.assertEqual(
            captured,
            {
                "auth": "Bearer bearer-1",
                "ctype": "application/json",
                "body": '{"ping":"pong"}',
            },
        )

    def test_resolves_oauth_clients_from_env_and_synthetic_binary(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"AGY_OAUTH_CLIENT_ID": "env-id", "AGY_OAUTH_CLIENT_SECRET": "env-sec"},
            clear=False,
        ):
            self.assertEqual(cloud_transport.resolve_oauth_clients(), (("env-id", "env-sec"),))

        fake_id = b"999999999999-testclient01.apps.googleusercontent.com"
        fake_sec = b"GOCSPX-" + (b"a" * 28)
        with tempfile.TemporaryDirectory() as tmp:
            blob = Path(tmp) / "agy.bin"
            # Concatenate adjacent rodata strings right after the secret to verify 28-char bound.
            blob.write_bytes(b"\x00" + fake_id + b"\x00" + fake_sec + b"nextgostring\x00")
            extracted = cloud_transport.extract_oauth_clients_from_binary(
                blob, cache_path=Path(tmp) / "oauth_cache.json"
            )
            self.assertEqual(extracted, ((fake_id.decode("ascii"), fake_sec.decode("ascii")),))

    def test_oauth_disk_cache_hits_and_promotes_working_client(self) -> None:
        id1 = b"111111111111-firstclient.apps.googleusercontent.com"
        id2 = b"222222222222-secondclient.apps.googleusercontent.com"
        sec1 = b"GOCSPX-" + (b"a" * 28)
        sec2 = b"GOCSPX-" + (b"b" * 28)
        with tempfile.TemporaryDirectory() as tmp:
            blob = Path(tmp) / "agy.bin"
            cache_file = Path(tmp) / "oauth_clients.json"
            blob.write_bytes(b"\x00".join((id1, id2, sec1, sec2)))
            first = cloud_oauth.extract_oauth_clients_from_binary(blob, cache_path=cache_file)
            self.assertEqual(len(first), 4)
            self.assertEqual(first[0], (id1.decode(), sec1.decode()))

            cloud_oauth.remember_working_oauth_client(
                id2.decode(), sec2.decode(), blob, cache_path=cache_file
            )
            with mock.patch.object(
                cloud_oauth, "_extract_from_binary", side_effect=AssertionError("rescanned")
            ):
                cached = cloud_oauth.extract_oauth_clients_from_binary(blob, cache_path=cache_file)
            self.assertEqual(cached[0], (id2.decode(), sec2.decode()))

    def test_oauth_invalid_grant_tries_next_distinct_client_and_401_retries_quota_step(
        self,
    ) -> None:
        future_exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        raw_login = make_token("carol@x.com", access="early-at", expiry=future_exp)
        seen_oauth_cids: list[str] = []

        def fake_post(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            _ = timeout
            if url.endswith("/oauth"):
                parsed = body.decode("utf-8")
                seen_oauth_cids.append(parsed)
                if "client_id=cid-1" in parsed:
                    return HttpResponse(400, b'{"error": "invalid_grant"}')
                return HttpResponse(200, b'{"access_token": "re-at-2", "expires_in": 3600}')
            if url.endswith(":loadCodeAssist"):
                return HttpResponse(200, b'{"currentTier": {"id": "pro", "name": "Pro"}}')
            if headers.get("Authorization") != "Bearer re-at-2":
                return HttpResponse(401, b'{"error": {"message": "expired mid-probe"}}')
            if url.endswith(":retrieveUserQuotaSummary"):
                return HttpResponse(
                    200,
                    (
                        b'{"groups":[{"displayName":"Gemini Models","buckets":'
                        b'[{"window":"5h","remainingFraction":0.8,"resetTime":"r"}]}]}'
                    ),
                )
            if url.endswith(":fetchUserInfo"):
                return HttpResponse(200, b'{"regionCode": "SG"}')
            return HttpResponse(404, b"{}")

        res = probe_account(
            raw_login,
            need_models=False,
            endpoint="https://mock.local",
            oauth_url="https://mock.local/oauth",
            http_post=fake_post,
            oauth_clients=(("cid-1", "sec-1"), ("cid-2", "sec-2")),
        )
        self.assertEqual(res.quota.status, "ok")
        self.assertEqual(res.quota.region_code, "SG")
        self.assertEqual(len(seen_oauth_cids), 2)

    def test_curl_post_direct_and_keep_alive_pool_reuse(self) -> None:
        curl_bin = cloud_transport._find_curl()
        if not (shutil.which(curl_bin) or Path(curl_bin).is_file()):
            self.skipTest("system curl not installed")

        client_addrs: set[int] = set()

        class KeepAliveHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                client_addrs.add(self.client_address[1])
                out = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, format: str, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), KeepAliveHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/rpc"
            with mock.patch.dict(os.environ, {"HTTP_PROXY": "", "http_proxy": "", "ALL_PROXY": ""}):
                r1 = default_http_post(url, {"Content-Type": "application/json"}, b"{}", 5.0)
                r2 = default_http_post(url, {"Content-Type": "application/json"}, b"{}", 5.0)
            r3 = cloud_transport._curl_post(url, {"Content-Type": "application/json"}, b"{}", 5.0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual((r1.status, r2.status, r3.status), (200, 200, 200))
        self.assertLessEqual(len(client_addrs), 2)


if __name__ == "__main__":
    unittest.main()
