"""What a session is doing: agy's own account of it where it gives one, else the tracker's.

agy's status payload knows what the conversation database cannot tell: that the agent waits for
an approval, an answer or a review, that only a subagent runs, that something failed. What the
database says about a turn running is no worse than the payload's `working`, and it leads the
payload by the moment between a message sent and agy's state changing, so it keeps the last word
on a session the payload calls idle.

[INPUT]
- agylib.conversation_meta::TurnActivity (POS: 对话元数据)
- agylib.hud::Activity, Status (POS: 会话 HUD)
- agylib.session_status::SessionActivity (POS: 会话状态文件)
[OUTPUT]
- activity_of: 会话此刻在做什么，及在跑的子代理数
[POS] 会话活动判定。把 agy 状态栏载荷里的活动与对话库的忙闲合成一个会话活动。
"""

from __future__ import annotations

from agylib.conversation_meta import TurnActivity
from agylib.hud import Activity, Status
from agylib.session_status import SessionActivity

_OF_PAYLOAD: dict[Activity, SessionActivity] = {
    Activity.STARTING: "starting",
    Activity.IDLE: "idle",
    Activity.WORKING: "working",
    Activity.CONFIRM: "confirm",
    Activity.INPUT: "input",
    Activity.REVIEW: "review",
    Activity.SUBAGENT: "subagent",
    Activity.ERROR: "error",
}


def activity_of(turn: TurnActivity, live: Status | None) -> tuple[SessionActivity, int]:
    """The activity of a running session and how many subagents run in it.

    `turn` is what the conversation database says; `live` is the newest status payload of the
    session's agy, None when it has given none or does not say what the session does.
    """
    reported = live.activity if live is not None else None
    if live is None or reported is None:
        return ("working" if turn == "busy" else "idle"), 0
    activity = _OF_PAYLOAD[reported]
    if activity == "idle" and turn == "busy":
        activity = "working"
    return activity, live.subagents
