"""Scripted ACP server mode for `tests/fake_agy.py`.

Reads the current launch step from `FAKE_AGY_PLAN`, handles Keychain sign-in log writing,
JSON-RPC 2.0 `initialize`, `session/new`, `session/load`, `session/resume`, `session/prompt`,
`session/set_config_option`, `session/cancel`, plus scripted streaming chunks, tool calls,
server->client `session/request_permission` / `elicitation/create`, and Stop quota events.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TypedDict

DEFAULT_SESSION = "conv-acp-0001"


class AcpTurnScript(TypedDict, total=False):
    chunks: list[str]
    thought_chunks: list[str]
    tool_call: dict[str, object]
    permission: dict[str, object]
    elicitation: dict[str, object]
    stop_reason: str
    error_rpc: dict[str, object]
    events: list[dict[str, object]]
    log_lines: list[str]
    delay: float
    wait_for_cancel: bool


def _log_file(argv: list[str]) -> Path | None:
    for idx, tok in enumerate(argv):
        if tok == "--log-file" and idx + 1 < len(argv):
            return Path(argv[idx + 1])
        if tok.startswith("--log-file="):
            return Path(tok.removeprefix("--log-file="))
    return None


def _deliver_stop_event(event: dict[str, object], default_session: str) -> None:
    sink_path = os.environ.get("AGY_AUTO_EVENTS")
    if not sink_path:
        return
    payload: dict[str, object] = {
        "hookEventName": "Stop",
        "conversationId": event.get("conversation_id", default_session),
        "modelName": event.get("model_name", "gemini-3.8-flash-high"),
        "terminationReason": event.get("reason", "ERROR"),
        "error": event.get("error", ""),
        "fullyIdle": event.get("fully_idle", True),
    }
    with Path(sink_path).open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(payload) + "\n")


class _FakeAcpServer:
    def __init__(self, step: dict[str, object], plan: dict[str, object]) -> None:
        self._step = step
        self._plan = plan
        self._write_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._client_pending: dict[int | str, tuple[threading.Event, list[dict[str, object]]]] = {}
        self._next_server_id = 9000
        self._session_id = str(step.get("session_id") or DEFAULT_SESSION)
        self._model = str(step.get("initial_model") or "gemini-3.8-flash-high")
        self._thought = str(step.get("initial_thought") or "high")
        self._mode = str(step.get("initial_mode") or "default")
        raw_turns = step.get("acp_turns")
        self._turns: list[dict[str, object]] = (
            [dict(item) for item in raw_turns if isinstance(item, dict)]
            if isinstance(raw_turns, list)
            else []
        )
        self._turn_index = 0
        self._log = _log_file(sys.argv[1:])

    def send(self, obj: dict[str, object]) -> None:
        with self._write_lock:
            sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def notify_update(self, update: dict[str, object]) -> None:
        self.send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {"sessionId": self._session_id, "update": update},
            }
        )

    def server_request(self, method: str, params: dict[str, object]) -> dict[str, object]:
        req_id = self._next_server_id
        self._next_server_id += 1
        evt = threading.Event()
        box: list[dict[str, object]] = []
        self._client_pending[req_id] = (evt, box)
        self.send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        evt.wait(timeout=10.0)
        return box[0] if box else {}

    def _config_options(self) -> list[dict[str, object]]:
        return [
            {
                "id": "model",
                "name": "Model",
                "category": "model",
                "type": "select",
                "currentValue": self._model,
                "options": [
                    {"value": "gemini-3.8-flash-high", "name": "Gemini 3.8 Flash (High)"},
                    {"value": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"},
                ],
            },
            {
                "id": "thought_level",
                "name": "Thought Level",
                "category": "thought_level",
                "type": "select",
                "currentValue": self._thought,
                "options": [
                    {"value": "low", "name": "Low"},
                    {"value": "high", "name": "High"},
                ],
            },
            {
                "id": "mode",
                "name": "Permission Mode",
                "category": "mode",
                "type": "select",
                "currentValue": self._mode,
                "options": [
                    {"value": "default", "name": "Ask permissions"},
                    {"value": "auto", "name": "Auto"},
                ],
            },
        ]

    def _session_result(self) -> dict[str, object]:
        return {
            "sessionId": self._session_id,
            "configOptions": self._config_options(),
            "modes": {
                "currentModeId": self._mode,
                "availableModes": [
                    {"id": "default", "name": "Ask permissions"},
                    {"id": "auto", "name": "Auto"},
                ],
            },
        }

    def _write_auth_log(self, slot: str) -> None:
        if self._log is not None and not self._step.get("skip_sign_in_log"):
            account = str(self._step.get("signed_in_as") or slot)
            self._log.write_text(
                f"OAuth: authenticated successfully as {account}\n", encoding="utf-8"
            )

    def _handle_prompt(self, req_id: int | str, params: dict[str, object], slot: str) -> None:
        self._cancel_event.clear()
        script = (
            self._turns[self._turn_index]
            if self._turn_index < len(self._turns)
            else {"chunks": ["OK"]}
        )
        self._turn_index += 1

        if script.get("wait_for_cancel"):
            self._cancel_event.wait(timeout=5.0)
            self.send({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "cancelled"}})
            return

        if isinstance(raw_delay := script.get("delay"), int | float):
            time.sleep(float(raw_delay))

        if isinstance(err := script.get("error_rpc"), dict):
            self.send({"jsonrpc": "2.0", "id": req_id, "error": err})
            return

        if isinstance(thoughts := script.get("thought_chunks"), list):
            for thought in thoughts:
                self.notify_update(
                    {
                        "sessionUpdate": "agent_thought_chunk",
                        "content": {"type": "text", "text": str(thought)},
                    }
                )

        if isinstance(tool_call := script.get("tool_call"), dict):
            self.notify_update({"sessionUpdate": "tool_call", **tool_call})

        if isinstance(perm_raw := script.get("permission"), dict):
            reply = self.server_request(
                "session/request_permission",
                {"sessionId": self._session_id, **perm_raw},
            )
            self.notify_update(
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": f"[perm:{json.dumps(reply)}]"},
                }
            )

        if isinstance(elic_raw := script.get("elicitation"), dict):
            reply = self.server_request(
                "elicitation/create",
                {"sessionId": self._session_id, **elic_raw},
            )
            self.notify_update(
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": f"[elic:{json.dumps(reply)}]"},
                }
            )

        if isinstance(chunks := script.get("chunks"), list):
            for chunk in chunks:
                self.notify_update(
                    {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": str(chunk)},
                    }
                )

        if self._log is not None and isinstance(lines := script.get("log_lines"), list):
            for line in lines:
                with self._log.open("a", encoding="utf-8") as handle:
                    handle.write(f"{line}\n")

        if isinstance(evs := script.get("events"), list):
            for ev in evs:
                if isinstance(ev, dict):
                    _deliver_stop_event(ev, self._session_id)

        self.send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "stopReason": script.get("stop_reason", "end_turn"),
                    "meta": {"account": slot, "prompt": params.get("prompt", [])},
                },
            }
        )

    def handle(self, slot: str) -> None:
        while True:
            raw = sys.stdin.readline()
            if not raw:
                break
            text = raw.strip()
            if not text:
                continue
            msg: dict[str, object] = json.loads(text)
            method = msg.get("method")
            req_id = msg.get("id")
            if not isinstance(method, str):
                if isinstance(req_id, int | str) and req_id in self._client_pending:
                    evt, box = self._client_pending.pop(req_id)
                    raw_res = msg.get("result")
                    box.append(dict(raw_res) if isinstance(raw_res, dict) else {})
                    evt.set()
                continue

            params_raw = msg.get("params")
            params: dict[str, object] = params_raw if isinstance(params_raw, dict) else {}
            if method == "session/cancel":
                self._cancel_event.set()
                continue
            if req_id is None:
                continue
            assert isinstance(req_id, int | str)

            if method == "initialize":
                self.send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"protocolVersion": 1, "agentInfo": {"name": "fake-agy"}},
                    }
                )
            elif method in ("session/new", "session/load", "session/resume"):
                if "sessionId" in params and isinstance(params["sessionId"], str):
                    self._session_id = params["sessionId"]
                if method == "session/load" and isinstance(
                    replays := self._step.get("replay_updates"), list
                ):
                    for replay in replays:
                        if isinstance(replay, dict):
                            self.notify_update(replay)
                self._write_auth_log(slot)
                self.send({"jsonrpc": "2.0", "id": req_id, "result": self._session_result()})
            elif method == "session/set_config_option":
                cid = str(params.get("configId") or "")
                val = str(params.get("value") or "")
                if cid == "model":
                    self._model = val
                elif cid == "thought_level":
                    self._thought = val
                elif cid == "mode":
                    self._mode = val
                self.send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"configOptions": self._config_options()},
                    }
                )
            elif method == "session/prompt":
                worker = threading.Thread(
                    target=self._handle_prompt, args=(req_id, params, slot), daemon=True
                )
                worker.start()


def run_fake_acp(step: dict[str, object], plan: dict[str, object], slot: str) -> None:
    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")

    if step.get("ignore_term"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    idle = [sys.executable, "-c", "import time; time.sleep(1000)"]
    helpers = [subprocess.Popen(idle) for _ in range(int(str(step.get("helpers") or 0)))]
    events_env = os.environ.get("AGY_AUTO_EVENTS")
    entry = {
        "argv": sys.argv[1:],
        "cwd": str(Path.cwd()),
        "slot": slot,
        "events_env": events_env,
        "events_mode": Path(events_env).stat().st_mode & 0o777 if events_env else None,
        "pid": os.getpid(),
        "helper_pids": [h.pid for h in helpers],
        "t": time.time(),
    }
    with Path(str(plan["record"])).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")

    if exit_code := step.get("immediate_exit_code"):
        sys.exit(int(str(exit_code)))

    _FakeAcpServer(step, plan).handle(slot)
