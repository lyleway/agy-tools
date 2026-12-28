"""The timings a supervised session runs on.

[INPUT] 无项目内依赖
[OUTPUT]
- Settings: 参数集合，测试时可替换
[POS] 监管时间参数。受监管会话使用的各项时间参数。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # A new quota error this soon after a switch means the switch did not help.
    fast_fail_seconds: float = 120.0
    # agy reads the slot once at startup; the lock is kept briefly when swapping another login back.
    credential_grace_seconds: float = 0.5
    # agy waits for its in-flight requests before exiting, which a flaky network stretches.
    terminate_timeout_seconds: float = 20.0
    # How long helper processes (MCP servers) left behind by agy get to exit before SIGKILL.
    helper_grace_seconds: float = 2.0
    poll_interval_seconds: float = 0.5
    lock_timeout_seconds: float = 300.0
    barrier_timeout_seconds: float = 120.0
    # How long a start waits for agy to confirm the account it signed in as.
    auth_timeout_seconds: float = 45.0
    # How long an automatic session stays idle before it may move to an account whose weekly
    # window is about to reset; how often that is checked while idle; and how long after any move
    # before a proactive move is considered again.
    expiring_idle_seconds: float = 30.0
    expiring_check_interval_seconds: float = 60.0
    expiring_cooldown_seconds: float = 300.0
    # After giving up, quota errors are not re-examined for this long: a look may probe every
    # candidate whose answer is not a fresh report, and an impatient retry must not start one each
    # time. Short, because what made it give up (the network, a refusal) can clear within a minute.
    give_up_cooldown_seconds: float = 60.0
    # After every account and family was confirmed out of usable quota, the session waits for the
    # earliest 5-hour/weekly reset before trying again; without any known reset time it retries
    # after a backoff that starts here and doubles up to the cap.
    exhausted_wait_backoff_seconds: float = 60.0
    exhausted_wait_backoff_max_seconds: float = 300.0
    continue_prompt: str = "继续"
