"""Tests for agylib.cloud_relay and Cloud Code metadata persistence/inventory exposure."""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from agylib import inventory, refresh
from agylib.accounts import AccountStore
from agylib.catalog import Model, ModelCatalog, parse_models
from agylib.cloud_relay import (
    CloudMeta,
    parse_available_models,
    parse_load_code_assist,
    parse_user_info,
    relay_for,
)
from agylib.probe import AgyResult
from agylib.quota import AccountQuota
from agylib.usage_cache import CACHE_VERSION, UsageCache
from tests.probe_results import REAL_USAGE
from tests.support import FakeKeychain


class ParseTests(unittest.TestCase):
    def test_load_code_assist_prefers_paid_tier(self) -> None:
        payload = {
            "currentTier": {"id": "free-tier", "name": "Antigravity"},
            "paidTier": {"id": "g1-ultra-tier", "name": "Google AI Ultra"},
        }
        self.assertEqual(parse_load_code_assist(payload), ("g1-ultra-tier", "Google AI Ultra"))

    def test_load_code_assist_falls_back_to_current_tier(self) -> None:
        payload = {"currentTier": {"id": "free-tier", "name": "Antigravity"}}
        self.assertEqual(parse_load_code_assist(payload), ("free-tier", "Antigravity"))

    def test_load_code_assist_handles_invalid_payload(self) -> None:
        self.assertEqual(parse_load_code_assist(None), ("", ""))
        self.assertEqual(parse_load_code_assist({}), ("", ""))

    def test_parse_user_info_extracts_region_code(self) -> None:
        self.assertEqual(parse_user_info({"regionCode": "TW"}), "TW")
        self.assertEqual(parse_user_info({}), "")

    def test_parse_available_models_extracts_default_and_tags(self) -> None:
        payload = {
            "defaultAgentModelId": "gemini-4-neon-high",
            "models": {
                "gemini-3.8-flash-high": {"tagTitle": "Leaving Soon"},
                "claude-opus-5-5-high": {"tagTitle": "New"},
                "gemini-2.5-flash": {},
            },
        }
        default_model, tags = parse_available_models(payload)
        self.assertEqual(default_model, "gemini-4-neon-high")
        self.assertEqual(
            tags,
            {"gemini-3.8-flash-high": "Leaving Soon", "claude-opus-5-5-high": "New"},
        )


