"""End-to-end check of the commands typed into an agy session.

Run by hand: python -m tests.e2e_inline

The installed agy runs on a pseudo-terminal under the supervisor, with the real guard hook script
and the skills of the commands installed in a throwaway gemini dir, while a fake Cloud Code server
answers every model call with the quota error. The run types the commands the way a user does,
bare ones included, and checks what appears on screen, that none of them reaches the model, and
that `/swap 2` really moves the session: agy is restarted on the same conversation without a first
message, and the next `/swap` marks the new account. `/stats` is asked for the usage of a
conversation put in the throwaway dir, as a report and as JSON. Accounts are simulated and no
quota is spent.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from pathlib import Path

from agylib import fakecloud, selftest, skills
from agylib.selftest import Check, Sandbox
from agylib.token_slot import FileTokenSlot, email_of
from tests.e2e_inline_hook import GROUP, SCRATCH_ENV, skills_dir
from tests.e2e_tui import Session, processes_matching, read_launches, report
from tests.stats_fixture import call, database_of_calls
from tests.support import ACCOUNTS
from tests.tui_harness import STAND_IN_ENV

READY_SECONDS = 90
ANSWER_SECONDS = 30
RELAUNCH_SECONDS = 60
# agy replays the conversation when it reopens one; typing before that is done mixes the two.
QUIET_SECONDS = 4.0
PROMPT_READY = "? for shortcuts"
SECOND = ACCOUNTS[1]
SEEDED_REQUESTS = 20


def seed_usage(scratch: Path) -> None:
    """A conversation of agy's with requests of the last twenty minutes, for `/stats` to report."""
    now_ms = int(time.time() * 1000)
    requests = [
        call(
            now_ms - minute * 60_000,
            input=40_000,
            output=1_500,
            cache_read=900_000,
            thinking=600,
            wait_ms=5_000,
            stream_ms=9_000,
        )
        for minute in range(1, SEEDED_REQUESTS + 1)
    ]
    conversations = scratch / "gemini" / "antigravity-cli" / "conversations"
    database_of_calls(
        conversations / "seeded.db",
        requests,
        {1532: ("Gemini 4 Neon (High)", "gemini-4-neon-high")},
    )


def prepare(scratch: Path) -> tuple[Sandbox, Path]:
    """The sandbox with the commands installed, the scratch machine, and the stand-in agy-auto."""
    sandbox = selftest.prepare_sandbox(scratch)
    skills.install(skills_dir(scratch))
    seed_usage(scratch)
    (scratch / "accounts.txt").write_text("".join(f"{email}\n" for email in ACCOUNTS))
    (scratch / "groups.json").write_text(json.dumps(dict.fromkeys(ACCOUNTS, GROUP)))
    stand_in = scratch / "agy-auto"
    stand_in.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m tests.e2e_inline_hook "$@"\n')
    stand_in.chmod(0o755)
    return sandbox, stand_in


