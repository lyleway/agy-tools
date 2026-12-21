"""A home folder as agy-bar 1.5.7 leaves it, rebuilt from the fixtures its own installer made.

To try the migration against another release, make its fixtures with
`scripts/make_agy_bar_fixtures.py PACKAGE_DIR OUT_DIR` and run the tests with `AGY_BAR_FIXTURES`
set to `OUT_DIR`.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

FIXTURES = Path(
    os.environ.get("AGY_BAR_FIXTURES") or Path(__file__).parent / "fixtures" / "agy_bar" / "v1.5.7"
)
# agy-bar is a macOS tool: its files are rebuilt with the paths a Mac has.
MACOS_ONLY = unittest.skipIf(sys.platform == "win32", "agy-bar is a macOS tool")
# Beside the files of a scenario: the keychain items agy-bar made, `{service: {account: secret}}`.
KEYCHAIN_FILE = "_keychain.json"


def unpack(scenario: str, home: Path) -> dict[str, dict[str, str]]:
    """Write the files of `scenario` under `home`; the keychain items agy-bar would have made."""
    source = FIXTURES / scenario
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if path.is_dir() or relative.as_posix() == KEYCHAIN_FILE:
            continue
        target = home / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            path.read_text(encoding="utf-8").replace("{HOME}", home.as_posix()), encoding="utf-8"
        )
        target.chmod(path.stat().st_mode & 0o777)
    keychain = source / KEYCHAIN_FILE
    if not keychain.is_file():
        return {}
    items: dict[str, dict[str, str]] = json.loads(keychain.read_text(encoding="utf-8"))
    return items
