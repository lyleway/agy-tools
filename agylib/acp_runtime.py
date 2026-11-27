"""Single-process ACP spawn, handshake, auth verification, and config initialization helpers.

[INPUT]
- agylib.acp_client::AcpClient, AcpRpcError, ExitHandler, JsonDict, NotificationHandler,
  RequestHandler, RequestId (POS: ACP stdio 客户端)
- agylib.acp_session_helpers::ConfigState, config_state_from_payload (POS: ACP 配置解析)
- agylib.launch::LaunchError, signed_in_as (POS: 登录日志校验)
- agylib.supervisor_settings::Settings (POS: 超时与重试参数)
[OUTPUT]
- HandshakeResult / spawn_and_handshake / apply_desired_configs
- permission_request_event / elicitation_request_event
[POS] ACP 启动与握手工具。负责拉起 `agy acp`、执行 initialize/new/load/resume 握手、
      校验当前登录账号并格式化服务端反向请求。
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from agylib.acp_client import (
    AcpClient,
    AcpRpcError,
    ExitHandler,
    JsonDict,
    NotificationHandler,
    RequestHandler,
    RequestId,
)
from agylib.acp_session_helpers import (
    ConfigState,
    config_state_from_payload,
    is_quota_error_chunk,
)
from agylib.acp_turn import TurnTracker
from agylib.conversation_meta import ConversationLogTail
from agylib.events import EventTail
from agylib.launch import LaunchError, signed_in_as
from agylib.supervisor_settings import Settings
from agylib.token_slot import AccountError, email_of

_AUTH_POLL_INTERVAL = 0.05


@dataclass(frozen=True)
class HandshakeResult:
    """Client and initial session state returned once handshake & auth succeed."""

    client: AcpClient
    session_id: str
    config: ConfigState
    agent_info: object
    auth_completed_at: float


def _child_env(events_file: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["AGY_AUTO_EVENTS"] = str(events_file)
    return env


def verify_signed_in(
    client: AcpClient,
    log_file: Path,
    expected_email: str,
    timeout_seconds: float,
    stop_event: threading.Event,
) -> None:
    """Wait until `log_file` proves `agy acp` authenticated as `expected_email`."""
    deadline = time.monotonic() + timeout_seconds
    while (signed := signed_in_as(log_file)) is None:
        if stop_event.is_set():
            return
        if not client.is_alive():
            raise LaunchError("agy 启动后立即退出，请重试")
        if time.monotonic() >= deadline:
            raise LaunchError("等待账号登录超时，请检查网络后重试")
        time.sleep(_AUTH_POLL_INTERVAL)
    if signed.lower() != expected_email.lower():
        raise LaunchError(f"登录的账号（{signed}）与所选账号不一致，已取消启动")


def apply_desired_configs(
    client: AcpClient,
    session_id: str,
    config: ConfigState,
    *,
    desired_model: str,
    desired_thought: str,
    desired_mode: str,
) -> ConfigState:
    """Ensure initial/preserved model, thought level, and permission mode are active."""
    current = config
    pairs = (
        ("model", desired_model, current.model),
        ("thought_level", desired_thought, current.thought_level),
        ("mode", desired_mode, current.permission_mode),
    )
    for config_id, desired, active in pairs:
        if not desired or desired == active:
            continue
        with contextlib.suppress(AcpRpcError):
            res = client.request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": config_id, "value": desired},
                timeout=10.0,
            )
            current = config_state_from_payload(res.get("configOptions"), previous=current)
    return current


def spawn_and_handshake(
    *,
    agy_bin: Path,
    cwd: Path,
    log_file: Path,
    events_file: Path,
    expected_email: str,
    resume_id: str,
    load_id: str,
    base_config: ConfigState,
    desired_model: str,
    desired_thought: str,
    desired_mode: str,
    settings: Settings,
    stop_event: threading.Event,
    emit: Callable[[JsonDict], None],
    on_notification: NotificationHandler,
    on_request: RequestHandler,
    on_exit: ExitHandler,
) -> HandshakeResult:
    """Start `agy acp`, initialize ACP, open/load/resume session, verify auth, and apply config."""
    client = AcpClient(
        agy_bin,
        cwd,
        _child_env(events_file),
        ["--log-file", str(log_file)],
        on_notification=on_notification,
        on_request=on_request,
        on_exit=on_exit,
    )
    client.start()
    try:
        init_res = client.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {"elicitation": {"form": {}}},
                "clientInfo": {"name": "agy-manager", "version": "1.0.0"},
            },
            timeout=settings.auth_timeout_seconds,
        )
        if load_id:
            emit({"event": "replay_start", "session_id": load_id})
            try:
                sess_res = client.request(
                    "session/load",
                    {"sessionId": load_id, "cwd": str(cwd), "mcpServers": []},
                    timeout=settings.auth_timeout_seconds,
                )
            finally:
                emit({"event": "replay_done", "session_id": load_id})
        elif resume_id:
            sess_res = client.request(
                "session/resume",
                {"sessionId": resume_id, "cwd": str(cwd), "mcpServers": []},
                timeout=settings.auth_timeout_seconds,
            )
        else:
            sess_res = client.request(
                "session/new",
                {"cwd": str(cwd), "mcpServers": []},
                timeout=settings.auth_timeout_seconds,
            )

        verify_signed_in(
            client, log_file, expected_email, settings.auth_timeout_seconds, stop_event
        )
        auth_completed_at = time.monotonic()
        session_id = str(sess_res.get("sessionId") or load_id or resume_id)
        parsed = config_state_from_payload(
            sess_res.get("configOptions"), sess_res.get("modes"), previous=base_config
        )
        applied = apply_desired_configs(
            client,
            session_id,
            parsed,
            desired_model=desired_model,
            desired_thought=desired_thought,
            desired_mode=desired_mode,
        )
        return HandshakeResult(
            client=client,
            session_id=session_id,
            config=applied,
            agent_info=init_res.get("agentInfo") or {},
            auth_completed_at=auth_completed_at,
        )
    except AcpRpcError as exc:
        client.stop()
        raise LaunchError(f"会话启动失败：{exc}", f"ACP RPC error {exc.code}: {exc}") from exc
    except Exception:
        client.stop()
        raise


def permission_request_event(req_id: RequestId, session_id: str, params: JsonDict) -> JsonDict:
    return {
        "event": "permission_request",
        "request_id": req_id,
        "session_id": str(params.get("sessionId") or session_id),
        "tool_call": params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {},
        "options": params.get("options") if isinstance(params.get("options"), list) else [],
    }


def elicitation_request_event(req_id: RequestId, session_id: str, params: JsonDict) -> JsonDict:
    raw_schema = params.get("requestedSchema")
    return {
        "event": "elicitation_request",
        "request_id": req_id,
        "session_id": str(params.get("sessionId") or session_id),
        "elicitation_id": str(params.get("elicitationId") or ""),
        "message": str(params.get("message") or ""),
        "schema": raw_schema if isinstance(raw_schema, dict) else {},
        "tool_call_id": str(params.get("toolCallId") or ""),
    }


def dispatch_server_request(
    client: AcpClient | None,
    req_id: RequestId,
    method: str,
    session_id: str,
    params: JsonDict,
    emit_json: Callable[[JsonDict], None],
) -> None:
    """Forward permission/elicitation requests to Desktop UI or reject unsupported RPCs."""
    if method == "session/request_permission":
        emit_json(permission_request_event(req_id, session_id, params))
        return
    if method == "elicitation/create":
        emit_json(elicitation_request_event(req_id, session_id, params))
        return
    if client is not None:
        with contextlib.suppress(AcpRpcError):
            client.reply_error(req_id, -32601, f"Unsupported method: {method}")


def prepare_session_files(
    log_file: Path, events_dir: Path, existing_events_file: Path | None
) -> tuple[Path, EventTail, ConversationLogTail]:
    """Reset active log and events files cleanly before starting a fresh `agy acp` child."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.unlink(missing_ok=True)
    events_dir.mkdir(parents=True, exist_ok=True)
    if existing_events_file is not None:
        existing_events_file.unlink(missing_ok=True)
    events_file = events_dir / f"acp-{os.getpid()}-{uuid.uuid4().hex[:8]}.jsonl"
    events_file.touch()
    with contextlib.suppress(OSError):
        events_file.chmod(0o600)
    return events_file, EventTail(events_file), ConversationLogTail(log_file)