class RelayTests(unittest.TestCase):
    def test_relay_captures_metadata_from_upstream(self) -> None:
        responses = {
            "/v1internal:loadCodeAssist": {
                "currentTier": {"id": "free-tier", "name": "Antigravity"},
                "paidTier": {"id": "g1-pro-tier", "name": "Google AI Pro"},
            },
            "/v1internal:fetchUserInfo": {"regionCode": "US"},
            "/v1internal:fetchAvailableModels": {
                "defaultAgentModelId": "gemini-4-neon-high",
                "models": {"gemini-3.8-flash-high": {"tagTitle": "Leaving Soon"}},
            },
        }

        class Upstream(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps(responses.get(self.path, {})).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        upstream = HTTPServer(("127.0.0.1", 0), Upstream)
        thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        thread.start()
        try:
            with relay_for(f"http://127.0.0.1:{upstream.server_port}") as relay:
                assert relay is not None
                for path in responses:
                    req = urllib.request.Request(relay.url + path, data=b"{}", method="POST")
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                meta = relay.meta()
            self.assertEqual(meta.tier_id, "g1-pro-tier")
            self.assertEqual(meta.tier_name, "Google AI Pro")
            self.assertEqual(meta.region_code, "US")
            self.assertEqual(meta.default_model, "gemini-4-neon-high")
            self.assertEqual(meta.model_tags, {"gemini-3.8-flash-high": "Leaving Soon"})
        finally:
            upstream.shutdown()
            upstream.server_close()
            thread.join(timeout=2)

    def test_relay_bind_skips_reverse_dns_lookup(self) -> None:
        with (
            mock.patch("socket.getfqdn", side_effect=AssertionError("unexpected reverse DNS")),
            relay_for("http://127.0.0.1:9") as relay,
        ):
            self.assertIsNotNone(relay)
            assert relay is not None
            self.assertTrue(relay.url.startswith("http://127.0.0.1:"))


class MetadataFlowTests(unittest.TestCase):
    def test_quota_catalog_and_inventory_round_trip_metadata(self) -> None:
        meta = CloudMeta(
            tier_id="g1-ultra-tier",
            tier_name="Google AI Ultra",
            region_code="TW",
            default_model="gemini-4-neon-high",
            model_tags={"gemini-3.8-flash-high": "Leaving Soon"},
        )
        quota = refresh.quota_from_result(AgyResult(0, REAL_USAGE, "", meta=meta))
        self.assertEqual(quota.tier_id, "g1-ultra-tier")
        self.assertEqual(quota.tier_name, "Google AI Ultra")
        self.assertEqual(quota.region_code, "TW")

        restored_quota = AccountQuota.from_json(quota.to_json())
        self.assertEqual(restored_quota, quota)

        models = parse_models(
            "gemini-3.8-flash-high\tGemini 3.8 Flash (High)\n", tags=meta.model_tags
        )
        self.assertEqual(
            models, [Model("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)", "Leaving Soon")]
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            accounts_file = root / "accounts.txt"
            manual_file = root / "manual.txt"
            cache_path = root / "quota.json"
            catalog_path = root / "models.json"
            accounts_file.write_text("alice@gmail.com\n", encoding="utf-8")

            cache = UsageCache(path=cache_path)
            cache.record("alice@gmail.com", quota, 1000.0)
            cache.save()

            catalog = ModelCatalog(path=catalog_path)
            catalog.record("alice@gmail.com", models, 1000.0, default_model=meta.default_model)
            catalog.save()

            store = AccountStore(FakeKeychain(), lock_path=root / "slot.lock")
            raw_login = (
                "go-keyring-base64:"
                + base64.b64encode(
                    json.dumps(
                        {"id_token_email": "alice@gmail.com", "auth_method": "consumer"}
                    ).encode()
                ).decode()
            )
            store.write_backup("alice@gmail.com", raw_login)
            snap = inventory.snapshot(
                store, 1005.0, accounts_file, manual_file, cache_path, catalog_path
            )
            accounts = snap["accounts"]
            assert isinstance(accounts, list)
            alice = accounts[0]
            self.assertEqual(alice["tier"], {"id": "g1-ultra-tier", "name": "Google AI Ultra"})
            self.assertEqual(alice["region_code"], "TW")
            self.assertEqual(alice["default_model"], "gemini-4-neon-high")
            self.assertEqual(
                alice["available_models"],
                [
                    {
                        "id": "gemini-3.8-flash-high",
                        "name": "Gemini 3.8 Flash (High)",
                        "tag": "Leaving Soon",
                    }
                ],
            )

    def test_inventory_flags_every_entry_cached_by_another_version_for_a_recheck(self) -> None:
        cached = {
            "failed@gmail.com": {"at": 1000.0, "result": AccountQuota("auth_failed").to_json()},
            "refused@gmail.com": {"at": 1000.0, "result": AccountQuota("ineligible").to_json()},
            "fine@gmail.com": {
                "at": 1000.0,
                "result": AccountQuota("ok", tier_id="g1-pro-tier").to_json(),
            },
        }
        for version, rechecked in ((CACHE_VERSION - 1, True), (CACHE_VERSION, False)):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                accounts_file = root / "accounts.txt"
                accounts_file.write_text("\n".join(cached) + "\n", encoding="utf-8")
                cache_path = root / "quota.json"
                content = {"version": version, "accounts": cached}
                cache_path.write_text(json.dumps(content), encoding="utf-8")
                store = AccountStore(FakeKeychain(), lock_path=root / "slot.lock")
                snap = inventory.snapshot(
                    store, 1005.0, accounts_file, root / "manual.txt", cache_path, root / "m.json"
                )
                accounts = snap["accounts"]
                assert isinstance(accounts, list)
                for account in accounts:
                    with self.subTest(email=account["email"]):
                        self.assertEqual("recheck" in account["quota"], rechecked)
