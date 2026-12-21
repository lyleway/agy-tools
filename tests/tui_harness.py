"""Process entry for the TUI end-to-end run: the supervisor driving the real agy on a pty.

Usage: python -m tests.tui_harness <scratch dir> <agy binary> [agy args...]
Accounts are simulated (a/b/c in a file keychain, rotated on every quota error): the real
agy reads the real login by itself, so only the swap bookkeeping is exercised here.
Every agy runs with its status line routed through the helper, as under `agy-auto`.
The hook scripts run whichever `agy-auto` the session names; `STAND_IN_ENV` names another one
than the repo's, for runs that must not reach the user's own accounts.
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

from agylib import agy_process
from agylib.accounts import AccountStore
from agylib.live_quota import LiveQuota
from agylib.selection import Choice, Family, Shortfall
from agylib.supervisor_settings import Settings
from tests.support import ACCOUNTS, make_supervisor

STAND_IN_ENV = "AGY_E2E_AUTO_BIN"


def next_account(
    _store: AccountStore,
    accounts: Sequence[str],
    current: str,
    _family: Family | None,
    _cancel: threading.Event,
) -> Choice | Shortfall:
    others = [email for email in accounts if email != current]
    return Choice(others[0], 90) if others else Shortfall()


def main() -> int:
    scratch, agy_bin, args = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    live = LiveQuota(
        helper=scratch / "statusline",
        live_file=scratch / "live" / "1.json",
        user_settings=None,
        cache_path=scratch / "quota.json",
        accounts=lambda: ACCOUNTS,
    )
    supervisor, _store, _keychain = make_supervisor(
        scratch, next_account, Settings(), agy_bin=agy_bin, live=live
    )
    with contextlib.ExitStack() as stack:
        if stand_in := os.environ.get(STAND_IN_ENV):
            stack.enter_context(mock.patch.object(agy_process, "AGY_AUTO_BIN", Path(stand_in)))
        return supervisor.run(args)


if __name__ == "__main__":
    sys.exit(main())
