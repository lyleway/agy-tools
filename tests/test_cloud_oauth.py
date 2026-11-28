"""OAuth client discovery and the refresh-token exchange across candidate clients."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.parse
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from agylib import cloud_auth, cloud_oauth, cloud_probe, cloud_transport
from agylib.cloud_auth import (
    AuthFailedError,
    ClientUnavailableError,
    HttpStatusError,
    refresh_access_token,
)
from agylib.cloud_probe import HttpResponse, probe_account
from agylib.quota import AccountQuota
from agylib.token_slot import decode_login_payload
from tests.support import make_token

TOKEN_URL = "https://mock.local/oauth"
# `agy` holds its client ids and its secrets as two unpaired lists, and each id owns exactly one
# of the secrets.
SECRET_OF = {"id-a": "sec-a", "id-b": "sec-b", "id-c": "sec-c"}
# What scanning that binary yields: every id with every secret, of which only the owned pairs work.
CANDIDATES = tuple((cid, secret) for cid in SECRET_OF for secret in SECRET_OF.values())
EXPIRED_LOGIN = make_token("dana@x.com", access="stale", expiry="2020-01-01T00:00:00Z")


def _refusal(status: int, code: str, description: str) -> HttpResponse:
    return HttpResponse(
        status, json.dumps({"error": code, "error_description": description}).encode()
    )


class GoogleTokenEndpoint:
    """Google's token endpoint as measured against the real one.

    A wrong secret is `invalid_client`; a right pair that did not issue the token is
    `unauthorized_client`; the issuing client refuses a revoked token with `invalid_grant`.
    """

    def __init__(self, issuer: str, *, revoked: bool = False, deleted: Sequence[str] = ()) -> None:
        self.issuer = issuer
        self.revoked = revoked
        self.deleted = tuple(deleted)
        self.asked: list[tuple[str, str]] = []

    def __call__(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        form = urllib.parse.parse_qs(body.decode("utf-8"))
        client_id, secret = form["client_id"][0], form["client_secret"][0]
        self.asked.append((client_id, secret))
        if client_id in self.deleted:
            return _refusal(401, "deleted_client", "The OAuth client was deleted.")
        if SECRET_OF.get(client_id) != secret:
            return _refusal(401, "invalid_client", "The provided client secret is invalid.")
        if client_id != self.issuer:
            return _refusal(400, "unauthorized_client", "Unauthorized")
        if self.revoked:
            return _refusal(400, "invalid_grant", "Token has been expired or revoked.")
        return HttpResponse(200, b'{"access_token": "fresh-at", "expires_in": 3600}')


class OAuthClientDiscoveryTest(unittest.TestCase):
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


class RefreshAccessTokenTest(unittest.TestCase):
    def _refresh(
        self, post: GoogleTokenEndpoint, candidates: Sequence[tuple[str, str]] = CANDIDATES
    ) -> tuple[str, str]:
        login = decode_login_payload(EXPIRED_LOGIN)
        return refresh_access_token(login, post, 5.0, TOKEN_URL, candidates)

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

    def test_finds_the_issuing_client_wherever_the_candidates_put_it(self) -> None:
        secrets_first = tuple((cid, secret) for secret in SECRET_OF.values() for cid in SECRET_OF)
        for order in (CANDIDATES, CANDIDATES[::-1], secrets_first):
            for issuer in SECRET_OF:
                with self.subTest(issuer=issuer, first=order[0]):
                    endpoint = GoogleTokenEndpoint(issuer)
                    access, raw = self._refresh(endpoint, order)
                    self.assertEqual(access, "fresh-at")
                    self.assertIn("fresh-at", raw)
                    self.assertEqual(endpoint.asked[-1], (issuer, SECRET_OF[issuer]))
                    self.assertEqual(len(set(endpoint.asked)), len(endpoint.asked))

    def test_a_secret_refused_for_one_client_is_still_tried_with_the_others(self) -> None:
        # ("id-a", "sec-b") fails on the secret. That says nothing about "sec-b" for "id-b", the
        # client that issued this login, and a search that blamed the secret never reached it.
        endpoint = GoogleTokenEndpoint("id-b")
        self._refresh(endpoint)
        self.assertEqual(
            endpoint.asked,
            [
                ("id-a", "sec-a"),
                ("id-a", "sec-b"),
                ("id-a", "sec-c"),
                ("id-b", "sec-a"),
                ("id-b", "sec-b"),
            ],
        )

    def test_a_deleted_client_does_not_end_the_search(self) -> None:
        access, _ = self._refresh(GoogleTokenEndpoint("id-b", deleted=("id-a",)))
        self.assertEqual(access, "fresh-at")

    def test_a_revoked_login_is_reported_in_the_words_of_the_client_that_accepted_it(self) -> None:
        with self.assertRaises(AuthFailedError) as caught:
            self._refresh(GoogleTokenEndpoint("id-b", revoked=True))
        self.assertIn("invalid_grant", str(caught.exception))

    def test_a_login_no_candidate_vouches_for_is_not_blamed_on_the_login(self) -> None:
        endpoint = GoogleTokenEndpoint("id-gone")
        with self.assertRaises(ClientUnavailableError):
            self._refresh(endpoint)
        self.assertEqual(len(endpoint.asked), len(CANDIDATES))

    def test_having_no_candidates_says_nothing_about_the_login(self) -> None:
        endpoint = GoogleTokenEndpoint("id-a")
        with self.assertRaises(ClientUnavailableError):
            self._refresh(endpoint, ())
        self.assertEqual(endpoint.asked, [])

    def test_a_login_without_a_refresh_token_cannot_be_refreshed(self) -> None:
        endpoint = GoogleTokenEndpoint("id-a")
        with self.assertRaises(AuthFailedError):
            refresh_access_token(
                {"token": {"access_token": "x"}}, endpoint, 5.0, TOKEN_URL, CANDIDATES
            )
        self.assertEqual(endpoint.asked, [])

    def test_a_server_error_ends_the_search_at_once(self) -> None:
        asked: list[str] = []

        def unavailable(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            asked.append(url)
            return HttpResponse(503, b"")

        with self.assertRaises(HttpStatusError):
            refresh_access_token(
                decode_login_payload(EXPIRED_LOGIN), unavailable, 5.0, TOKEN_URL, CANDIDATES
            )
        self.assertEqual(asked, [TOKEN_URL])

    def test_remembers_the_pair_that_worked_only_for_clients_found_in_the_binary(self) -> None:
        login = decode_login_payload(EXPIRED_LOGIN)
        with (
            mock.patch.object(cloud_auth, "resolve_oauth_clients", return_value=CANDIDATES),
            mock.patch.object(cloud_auth, "remember_working_oauth_client") as remember,
        ):
            refresh_access_token(login, GoogleTokenEndpoint("id-b"), 5.0, TOKEN_URL)
            remember.assert_called_once_with("id-b", "sec-b")
            remember.reset_mock()
            self._refresh(GoogleTokenEndpoint("id-b"))
            remember.assert_not_called()


class ProbeAccountOAuthTest(unittest.TestCase):
    def _quota(self, post: GoogleTokenEndpoint, clients: Sequence[tuple[str, str]]) -> AccountQuota:
        result = probe_account(
            EXPIRED_LOGIN,
            need_models=False,
            endpoint="https://mock.local",
            oauth_url=TOKEN_URL,
            http_post=post,
            oauth_clients=clients,
        )
        return result.quota

    def test_a_revoked_login_asks_for_signing_in_again(self) -> None:
        quota = self._quota(GoogleTokenEndpoint("id-b", revoked=True), CANDIDATES)
        self.assertEqual(quota.status, "auth_failed")

    def test_a_login_no_candidate_vouches_for_is_a_plain_error(self) -> None:
        quota = self._quota(GoogleTokenEndpoint("id-gone"), CANDIDATES)
        self.assertEqual(quota.status, "error")
        self.assertIn("OAuth client", quota.message)

    def test_having_no_candidates_is_a_plain_error(self) -> None:
        quota = self._quota(GoogleTokenEndpoint("id-a"), ())
        self.assertEqual(quota.status, "error")
        self.assertIn("OAuth client", quota.message)

    def test_token_url_is_looked_up_when_the_probe_runs(self) -> None:
        urls: list[str] = []

        def refuse(
            url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            urls.append(url)
            return _refusal(400, "invalid_grant", "revoked")

        with mock.patch.object(cloud_probe, "OAUTH_TOKEN_URL", "https://token.invalid/oauth"):
            probe_account(EXPIRED_LOGIN, http_post=refuse, oauth_clients=(("id-a", "sec-a"),))
        self.assertEqual(urls, ["https://token.invalid/oauth"])


if __name__ == "__main__":
    unittest.main()
