"""The loopback Cloud Code stand-in: model calls get the quota error, the rest is canned."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import socket
import struct
import threading
import unittest
from unittest import mock

from agylib import fakecloud


def request(
    server: fakecloud.Server, method: str, path: str, body: bytes | list[bytes] = b""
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

    def test_only_the_model_call_counts_as_one(self) -> None:
        with fakecloud.serve() as server:
            request(server, "POST", "/v1internal:loadCodeAssist", b"{}")
            self.assertEqual(server.model_calls, 0)
            request(server, "POST", "/v1internal:streamGenerateContent?alt=sse", b"{}")
            request(server, "POST", "/v1/models/x:GenerateContent", b"{}")
            self.assertEqual((server.model_calls, len(server.requests)), (2, 3))

    def test_agys_own_housekeeping_calls_are_not_the_conversations(self) -> None:
        path = "/v1internal:streamGenerateContent?alt=sse"
        with fakecloud.serve() as server:
            request(server, "POST", path, b'{"requestType":"checkpoint","request":{}}')
            self.assertEqual((server.model_calls, server.conversation_calls), (1, 0))
            request(server, "POST", path, b'{"requestType":"agent","request":{}}')
            request(server, "POST", path, [b'{"request"', b":{}}"])
            request(server, "POST", path, b"not json")
            request(server, "POST", "/v1internal:loadCodeAssist", b'{"requestType":"agent"}')
            self.assertEqual((server.model_calls, server.conversation_calls), (4, 3))

    def test_the_account_agy_needs_to_reach_the_model_call_is_canned(self) -> None:
        with fakecloud.serve() as server:
            _, _, tier = request(server, "POST", "/v1internal:loadCodeAssist", b'{"a":1}')
            _, _, models = request(server, "POST", "/v1internal:fetchAvailableModels", b"{}")
        self.assertEqual(tier["currentTier"], {"id": "free-tier", "name": "Antigravity"})
        listed = models["models"]
        assert isinstance(listed, dict)
        self.assertEqual(list(listed), [models["defaultAgentModelId"]])

    def test_the_features_hooks_and_skill_commands_depend_on_are_switched_on(self) -> None:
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
                "enable-customization-kind-skill": True,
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

    def test_a_client_that_hangs_up_mid_request_leaves_nothing_on_stderr(self) -> None:
        # The self-test may run beside a live session, whose terminal is not ours to write on.
        handled = threading.Event()
        with (
            fakecloud.serve() as server,
            contextlib.redirect_stderr(io.StringIO()) as stderr,
        ):
            default = server.handle_error

            def noticed(
                request: socket.socket | tuple[bytes, socket.socket], client_address: object
            ) -> None:
                default(request, client_address)
                handled.set()

            with mock.patch.object(server, "handle_error", side_effect=noticed):
                client = socket.create_connection(("127.0.0.1", server.server_address[1]))
                client.sendall(b"POST /v1internal:x HTTP/1.1\r\nContent-Length: 100\r\n\r\nhalf")
                # A reset rather than an orderly close: the server's read fails outright.
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                client.close()
                self.assertTrue(handled.wait(10))
        self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
