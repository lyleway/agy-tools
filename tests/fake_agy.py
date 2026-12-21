#!/usr/bin/env python3
"""A scripted stand-in for agy, used by the supervisor tests.

FAKE_AGY_PLAN names a JSON file:
  {"record": <file>, "keychain": <file>, "launches": [Step, ...]}
Launch N follows Step N (see the TypedDicts below). Every launch appends
{"argv", "cwd", "slot", "events_env", "events_mode", "account_env", "auto_bin_env", "cloud_url",
"auto_update", "pid", "helper_pids", "t"} to the record file (`events_mode` is null when the
events file does not exist yet: the supervisor creates it, the self-test leaves that to the hook).
A step with `status_payload` also runs the status line command of `--settings` on it and
appends {"stdout", "returncode"} to `<record>.status`, as agy does for its status line; its
`status_refreshes` do so again, each with its own payload, at their times.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

DEFAULT_CONVERSATION = "conv-0001-aaaa"


class Event(TypedDict, total=False):
    """A hook payload delivered the way the real hook does: one JSON line in $AGY_AUTO_EVENTS.

    A Stop payload by default; with `swap_to` it is the swap request of a `/swap` typed in the
    session instead.
    """

    after: float  # seconds after launch
    reason: str  # terminationReason, default "ERROR"
    error: str
    conversation_id: str
    model_name: str  # default: a Gemini 3.8 Flash id
    fully_idle: bool
    swap_to: str  # the account asked for; empty leaves the choice to the supervisor


class LogLine(TypedDict):
    """A log line appended to `--log-file` at a scheduled time offset."""

    after: float
    line: str


class DetachedHelper(TypedDict):
    """A background command spawned in its own session, like agy's `run_command`."""

    after: float
    duration: float


class StatusRefresh(TypedDict):
    """The status line run again while the session lives, as agy redraws it."""

    after: float
    payload: dict[str, object]


class Step(TypedDict, total=False):
    events: list[Event]
    log_lines: list[LogLine]
    detached_helpers: list[DetachedHelper]
    exit_after: float  # seconds after launch; absent means run until signalled
    exit_code: int  # status used with exit_after
    ignore_term: bool  # only SIGKILL stops it
    remove_wrapper: str  # file deleted at start, to simulate agy disappearing
    helpers: int  # long-lived child processes, like MCP servers; they outlive a stopped agy
    write_back: bool  # store a refreshed token in the slot at start-up, as agy does
    signed_in_as: str  # account named in the log line, instead of the slot's
    skip_sign_in_log: bool  # never report a login
    # An empty slot makes agy ask for a Google sign-in; these decide how that ends.
    login_email: str  # the account that signs in
    login_code: str  # the authorization code that completes it when pasted
    login_auto_after: float  # seconds until it completes by itself, as through the browser
    login_refresh: str  # refresh token of the new login (default "fresh")
    adopt_email: str  # instead, store a login another session wrote back (known refresh token)
    status_payload: dict[str, object]  # what agy hands its status line at start-up
    status_refreshes: list[StatusRefresh]
    reach_cloud: bool  # make the model call against CLOUD_CODE_URL, before any hook can fire
    say: str  # printed on stderr at start-up, like an agy that stops with an error


def _active_slot_path(argv: list[str], plan: Mapping[str, object]) -> Path:
    """Resolve the CLI OAuth token file path (`--gemini_dir` override or default plan slot_file)."""
    for position, token in enumerate(argv):
        if token == "--gemini_dir" and position + 1 < len(argv):
            return Path(argv[position + 1]) / "antigravity-cli" / "antigravity-oauth-token"
        if token.startswith("--gemini_dir="):
            gdir = token.removeprefix("--gemini_dir=")
            return Path(gdir) / "antigravity-cli" / "antigravity-oauth-token"
    return Path(str(plan["slot_file"]))


def save_slot(path: Path, raw: str) -> None:
    """Replace the token file in one atomic step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, staged = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(raw)
    Path(staged).replace(path)


def _decode_slot_payload(raw: str) -> dict[str, object]:
    if raw.startswith("{"):
        data: dict[str, object] = json.loads(raw)
        return data
    body = raw.removeprefix("go-keyring-base64:")
    parsed: dict[str, object] = json.loads(base64.b64decode(body))
    return parsed


def slot_email(slot_file: Path) -> str:
    """Account in the fake agy CLI token file."""
    return str(_decode_slot_payload(slot_file.read_text(encoding="utf-8"))["id_token_email"])


def write_back(slot_file: Path) -> None:
    """Replace the slot's access token in-place, like agy storing the token it just refreshed."""
    payload = _decode_slot_payload(slot_file.read_text(encoding="utf-8"))
    token = payload["token"]
    assert isinstance(token, dict)
    token["access_token"] = "refreshed"
    save_slot(slot_file, json.dumps(payload, separators=(",", ":")))


