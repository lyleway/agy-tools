"""The loopback Cloud Code stand-in: model calls get the quota error, the rest is canned."""

from __future__ import annotations

import http.client
import json
import unittest

from agylib import fakecloud


def request(
    server: fakecloud._Server, method: str, path: str, body: bytes | list[bytes] = b""
) -> tuple[int, dict[str, str], dict[str, object]]:
    """One HTTP exchange; a list body is sent with chunked transfer encoding."""
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    headers = {"Authorization": "Bearer t"}
    try:
        if isinstance(body, list):
            headers["Transfer-Encoding"] = "chunked"
            connection.request(method, path, body=iter(body), headers=headers, encode_chunked=True)
        else:
            connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), json.loads(response.read())
    finally:
        connection.close()


class ServerTest(unittest.TestCase):
    def test_model_calls_get_the_quota_error(self) -> None:
        with fakecloud.serve() as server:
            for path in (
                "/v1internal:streamGenerateContent?alt=sse",
                "/v1/models/x:GenerateContent",
            ):
                status, headers, body = request(server, "POST", path, b"{}")
                error = body["error"]
                assert isinstance(error, dict)
                self.assertEqual((status, error["status"]), (429, "RESOURCE_EXHAUSTED"))
                self.assertEqual(error["message"], fakecloud.QUOTA_MESSAGE)
                self.assertEqual(headers["Content-Type"], "application/json")
            self.assertEqual(len(server.requests), 2)

    def test_the_account_agy_needs_to_reach_the_model_call_is_canned(self) -> None:
        with fakecloud.serve() as server:
            _, _, tier = request(server, "POST", "/v1internal:loadCodeAssist", b'{"a":1}')
            _, _, models = request(server, "POST", "/v1internal:fetchAvailableModels", b"{}")
        self.assertEqual(tier["currentTier"], {"id": "free-tier", "name": "Antigravity"})
        listed = models["models"]
        assert isinstance(listed, dict)
        self.assertEqual(list(listed), [models["defaultAgentModelId"]])

    def test_the_features_hooks_depend_on_are_switched_on(self) -> None:
        with fakecloud.serve() as server:
            _, _, experiments = request(server, "POST", "/v1internal:listExperiments", b"{}")
        flags = experiments["flags"]
        assert isinstance(flags, list)
        self.assertEqual(
            {flag["name"]: flag["boolValue"] for flag in flags},
            {
                "enable-customization-kind-hooks": True,
                "enable-hook-status": True,
                "json-hooks-enabled": True,
            },
        )

    def test_other_calls_get_an_empty_object(self) -> None:
        with fakecloud.serve() as server:
            self.assertEqual(request(server, "POST", "/v1internal:other", b"{}")[::2], (200, {}))
            self.assertEqual(request(server, "GET", "/v1internal:ping")[::2], (200, {}))

    def test_chunked_request_bodies_are_read_to_their_end(self) -> None:
        with fakecloud.serve() as server:
            status, _, body = request(server, "POST", "/v1internal:other", [b"hel", b"lo"])
        self.assertEqual((status, body), (200, {}))


if __name__ == "__main__":
    unittest.main()