def ready_event_payload(
    *,
    session_id: str,
    account: str,
    pinned: bool,
    config: ConfigState,
    resumed: bool,
    loaded: bool,
    agent_info: object,
) -> JsonDict:
    return {
        "event": "ready",
        "session_id": session_id,
        "account": account,
        "mode": "pinned" if pinned else "auto",
        "model": config.model,
        "thought_level": config.thought_level,
        "permission_mode": config.permission_mode,
        "available_models": config.available_models,
        "thought_levels": config.thought_levels,
        "available_modes": config.available_modes,
        "resumed": resumed,
        "loaded": loaded,
        "agent_info": agent_info,
    }


def status_event_payload(
    *,
    state: str,
    pinned: bool,
    account: str,
    config: ConfigState,
    session_id: str,
    message: str,
    connection_problem: str | None,
) -> JsonDict:
    return {
        "event": "status",
        "state": state,
        "mode": "pinned" if pinned else "auto",
        "account": account,
        "model": config.model,
        "thought_level": config.thought_level,
        "permission_mode": config.permission_mode,
        "session_id": session_id,
        "message": message,
        "connection_problem": connection_problem,
    }


def process_session_update(
    params: JsonDict,
    config: ConfigState,
    desired_mode: str,
    tracker: TurnTracker,
    *,
    emit_json: Callable[[JsonDict], None],
    emit_status: Callable[[], None],
) -> tuple[ConfigState, str] | None:
    """Translate one ACP `session/update` notification and update session/turn state."""
    raw_update = params.get("update")
    if not isinstance(raw_update, dict):
        return None
    update = dict(raw_update)
    kind = update.get("sessionUpdate")
    if kind == "config_option_update":
        updated = config_state_from_payload(update.get("configOptions"), previous=config)
        emit_json({"event": "update", "update": update})
        emit_status()
        return (updated, desired_mode)
    if kind == "current_mode_update":
        mode_id = update.get("currentModeId")
        if isinstance(mode_id, str) and mode_id:
            config = replace(config, permission_mode=mode_id)
            desired_mode = mode_id
        emit_json({"event": "update", "update": update})
        emit_status()
        return (config, desired_mode)
    if kind == "agent_message_chunk":
        content = update.get("content")
        text = str(content.get("text") or "") if isinstance(content, dict) else ""
        if is_quota_error_chunk(text):
            tracker.quota_tail_chunks += 1
        elif text.strip():
            tracker.quota_tail_chunks = 0
            tracker.productive = True
    if kind == "tool_call" or kind == "tool_call_update":
        tracker.quota_tail_chunks = 0
        tracker.productive = True
    emit_json({"event": "update", "update": update})
    return None


def wait_credential_grace(
    original: str | None,
    target_email: str,
    auth_completed_at: float,
    grace_seconds: float,
    stop_event: threading.Event,
) -> None:
    """Wait only when restoring a different prior CLI account after startup write-back."""
    if not original or grace_seconds <= 0:
        return
    try:
        prior_email = email_of(original)
    except AccountError:
        prior_email = ""
    if prior_email and prior_email.lower() == target_email.lower():
        return
    elapsed = time.monotonic() - auth_completed_at
    rem = max(0.0, grace_seconds - elapsed)
    if rem > 0:
        stop_event.wait(timeout=rem)