def slot_is_empty(slot_file: Path) -> bool:
    return not slot_file.is_file() or not slot_file.read_text(encoding="utf-8").strip()


def store_login(slot_file: Path, email: str, refresh: str) -> None:
    payload = {
        "token": {"access_token": "new-login", "refresh_token": refresh},
        "auth_method": "consumer",
        "id_token_email": email,
    }
    save_slot(slot_file, json.dumps(payload, separators=(",", ":")))


def sign_in(step: Step, plan: dict[str, object], slot_file: Path) -> None:
    """What agy does with an empty slot: print the sign-in prompt, then wait for a login."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    entry = {"argv": sys.argv[1:], "slot": None, "pid": os.getpid(), "t": time.time()}
    with Path(str(plan["record"])).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    print(
        "Authentication required. Please visit the URL to log in:\n"
        "  https://accounts.google.com/o/oauth2/auth?client_id=x&state=y\n\n"
        "Waiting for authentication (timeout 60s)...\n"
        "Or, paste the authorization code here and press Enter:",
        flush=True,
    )
    if "adopt_email" in step:
        store_login(slot_file, step["adopt_email"], "refresh")
        sys.exit(0)
    if "login_auto_after" in step:
        time.sleep(step["login_auto_after"])
        store_login(slot_file, step["login_email"], step.get("login_refresh", "fresh"))
        sys.exit(0)
    code = sys.stdin.readline().strip()
    if code and code == step.get("login_code"):
        store_login(slot_file, step["login_email"], step.get("login_refresh", "fresh"))
        sys.exit(0)
    print("OAuth: token exchange failed", flush=True)
    sys.exit(1)


def log_file_of(argv: list[str]) -> Path | None:
    for position, token in enumerate(argv):
        if token == "--log-file" and position + 1 < len(argv):
            return Path(argv[position + 1])
        if token.startswith("--log-file="):
            return Path(token.removeprefix("--log-file="))
    return None


def run_status_line(argv: list[str], payload: dict[str, object], record: Path) -> None:
    """Run the `--settings` status line on `payload` through `sh -c`, as agy does."""
    settings: dict[str, dict[str, str]] = {}
    for position, token in enumerate(argv[:-1]):
        if token == "--settings":
            settings = json.loads(argv[position + 1])
    command = settings["statusLine"]["command"]
    done = subprocess.run(
        ["sh", "-c", command], input=json.dumps(payload).encode(), capture_output=True, check=False
    )
    result = {"stdout": done.stdout.decode(), "returncode": done.returncode}
    with record.with_suffix(".status").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(result) + "\n")


def deliver(event: Event) -> None:
    payload: dict[str, object] = {
        "hookEventName": "Stop",
        "conversationId": event.get("conversation_id", DEFAULT_CONVERSATION),
        "modelName": event.get("model_name", "gemini-3.8-flash-high"),
        "terminationReason": event.get("reason", "ERROR"),
        "error": event.get("error", ""),
    }
    if "fully_idle" in event:
        payload["fullyIdle"] = event["fully_idle"]
    if "swap_to" in event:
        payload = {
            "hookEventName": "SwapRequest",
            "conversationId": payload["conversationId"],
            "modelName": payload["modelName"],
            "target": event["swap_to"],
        }
    with Path(os.environ["AGY_AUTO_EVENTS"]).open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(payload) + "\n")


def call_model(cloud_url: str) -> None:
    """The model call agy makes against CLOUD_CODE_URL; the refusal it gets back is the point."""
    target = urlsplit(cloud_url)
    assert target.hostname is not None
    connection = http.client.HTTPConnection(target.hostname, target.port, timeout=10)
    try:
        connection.request("POST", "/v1internal:streamGenerateContent?alt=sse", body=b"{}")
        connection.getresponse().read()
    finally:
        connection.close()


def events_mode(events_env: str | None) -> int | None:
    """Permissions of the events file as agy finds it at start-up; None if it is not there yet."""
    if events_env is None or not Path(events_env).exists():
        return None
    return Path(events_env).stat().st_mode & 0o777


def main() -> None:
    if "--help" in sys.argv[1:]:
        print("Flags:\n  --settings   Settings for this session only, never saved")
        return
    plan = json.loads(Path(os.environ["FAKE_AGY_PLAN"]).read_text(encoding="utf-8"))
    record = Path(plan["record"])
    index = len(record.read_text(encoding="utf-8").splitlines()) if record.exists() else 0
    launches: list[Step] = plan["launches"]
    step: Step = launches[index] if index < len(launches) else {"exit_after": 0.1}
    slot_file = _active_slot_path(sys.argv[1:], plan)
    if slot_is_empty(slot_file):
        sign_in(step, plan, slot_file)

    # Handlers first: the record line is the tests' "ready" signal, so a signal sent right
    # after it must already find the handler in place.
    if step.get("ignore_term"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    idle = [sys.executable, "-c", "import time; time.sleep(1000)"]
    helpers = [subprocess.Popen(idle) for _ in range(step.get("helpers", 0))]
    events_env = os.environ.get("AGY_AUTO_EVENTS")
    entry = {
        "argv": sys.argv[1:],
        "cwd": str(Path.cwd()),
        "slot": slot_email(slot_file),
        "events_env": events_env,
        "events_mode": events_mode(events_env),
        "account_env": os.environ.get("AGY_AUTO_ACCOUNT"),
        "auto_bin_env": os.environ.get("AGY_AUTO_BIN"),
        "cloud_url": os.environ.get("CLOUD_CODE_URL"),
        "auto_update": os.environ.get("AGY_CLI_DISABLE_AUTO_UPDATE"),
        "pid": os.getpid(),
        "helper_pids": [helper.pid for helper in helpers],
        "t": time.time(),
    }
    with record.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")

    if "say" in step:
        print(step["say"], file=sys.stderr, flush=True)
    if step.get("reach_cloud"):
        call_model(os.environ["CLOUD_CODE_URL"])
    if "status_payload" in step:
        run_status_line(sys.argv[1:], step["status_payload"], record)
    log_file = log_file_of(sys.argv[1:])
    if step.get("write_back"):
        write_back(slot_file)
    if log_file is not None and not step.get("skip_sign_in_log"):
        account = step.get("signed_in_as", str(entry["slot"]))
        log_file.write_text(f"OAuth: authenticated successfully as {account}\n", encoding="utf-8")

    if "remove_wrapper" in step:
        Path(step["remove_wrapper"]).unlink()

    started = time.monotonic()
    events_to_run = sorted(step.get("events", []), key=lambda item: item["after"])
    logs_to_run = (
        sorted(step.get("log_lines", []), key=lambda item: item["after"])
        if log_file is not None
        else []
    )
    helpers_to_run = sorted(step.get("detached_helpers", []), key=lambda item: item["after"])
    actions: list[tuple[float, int, Event | LogLine | DetachedHelper | StatusRefresh]] = [
        (item["after"], 0, item) for item in logs_to_run
    ]
    actions.extend((item["after"], 1, item) for item in helpers_to_run)
    actions.extend((item["after"], 2, item) for item in events_to_run)
    actions.extend((item["after"], 3, item) for item in step.get("status_refreshes", []))
    detached_procs: list[subprocess.Popen[bytes]] = []
    for after, kind, payload in sorted(actions, key=lambda entry: (entry[0], entry[1])):
        time.sleep(max(0.0, started + after - time.monotonic()))
        if kind == 0 and log_file is not None:
            log_item: LogLine = payload  # type: ignore[assignment]
            with log_file.open("a", encoding="utf-8") as handle:
                handle.write(f"{log_item['line']}\n")
        elif kind == 1:
            helper_item: DetachedHelper = payload  # type: ignore[assignment]
            detached_flag = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_group_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            creationflags = (detached_flag | new_group_flag) if sys.platform == "win32" else 0
            detached_procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", f"import time; time.sleep({helper_item['duration']})"],
                    start_new_session=(start_new := sys.platform != "win32"),
                    creationflags=creationflags,
                )
            )
            del start_new
        elif kind == 2:
            deliver(payload)  # type: ignore[arg-type]
        elif kind == 3:
            refresh: StatusRefresh = payload  # type: ignore[assignment]
            run_status_line(sys.argv[1:], refresh["payload"], record)

    for proc in detached_procs:
        proc.wait()

    if "exit_after" in step:
        time.sleep(max(0.0, started + step["exit_after"] - time.monotonic()))
        sys.exit(step.get("exit_code", 0))
    while True:
        time.sleep(0.05)


if __name__ == "__main__":
    main()
