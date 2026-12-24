"""The `agy-auto` an inline-command run puts in place of the real one.

The real `agy-auto --inline` reads the keychain and the account list of whoever runs it, which a
test must not touch. This one answers the same way (`inline_hook.respond`) from the scratch machine
the run set up: simulated accounts in a file keychain, and the sandbox's own hooks and skills.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import date
from pathlib import Path

from agylib.accounts import AccountStore
from agylib.inline_accounts import load_roster
from agylib.inline_doctor import collect_health
from agylib.inline_hook import respond
from agylib.inline_stats import stats_reply
from agylib.journal import Journal
from agylib.paths import HOOK_BIN
from agylib.stats_query import Query
from agylib.stats_refresh import Root, StatsSettings
from tests.support import FileKeychain

SCRATCH_ENV = "AGY_E2E_SCRATCH"
GROUP = "G"


def skills_dir(scratch: Path) -> Path:
    """Where agy looks for global skills in the run's sandbox (`selftest.prepare_sandbox`)."""
    return scratch / "gemini" / "antigravity-cli" / "skills"


def main() -> int:
    if sys.argv[1:] != ["--inline"]:
        # Anything else is not ours: the guard goes on as if this had not been asked.
        return 1
    scratch = Path(os.environ[SCRATCH_ENV])
    gemini = scratch / "gemini"
    store = AccountStore(FileKeychain(scratch / "keychain.json"), scratch / "slot.lock")
    weights = scratch / "weights.json"
    usage = StatsSettings(
        roots=(Root("cli", gemini / "antigravity-cli" / "conversations"),),
        ledger_file=scratch / "usage-stats.json",
        lock_file=scratch / "usage-stats.lock",
        rates_file=scratch / "usage-rates.json",
        accounts_file=scratch / "usage-accounts.jsonl",
    )

    def stats(query: Query) -> str:
        return stats_reply(query, usage, today=date.today(), start_reader=lambda: None)

    reply = respond(
        sys.stdin.read(),
        os.environ,
        lambda: load_roster(
            store,
            time.time(),
            scratch / "accounts.txt",
            scratch / "groups.json",
            scratch / "quota.json",
            scratch / "models.json",
            weights,
        ),
        lambda: collect_health(
            os.environ,
            scratch / "hud.json",
            scratch / "title.json",
            gemini / "config" / "hooks.json",
            HOOK_BIN,
            skills_dir(scratch),
        ),
        Journal(scratch / "journal.log"),
        stats,
        weights,
    )
    if reply is None:
        return 1
    print(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
