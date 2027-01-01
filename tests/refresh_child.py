"""Child process of the termination tests: a refresh whose first probe never finishes."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from unittest import mock

from agylib import refresh
from agylib.account_probe import ProbeResult
from agylib.accounts import AccountStore
from agylib.probe_home import ProbeHome
from agylib.quota import AccountQuota
from agylib.termination import exit_on_termination
from tests.support import ACCOUNTS, FileKeychain


def main() -> None:
    tmp = Path(sys.argv[1])
    store = AccountStore(FileKeychain(tmp / "keychain.json"), tmp / "slot.lock")
    stop_stuck = threading.Event()

    def stuck(
        _home: ProbeHome, _raw: str, *, cancel: threading.Event | None = None, **_kwargs: object
    ) -> ProbeResult:
        (tmp / "probing").touch()
        # A real probe stops as soon as it is cancelled; so does this one.
        while not stop_stuck.is_set() and not (cancel is not None and cancel.is_set()):
            time.sleep(0.02)
        return ProbeResult(AccountQuota("ok"))

    with (
        exit_on_termination(),
        mock.patch.object(refresh, "probe_account", side_effect=stuck),
    ):
        try:
            refresh.refresh_stale(
                store,
                ACCOUNTS,
                cache_path=tmp / "cache.json",
                catalog_path=tmp / "models.json",
                warmup_path=tmp / "warmup.json",
                home_root=tmp / "homes",
            )
        finally:
            stop_stuck.set()


if __name__ == "__main__":
    main()
