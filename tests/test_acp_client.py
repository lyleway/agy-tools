"""Tests for `agylib.acp_client.AcpClient` transport, concurrent RPCs, and process cleanup."""

from __future__ import annotations

import json
import os
import threading
import unittest

from agylib import proctree
from agylib.acp_client import AcpClient, AcpRpcError, JsonDict, RequestHandler, RequestId
from tests.support import FAKE_AGY, FileKeychain, kill_quietly, write_plan
from tests.tmpdir import TempDirTestCase


class AcpClientTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.workdir = self.tmp / "work"
        self.workdir.mkdir()
        self.keychain = FileKeychain(self.tmp / "keychain.json")
        self.keychain.seed(["a@x.com"], live="a@x.com")

    def _spawn_client(
        self,
        steps: list[dict[str, object]],
        *,
        on_notification: list[tuple[str, JsonDict]] | None = None,
        on_request: RequestHandler | None = None,
    ) -> AcpClient:
        plan = write_plan(self.tmp, steps)
        log = self.tmp / "acp.log"
        updates = on_notification if on_notification is not None else []
        client = AcpClient(
            FAKE_AGY,
            self.workdir,
            {**os.environ, "FAKE_AGY_PLAN": str(plan)},
            ["--log-file", str(log)],
            on_notification=lambda m, p: updates.append((m, p)),
            on_request=on_request,
        )
        client.start()
        self.addCleanup(client.stop, 0.5, 0.5)
        return client

    def test_handshake_concurrent_permission_and_notification_stream(self) -> None:
        notifications: list[tuple[str, JsonDict]] = []
        client_box: list[AcpClient] = []

        def handle_req(req_id: RequestId, method: str, params: JsonDict) -> None:
            if method == "session/request_permission":
                client_box[0].reply(
                    req_id, {"outcome": {"outcome": "selected", "optionId": "allow-once"}}
                )
            elif method == "elicitation/create":
                client_box[0].reply(
                    req_id, {"action": "accept", "content": {"answer": "yes"}}
                )

        step: dict[str, object] = {
            "acp_turns": [
                {
                    "thought_chunks": ["thinking..."],
                    "tool_call": {"toolCallId": "tc-1", "title": "Read file", "kind": "read"},
                    "permission": {
                        "toolCall": {"toolCallId": "tc-1", "title": "Run tool"},
                        "options": [{"optionId": "allow-once", "name": "Allow once"}],
                    },
                    "elicitation": {
                        "elicitationId": "el-1",
                        "message": "Need choice",
                        "requestedSchema": {"type": "object"},
                    },
                    "chunks": ["Hello ", "ACP!"],
                }
            ]
        }
        client = self._spawn_client([step], on_notification=notifications, on_request=handle_req)
        client_box.append(client)

        init_res = client.request("initialize", {"protocolVersion": 1}, timeout=5.0)
        self.assertEqual(init_res["protocolVersion"], 1)
        sess_res = client.request(
            "session/new", {"cwd": str(self.workdir), "mcpServers": []}, timeout=5.0
        )
        sid = str(sess_res["sessionId"])
        prompt_res = client.request(
            "session/prompt",
            {"sessionId": sid, "prompt": [{"type": "text", "text": "hi"}]},
            timeout=5.0,
        )
        self.assertEqual(prompt_res["stopReason"], "end_turn")
        texts: list[str] = []
        for _, payload in notifications:
            upd = payload.get("update")
            if isinstance(upd, dict) and upd.get("sessionUpdate") == "agent_message_chunk":
                content = upd.get("content")
                if isinstance(content, dict):
                    texts.append(str(content.get("text") or ""))
        joined = "".join(texts)
        self.assertIn('"allow-once"', joined)
        self.assertIn('"answer": "yes"', joined)
        self.assertIn("Hello ACP!", joined)

    def test_stop_reaps_helper_descendants_and_unblocks_pending_requests(self) -> None:
        client = self._spawn_client(
            [{"helpers": 2, "acp_turns": [{"wait_for_cancel": True}]}]
        )
        client.request("initialize", {"protocolVersion": 1}, timeout=5.0)
        sess = client.request(
            "session/new", {"cwd": str(self.workdir), "mcpServers": []}, timeout=5.0
        )
        record_path = self.tmp / "record.jsonl"
        record_line = json.loads(record_path.read_text(encoding="utf-8").splitlines()[0])
        helpers = [int(pid) for pid in record_line["helper_pids"]]
        for pid in helpers:
            self.addCleanup(kill_quietly, pid)
        self.assertEqual(proctree.live_pids(helpers), set(helpers))

        errors: list[AcpRpcError] = []

        def send_hanging_prompt() -> None:
            try:
                client.request(
                    "session/prompt",
                    {"sessionId": sess["sessionId"], "prompt": [{"type": "text", "text": "x"}]},
                    timeout=5.0,
                )
            except AcpRpcError as exc:
                errors.append(exc)

        thread = threading.Thread(target=send_hanging_prompt)
        thread.start()
        client.stop(grace_seconds=0.3, reap_seconds=0.5)
        thread.join(timeout=3.0)

        self.assertTrue(errors)
        self.assertEqual(proctree.live_pids(helpers), set())

    def test_crash_fails_in_flight_request(self) -> None:
        client = self._spawn_client([{"immediate_exit_code": 7}])
        with self.assertRaises(AcpRpcError):
            client.request("initialize", {"protocolVersion": 1}, timeout=3.0)


if __name__ == "__main__":
    unittest.main()
