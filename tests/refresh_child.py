"""Child process of the termination tests: a refresh whose first probe never finishes."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from unittest import mock

from agylib import refresh
from agylib.accounts import AccountStore
from agylib.cloud_probe import CloudProbeResult
from agylib.quota import AccountQuota
from agylib.termination import exit_on_termination
from tests.support import ACCOUNTS, FileKeychain


def main() -> None:
    tmp = Path(sys.argv[1])
    store = AccountStore(FileKeychain(tmp / "keychain.json"), tmp / "slot.lock")
    stop_stuck = threading.Event()

    def stuck(
        _raw: str, *, need_models: bool = True, **_kwargs: object
    ) -> CloudProbeResult:
        _ = need_models
        (tmp / "probing").touch()
        stop_stuck.wait(60)
        return CloudProbeResult(quota=AccountQuota("ok"))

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
            )
        finally:
            stop_stuck.set()


if __name__ == "__main__":
    main()