def wait_for(session: Session, pattern: str, since: int, seconds: float) -> str:
    """The transcript from `since` on, once it matches `pattern` (or time is up)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and session.proc.poll() is None:
        session.pump(0.3)
        if re.search(pattern, session.transcript[since:]):
            break
    return session.transcript[since:]


def command(session: Session, line: str, answer: str) -> str:
    """Type `line`; what agy shows up to the point `answer` appears."""
    since = len(session.transcript)
    session.type_line(line)
    return wait_for(session, answer, since, ANSWER_SECONDS)


def settle(session: Session) -> None:
    """Wait until agy has stopped drawing for a while."""
    deadline = time.monotonic() + READY_SECONDS
    quiet_since = time.monotonic()
    shown = len(session.transcript)
    while time.monotonic() < deadline and time.monotonic() - quiet_since < QUIET_SECONDS:
        session.pump(0.3)
        if len(session.transcript) != shown:
            shown, quiet_since = len(session.transcript), time.monotonic()


def launches_until(session: Session, scratch: Path, count: int) -> list[str]:
    """The agy launches logged so far, once there are `count` of them (or time is up)."""
    deadline = time.monotonic() + RELAUNCH_SECONDS
    launches = read_launches(scratch)
    while time.monotonic() < deadline and len(launches) < count and session.proc.poll() is None:
        session.pump(0.5)
        launches = read_launches(scratch)
    return launches


def drive(
    scratch: Path, sandbox: Sandbox, stand_in: Path, cloud: fakecloud.Server
) -> tuple[list[Check], str]:
    env = {SCRATCH_ENV: str(scratch), STAND_IN_ENV: str(stand_in)}
    session = Session(scratch, sandbox, cloud, agy_args=(), env=env)
    ready = wait_for(session, re.escape(PROMPT_READY), 0, READY_SECONDS)
    settle(session)
    listing = command(session, "/swap", re.escape(ACCOUNTS[-1]))
    listed_by_word = command(session, "/swap ls", re.escape(ACCOUNTS[-1]))
    launches_after_listing = len(read_launches(scratch))
    weighted = command(session, "/weight 2 60", "权重设为")
    checked = command(session, "/doctor", "钩子")
    help_text = command(session, "/agy-auto", "看用量")
    usage_text = command(session, "/stats", "不读对话内容")
    numbers_text = command(session, "/stats today --json", r'"coverage"')
    asked_before_swap = cloud.conversation_calls
    session.type_line("/swap 2")
    launches = launches_until(session, scratch, 2)
    settle(session)
    relisting = command(session, "/swap", rf"●\s+{re.escape(SECOND)}")
    session.stop()
    time.sleep(1)  # let reparented helpers finish dying
    leftovers = processes_matching(scratch.name)
    slot = FileTokenSlot(scratch / "antigravity-oauth-token").read()
    weights_file = scratch / "weights.json"
    weights = json.loads(weights_file.read_text()) if weights_file.exists() else {}
    second = launches[1] if len(launches) > 1 else ""
    checks = [
        Check("agy 起得来并出现输入框", PROMPT_READY in ready),
        Check(
            "不带参数的 /swap 能输入出来，并列出全部账号",
            all(email in listing for email in ACCOUNTS),
        ),
        Check(
            "/swap ls 和 /swap 一样列出全部账号，不换号（agy 仍只启动过一次）",
            all(email in listed_by_word for email in ACCOUNTS) and launches_after_listing == 1,
        ),
        Check(
            "/weight 2 60 回显并写入权重文件",
            "权重设为 60" in weighted and weights.get(SECOND) == 60,
        ),
        Check(
            "/doctor 说明会话受监管、命令已装好",
            "受 agy管家 监管" in checked and "已装好" in checked,
        ),
        Check("不带参数的 /agy-auto 列出命令", "/swap" in help_text and "/stats" in help_text),
        Check(
            "不带参数的 /stats 给出用量报告：期间、模型、首字等待与速度、费用估算",
            all(
                word in usage_text
                for word in ("用量统计", "按模型", "首字等待", "输出速度", "估算费用", "不是账单")
            )
            and f"{SEEDED_REQUESTS} 次" in usage_text,
        ),
        Check(
            "/stats today --json 给出同一份数字的 JSON：期间与请求数",
            '"period": "today"' in numbers_text
            and f'"requests": {SEEDED_REQUESTS},' in numbers_text,
        ),
        Check("换号之前没有任何命令进入会话的模型调用", asked_before_swap == 0),
        Check(
            "/swap 2 之后 agy 带着原会话重新启动，且没有第一条消息",
            "--conversation=" in second and " -i " not in f" {second} ",
            f"共启动 {len(launches)} 次，第二次的参数以 …{second[-60:]} 结尾",
        ),
        Check("登录槽换成了第二个账号", slot is not None and email_of(slot) == SECOND),
        Check(
            "换号后再看列表，当前账号标在第二个账号上",
            bool(re.search(rf"●\s+{re.escape(SECOND)}", relisting)),
        ),
        Check("整个过程中没有命令进入会话的模型调用", cloud.conversation_calls == 0),
        Check("没有遗留进程", not leftovers, "; ".join(leftovers)[:200]),
    ]
    return checks, session.transcript


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="agy-e2e-") as tmp, fakecloud.serve() as cloud:
        scratch = Path(tmp)
        sandbox, stand_in = prepare(scratch)
        checks, transcript = drive(scratch, sandbox, stand_in, cloud)
        report(checks)
        if all(check.ok for check in checks):
            return 0
        print("\n--- 终端输出末尾 ---")
        print("\n".join(line for line in transcript.splitlines() if line.strip())[-2500:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
