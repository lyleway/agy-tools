"""Process entry for the TUI end-to-end run: the supervisor driving the real agy on a pty.

Usage: python -m tests.tui_harness <scratch dir> <agy binary> [agy args...]
Accounts are simulated (a/b/c in a file keychain, rotated on every quota error): the real
agy reads the real login by itself, so only the swap bookkeeping is exercised here.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Sequence
from pathlib import Path

from agylib.accounts import AccountStore
from agylib.selection import Choice, Family
from agylib.supervisor_settings import Settings
from tests.support import make_supervisor


def next_account(
    _store: AccountStore,
    accounts: Sequence[str],
    current: str,
    _family: Family | None,
    _cancel: threading.Event,
) -> Choice | None:
    others = [email for email in accounts if email != current]
    return Choice(others[0], 90) if others else None


def main() -> int:
    scratch, agy_bin, args = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    supervisor, _store, _keychain = make_supervisor(
        scratch, next_account, Settings(), agy_bin=agy_bin
    )
    return supervisor.run(args)


if __name__ == "__main__":
    sys.exit(main())
