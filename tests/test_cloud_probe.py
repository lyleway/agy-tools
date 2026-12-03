"""Direct HTTPS probing & Cloud Code v1internal response parsing tests."""

from __future__ import annotations

import json
import os
import shutil
import threading
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from agylib import cloud_transport
from agylib.catalog import Model
from agylib.cloud_probe import HttpResponse, default_http_post, probe_account
from agylib.token_slot import decode_login_payload
from tests.support import make_token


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
                        status, resp = (
                            200,
                            {
                                "access_token": "fresh-at-999",
                                "expires_in": 3600,
                                "refresh_token": "rotated-rt-2",
                            },
                        )
                else:
                    auth = self.headers.get("Authorization")
                    if auth != "Bearer fresh-at-999":
                        status, resp = 401, {"error": {"message": "expired"}}
                    elif self.path == "/v1internal:loadCodeAssist":
                        status, resp = (
                            200,
                            {
                                "paidTier": {"id": "g1-ultra-tier", "name": "Google AI Ultra"},
                                "cloudaicompanionProject": "proj-123",
                            },
                        )
                    elif self.path == "/v1internal:retrieveUserQuotaSummary":
                        status, resp = (
                            200,
                            {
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
                            },
                        )
                    elif self.path == "/v1internal:fetchUserInfo":
                        status, resp = 200, {"regionCode": "SG"}
                    elif self.path == "/v1internal:fetchAvailableModels":
                        status, resp = (
                            200,
                            {
                                "defaultAgentModelId": "gemini-4-neon-high",
                                "models": {
                                    "gemini-4-neon-high": {"displayName": "Gemini 4 Neon (High)"}
                                },
                            },
                        )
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

    def test_an_account_asked_to_verify_keeps_the_link_though_its_tier_is_known(self) -> None:
        # Cloud Code names a tier even for an account it refuses until its owner verifies it, so
        # the current link only comes with the quota call's 403 (every request hands out a new one).
        link = "https://example.test/verify?plt=fresh"
        future_exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        def fake_post(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            _ = (headers, body, timeout)
            if url.endswith(":loadCodeAssist"):
                load = {
                    "paidTier": {"id": "g1-pro-tier", "name": "Google AI Pro"},
                    "cloudaicompanionProject": "proj-1",
                    "ineligibleTiers": [
                        {
                            "reasonCode": "VALIDATION_REQUIRED",
                            "validationUrl": "https://example.test/verify?plt=old",
                        }
                    ],
                }
                return HttpResponse(200, json.dumps(load).encode())
            if url.endswith(":retrieveUserQuotaSummary"):
                refusal = {
                    "error": {
                        "code": 403,
                        "message": "Verify your account to continue.",
                        "details": [{"metadata": {"validation_url": link}}],
                    }
                }
                return HttpResponse(403, json.dumps(refusal).encode())
            return HttpResponse(200, b"{}")

        res = probe_account(
            make_token("carol@x.com", access="at", expiry=future_exp),
            endpoint="https://mock.local",
            http_post=fake_post,
        )
        self.assertEqual((res.quota.status, res.quota.message), ("ineligible", link))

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
